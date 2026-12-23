"""Docling-based document parser preserving page numbers, headings, tables, and captions."""

import csv
import importlib.util
import logging
from pathlib import Path
import re
from typing import Any

from app.pipeline.pymupdf_parser import is_pymupdf_available, parse_pdf_with_pymupdf
from app.pipeline.types import PageSummary, ParsedDocument, ParsedElement

logger = logging.getLogger(__name__)

PIPELINE_VERSION = "pymupdf+docling-v1"
_PLAIN_TEXT_EXTENSIONS = {".txt", ".md"}
_NUMBERED_HEADING_RE = re.compile(r"^\d+(?:\.\d+)*\.?\s+[A-Z][^\n]{2,110}$")


def is_docling_available() -> bool:
    """Return True if the docling package is installed without importing PyTorch eagerly."""
    return importlib.util.find_spec("docling") is not None


def _extract_provenance(item: Any) -> tuple[int | None, dict[str, Any] | None]:
    """Safely extract 1-based page number and bounding box from a Docling item."""
    prov_list = getattr(item, "prov", None) or []
    if not prov_list:
        return None, None
    first = prov_list[0]
    page_no = getattr(first, "page_no", None)
    bbox = getattr(first, "bbox", None)
    bbox_json: dict[str, Any] | None = None
    if bbox is not None:
        try:
            bbox_json = {
                "l": float(bbox.l),
                "t": float(bbox.t),
                "r": float(bbox.r),
                "b": float(bbox.b),
                "coord_origin": str(getattr(bbox, "coord_origin", "")),
            }
        except (TypeError, ValueError, AttributeError):
            bbox_json = None
    return (int(page_no) if page_no is not None else None), bbox_json


def _table_to_structured(table_item: Any, doc: Any) -> tuple[str, dict[str, Any] | None]:
    """Export a Docling table item as Markdown text + structured JSON rows/headers."""
    markdown_text = ""
    structured: dict[str, Any] | None = None

    try:
        markdown_text = table_item.export_to_markdown(doc=doc) or ""
    except TypeError:
        markdown_text = table_item.export_to_markdown() or ""
    except Exception as exc:
        logger.warning("Table markdown export failed: %s", exc)

    try:
        df = table_item.export_to_dataframe(doc=doc)
        headers = [str(c) for c in df.columns.tolist()]
        rows = [["" if v is None else str(v) for v in row] for row in df.values.tolist()]
        structured = {"headers": headers, "rows": rows, "row_count": len(rows)}
        if not markdown_text and headers:
            markdown_text = " | ".join(headers)
    except Exception as exc:
        logger.warning("Table dataframe export skipped: %s", exc)

    return markdown_text.strip(), structured


def _parse_plain_text(file_path: Path) -> ParsedDocument:
    """Fast deterministic parser for UTF-8 plain text and markdown files."""
    text = file_path.read_text(encoding="utf-8", errors="replace")
    elements: list[ParsedElement] = []
    current_heading: str | None = None

    for block in text.split("\n\n"):
        cleaned = block.strip()
        if not cleaned:
            continue
        is_md_heading = file_path.suffix.lower() == ".md" and cleaned.startswith("#")
        is_numbered_heading = (
            "\n" not in cleaned
            and not cleaned.endswith(".")
            and bool(_NUMBERED_HEADING_RE.match(cleaned))
        )
        if is_md_heading or is_numbered_heading:
            heading = cleaned.lstrip("#").strip() if is_md_heading else cleaned
            current_heading = heading
            elements.append(
                ParsedElement(
                    element_type="heading",
                    content=heading,
                    page_start=1,
                    page_end=1,
                    section_heading=heading,
                )
            )
        else:
            elements.append(
                ParsedElement(
                    element_type="text",
                    content=cleaned,
                    page_start=1,
                    page_end=1,
                    section_heading=current_heading,
                )
            )

    return ParsedDocument(
        parser_name="plain-text-utf8",
        page_count=1,
        elements=elements,
        pages=[
            PageSummary(
                page_number=1,
                ocr_applied=False,
                has_tables=False,
                has_images=False,
                extracted_text_length=len(text),
            )
        ],
    )


def _parse_csv(file_path: Path) -> ParsedDocument:
    """Deterministic parser for CSV datasets preserving headers and rows as a table record."""
    with file_path.open("r", encoding="utf-8", errors="replace", newline="") as handle:
        reader = list(csv.reader(handle))

    if not reader:
        return ParsedDocument(
            parser_name="csv-table",
            page_count=1,
            elements=[],
            pages=[PageSummary(page_number=1, has_tables=False, extracted_text_length=0)],
        )

    headers = reader[0]
    rows = reader[1:]
    preview_lines = [" | ".join(headers), " | ".join("---" for _ in headers)]
    for row in rows[:50]:
        preview_lines.append(" | ".join(row))
    if len(rows) > 50:
        preview_lines.append(f"... ({len(rows) - 50} more rows stored in structured_json)")
    markdown = "\n".join(preview_lines)

    return ParsedDocument(
        parser_name="csv-table",
        page_count=1,
        elements=[
            ParsedElement(
                element_type="table",
                title=file_path.stem,
                content=markdown,
                page_start=1,
                page_end=1,
                structured_json={"headers": headers, "rows": rows, "row_count": len(rows)},
            )
        ],
        pages=[
            PageSummary(
                page_number=1,
                ocr_applied=False,
                has_tables=True,
                has_images=False,
                extracted_text_length=len(markdown),
            )
        ],
    )


