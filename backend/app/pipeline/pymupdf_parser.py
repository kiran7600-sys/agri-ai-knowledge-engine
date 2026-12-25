"""Fast, accurate PyMuPDF parser for text-based agricultural PDFs.

Preserves exact 1-based page numbers, typography-based headings, paragraphs,
reading order, native vector tables, and figure/table captions — without loading
PyTorch or downloading multi-GB ML models. Detects scanned/image-only PDFs so
the caller can fall back to Docling OCR when appropriate.
"""

from collections import Counter
from dataclasses import dataclass, field
import importlib.util
import logging
from pathlib import Path
import re
from typing import Any

from app.pipeline.types import PageSummary, ParsedDocument, ParsedElement

logger = logging.getLogger(__name__)

PYMUPDF_PIPELINE_VERSION = "pymupdf-v1"
_MIN_CHARS_FOR_TEXT_PAGE = 50
_SCANNED_PAGE_RATIO_THRESHOLD = 0.60
_BOLD_FONT_FLAG = 16
_CAPTION_RE = re.compile(r"^(?:figure|fig\.?|table|box|plate)\s+\d+(?:\.\d+)*\b", re.IGNORECASE)
_BARE_CAPTION_LABEL_RE = re.compile(
    r"^(?:figure|fig\.?|table|box|plate)\s+\d+(?:\.\d+)*[a-z]?\.?$",
    re.IGNORECASE,
)
_RUNNING_HEADER_RE = re.compile(
    r"^\d{1,4}\s+(?:chapter\s+\d+|\d+(?:\.\d+){1,3})\s+[A-Z][^.!?\n]{2,90}$",
    re.IGNORECASE,
)
_NUMBERED_HEADING_RE = re.compile(
    r"^(?:chapter\s+\d+|section\s+\d+|\d+(?:\.\d+){0,3}\.?)\s+[A-Z]",
    re.IGNORECASE,
)
_HYPHEN_WRAP_RE = re.compile(r"([A-Za-z]{2,})-\s*\n\s*([a-z]{2,})")
_MULTI_SPACE_RE = re.compile(r"[ \t]{2,}")
_ALPHA_NUM_RE = re.compile(r"[A-Za-z0-9]")


def is_pymupdf_available() -> bool:
    """Return True if PyMuPDF is installed."""
    return importlib.util.find_spec("pymupdf") is not None


@dataclass(slots=True)
class PyMuPDFParseResult:
    document: ParsedDocument
    needs_ocr_fallback: bool
    low_text_pages: list[int] = field(default_factory=list)
    total_extracted_chars: int = 0
    complex_table_pages: list[int] = field(default_factory=list)


def _clean_block_text(raw: str) -> str:
    """Join wrapped PDF lines cleanly while repairing end-of-line hyphenation."""
    text = raw.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        return ""
    # Repair line-break hyphenations like "culti-\nvation" -> "cultivation"
    text = _HYPHEN_WRAP_RE.sub(r"\1\2", text)
    # Collapse single line wraps inside a paragraph block into spaces
    lines = [line.strip() for line in text.split("\n") if line.strip()]
    joined = " ".join(lines)
    return _MULTI_SPACE_RE.sub(" ", joined).strip()


def _bbox_to_dict(bbox: tuple[float, float, float, float] | list[float] | None) -> dict[str, Any] | None:
    if not bbox or len(bbox) != 4:
        return None
    try:
        return {
            "l": round(float(bbox[0]), 2),
            "t": round(float(bbox[1]), 2),
            "r": round(float(bbox[2]), 2),
            "b": round(float(bbox[3]), 2),
            "coord_origin": "TOPLEFT",
        }
    except (TypeError, ValueError):
        return None


def _analyze_block_typography(block: dict[str, Any]) -> tuple[str, float, bool]:
    """Extract cleaned text, dominant font size (char-weighted), and boldness for a text block."""
    line_texts: list[str] = []
    size_weights: Counter[float] = Counter()
    bold_chars = 0
    total_chars = 0

    for line in block.get("lines") or []:
        spans = line.get("spans") or []
        parts: list[str] = []
        for span in spans:
            st = span.get("text") or ""
            if not st:
                continue
            parts.append(st)
            non_ws = len(st.strip())
            if non_ws == 0:
                continue
            sz = round(float(span.get("size") or 0.0), 1)
            if sz > 0:
                size_weights[sz] += non_ws
            font_name = (span.get("font") or "").lower()
            flags = int(span.get("flags") or 0)
            is_bold = bool(flags & _BOLD_FONT_FLAG) or any(
                k in font_name for k in ("bold", "black", "heavy", "demi", "semibold")
            )
            if is_bold:
                bold_chars += non_ws
            total_chars += non_ws
        joined_line = "".join(parts).strip()
        if joined_line:
            line_texts.append(joined_line)

    cleaned = _clean_block_text("\n".join(line_texts))
    dominant_size = size_weights.most_common(1)[0][0] if size_weights else 0.0
    mostly_bold = total_chars > 0 and (bold_chars / total_chars) >= 0.70
    return cleaned, dominant_size, mostly_bold


