from contextlib import contextmanager
import logging
from typing import Iterator

from fastapi import status

from app.core.config import Settings
from app.core.errors import AppError

logger = logging.getLogger(__name__)


def _ensure_database_configured(settings: Settings) -> str:
    if not settings.is_database_configured:
        raise AppError(
            message=(
                "PostgreSQL DATABASE_URL is not configured yet. Set DATABASE_URL in "
                "backend/.env (without placeholder password text) and restart the backend."
            ),
            code="DATABASE_NOT_CONFIGURED",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )
    return settings.database_url.strip()


@contextmanager
def get_db_connection(settings: Settings) -> Iterator[object]:
    """Open a PostgreSQL connection using psycopg with explicit error mapping."""
    dsn = _ensure_database_configured(settings)

    try:
        import psycopg
        from psycopg.rows import dict_row
    except ImportError as exc:
        logger.error("psycopg driver is not installed: %s", exc)
        raise AppError(
            message="PostgreSQL driver (psycopg) is not installed in the backend environment.",
            code="DATABASE_DRIVER_MISSING",
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        ) from exc

    conn = None
    try:
        conn = psycopg.connect(dsn, connect_timeout=25, row_factory=dict_row)
        yield conn
        conn.commit()
    except AppError:
        if conn is not None and not conn.closed:
            try:
                conn.rollback()
            except Exception:
                pass
        raise
    except Exception as exc:
        if conn is not None and not conn.closed:
            try:
                conn.rollback()
            except Exception:
                pass
        logger.exception("Database operation failed: %s", exc)
        raise AppError(
            message="Database operation failed. Check backend logs and DATABASE_URL configuration.",
            code="DATABASE_ERROR",
            status_code=status.HTTP_502_BAD_GATEWAY,
        ) from exc
    finally:
        if conn is not None and not conn.closed:
            try:
                conn.close()
            except Exception:
                pass


def check_database_connectivity(settings: Settings) -> tuple[bool, str]:
    """Actively test PostgreSQL connectivity and pgvector availability."""
    if not settings.is_database_configured:
        return False, "DATABASE_URL is not configured in backend/.env."

    try:
        import psycopg
    except ImportError:
        return False, "psycopg driver is not installed."

    try:
        with psycopg.connect(settings.database_url.strip(), connect_timeout=20) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT version()")
                pg_row = cur.fetchone()
                cur.execute("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
                vec_row = cur.fetchone()
                cur.execute("SELECT to_regclass('public.source_documents')")
                tbl_row = cur.fetchone()
        pg_info = (pg_row[0].split(",")[0] if pg_row else "PostgreSQL")
        vec_info = f"pgvector {vec_row[0]}" if vec_row else "pgvector NOT enabled"
        tbl_info = "schema ready" if (tbl_row and tbl_row[0]) else "run 0001_initial_schema.sql"
        return True, f"Connected ({pg_info}; {vec_info}; {tbl_info})."
    except Exception as exc:
        logger.warning("Database connectivity check failed: %s", exc)
        return False, f"Connection failed: {type(exc).__name__} — verify URI, password, and IPv4/pooler settings."
