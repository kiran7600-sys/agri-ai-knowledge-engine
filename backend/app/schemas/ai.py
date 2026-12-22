"""Pydantic schemas for AI provider status, pgvector indexing, and retrieval testing."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.models.processing import RecordType, ReviewStatus

RetrievalMode = Literal["auto", "hybrid", "vector", "keyword"]
MatchMethod = Literal["vector", "keyword", "hybrid"]


class AIStatusResponse(BaseModel):
    llm_configured: bool
    llm_provider: str | None = None
    llm_model: str | None = None
    embedding_configured: bool
    embedding_provider: str | None = None
    embedding_model: str | None = None
    embedding_dimensions: int
    schema_vector_dimensions: int
    indexed_embeddings_count: int
    approved_records_count: int
    eligible_records_count: int
    supported_llm_providers: list[str]
    supported_embedding_providers: list[str]


class IndexEmbeddingsRequest(BaseModel):
    approved_only: bool = True
    limit: int = Field(default=50, ge=1, le=200)


class IndexEmbeddingsResponse(BaseModel):
    indexed_count: int
    skipped_count: int
    provider: str
    model: str
    dimensions: int


class RetrievalTestRequest(BaseModel):
    query: str = Field(..., min_length=2, max_length=1000)
    mode: RetrievalMode = "auto"
    approved_only: bool = False
    top_k: int = Field(default=5, ge=1, le=20)
    generate_answer: bool = True


class RetrievedChunk(BaseModel):
    knowledge_record_id: UUID
    source_document_id: UUID
    source_title: str | None = None
    source_file_name: str | None = None
    record_type: RecordType
    title: str | None = None
    section_heading: str | None = None
    content: str
    page_start: int | None = None
    page_end: int | None = None
    review_status: ReviewStatus
    match_method: MatchMethod
    score: float


class RetrievalTestResponse(BaseModel):
    query: str
    mode_used: str
    answer: str | None = None
    answer_provider: str | None = None
    answer_model: str | None = None
    answer_status_note: str | None = None
    citations: list[RetrievedChunk] = Field(default_factory=list)
    latency_ms: int
    log_id: UUID | None = None


class RetrievalTestLogItem(BaseModel):
    id: UUID
    query_text: str
    provider: str | None = None
    model_name: str | None = None
    retrieved_count: int
    response_text: str | None = None
    latency_ms: int | None = None
    created_at: datetime


class RetrievalTestLogListResponse(BaseModel):
    items: list[RetrievalTestLogItem]
    total: int
