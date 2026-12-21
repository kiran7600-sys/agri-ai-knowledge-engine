"""Database repository for processing_jobs and processing_job_logs."""

from typing import Any
from uuid import UUID

from psycopg.types.json import Jsonb

from app.models.processing import ProcessingJobLogRecord, ProcessingJobRecord

_JOB_SELECT = """
    j.id, j.source_document_id, j.job_status, j.current_stage,
    j.attempt_count, j.progress_percent, j.pipeline_version,
    j.error_code, j.error_message, j.started_at, j.completed_at,
    j.created_at, j.updated_at,
    d.title AS source_title,
    d.file_name AS source_file_name,
    d.document_type AS source_document_type
"""


def _row_to_job(row: dict[str, Any]) -> ProcessingJobRecord:
    return ProcessingJobRecord(
        id=row["id"],
        source_document_id=row["source_document_id"],
        job_status=row["job_status"],
        current_stage=row["current_stage"],
        attempt_count=int(row["attempt_count"]),
        progress_percent=int(row["progress_percent"]),
        pipeline_version=row.get("pipeline_version"),
        error_code=row.get("error_code"),
        error_message=row.get("error_message"),
        started_at=row.get("started_at"),
        completed_at=row.get("completed_at"),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        source_title=row.get("source_title"),
        source_file_name=row.get("source_file_name"),
        source_document_type=row.get("source_document_type"),
    )


def _row_to_log(row: dict[str, Any]) -> ProcessingJobLogRecord:
    return ProcessingJobLogRecord(
        id=int(row["id"]),
        processing_job_id=row["processing_job_id"],
        stage=row["stage"],
        level=row["level"],
        message=row["message"],
        details_json=row.get("details_json") or {},
        created_at=row["created_at"],
    )


