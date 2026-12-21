"""Orchestrates a single document processing job end-to-end with explicit stage logging."""

import asyncio
import logging
from pathlib import Path
import tempfile
from uuid import UUID

import anyio

from app.core.config import Settings
from app.core.database import get_db_connection
from app.pipeline.chunker import build_knowledge_drafts
from app.pipeline.docling_parser import parse_document_file
from app.repositories.knowledge_repository import KnowledgeRepository
from app.repositories.processing_job_repository import ProcessingJobRepository
from app.repositories.source_document_repository import SourceDocumentRepository
from app.storage.supabase_storage import SupabaseStorageClient

logger = logging.getLogger(__name__)


def _log_stage(
    settings: Settings,
    job_id: UUID,
    *,
    stage: str,
    level: str,
    message: str,
    progress_percent: int | None = None,
    details: dict | None = None,
) -> None:
    with get_db_connection(settings) as conn:
        repo = ProcessingJobRepository(conn)
        if progress_percent is not None:
            repo.update_progress(job_id, stage=stage, progress_percent=progress_percent)
        repo.append_log(job_id, stage=stage, level=level, message=message, details=details)


def run_processing_job(settings: Settings, job_id: UUID) -> None:
    """Execute one queued processing job synchronously inside a background worker thread."""
    source_document_id: UUID | None = None

    try:
        with get_db_connection(settings) as conn:
            job_repo = ProcessingJobRepository(conn)
            doc_repo = SourceDocumentRepository(conn)
            job = job_repo.get_job(job_id)
            if job is None:
                logger.error("Processing job %s not found; aborting.", job_id)
                return
            source_document_id = job.source_document_id
            document = doc_repo.get_by_id(source_document_id)
            if document is None:
                job_repo.mark_failed(
                    job_id,
                    source_document_id,
                    error_code="DOCUMENT_NOT_FOUND",
                    error_message="Source document record no longer exists.",
                )
                return
            job_repo.mark_running(job_id, source_document_id)
            job_repo.append_log(
                job_id,
                stage="downloading",
                level="INFO",
                message=f"Downloading original file '{document.file_name}' from Supabase Storage.",
                details={"storage_path": document.storage_path},
            )

        storage_client = SupabaseStorageClient(settings)
        file_bytes = asyncio.run(storage_client.download_object(document.storage_path))
        ext = Path(document.file_name).suffix.lower()

        _log_stage(
            settings,
            job_id,
            stage="parsing",
            level="INFO",
            message=f"Downloaded {len(file_bytes)} bytes. Starting document parser.",
            progress_percent=35,
            details={"bytes": len(file_bytes), "extension": ext},
        )

        with tempfile.TemporaryDirectory(prefix="agri_ai_doc_") as tmpdir:
            tmp_path = Path(tmpdir) / f"source{ext}"
            tmp_path.write_bytes(file_bytes)
            parsed = parse_document_file(tmp_path, ext)

        _log_stage(
            settings,
            job_id,
            stage="chunking",
            level="INFO",
            message=(
                f"Parsed {parsed.page_count} page(s) and {len(parsed.elements)} element(s) "
                f"using {parsed.parser_name}. Building provenance-linked records."
            ),
            progress_percent=65,
            details={
                "parser": parsed.parser_name,
                "page_count": parsed.page_count,
                "element_count": len(parsed.elements),
            },
        )

        drafts = build_knowledge_drafts(parsed.elements)
        chunk_count = sum(1 for d in drafts if d.record_type == "chunk")
        table_count = sum(1 for d in drafts if d.record_type == "table")
        caption_count = sum(1 for d in drafts if d.record_type == "figure_caption")

        _log_stage(
            settings,
            job_id,
            stage="storing",
            level="INFO",
            message=(
                f"Storing {len(drafts)} knowledge record(s) "
                f"({chunk_count} chunks, {table_count} tables, {caption_count} figure captions)."
            ),
            progress_percent=85,
            details={
                "chunks": chunk_count,
                "tables": table_count,
                "figure_captions": caption_count,
            },
        )

        with get_db_connection(settings) as conn:
            k_repo = KnowledgeRepository(conn)
            job_repo = ProcessingJobRepository(conn)
            stored_count = k_repo.replace_document_extraction(
                source_document_id=source_document_id,
                processing_job_id=job_id,
                pages=parsed.pages,
                drafts=drafts,
            )
            job_repo.mark_completed(job_id, source_document_id, parsed.page_count)
            job_repo.append_log(
                job_id,
                stage="completed",
                level="INFO",
                message=f"Processing completed successfully ({stored_count} records pending review).",
                details={"stored_records": stored_count, "page_count": parsed.page_count},
            )

        logger.info("Completed processing job %s (%d records)", job_id, stored_count)

    except Exception as exc:
        logger.exception("Processing job %s failed: %s", job_id, exc)
        if source_document_id is not None:
            try:
                with get_db_connection(settings) as conn:
                    job_repo = ProcessingJobRepository(conn)
                    job_repo.mark_failed(
                        job_id,
                        source_document_id,
                        error_code=type(exc).__name__,
                        error_message=str(exc),
                    )
                    job_repo.append_log(
                        job_id,
                        stage="failed",
                        level="ERROR",
                        message=str(exc),
                        details={"exception_type": type(exc).__name__},
                    )
            except Exception as inner_exc:
                logger.exception("Failed to record job failure state for %s: %s", job_id, inner_exc)


async def run_processing_job_async(settings: Settings, job_id: UUID) -> None:
    """Run CPU/IO-heavy document processing inside a worker threadpool."""
    await anyio.to_thread.run_sync(run_processing_job, settings, job_id)
