from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

DocumentType = Literal[
    "book",
    "research_paper",
    "technical_publication",
    "article",
    "manual",
    "report",
    "dataset",
    "image_diagram",
    "other",
]

DocumentStatus = Literal[
    "uploaded",
    "queued",
    "processing",
    "processed",
    "failed",
    "archived",
]


@dataclass(slots=True)
class SourceDocumentRecord:
    """Domain representation of a row in public.source_documents."""

    id: UUID
    title: str
    author: str | None
    publisher: str | None
    publication_year: int | None
    edition: str | None
    document_type: DocumentType
    language: str
    description: str | None
    file_name: str
    mime_type: str
    file_size_bytes: int
    sha256_hash: str
    storage_bucket: str
    storage_path: str
    page_count: int | None
    status: DocumentStatus
    metadata_json: dict[str, Any]
    created_at: datetime
    updated_at: datetime