class ProcessingJobRepository:
    def __init__(self, conn: Any) -> None:
        self._conn = conn

    def create_job(
        self,
        *,
        source_document_id: UUID,
        pipeline_version: str,
    ) -> ProcessingJobRecord:
        with self._conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO public.processing_jobs (
                    source_document_id, job_status, current_stage,
                    attempt_count, progress_percent, pipeline_version
                )
                VALUES (%s, 'queued', 'queued', 0, 0, %s)
                RETURNING id
                """,
                (source_document_id, pipeline_version),
            )
            job_id = cur.fetchone()["id"]
            cur.execute(
                "UPDATE public.source_documents SET status = 'queued' WHERE id = %s",
                (source_document_id,),
            )
        return self.get_job(job_id)  # type: ignore[return-value]

    def get_job(self, job_id: UUID) -> ProcessingJobRecord | None:
        with self._conn.cursor() as cur:
            cur.execute(
                f"""
                SELECT {_JOB_SELECT}
                FROM public.processing_jobs j
                JOIN public.source_documents d ON d.id = j.source_document_id
                WHERE j.id = %s
                LIMIT 1
                """,
                (job_id,),
            )
            row = cur.fetchone()
        return _row_to_job(row) if row else None

    def get_active_job_for_document(self, source_document_id: UUID) -> ProcessingJobRecord | None:
        with self._conn.cursor() as cur:
            cur.execute(
                f"""
                SELECT {_JOB_SELECT}
                FROM public.processing_jobs j
                JOIN public.source_documents d ON d.id = j.source_document_id
                WHERE j.source_document_id = %s
                  AND j.job_status IN ('queued', 'running')
                ORDER BY j.created_at DESC
                LIMIT 1
                """,
                (source_document_id,),
            )
            row = cur.fetchone()
        return _row_to_job(row) if row else None

    def list_jobs(
        self,
        *,
        job_status: str | None = None,
        limit: int = 25,
        offset: int = 0,
    ) -> tuple[list[ProcessingJobRecord], int]:
        clauses: list[str] = []
        params: list[Any] = []
        if job_status:
            clauses.append("j.job_status = %s")
            params.append(job_status)
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""

        with self._conn.cursor() as cur:
            cur.execute(
                f"SELECT COUNT(*) AS total FROM public.processing_jobs j {where_sql}",
                params,
            )
            total = int(cur.fetchone()["total"])
            cur.execute(
                f"""
                SELECT {_JOB_SELECT}
                FROM public.processing_jobs j
                JOIN public.source_documents d ON d.id = j.source_document_id
                {where_sql}
                ORDER BY j.created_at DESC
                LIMIT %s OFFSET %s
                """,
                [*params, limit, offset],
            )
            rows = cur.fetchall()
        return [_row_to_job(r) for r in rows], total

    def get_logs(self, job_id: UUID) -> list[ProcessingJobLogRecord]:
        with self._conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, processing_job_id, stage, level, message, details_json, created_at
                FROM public.processing_job_logs
                WHERE processing_job_id = %s
                ORDER BY created_at ASC, id ASC
                """,
                (job_id,),
            )
            rows = cur.fetchall()
        return [_row_to_log(r) for r in rows]

    def append_log(
        self,
        job_id: UUID,
        *,
        stage: str,
        level: str,
        message: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        with self._conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO public.processing_job_logs (
                    processing_job_id, stage, level, message, details_json
                )
                VALUES (%s, %s, %s, %s, %s)
                """,
                (job_id, stage, level, message, Jsonb(details or {})),
            )

    def mark_running(self, job_id: UUID, source_document_id: UUID) -> None:
        with self._conn.cursor() as cur:
            cur.execute(
                """
                UPDATE public.processing_jobs
                SET job_status = 'running',
                    current_stage = 'downloading',
                    attempt_count = attempt_count + 1,
                    progress_percent = 10,
                    error_code = NULL,
                    error_message = NULL,
                    started_at = NOW(),
                    completed_at = NULL
                WHERE id = %s
                """,
                (job_id,),
            )
            cur.execute(
                "UPDATE public.source_documents SET status = 'processing' WHERE id = %s",
                (source_document_id,),
            )

    def update_progress(self, job_id: UUID, *, stage: str, progress_percent: int) -> None:
        with self._conn.cursor() as cur:
            cur.execute(
                """
                UPDATE public.processing_jobs
                SET current_stage = %s,
                    progress_percent = %s
                WHERE id = %s
                """,
                (stage, max(0, min(100, progress_percent)), job_id),
            )

    def mark_completed(self, job_id: UUID, source_document_id: UUID, page_count: int) -> None:
        with self._conn.cursor() as cur:
            cur.execute(
                """
                UPDATE public.processing_jobs
                SET job_status = 'completed',
                    current_stage = 'completed',
                    progress_percent = 100,
                    completed_at = NOW()
                WHERE id = %s
                """,
                (job_id,),
            )
            cur.execute(
                """
                UPDATE public.source_documents
                SET status = 'processed',
                    page_count = %s
                WHERE id = %s
                """,
                (page_count, source_document_id),
            )

    def mark_failed(
        self,
        job_id: UUID,
        source_document_id: UUID,
        *,
        error_code: str,
        error_message: str,
    ) -> None:
        with self._conn.cursor() as cur:
            cur.execute(
                """
                UPDATE public.processing_jobs
                SET job_status = 'failed',
                    current_stage = 'failed',
                    error_code = %s,
                    error_message = %s,
                    completed_at = NOW()
                WHERE id = %s
                """,
                (error_code, error_message[:2000], job_id),
            )
            cur.execute(
                "UPDATE public.source_documents SET status = 'failed' WHERE id = %s",
                (source_document_id,),
            )

    def reset_for_retry(self, job_id: UUID, source_document_id: UUID) -> ProcessingJobRecord | None:
        with self._conn.cursor() as cur:
            cur.execute(
                """
                UPDATE public.processing_jobs
                SET job_status = 'queued',
                    current_stage = 'queued',
                    progress_percent = 0,
                    error_code = NULL,
                    error_message = NULL,
                    completed_at = NULL
                WHERE id = %s
                """,
                (job_id,),
            )
            cur.execute(
                "UPDATE public.source_documents SET status = 'queued' WHERE id = %s",
                (source_document_id,),
            )
        return self.get_job(job_id)
