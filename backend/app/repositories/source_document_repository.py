from typing import Any
from uuid import UUID

from psycopg.types.json import Jsonb

from app.models.documents import SourceDocumentRecord

_SELECT_COLUMNS = """
    id, title, author, publisher, publication_year, edition,
    document_type, language, description, file_name, mime_type,
    file_size_bytes, sha256_hash, storage_bucket, storage_path,
    page_count, status, metadata_json, created_at, updated_at
"""


def _row_to_record(row: dict[str, Any]) -> SourceDocumentRecord:
    return SourceDocumentRecord(
        id=row["id"],
        title=row["title"],
        author=row.get("author"),
        publisher=row.get("publisher"),
        publication_year=row.get("publication_year"),
        edition=row.get("edition"),
        document_type=row["document_type"],
        language=row["language"],
        description=row.get("description"),
        file_name=row["file_name"],
        mime_type=row["mime_type"],
        file_size_bytes=int(row["file_size_bytes"]),
        sha256_hash=row["sha256_hash"].strip(),
        storage_bucket=row["storage_bucket"],
        storage_path=row["storage_path"],
        page_count=row.get("page_count"),
        status=row["status"],
        metadata_json=row.get("metadata_json") or {},
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


class SourceDocumentRepository:
    """Database access layer for public.source_documents (isolated from business logic)."""

    def __init__(self, conn: Any) -> None:
        self._conn = conn

    def find_by_sha256(self, sha256_hash: str) -> SourceDocumentRecord | None:
        with self._conn.cursor() as cur:
            cur.execute(
                f"SELECT {_SELECT_COLUMNS} FROM public.source_documents WHERE sha256_hash = %s LIMIT 1",
                (sha256_hash,),
            )
            row = cur.fetchone()
        return _row_to_record(row) if row else None

    def get_by_id(self, document_id: UUID) -> SourceDocumentRecord | None:
        with self._conn.cursor() as cur:
            cur.execute(
                f"SELECT {_SELECT_COLUMNS} FROM public.source_documents WHERE id = %s LIMIT 1",
                (document_id,),
            )
            row = cur.fetchone()
        return _row_to_record(row) if row else None

    def create(
        self,
        *,
        document_id: UUID,
        title: str,
        author: str | None,
        publisher: str | None,
        publication_year: int | None,
        edition: str | None,
        document_type: str,
        language: str,
        description: str | None,
        file_name: str,
        mime_type: str,
        file_size_bytes: int,
        sha256_hash: str,
        storage_bucket: str,
        storage_path: str,
        metadata_json: dict[str, Any],
    ) -> SourceDocumentRecord:
        with self._conn.cursor() as cur:
            cur.execute(
                f"""
                INSERT INTO public.source_documents (
                    id, title, author, publisher, publication_year, edition,
                    document_type, language, description, file_name, mime_type,
                    file_size_bytes, sha256_hash, storage_bucket, storage_path,
                    status, metadata_json
                )
                VALUES (
                    %s, %s, %s, %s, %s, %s,
                    %s, %s, %s, %s, %s,
                    %s, %s, %s, %s,
                    'uploaded', %s
                )
                RETURNING {_SELECT_COLUMNS}
                """,
                (
                    document_id,
                    title,
                    author,
                    publisher,
                    publication_year,
                    edition,
                    document_type,
                    language,
                    description,
                    file_name,
                    mime_type,
                    file_size_bytes,
                    sha256_hash,
                    storage_bucket,
                    storage_path,
                    Jsonb(metadata_json),
                ),
            )
            row = cur.fetchone()
        return _row_to_record(row)

    def list_documents(
        self,
        *,
        search: str | None = None,
        document_type: str | None = None,
        status_filter: str | None = None,
        limit: int = 25,
        offset: int = 0,
    ) -> tuple[list[SourceDocumentRecord], int]:
        clauses: list[str] = []
        params: list[Any] = []

        if search and search.strip():
            pattern = f"%{search.strip()}%"
            clauses.append(
                "(title ILIKE %s OR COALESCE(author, '') ILIKE %s OR COALESCE(publisher, '') ILIKE %s OR file_name ILIKE %s)"
            )
            params.extend([pattern, pattern, pattern, pattern])

        if document_type:
            clauses.append("document_type = %s")
            params.append(document_type)

        if status_filter:
            clauses.append("status = %s")
            params.append(status_filter)

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""

        with self._conn.cursor() as cur:
            cur.execute(
                f"SELECT COUNT(*) AS total FROM public.source_documents {where_sql}",
                params,
            )
            total = int(cur.fetchone()["total"])

            cur.execute(
                f"""
                SELECT {_SELECT_COLUMNS}
                FROM public.source_documents
                {where_sql}
                ORDER BY created_at DESC
                LIMIT %s OFFSET %s
                """,
                [*params, limit, offset],
            )
            rows = cur.fetchall()

        return [_row_to_record(r) for r in rows], total

    def update_metadata(
        self,
        document_id: UUID,
        fields: dict[str, Any],
    ) -> SourceDocumentRecord | None:
        if not fields:
            return self.get_by_id(document_id)

        allowed = {
            "title",
            "author",
            "publisher",
            "publication_year",
            "edition",
            "document_type",
            "language",
            "description",
        }
        assignments: list[str] = []
        params: list[Any] = []
        for key, value in fields.items():
            if key in allowed:
                assignments.append(f"{key} = %s")
                params.append(value)

        if not assignments:
            return self.get_by_id(document_id)

        params.append(document_id)
        with self._conn.cursor() as cur:
            cur.execute(
                f"""
                UPDATE public.source_documents
                SET {', '.join(assignments)}
                WHERE id = %s
                RETURNING {_SELECT_COLUMNS}
                """,
                params,
            )
            row = cur.fetchone()
        return _row_to_record(row) if row else None
