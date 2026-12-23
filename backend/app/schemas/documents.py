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


class SignedUploadUrlRequest(BaseModel):
    file_name: str = Field(..., min_length=1, max_length=255)
    file_size_bytes: int = Field(..., gt=0)
    mime_type: str | None = Field(default=None, max_length=150)
    sha256_hash: str = Field(..., min_length=64, max_length=64, pattern=r"^[0-9a-fA-F]{64}$")


class SignedUploadUrlResponse(BaseModel):
    document_id: UUID
    storage_bucket: str
    storage_path: str
    upload_url: str
    mime_type: str
    file_name: str


class RegisterUploadedDocumentRequest(BaseModel):
    document_id: UUID
    storage_path: str = Field(..., min_length=1, max_length=500)
    file_name: str = Field(..., min_length=1, max_length=255)
    file_size_bytes: int = Field(..., gt=0)
    mime_type: str | None = Field(default=None, max_length=150)
    sha256_hash: str = Field(..., min_length=64, max_length=64, pattern=r"^[0-9a-fA-F]{64}$")
    title: str = Field(..., min_length=1, max_length=300)
    document_type: DocumentType = "other"
    author: str | None = Field(default=None, max_length=200)
    publisher: str | None = Field(default=None, max_length=200)
    publication_year: int | None = Field(default=None, ge=1800, le=2200)
    edition: str | None = Field(default=None, max_length=100)
    language: str = Field(default="en", min_length=2, max_length=16)
    description: str | None = Field(default=None, max_length=2000)
