"""Pydantic schemas for processing jobs and extracted knowledge records."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from app.models.processing import JobStatus, LogLevel, RecordType, ReviewStatus


class ProcessingJobResponse(BaseModel):
    id: UUID
    source_document_id: UUID
    job_status: JobStatus
    current_stage: str
    attempt_count: int
    progress_percent: int
    pipeline_version: str | None = None
    error_code: str | None = None
    error_message: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    source_title: str | None = None
    source_file_name: str | None = None
    source_document_type: str | None = None


class ProcessingJobLogResponse(BaseModel):
    id: int
    processing_job_id: UUID
    stage: str
    level: LogLevel
    message: str
    details_json: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class ProcessingJobDetailResponse(ProcessingJobResponse):
    logs: list[ProcessingJobLogResponse] = Field(default_factory=list)


class ProcessingJobListResponse(BaseModel):
    items: list[ProcessingJobResponse]
    total: int
    limit: int
    offset: int


class KnowledgeRecordResponse(BaseModel):
    id: UUID
    source_document_id: UUID
    processing_job_id: UUID | None = None
    record_type: RecordType
    title: str | None = None
    content: str
    structured_json: dict[str, Any] | list[Any] | None = None
    page_start: int | None = None
    page_end: int | None = None
    section_heading: str | None = None
    bounding_box_json: dict[str, Any] | None = None
    review_status: ReviewStatus
    version: int
    created_at: datetime
    updated_at: datetime
    source_title: str | None = None
    source_file_name: str | None = None
    source_document_type: str | None = None


class KnowledgeRecordListResponse(BaseModel):
    items: list[KnowledgeRecordResponse]
    total: int
    limit: int
    offset: int
