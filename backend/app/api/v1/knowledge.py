from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.core.config import Settings, get_settings
from app.models.processing import RecordType, ReviewStatus
from app.schemas.processing import KnowledgeRecordListResponse, KnowledgeRecordResponse
from app.schemas.reviews import (
    KnowledgeReviewActionResponse,
    KnowledgeReviewHistoryResponse,
    KnowledgeReviewRequest,
)
from app.services.knowledge_service import get_knowledge_record, list_knowledge_records
from app.services.review_service import (
    get_knowledge_review_history,
    submit_knowledge_review,
)

router = APIRouter(prefix="/knowledge", tags=["Knowledge Library"])


@router.get(
    "",
    response_model=KnowledgeRecordListResponse,
    summary="Search and list extracted knowledge records with source citations",
)
def list_knowledge(
    search: str | None = Query(default=None, max_length=200),
    record_type: RecordType | None = Query(default=None),
    review_status: ReviewStatus | None = Query(default=None),
    source_document_id: UUID | None = Query(default=None),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    settings: Settings = Depends(get_settings),
) -> KnowledgeRecordListResponse:
    return list_knowledge_records(
        settings,
        search=search,
        record_type=record_type,
        review_status=review_status,
        source_document_id=source_document_id,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{record_id}",
    response_model=KnowledgeRecordResponse,
    summary="Get a single extracted knowledge record with provenance metadata",
)
def get_knowledge(
    record_id: UUID,
    settings: Settings = Depends(get_settings),
) -> KnowledgeRecordResponse:
    return get_knowledge_record(settings, record_id)


@router.post(
    "/{record_id}/review",
    response_model=KnowledgeReviewActionResponse,
    summary="Approve, edit, reject, or flag a knowledge record with audit trail",
)
def review_knowledge(
    record_id: UUID,
    payload: KnowledgeReviewRequest,
    settings: Settings = Depends(get_settings),
) -> KnowledgeReviewActionResponse:
    return submit_knowledge_review(settings, record_id, payload)


@router.get(
    "/{record_id}/reviews",
    response_model=KnowledgeReviewHistoryResponse,
    summary="List human review audit history for a knowledge record",
)
def knowledge_review_history(
    record_id: UUID,
    settings: Settings = Depends(get_settings),
) -> KnowledgeReviewHistoryResponse:
    return get_knowledge_review_history(settings, record_id)
