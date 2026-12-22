"""Database repository for pgvector embeddings, hybrid retrieval, and retrieval test logs."""

from typing import Any
from uuid import UUID

from psycopg.types.json import Jsonb


def _format_pgvector(values: list[float]) -> str:
    return "[" + ",".join(f"{v:.8f}" for v in values) + "]"


class RetrievalRepository:
    def __init__(self, conn: Any) -> None:
        self._conn = conn

    def get_embedding_counts(self, *, provider: str | None, model_name: str | None) -> dict[str, int]:
        with self._conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    (SELECT COUNT(*) FROM public.knowledge_records WHERE review_status = 'approved') AS approved_records_count,
                    (SELECT COUNT(*) FROM public.knowledge_records WHERE review_status <> 'rejected') AS eligible_records_count,
                    (SELECT COUNT(*) FROM public.knowledge_embeddings) AS total_embeddings_count
                """
            )
            row = cur.fetchone()
            indexed = int(row["total_embeddings_count"])
            if provider and model_name:
                cur.execute(
                    """
                    SELECT COUNT(*) AS cnt
                    FROM public.knowledge_embeddings
                    WHERE provider = %s AND model_name = %s
                    """,
                    (provider, model_name),
                )
                indexed = int(cur.fetchone()["cnt"])
        return {
            "indexed_embeddings_count": indexed,
            "approved_records_count": int(row["approved_records_count"]),
            "eligible_records_count": int(row["eligible_records_count"]),
        }

    def find_records_missing_embeddings(
        self,
        *,
        provider: str,
        model_name: str,
        approved_only: bool,
        limit: int,
    ) -> list[dict[str, Any]]:
        status_clause = (
            "k.review_status = 'approved'" if approved_only else "k.review_status <> 'rejected'"
        )
        with self._conn.cursor() as cur:
            cur.execute(
                f"""
                SELECT k.id, k.title, k.section_heading, k.content, d.title AS source_title
                FROM public.knowledge_records k
                JOIN public.source_documents d ON d.id = k.source_document_id
                WHERE {status_clause}
                  AND NOT EXISTS (
                      SELECT 1
                      FROM public.knowledge_embeddings e
                      WHERE e.knowledge_record_id = k.id
                        AND e.provider = %s
                        AND e.model_name = %s
                  )
                ORDER BY k.created_at ASC
                LIMIT %s
                """,
                (provider, model_name, limit),
            )
            return list(cur.fetchall())

    def upsert_embedding(
        self,
        *,
        knowledge_record_id: UUID,
        embedding: list[float],
        provider: str,
        model_name: str,
    ) -> None:
        vec_literal = _format_pgvector(embedding)
        with self._conn.cursor() as cur:
            cur.execute(
                """
                DELETE FROM public.knowledge_embeddings
                WHERE knowledge_record_id = %s
                  AND provider = %s
                  AND model_name = %s
                """,
                (knowledge_record_id, provider, model_name),
            )
            cur.execute(
                """
                INSERT INTO public.knowledge_embeddings (
                    knowledge_record_id, embedding, provider, model_name, dimensions
                )
                VALUES (%s, %s::extensions.vector, %s, %s, %s)
                """,
                (knowledge_record_id, vec_literal, provider, model_name, len(embedding)),
            )

    def search_keyword(
        self,
        *,
        query_text: str,
        approved_only: bool,
        limit: int,
    ) -> list[dict[str, Any]]:
        status_clause = (
            "k.review_status = 'approved'" if approved_only else "k.review_status <> 'rejected'"
        )
        like_pattern = f"%{query_text.strip()}%"
        with self._conn.cursor() as cur:
            cur.execute(
                f"""
                WITH query_data AS (
                    SELECT plainto_tsquery('english', %s) AS tsq
                )
                SELECT
                    k.id AS knowledge_record_id,
                    k.source_document_id,
                    d.title AS source_title,
                    d.file_name AS source_file_name,
                    k.record_type,
                    k.title,
                    k.section_heading,
                    k.content,
                    k.page_start,
                    k.page_end,
                    k.review_status,
                    COALESCE(
                        ts_rank_cd(
                            to_tsvector('english', COALESCE(k.title, '') || ' ' || COALESCE(k.section_heading, '') || ' ' || k.content),
                            q.tsq
                        ),
                        0.0
                    )::float8 AS ft_score
                FROM public.knowledge_records k
                JOIN public.source_documents d ON d.id = k.source_document_id
                CROSS JOIN query_data q
                WHERE {status_clause}
                  AND (
                      to_tsvector('english', COALESCE(k.title, '') || ' ' || COALESCE(k.section_heading, '') || ' ' || k.content) @@ q.tsq
                      OR k.content ILIKE %s
                      OR COALESCE(k.title, '') ILIKE %s
                      OR COALESCE(k.section_heading, '') ILIKE %s
                  )
                ORDER BY ft_score DESC, k.page_start ASC NULLS LAST
                LIMIT %s
                """,
                (query_text, like_pattern, like_pattern, like_pattern, limit),
            )
            rows = list(cur.fetchall())
        for row in rows:
            raw_score = float(row.pop("ft_score", 0.0) or 0.0)
            row["score"] = round(raw_score if raw_score > 0 else 0.1, 4)
        return rows

    def search_vector(
        self,
        *,
        query_embedding: list[float],
        provider: str,
        model_name: str,
        approved_only: bool,
        limit: int,
    ) -> list[dict[str, Any]]:
        status_clause = (
            "k.review_status = 'approved'" if approved_only else "k.review_status <> 'rejected'"
        )
        vec_literal = _format_pgvector(query_embedding)
        with self._conn.cursor() as cur:
            cur.execute(
                f"""
                SELECT
                    k.id AS knowledge_record_id,
                    k.source_document_id,
                    d.title AS source_title,
                    d.file_name AS source_file_name,
                    k.record_type,
                    k.title,
                    k.section_heading,
                    k.content,
                    k.page_start,
                    k.page_end,
                    k.review_status,
                    (1 - (e.embedding <=> %s::extensions.vector))::float8 AS score
                FROM public.knowledge_embeddings e
                JOIN public.knowledge_records k ON k.id = e.knowledge_record_id
                JOIN public.source_documents d ON d.id = k.source_document_id
                WHERE {status_clause}
                  AND e.provider = %s
                  AND e.model_name = %s
                ORDER BY e.embedding <=> %s::extensions.vector ASC
                LIMIT %s
                """,
                (vec_literal, provider, model_name, vec_literal, limit),
            )
            rows = list(cur.fetchall())
        for row in rows:
            row["score"] = round(float(row.get("score") or 0.0), 4)
        return rows

    def log_retrieval_test(
        self,
        *,
        query_text: str,
        provider: str | None,
        model_name: str | None,
        retrieved_ids: list[str],
        response_text: str | None,
        latency_ms: int,
    ) -> UUID:
        with self._conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO public.retrieval_test_logs (
                    query_text, provider, model_name, retrieved_ids, response_text, latency_ms
                )
                VALUES (%s, %s, %s, %s, %s, %s)
                RETURNING id
                """,
                (query_text, provider, model_name, Jsonb(retrieved_ids), response_text, latency_ms),
            )
            return cur.fetchone()["id"]

    def list_retrieval_test_logs(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, query_text, provider, model_name, retrieved_ids, response_text, latency_ms, created_at
                FROM public.retrieval_test_logs
                ORDER BY created_at DESC
                LIMIT %s
                """,
                (limit,),
            )
            return list(cur.fetchall())
