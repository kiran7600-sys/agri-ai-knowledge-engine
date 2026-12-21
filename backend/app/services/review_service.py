"""Business logic for human review decisions, audit history, and real metrics."""

from dataclasses import asdict
from uuid import UUID

from fastapi import status

from app.core.config import Settings
from app.core.database import get_db_connection
from app.core.errors import AppError
from app.repositories.knowledge_repository import KnowledgeRepository
from app.repositories.review_repository import ReviewRepository
from app.schemas.processing import KnowledgeRecordResponse
from app.schemas.reviews import (
    DashboardMetricsResponse,
    KnowledgeReviewActionResponse,
    KnowledgeReviewHistoryResponse,
    KnowledgeReviewRequest,
    KnowledgeReviewResponse,
)


def submit_knowledge_review(
    settings: Settings,
    record_id: UUID,
    payload: KnowledgeReviewRequest,
) -> KnowledgeReviewActionResponse:
    """Apply an approve/edit/reject/needs_edit decision and record an audit trail entry."""
    comments = payload.comments.strip() if payload.comments and payload.comments.strip() else None
    reviewer_id = (
        payload.reviewer_id.strip()
        if payload.reviewer_id and payload.reviewer_id.strip()
        else None
    )

    with get_db_connection(settings) as conn:
        k_repo = KnowledgeRepository(conn)
        r_repo = ReviewRepository(conn)

        existing = k_repo.get_record(record_id)
        if existing is None:
            raise AppError(
                message="Knowledge record not found.",
                code="KNOWLEDGE_RECORD_NOT_FOUND",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        next_content = (
            payload.updated_content.strip()
            if payload.updated_content is not None
            else existing.content
        )
        if not next_content:
            raise AppError(
                message="Knowledge record content cannot be empty.",
                code="VALIDATION_ERROR",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        next_title = (
            (payload.updated_title.strip() or None)
            if payload.updated_title is not None
            else existing.title
        )
        content_changed = next_content != existing.content

        if payload.decision == "edited":
            next_status = existing.review_status
        else:
            next_status = payload.decision

        review = r_repo.apply_review(
            knowledge_record_id=record_id,
            decision=payload.decision,
            previous_content=existing.content,
            next_content=next_content,
            next_title=next_title,
            next_status=next_status,
            content_changed=content_changed,
            comments=comments,
            reviewer_id=reviewer_id,
        )
        updated_record = k_repo.get_record(record_id)

    return KnowledgeReviewActionResponse(
        record=KnowledgeRecordResponse(**asdict(updated_record)),  # type: ignore[arg-type]
        review=KnowledgeReviewResponse(**asdict(review)),
    )


def get_knowledge_review_history(
    settings: Settings,
    record_id: UUID,
) -> KnowledgeReviewHistoryResponse:
    with get_db_connection(settings) as conn:
        k_repo = KnowledgeRepository(conn)
        r_repo = ReviewRepository(conn)
        if k_repo.get_record(record_id) is None:
            raise AppError(
                message="Knowledge record not found.",
                code="KNOWLEDGE_RECORD_NOT_FOUND",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        items = r_repo.list_reviews(record_id)
    return KnowledgeReviewHistoryResponse(
        knowledge_record_id=record_id,
        items=[KnowledgeReviewResponse(**asdict(item)) for item in items],
        total=len(items),
    )


def get_dashboard_metrics(settings: Settings) -> DashboardMetricsResponse:
    with get_db_connection(settings) as conn:
        r_repo = ReviewRepository(conn)
        metrics = r_repo.get_dashboard_metrics()
    return DashboardMetricsResponse(**asdict(metrics))
