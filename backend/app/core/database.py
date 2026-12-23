from contextlib import contextmanager
import logging
import threading
from typing import Iterator

from fastapi import status

from app.core.config import Settings
from app.core.errors import AppError

logger = logging.getLogger(__name__)

_pool_lock = threading.Lock()
_db_pool = None
_db_pool_dsn: str | None = None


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


def _get_or_create_pool(dsn: str):
    """Lazily create a shared psycopg_pool.ConnectionPool keyed by DSN."""
    global _db_pool, _db_pool_dsn
    with _pool_lock:
        if _db_pool is not None and _db_pool_dsn == dsn and not _db_pool.closed:
            return _db_pool

        if _db_pool is not None:
            try:
                _db_pool.close()
            except Exception:
                pass
            _db_pool = None

        from psycopg.rows import dict_row
        from psycopg_pool import ConnectionPool

        pool = ConnectionPool(
            conninfo=dsn,
            min_size=1,
            max_size=5,
            timeout=15.0,
            max_idle=120.0,
            max_lifetime=1800.0,
            reconnect_timeout=15.0,
            check=ConnectionPool.check_connection,
            kwargs={
                "connect_timeout": 10,
                "row_factory": dict_row,
                "prepare_threshold": None,
                "keepalives": 1,
                "keepalives_idle": 20,
                "keepalives_interval": 10,
                "keepalives_count": 3,
            },
            open=True,
        )
        _db_pool = pool
        _db_pool_dsn = dsn
        logger.info("Initialized PostgreSQL connection pool (min_size=1, max_size=5)")
        return pool


def warmup_db_pool(settings: Settings) -> None:
    """Best-effort pool warmup during API startup so the first query is warm."""
    if not settings.is_database_configured:
        return
    try:
        pool = _get_or_create_pool(settings.database_url.strip())
        pool.wait(timeout=10.0)
        logger.info("PostgreSQL connection pool warmed up")
    except Exception as exc:
        logger.warning("Database pool warmup skipped: %s", exc)


def close_db_pool() -> None:
    """Gracefully close the shared PostgreSQL connection pool on shutdown."""
    global _db_pool, _db_pool_dsn
    with _pool_lock:
        if _db_pool is not None:
            try:
                _db_pool.close()
            except Exception as exc:
                logger.warning("Error closing database pool: %s", exc)
            _db_pool = None
            _db_pool_dsn = None


@contextmanager
def get_db_connection(settings: Settings) -> Iterator[object]:
    """Borrow a pooled PostgreSQL connection with explicit error mapping."""
    dsn = _ensure_database_configured(settings)

    try:
        import psycopg  # noqa: F401
        import psycopg_pool  # noqa: F401
    except ImportError as exc:
        logger.error("psycopg / psycopg_pool driver is not installed: %s", exc)
        raise AppError(
            message="PostgreSQL driver (psycopg/psycopg_pool) is not installed in the backend environment.",
            code="DATABASE_DRIVER_MISSING",
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        ) from exc

    try:
        pool = _get_or_create_pool(dsn)
    except Exception as exc:
        logger.exception("Failed to initialize database pool: %s", exc)
        raise AppError(
            message="Database operation failed. Check backend logs and DATABASE_URL configuration.",
            code="DATABASE_ERROR",
            status_code=status.HTTP_502_BAD_GATEWAY,
        ) from exc

    conn = None
    try:
        with pool.connection(timeout=15.0) as conn:
            yield conn
            if not conn.closed:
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
