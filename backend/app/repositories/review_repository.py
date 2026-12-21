"""Database repository for knowledge_reviews and real dashboard metrics."""

from typing import Any
from uuid import UUID

from app.models.reviews import DashboardMetrics, KnowledgeReviewRecord, ReviewDecision


def _row_to_review(row: dict[str, Any]) -> KnowledgeReviewRecord:
    return KnowledgeReviewRecord(
        id=row["id"],
        knowledge_record_id=row["knowledge_record_id"],
        reviewer_id=row.get("reviewer_id"),
        decision=row["decision"],
        previous_content=row.get("previous_content"),
        updated_content=row.get("updated_content"),
        comments=row.get("comments"),
        reviewed_at=row["reviewed_at"],
    )


class ReviewRepository:
    def __init__(self, conn: Any) -> None:
        self._conn = conn

    def apply_review(
        self,
        *,
        knowledge_record_id: UUID,
        decision: ReviewDecision,
        previous_content: str,
        next_content: str,
        next_title: str | None,
        next_status: str,
        content_changed: bool,
        comments: str | None,
        reviewer_id: str | None,
    ) -> KnowledgeReviewRecord:
        with self._conn.cursor() as cur:
            if content_changed:
                cur.execute(
                    """
                    UPDATE public.knowledge_records
                    SET content = %s,
                        title = %s,
                        review_status = %s,
                        version = version + 1
                    WHERE id = %s
                    """,
                    (next_content, next_title, next_status, knowledge_record_id),
                )
            else:
                cur.execute(
                    """
                    UPDATE public.knowledge_records
                    SET title = %s,
                        review_status = %s
                    WHERE id = %s
                    """,
                    (next_title, next_status, knowledge_record_id),
                )

            cur.execute(
                """
                INSERT INTO public.knowledge_reviews (
                    knowledge_record_id, reviewer_id, decision,
                    previous_content, updated_content, comments
                )
                VALUES (%s, %s, %s, %s, %s, %s)
                RETURNING id, knowledge_record_id, reviewer_id, decision,
                          previous_content, updated_content, comments, reviewed_at
                """,
                (
                    knowledge_record_id,
                    reviewer_id,
                    decision,
                    previous_content,
                    next_content if content_changed else None,
                    comments,
                ),
            )
            row = cur.fetchone()
        return _row_to_review(row)

    def list_reviews(self, knowledge_record_id: UUID) -> list[KnowledgeReviewRecord]:
        with self._conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, knowledge_record_id, reviewer_id, decision,
                       previous_content, updated_content, comments, reviewed_at
                FROM public.knowledge_reviews
                WHERE knowledge_record_id = %s
                ORDER BY reviewed_at DESC, id DESC
                """,
                (knowledge_record_id,),
            )
            rows = cur.fetchall()
        return [_row_to_review(r) for r in rows]

    def get_dashboard_metrics(self) -> DashboardMetrics:
        with self._conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    (SELECT COUNT(*) FROM public.source_documents) AS source_documents_total,
                    (SELECT COUNT(*) FROM public.source_documents WHERE status = 'uploaded') AS documents_uploaded,
                    (SELECT COUNT(*) FROM public.source_documents WHERE status IN ('queued', 'processing')) AS documents_processing,
                    (SELECT COUNT(*) FROM public.source_documents WHERE status = 'processed') AS documents_processed,
                    (SELECT COUNT(*) FROM public.source_documents WHERE status = 'failed') AS documents_failed,
                    (SELECT COUNT(*) FROM public.processing_jobs WHERE job_status = 'queued') AS jobs_queued,
                    (SELECT COUNT(*) FROM public.processing_jobs WHERE job_status = 'running') AS jobs_running,
                    (SELECT COUNT(*) FROM public.processing_jobs WHERE job_status = 'completed') AS jobs_completed,
                    (SELECT COUNT(*) FROM public.processing_jobs WHERE job_status = 'failed') AS jobs_failed,
                    (SELECT COUNT(*) FROM public.knowledge_records) AS knowledge_total,
                    (SELECT COUNT(*) FROM public.knowledge_records WHERE review_status = 'pending') AS knowledge_pending,
                    (SELECT COUNT(*) FROM public.knowledge_records WHERE review_status = 'approved') AS knowledge_approved,
                    (SELECT COUNT(*) FROM public.knowledge_records WHERE review_status = 'rejected') AS knowledge_rejected,
                    (SELECT COUNT(*) FROM public.knowledge_records WHERE review_status = 'needs_edit') AS knowledge_needs_edit,
                    (SELECT COUNT(*) FROM public.knowledge_reviews) AS reviews_total
                """
            )
            row = cur.fetchone()
        return DashboardMetrics(**{k: int(v) for k, v in row.items()})