def _estimate_body_font_size(doc: Any, sample_pages: int = 60) -> float:
    """Estimate document body font size using character-weighted mode across sampled pages."""
    weights: Counter[float] = Counter()
    total = len(doc)
    if total == 0:
        return 10.0

    step = max(1, total // sample_pages)
    for page_idx in range(0, total, step):
        try:
            page_dict = doc[page_idx].get_text("dict")
        except Exception:
            continue
        for block in page_dict.get("blocks") or []:
            if block.get("type") != 0:
                continue
            for line in block.get("lines") or []:
                for span in line.get("spans") or []:
                    st = (span.get("text") or "").strip()
                    if len(st) < 4:
                        continue
                    sz = round(float(span.get("size") or 0.0), 1)
                    if 5.0 <= sz <= 30.0:
                        weights[sz] += len(st)

    if not weights:
        return 10.0
    return float(weights.most_common(1)[0][0])


def _is_heading(text: str, font_size: float, mostly_bold: bool, body_size: float) -> bool:
    if not text or len(text) > 140 or len(text) < 2:
        return False
    if len(_ALPHA_NUM_RE.findall(text)) < 2:
        return False
    if _CAPTION_RE.match(text):
        return False
    # Ignore pure page numbers or running citation lines
    if text.isdigit():
        return False
    if text.endswith((",", ";")):
        return False
    # Clearly larger font than body text -> heading
    if body_size > 0 and font_size >= (body_size * 1.18):
        return True
    # Explicit chapter / numbered section headings
    if _NUMBERED_HEADING_RE.match(text) and not text.endswith(".") and len(text) <= 110:
        return True
    # Bold short line without trailing period -> subheading
    if mostly_bold and len(text) <= 95 and not text.endswith("."):
        return True
    return False


def _table_rows_to_markdown(rows: list[list[Any]]) -> tuple[str, dict[str, Any] | None]:
    if not rows:
        return "", None
    normalized = [
        ["" if cell is None else _clean_block_text(str(cell)) for cell in row]
        for row in rows
    ]
    # Skip completely empty tables
    if not any(any(cell for cell in row) for row in normalized):
        return "", None
    headers = normalized[0]
    body_rows = normalized[1:]
    col_count = max(len(r) for r in normalized)
    headers = headers + [""] * (col_count - len(headers))
    md_lines = [
        " | ".join(headers),
        " | ".join("---" for _ in range(col_count)),
    ]
    for r in body_rows:
        padded = r + [""] * (col_count - len(r))
        md_lines.append(" | ".join(padded))
    structured = {
        "headers": headers,
        "rows": [r + [""] * (col_count - len(r)) for r in body_rows],
        "row_count": len(body_rows),
    }
    return "\n".join(md_lines).strip(), structured


def _rect_overlaps_any(bbox: tuple[float, float, float, float], rects: list[tuple[float, float, float, float]]) -> bool:
    if not rects:
        return False
    x0, y0, x1, y1 = bbox
    area = max(0.0, x1 - x0) * max(0.0, y1 - y0)
    if area <= 0:
        return False
    for rx0, ry0, rx1, ry1 in rects:
        ix0 = max(x0, rx0)
        iy0 = max(y0, ry0)
        ix1 = min(x1, rx1)
        iy1 = min(y1, ry1)
        if ix1 > ix0 and iy1 > iy0:
            inter = (ix1 - ix0) * (iy1 - iy0)
            if inter / area >= 0.50:
                return True
    return False


def parse_pdf_with_pymupdf(file_path: Path) -> PyMuPDFParseResult:
    """Parse a PDF using PyMuPDF, preserving exact page numbers, headings, tables, and captions."""
    import pymupdf as fitz

    elements: list[ParsedElement] = []
    pages: list[PageSummary] = []
    low_text_pages: list[int] = []
    complex_table_pages: list[int] = []
    total_chars = 0
    current_heading: str | None = None

    with fitz.open(str(file_path)) as doc:
        page_count = len(doc)
        body_font_size = _estimate_body_font_size(doc)
        logger.info(
            "PyMuPDF opened '%s' (%d pages, estimated body font=%.1fpt)",
            file_path.name,
            page_count,
            body_font_size,
        )

        for page_idx in range(page_count):
            page_number = page_idx + 1
            page = doc[page_idx]
            has_images = False
            has_tables = False
            page_chars = 0

            try:
                has_images = len(page.get_images(full=False)) > 0
            except Exception:
                has_images = False

            # Detect structured tables only when the page has vector lines/rules (keeps text pages instant)
            table_bboxes: list[tuple[float, float, float, float]] = []
            try:
                drawings_count = len(page.get_drawings())
            except Exception:
                drawings_count = 0

            if drawings_count >= 6 and hasattr(page, "find_tables"):
                try:
                    finder = page.find_tables()
                    for tbl in getattr(finder, "tables", None) or []:
                        rows = tbl.extract() or []
                        if len(rows) >= 2 and max((len(r) for r in rows), default=0) >= 2:
                            md_text, structured = _table_rows_to_markdown(rows)
                            if md_text:
                                t_bbox = tuple(float(v) for v in tbl.bbox)
                                table_bboxes.append(t_bbox)  # type: ignore[arg-type]
                                elements.append(
                                    ParsedElement(
                                        element_type="table",
                                        title=current_heading or "Extracted Table",
                                        content=md_text,
                                        page_start=page_number,
                                        page_end=page_number,
                                        section_heading=current_heading,
                                        structured_json=structured,
                                        bounding_box_json=_bbox_to_dict(t_bbox),
                                    )
                                )
                                has_tables = True
                                page_chars += len(md_text)
                except Exception as exc:
                    logger.debug("Table detection skipped on page %d: %s", page_number, exc)
                    complex_table_pages.append(page_number)

            # Extract text blocks in stream/reading order
            try:
                page_dict = page.get_text("dict")
            except Exception as exc:
                logger.warning("PyMuPDF text extraction failed on page %d: %s", page_number, exc)
                page_dict = {"blocks": []}

            pending_caption_label: str | None = None
            pending_caption_bbox: dict[str, Any] | None = None

            for block in page_dict.get("blocks") or []:
                btype = block.get("type")
                if btype == 1:
                    has_images = True
                    continue
                if btype != 0:
                    continue

                bbox = block.get("bbox")
                if bbox and len(bbox) == 4 and _rect_overlaps_any(tuple(bbox), table_bboxes):
                    continue

                cleaned, font_size, mostly_bold = _analyze_block_typography(block)
                if not cleaned:
                    continue

                bbox_dict = _bbox_to_dict(bbox)
                page_chars += len(cleaned)

                # Skip pure running page headers (e.g. "35 1.3 Morphology and anatomy")
                if _RUNNING_HEADER_RE.match(cleaned):
                    continue

                # If previous block was a bare "FIG. X.Y" label, attach the next short descriptive block as its caption
                if pending_caption_label is not None:
                    if len(cleaned) <= 450 and not _CAPTION_RE.match(cleaned) and not _is_heading(cleaned, font_size, mostly_bold, body_font_size):
                        elements.append(
                            ParsedElement(
                                element_type="figure_caption",
                                title=current_heading or "Figure / Table Caption",
                                content=f"{pending_caption_label}: {cleaned}",
                                page_start=page_number,
                                page_end=page_number,
                                section_heading=current_heading,
                                bounding_box_json=pending_caption_bbox or bbox_dict,
                            )
                        )
                        pending_caption_label = None
                        pending_caption_bbox = None
                        continue
                    # Flush unmatched bare label so audit trail preserves it
                    pending_caption_label = None
                    pending_caption_bbox = None

                if _BARE_CAPTION_LABEL_RE.match(cleaned):
                    pending_caption_label = cleaned
                    pending_caption_bbox = bbox_dict
                    continue

                if _CAPTION_RE.match(cleaned) and len(cleaned) <= 500:
                    elements.append(
                        ParsedElement(
                            element_type="figure_caption",
                            title=current_heading or "Figure / Table Caption",
                            content=cleaned,
                            page_start=page_number,
                            page_end=page_number,
                            section_heading=current_heading,
                            bounding_box_json=bbox_dict,
                        )
                    )
                    continue

                if _is_heading(cleaned, font_size, mostly_bold, body_font_size):
                    current_heading = cleaned
                    elements.append(
                        ParsedElement(
                            element_type="heading",
                            content=cleaned,
                            page_start=page_number,
                            page_end=page_number,
                            section_heading=cleaned,
                            bounding_box_json=bbox_dict,
                        )
                    )
                    continue

                elements.append(
                    ParsedElement(
                        element_type="text",
                        content=cleaned,
                        page_start=page_number,
                        page_end=page_number,
                        section_heading=current_heading,
                        bounding_box_json=bbox_dict,
                    )
                )

            if page_chars < _MIN_CHARS_FOR_TEXT_PAGE:
                low_text_pages.append(page_number)
            total_chars += page_chars

            pages.append(
                PageSummary(
                    page_number=page_number,
                    ocr_applied=False,
                    has_tables=has_tables,
                    has_images=has_images,
                    extracted_text_length=page_chars,
                )
            )

    low_ratio = (len(low_text_pages) / page_count) if page_count > 0 else 1.0
    needs_ocr = (page_count > 0 and total_chars < 100) or (
        page_count > 0 and low_ratio >= _SCANNED_PAGE_RATIO_THRESHOLD
    )

    parser_label = f"pymupdf ({PYMUPDF_PIPELINE_VERSION})"
    return PyMuPDFParseResult(
        document=ParsedDocument(
            parser_name=parser_label,
            page_count=page_count,
            elements=elements,
            pages=pages,
        ),
        needs_ocr_fallback=needs_ocr,
        low_text_pages=low_text_pages,
        total_extracted_chars=total_chars,
        complex_table_pages=complex_table_pages,
    )
