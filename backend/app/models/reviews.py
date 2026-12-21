"""Domain models for human-in-the-loop knowledge reviews and dashboard metrics."""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID

ReviewDecision = Literal["approved", "rejected", "needs_edit", "edited"]


@dataclass(slots=True)
class KnowledgeReviewRecord:
    id: UUID
    knowledge_record_id: UUID
    reviewer_id: str | None
    decision: ReviewDecision
    previous_content: str | None
    updated_content: str | None
    comments: str | None
    reviewed_at: datetime


@dataclass(slots=True)
class DashboardMetrics:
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