def parse_document_file(file_path: Path, original_ext: str) -> ParsedDocument:
    """Parse an agricultural document using PyMuPDF (fast text PDFs) or Docling (OCR/complex)."""
    ext = original_ext.lower()
    if ext in _PLAIN_TEXT_EXTENSIONS:
        return _parse_plain_text(file_path)
    if ext == ".csv":
        return _parse_csv(file_path)

    # Primary fast path for PDFs: PyMuPDF preserves exact page numbers, headings, paragraphs & tables
    # without loading PyTorch or downloading multi-GB OCR models.
    if ext == ".pdf" and is_pymupdf_available():
        mu_result = parse_pdf_with_pymupdf(file_path)
        if not mu_result.needs_ocr_fallback:
            if mu_result.low_text_pages:
                sample = mu_result.low_text_pages[:15]
                logger.info(
                    "PyMuPDF parsed '%s' (%d pages, %d chars; %d low-text/image page(s) e.g. %s)",
                    file_path.name,
                    mu_result.document.page_count,
                    mu_result.total_extracted_chars,
                    len(mu_result.low_text_pages),
                    sample,
                )
            else:
                logger.info(
                    "PyMuPDF parsed '%s' cleanly (%d pages, %d chars)",
                    file_path.name,
                    mu_result.document.page_count,
                    mu_result.total_extracted_chars,
                )
            return mu_result.document

        logger.warning(
            "PDF '%s' appears scanned or image-only (%d/%d low-text pages, %d total chars). "
            "Falling back to Docling OCR.",
            file_path.name,
            len(mu_result.low_text_pages),
            mu_result.document.page_count,
            mu_result.total_extracted_chars,
        )
        if not is_docling_available():
            raise RuntimeError(
                "This PDF appears to be scanned/image-only with insufficient embedded text. "
                "Docling OCR is required but not installed in this environment."
            )

    if not is_docling_available():
        raise RuntimeError(
            "Docling is not installed in the backend environment. "
            "Install it with `pip install -r requirements-docling.txt` to parse scanned PDFs, DOCX, XLSX, and image files."
        )

    # Lazy import keeps FastAPI startup fast
    from docling.document_converter import DocumentConverter
    from docling_core.types.doc import PictureItem, SectionHeaderItem, TableItem, TextItem

    converter = DocumentConverter()
    result = converter.convert(str(file_path))
    doc = result.document

    elements: list[ParsedElement] = []
    page_stats: dict[int, PageSummary] = {}
    current_heading: str | None = None

    def ensure_page(page_no: int | None) -> PageSummary | None:
        if page_no is None or page_no < 1:
            return None
        if page_no not in page_stats:
            page_stats[page_no] = PageSummary(page_number=page_no)
        return page_stats[page_no]

    for item, _level in doc.iterate_items():
        page_no, bbox_json = _extract_provenance(item)
        summary = ensure_page(page_no)

        if isinstance(item, SectionHeaderItem):
            heading = (item.text or "").strip()
            if heading:
                current_heading = heading
                elements.append(
                    ParsedElement(
                        element_type="heading",
                        content=heading,
                        page_start=page_no,
                        page_end=page_no,
                        section_heading=heading,
                        bounding_box_json=bbox_json,
                    )
                )
                if summary:
                    summary.extracted_text_length += len(heading)
            continue

        if isinstance(item, TableItem):
            md_text, structured = _table_to_structured(item, doc)
            if md_text:
                elements.append(
                    ParsedElement(
                        element_type="table",
                        title=current_heading or "Extracted Table",
                        content=md_text,
                        page_start=page_no,
                        page_end=page_no,
                        section_heading=current_heading,
                        structured_json=structured,
                        bounding_box_json=bbox_json,
                    )
                )
                if summary:
                    summary.has_tables = True
                    summary.extracted_text_length += len(md_text)
            continue

        if isinstance(item, PictureItem):
            caption_text = ""
            try:
                caption_text = (item.caption_text(doc=doc) or "").strip()
            except Exception:
                caption_text = ""
            if summary:
                summary.has_images = True
            if caption_text:
                elements.append(
                    ParsedElement(
                        element_type="figure_caption",
                        title=current_heading or "Figure Caption",
                        content=caption_text,
                        page_start=page_no,
                        page_end=page_no,
                        section_heading=current_heading,
                        bounding_box_json=bbox_json,
                    )
                )
                if summary:
                    summary.extracted_text_length += len(caption_text)
            continue

        if isinstance(item, TextItem):
            text = (item.text or "").strip()
            if text:
                elements.append(
                    ParsedElement(
                        element_type="text",
                        content=text,
                        page_start=page_no,
                        page_end=page_no,
                        section_heading=current_heading,
                        bounding_box_json=bbox_json,
                    )
                )
                if summary:
                    summary.extracted_text_length += len(text)

    pages = [page_stats[k] for k in sorted(page_stats)]
    page_count = max((p.page_number for p in pages), default=len(getattr(doc, "pages", {}) or {}) or 0)

    # Mark OCR flag when parsing raster images
    if ext in {".png", ".jpg", ".jpeg", ".webp"}:
        for p in pages:
            p.ocr_applied = True

    return ParsedDocument(
        parser_name=f"docling ({PIPELINE_VERSION})",
        page_count=page_count,
        elements=elements,
        pages=pages,
    )
