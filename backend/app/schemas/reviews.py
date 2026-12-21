"""Pydantic schemas for knowledge reviews and real operational dashboard metrics."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from app.models.reviews import ReviewDecision
from app.schemas.processing import KnowledgeRecordResponse


class KnowledgeReviewRequest(BaseModel):
    decision: ReviewDecision
    updated_title: str | None = Field(default=None, max_length=300)
    updated_content: str | None = Field(default=None, min_length=1, max_length=50000)
    comments: str | None = Field(default=None, max_length=2000)
    reviewer_id: str | None = Field(default=None, max_length=120)


class KnowledgeReviewResponse(BaseModel):
    id: UUID
    knowledge_record_id: UUID
    reviewer_id: str | None = None
    decision: ReviewDecision
    previous_content: str | None = None
    updated_content: str | None = None
    comments: str | None = None
    reviewed_at: datetime


class KnowledgeReviewActionResponse(BaseModel):
    record: KnowledgeRecordResponse
    review: KnowledgeReviewResponse


class KnowledgeReviewHistoryResponse(BaseModel):
    knowledge_record_id: UUID
    items: list[KnowledgeReviewResponse]
    total: int


class DashboardMetricsResponse(BaseModel):
    source_documents_total: int
    documents_uploaded: int
    documents_processing: int
    documents_processed: int
    documents_failed: int
    jobs_queued: int
    jobs_running: int
    jobs_completed: int
    jobs_failed: int
    knowledge_total: int
    knowledge_pending: int
    knowledge_approved: int
    knowledge_rejected: int
    knowledge_needs_edit: int
    reviews_total: int
