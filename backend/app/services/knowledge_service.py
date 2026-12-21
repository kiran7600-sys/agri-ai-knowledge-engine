"""Business logic for browsing and inspecting extracted knowledge records."""

from dataclasses import asdict
from uuid import UUID

from fastapi import status

from app.core.config import Settings
from app.core.database import get_db_connection
from app.core.errors import AppError
from app.repositories.knowledge_repository import KnowledgeRepository
from app.schemas.processing import KnowledgeRecordListResponse, KnowledgeRecordResponse


def list_knowledge_records(
    settings: Settings,
    *,
    search: str | None = None,
    record_type: str | None = None,
    review_status: str | None = None,
    source_document_id: UUID | None = None,
    limit: int = 25,
    offset: int = 0,
) -> KnowledgeRecordListResponse:
    with get_db_connection(settings) as conn:
        repo = KnowledgeRepository(conn)
        items, total = repo.list_records(
            search=search,
            record_type=record_type,
            review_status=review_status,
            source_document_id=source_document_id,
            limit=limit,
            offset=offset,
        )
    return KnowledgeRecordListResponse(
        items=[KnowledgeRecordResponse(**asdict(item)) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


def get_knowledge_record(settings: Settings, record_id: UUID) -> KnowledgeRecordResponse:
    with get_db_connection(settings) as conn:
        repo = KnowledgeRepository(conn)
        item = repo.get_record(record_id)
    if item is None:
        raise AppError(
            message="Knowledge record not found.",
            code="KNOWLEDGE_RECORD_NOT_FOUND",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    return KnowledgeRecordResponse(**asdict(item))
