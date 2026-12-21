from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from app.models.documents import DocumentStatus, DocumentType


class SourceDocumentResponse(BaseModel):
    id: UUID
    title: str
    author: str | None = None
    publisher: str | None = None
    publication_year: int | None = None
    edition: str | None = None
    document_type: DocumentType
    language: str
    description: str | None = None
    file_name: str
    mime_type: str
    file_size_bytes: int
    sha256_hash: str
    storage_bucket: str
    storage_path: str
    page_count: int | None = None
    status: DocumentStatus
    metadata_json: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    updated_at: datetime


class SourceDocumentListResponse(BaseModel):
    items: list[SourceDocumentResponse]
    total: int
    limit: int
    offset: int


class SourceDocumentUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    author: str | None = Field(default=None, max_length=200)
    publisher: str | None = Field(default=None, max_length=200)
    publication_year: int | None = Field(default=None, ge=1800, le=2200)
    edition: str | None = Field(default=None, max_length=100)
    document_type: DocumentType | None = None
    language: str | None = Field(default=None, min_length=2, max_length=16)
    description: str | None = Field(default=None, max_length=2000)


class SignedDownloadUrlResponse(BaseModel):
    document_id: UUID
    file_name: str
    download_url: str
    expires_in_seconds: int
