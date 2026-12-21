from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, Query, status

from app.core.config import Settings, get_settings
from app.models.processing import JobStatus
from app.schemas.processing import (
    ProcessingJobDetailResponse,
    ProcessingJobListResponse,
    ProcessingJobResponse,
)
from app.services.processing_service import (
    get_processing_job_detail,
    list_processing_jobs,
    retry_processing_job,
)

router = APIRouter(prefix="/jobs", tags=["Processing Queue"])


@router.get(
    "",
    response_model=ProcessingJobListResponse,
    summary="List document processing jobs",
)
def list_jobs(
    job_status: JobStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    settings: Settings = Depends(get_settings),
) -> ProcessingJobListResponse:
    return list_processing_jobs(settings, job_status=job_status, limit=limit, offset=offset)


@router.get(
    "/{job_id}",
    response_model=ProcessingJobDetailResponse,
    summary="Get processing job status and stage logs",
)
def get_job(
    job_id: UUID,
    settings: Settings = Depends(get_settings),
) -> ProcessingJobDetailResponse:
    return get_processing_job_detail(settings, job_id)


@router.post(
    "/{job_id}/retry",
    response_model=ProcessingJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Retry a failed or cancelled processing job",
)
def retry_job(
    job_id: UUID,
    background_tasks: BackgroundTasks,
    settings: Settings = Depends(get_settings),
) -> ProcessingJobResponse:
    return retry_processing_job(settings, job_id, background_tasks)
