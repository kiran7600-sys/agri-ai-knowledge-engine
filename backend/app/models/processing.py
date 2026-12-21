"""Processing job and knowledge record domain models."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

JobStatus = Literal["queued", "running", "completed", "failed", "cancelled"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR"]
RecordType = Literal["chunk", "table", "figure_caption", "fact"]
ReviewStatus = Literal["pending", "approved", "rejected", "needs_edit"]


@dataclass(slots=True)
class ProcessingJobRecord:
    id: UUID
    source_document_id: UUID
    job_status: JobStatus
    current_stage: str
    attempt_count: int
    progress_percent: int
    pipeline_version: str | None
    error_code: str | None
    error_message: str | None
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime
    updated_at: datetime
    source_title: str | None = None
    source_file_name: str | None = None
    source_document_type: str | None = None


@dataclass(slots=True)
class ProcessingJobLogRecord:
    id: int
    processing_job_id: UUID
    stage: str
    level: LogLevel
    message: str
    details_json: dict[str, Any]
    created_at: datetime


@dataclass(slots=True)
class KnowledgeRecordItem:
    id: UUID
    source_document_id: UUID
    processing_job_id: UUID | None
    record_type: RecordType
    title: str | None
    content: str
    structured_json: dict[str, Any] | list[Any] | None
    page_start: int | None
    page_end: int | None
    section_heading: str | None
    bounding_box_json: dict[str, Any] | None
    review_status: ReviewStatus
    version: int
    created_at: datetime
    updated_at: datetime
    source_title: str | None = None
    source_file_name: str | None = None
    source_document_type: str | None = None
