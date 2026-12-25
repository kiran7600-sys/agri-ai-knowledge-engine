"""Provenance-preserving chunker for parsed agricultural documents."""

from app.pipeline.quality import classify_chunk_quality, merge_quality_audit
from app.pipeline.types import KnowledgeRecordDraft, ParsedElement


def _split_long_text(text: str, max_chars: int, overlap_chars: int) -> list[str]:
    """Split oversized text cleanly on paragraph, sentence, or word boundaries."""
    cleaned = text.strip()
    if len(cleaned) <= max_chars:
        return [cleaned] if cleaned else []

    chunks: list[str] = []
    start = 0
    total = len(cleaned)
    step_back = min(overlap_chars, max_chars // 4)

    while start < total:
        end = min(start + max_chars, total)
        if end < total:
            # Prefer breaking at double newline, newline, sentence end, or space
            for sep in ("\n\n", "\n", ". ", " "):
                split_at = cleaned.rfind(sep, start + max_chars // 2, end)
                if split_at != -1:
                    end = split_at + (1 if sep == ". " else len(sep))
                    break

        piece = cleaned[start:end].strip()
        if piece:
            chunks.append(piece)

        if end >= total:
            break
        start = max(start + 1, end - step_back)

    return chunks


def build_knowledge_drafts(
    elements: list[ParsedElement],
    *,
    max_chars: int = 1600,
    overlap_chars: int = 200,
) -> list[KnowledgeRecordDraft]:
    """Group consecutive text blocks under the same section while preserving page ranges."""
    drafts: list[KnowledgeRecordDraft] = []
    buffer_parts: list[str] = []
    buffer_section: str | None = None
    buffer_page_start: int | None = None
    buffer_page_end: int | None = None

    def flush_buffer() -> None:
        nonlocal buffer_parts, buffer_section, buffer_page_start, buffer_page_end
        if not buffer_parts:
            return
        combined = "\n\n".join(buffer_parts).strip()
        if combined:
            for piece in _split_long_text(combined, max_chars=max_chars, overlap_chars=overlap_chars):
                qa = classify_chunk_quality(content=piece, record_type="chunk")
                drafts.append(
                    KnowledgeRecordDraft(
                        record_type="chunk",
                        title=buffer_section,
                        content=piece,
                        structured_json=merge_quality_audit(None, qa),
                        page_start=buffer_page_start,
                        page_end=buffer_page_end,
                        section_heading=buffer_section,
                    )
                )
        buffer_parts = []
        buffer_page_start = None
        buffer_page_end = None

    for el in elements:
        text = el.content.strip()
        if not text:
            continue

        if el.element_type == "heading":
            flush_buffer()
            buffer_section = text
            continue

        if el.element_type in ("table", "figure_caption"):
            flush_buffer()
            rec_type = "table" if el.element_type == "table" else "figure_caption"
            qa = classify_chunk_quality(
                content=text,
                record_type=rec_type,
                structured_json=el.structured_json,
            )
            drafts.append(
                KnowledgeRecordDraft(
                    record_type=rec_type,
                    title=el.title or buffer_section,
                    content=text,
                    structured_json=merge_quality_audit(el.structured_json, qa),
                    page_start=el.page_start,
                    page_end=el.page_end or el.page_start,
                    section_heading=el.section_heading or buffer_section,
                    bounding_box_json=el.bounding_box_json,
                )
            )
            continue

        # Regular text block: flush if adding would exceed target chunk size or section changed
        candidate_len = sum(len(p) for p in buffer_parts) + len(buffer_parts) * 2 + len(text)
        if buffer_parts and (candidate_len > max_chars or el.section_heading != buffer_section and el.section_heading is not None):
            flush_buffer()
            if el.section_heading:
                buffer_section = el.section_heading

        if not buffer_parts:
            buffer_page_start = el.page_start
            buffer_page_end = el.page_end or el.page_start
            if el.section_heading:
                buffer_section = el.section_heading
        else:
            if el.page_start is not None:
                buffer_page_start = (
                    el.page_start
                    if buffer_page_start is None
                    else min(buffer_page_start, el.page_start)
                )
            end_candidate = el.page_end or el.page_start
            if end_candidate is not None:
                buffer_page_end = (
                    end_candidate
                    if buffer_page_end is None
                    else max(buffer_page_end, end_candidate)
                )

        buffer_parts.append(text)

    flush_buffer()
    return drafts
