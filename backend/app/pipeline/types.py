"""Intermediate data structures produced by the document processing pipeline."""

from dataclasses import dataclass, field
from typing import Any, Literal

ExtractedType = Literal["chunk", "table", "figure_caption", "fact"]


@dataclass(slots=True)
class ParsedElement:
    """Single extracted text block, table, or figure caption with page provenance."""

    element_type: Literal["text", "heading", "table", "figure_caption"]
    content: str
    page_start: int | None = None
    page_end: int | None = None
    section_heading: str | None = None
    title: str | None = None
    structured_json: dict[str, Any] | list[Any] | None = None
    bounding_box_json: dict[str, Any] | None = None


@dataclass(slots=True)
class PageSummary:
    """Per-page extraction summary stored in public.document_pages."""

    page_number: int
    ocr_applied: bool = False
    has_tables: bool = False
    has_images: bool = False
    extracted_text_length: int = 0


@dataclass(slots=True)
class ParsedDocument:
    """Normalized output of parsing one source document."""

    parser_name: str
    page_count: int
    elements: list[ParsedElement] = field(default_factory=list)
    pages: list[PageSummary] = field(default_factory=list)


@dataclass(slots=True)
class KnowledgeRecordDraft:
    """Ready-to-persist knowledge record retaining source/page provenance."""

    record_type: ExtractedType
    title: str | None
    content: str
    structured_json: dict[str, Any] | list[Any] | None = None
    page_start: int | None = None
    page_end: int | None = None
    section_heading: str | None = None
    bounding_box_json: dict[str, Any] | None = None
