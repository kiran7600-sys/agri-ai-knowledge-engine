"""Database repository for document_pages and knowledge_records."""

from typing import Any
from uuid import UUID

from psycopg.types.json import Jsonb

from app.models.processing import KnowledgeRecordItem
from app.pipeline.types import KnowledgeRecordDraft, PageSummary

_KNOWLEDGE_SELECT = """
    k.id, k.source_document_id, k.processing_job_id, k.record_type,
    k.title, k.content, k.structured_json, k.page_start, k.page_end,
    k.section_heading, k.bounding_box_json, k.review_status, k.version,
    k.created_at, k.updated_at,
    d.title AS source_title,
    d.file_name AS source_file_name,
    d.document_type AS source_document_type
"""


def _row_to_item(row: dict[str, Any]) -> KnowledgeRecordItem:
    return KnowledgeRecordItem(
        id=row["id"],
        source_document_id=row["source_document_id"],
        processing_job_id=row.get("processing_job_id"),
        record_type=row["record_type"],
        title=row.get("title"),
        content=row["content"],
        structured_json=row.get("structured_json"),
        page_start=row.get("page_start"),
        page_end=row.get("page_end"),
        section_heading=row.get("section_heading"),
        bounding_box_json=row.get("bounding_box_json"),
        review_status=row["review_status"],
        version=int(row["version"]),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        source_title=row.get("source_title"),
        source_file_name=row.get("source_file_name"),
        source_document_type=row.get("source_document_type"),
    )


class KnowledgeRepository:
    def __init__(self, conn: Any) -> None:
        self._conn = conn

    def replace_document_extraction(
        self,
        *,
        source_document_id: UUID,
        processing_job_id: UUID,
        pages: list[PageSummary],
        drafts: list[KnowledgeRecordDraft],
    ) -> int:
        """Atomically replace pages and knowledge records for a reprocessed document."""
        with self._conn.cursor() as cur:
            cur.execute(
                "DELETE FROM public.document_pages WHERE source_document_id = %s",
                (source_document_id,),
            )
            cur.execute(
                "DELETE FROM public.knowledge_records WHERE source_document_id = %s",
                (source_document_id,),
            )

            if pages:
                cur.executemany(
                    """
                    INSERT INTO public.document_pages (
                        source_document_id, page_number, ocr_applied,
                        has_tables, has_images, extracted_text_length
                    )
                    VALUES (%s, %s, %s, %s, %s, %s)
                    """,
                    [
                        (
                            source_document_id,
                            p.page_number,
                            p.ocr_applied,
                            p.has_tables,
                            p.has_images,
                            p.extracted_text_length,
                        )
                        for p in pages
                    ],
                )

            if drafts:
                cur.executemany(
                    """
                    INSERT INTO public.knowledge_records (
                        source_document_id, processing_job_id, record_type,
                        title, content, structured_json, page_start, page_end,
                        section_heading, bounding_box_json, review_status, version
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'pending', 1)
                    """,
                    [
                        (
                            source_document_id,
                            processing_job_id,
                            draft.record_type,
                            draft.title,
                            draft.content,
                            Jsonb(draft.structured_json) if draft.structured_json is not None else None,
                            draft.page_start,
                            draft.page_end,
                            draft.section_heading,
                            Jsonb(draft.bounding_box_json) if draft.bounding_box_json is not None else None,
                        )
                        for draft in drafts
                    ],
                )
        return len(drafts)

    def list_records(
        self,
        *,
        search: str | None = None,
        record_type: str | None = None,
        review_status: str | None = None,
        source_document_id: UUID | None = None,
        limit: int = 25,
        offset: int = 0,
    ) -> tuple[list[KnowledgeRecordItem], int]:
        clauses: list[str] = []
        params: list[Any] = []

        if search and search.strip():
            pattern = f"%{search.strip()}%"
            clauses.append(
                "(k.content ILIKE %s OR COALESCE(k.title, '') ILIKE %s OR COALESCE(k.section_heading, '') ILIKE %s OR d.title ILIKE %s)"
            )
            params.extend([pattern, pattern, pattern, pattern])

        if record_type:
            clauses.append("k.record_type = %s")
            params.append(record_type)

        if review_status:
            clauses.append("k.review_status = %s")
            params.append(review_status)

        if source_document_id:
            clauses.append("k.source_document_id = %s")
            params.append(source_document_id)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""

        with self._conn.cursor() as cur:
            cur.execute(
                f"""
                SELECT COUNT(*) AS total
                FROM public.knowledge_records k
                JOIN public.source_documents d ON d.id = k.source_document_id
                {where_sql}
                """,
                params,
            )
            total = int(cur.fetchone()["total"])

            cur.execute(
                f"""
                SELECT {_KNOWLEDGE_SELECT}
                FROM public.knowledge_records k
                JOIN public.source_documents d ON d.id = k.source_document_id
                {where_sql}
                ORDER BY d.created_at DESC, k.page_start ASC NULLS LAST, k.created_at ASC
                LIMIT %s OFFSET %s
                """,
                [*params, limit, offset],
            )
            rows = cur.fetchall()
        return [_row_to_item(r) for r in rows], total

    def get_record(self, record_id: UUID) -> KnowledgeRecordItem | None:
        with self._conn.cursor() as cur:
            cur.execute(
                f"""
                SELECT {_KNOWLEDGE_SELECT}
                FROM public.knowledge_records k
                JOIN public.source_documents d ON d.id = k.source_document_id
                WHERE k.id = %s
                LIMIT 1
                """,
                (record_id,),
            )
            row = cur.fetchone()
        return _row_to_item(row) if row else None
