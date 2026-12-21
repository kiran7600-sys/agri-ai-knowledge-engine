"""Business logic for enqueueing, tracking, and retrying document processing jobs."""

from dataclasses import asdict
from uuid import UUID

from fastapi import BackgroundTasks, status

from app.core.config import Settings
from app.core.database import get_db_connection
from app.core.errors import AppError
from app.models.processing import ProcessingJobLogRecord, ProcessingJobRecord
from app.pipeline.docling_parser import PIPELINE_VERSION
from app.pipeline.processor import run_processing_job_async
from app.repositories.processing_job_repository import ProcessingJobRepository
from app.repositories.source_document_repository import SourceDocumentRepository
from app.schemas.processing import (
    ProcessingJobDetailResponse,
    ProcessingJobListResponse,
    ProcessingJobLogResponse,
    ProcessingJobResponse,
)


def _job_to_response(record: ProcessingJobRecord) -> ProcessingJobResponse:
    return ProcessingJobResponse(**asdict(record))


def _log_to_response(record: ProcessingJobLogRecord) -> ProcessingJobLogResponse:
    return ProcessingJobLogResponse(**asdict(record))


def enqueue_document_processing(
    settings: Settings,
    document_id: UUID,
    background_tasks: BackgroundTasks,
) -> ProcessingJobResponse:
    """Create a processing job and schedule asynchronous background execution."""
    with get_db_connection(settings) as conn:
        doc_repo = SourceDocumentRepository(conn)
        job_repo = ProcessingJobRepository(conn)

        document = doc_repo.get_by_id(document_id)
        if document is None:
            raise AppError(
                message="Source document not found.",
                code="DOCUMENT_NOT_FOUND",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        active_job = job_repo.get_active_job_for_document(document_id)
        if active_job is not None:
            raise AppError(
                message="A processing job is already queued or running for this document.",
                code="JOB_ALREADY_ACTIVE",
                status_code=status.HTTP_409_CONFLICT,
                details={"job_id": str(active_job.id)},
            )

        job = job_repo.create_job(
            source_document_id=document_id,
            pipeline_version=PIPELINE_VERSION,
        )
        job_repo.append_log(
            job.id,
            stage="queued",
            level="INFO",
            message=f"Queued '{document.title}' for processing ({PIPELINE_VERSION}).",
        )

    background_tasks.add_task(run_processing_job_async, settings, job.id)
    return _job_to_response(job)


def list_processing_jobs(
    settings: Settings,
    *,
    job_status: str | None = None,
    limit: int = 25,
    offset: int = 0,
) -> ProcessingJobListResponse:
    with get_db_connection(settings) as conn:
        repo = ProcessingJobRepository(conn)
        items, total = repo.list_jobs(job_status=job_status, limit=limit, offset=offset)
    return ProcessingJobListResponse(
        items=[_job_to_response(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


def get_processing_job_detail(
    settings: Settings,
    job_id: UUID,
) -> ProcessingJobDetailResponse:
    with get_db_connection(settings) as conn:
        repo = ProcessingJobRepository(conn)
        job = repo.get_job(job_id)
        if job is None:
            raise AppError(
                message="Processing job not found.",
                code="JOB_NOT_FOUND",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        logs = repo.get_logs(job_id)

    return ProcessingJobDetailResponse(
        **asdict(job),
        logs=[_log_to_response(log) for log in logs],
    )


def retry_processing_job(
    settings: Settings,
    job_id: UUID,
    background_tasks: BackgroundTasks,
) -> ProcessingJobResponse:
    with get_db_connection(settings) as conn:
        repo = ProcessingJobRepository(conn)
        job = repo.get_job(job_id)
        if job is None:
            raise AppError(
                message="Processing job not found.",
                code="JOB_NOT_FOUND",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        if job.job_status in ("queued", "running"):
            raise AppError(
                message="Cannot retry a job that is already queued or running.",
                code="JOB_ALREADY_ACTIVE",
                status_code=status.HTTP_409_CONFLICT,
            )
        updated = repo.reset_for_retry(job_id, job.source_document_id)
        repo.append_log(
            job_id,
            stage="queued",
            level="INFO",
            message="Job re-queued manually for retry.",
        )

    background_tasks.add_task(run_processing_job_async, settings, job_id)
    return _job_to_response(updated)  # type: ignore[arg-type]
