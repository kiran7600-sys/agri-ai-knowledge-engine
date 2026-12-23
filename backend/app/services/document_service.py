from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import logging
import mimetypes
from pathlib import Path
import re
from uuid import UUID, uuid4

from fastapi import UploadFile, status

from app.core.config import Settings
from app.core.database import get_db_connection
from app.core.errors import AppError
from app.models.documents import DocumentType, SourceDocumentRecord
from app.repositories.source_document_repository import SourceDocumentRepository
from app.schemas.documents import (
    RegisterUploadedDocumentRequest,
    SignedDownloadUrlResponse,
    SignedUploadUrlRequest,
    SignedUploadUrlResponse,
    SourceDocumentListResponse,
    SourceDocumentResponse,
    SourceDocumentUpdateRequest,
)
from app.storage.supabase_storage import SupabaseStorageClient

logger = logging.getLogger(__name__)

_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")
_ALLOWED_MIME_FALLBACKS = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".csv": "text/csv",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}


def _sanitize_filename(filename: str) -> str:
    base = Path(filename).name.strip()
    if not base:
        return "document"
    cleaned = _SAFE_FILENAME_RE.sub("_", base).strip("._")
    return cleaned[:160] or "document"


def _to_response(record: SourceDocumentRecord) -> SourceDocumentResponse:
    return SourceDocumentResponse(**asdict(record))


def _resolve_mime_type(filename: str, uploaded_content_type: str | None) -> str:
    ext = Path(filename).suffix.lower()
    if ext in _ALLOWED_MIME_FALLBACKS:
        return _ALLOWED_MIME_FALLBACKS[ext]
    if uploaded_content_type and uploaded_content_type != "application/octet-stream":
        return uploaded_content_type
    guessed, _ = mimetypes.guess_type(filename)
    return guessed or "application/octet-stream"


def _validate_upload_metadata(settings: Settings, filename: str, file_size_bytes: int) -> str:
    ext = Path(filename).suffix.lower()
    allowed = settings.allowed_extensions_set
    if ext not in allowed:
        raise AppError(
            message=f"Unsupported file type '{ext or 'none'}'. Allowed: {', '.join(sorted(allowed))}.",
            code="UNSUPPORTED_FILE_TYPE",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    if file_size_bytes <= 0:
        raise AppError(
            message="Uploaded file is empty.",
            code="EMPTY_FILE",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    if file_size_bytes > settings.max_upload_size_bytes:
        raise AppError(
            message=f"File exceeds the maximum allowed size of {settings.max_upload_size_mb} MB.",
            code="FILE_TOO_LARGE",
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
        )
    return ext


def _validate_upload(settings: Settings, filename: str, content: bytes) -> str:
    return _validate_upload_metadata(settings, filename, len(content))


async def create_direct_upload_url(
    settings: Settings,
    payload: SignedUploadUrlRequest,
) -> SignedUploadUrlResponse:
    """Validate metadata & SHA-256 duplicate check, then issue a Supabase signed upload URL."""
    original_name = Path(payload.file_name).name
    _validate_upload_metadata(settings, original_name, payload.file_size_bytes)
    sha256_hash = payload.sha256_hash.lower()
    mime_type = _resolve_mime_type(original_name, payload.mime_type)

    with get_db_connection(settings) as conn:
        repo = SourceDocumentRepository(conn)
        existing = repo.find_by_sha256(sha256_hash)
        if existing is not None:
            raise AppError(
                message=(
                    f"This exact file has already been uploaded as '{existing.title}' "
                    f"(ID: {existing.id})."
                ),
                code="DUPLICATE_DOCUMENT",
                status_code=status.HTTP_409_CONFLICT,
                details={"existing_document_id": str(existing.id), "existing_title": existing.title},
            )

    document_id = uuid4()
    now = datetime.now(timezone.utc)
    safe_name = _sanitize_filename(original_name)
    storage_path = f"originals/{now.year:04d}/{now.month:02d}/{document_id}/{safe_name}"

    storage_client = SupabaseStorageClient(settings)
    upload_url = await storage_client.create_signed_upload_url(storage_path)

    return SignedUploadUrlResponse(
        document_id=document_id,
        storage_bucket=storage_client.bucket,
        storage_path=storage_path,
        upload_url=upload_url,
        mime_type=mime_type,
        file_name=original_name,
    )


async def register_uploaded_document(
    settings: Settings,
    payload: RegisterUploadedDocumentRequest,
) -> SourceDocumentResponse:
    """Verify a directly uploaded object in Supabase Storage and register its metadata row."""
    original_name = Path(payload.file_name).name
    _validate_upload_metadata(settings, original_name, payload.file_size_bytes)

    normalized_title = payload.title.strip()
    if not normalized_title:
        raise AppError(
            message="Document title is required.",
            code="VALIDATION_ERROR",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    expected_token = f"/{payload.document_id}/"
    if (
        not payload.storage_path.startswith("originals/")
        or ".." in payload.storage_path
        or expected_token not in payload.storage_path
    ):
        raise AppError(
            message="Invalid storage path for this document ID.",
            code="INVALID_STORAGE_PATH",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    sha256_hash = payload.sha256_hash.lower()
    mime_type = _resolve_mime_type(original_name, payload.mime_type)
    storage_client = SupabaseStorageClient(settings)

    exists = await storage_client._object_exists_with_size(
        payload.storage_path,
        expected_size=payload.file_size_bytes,
    )
    if not exists:
        raise AppError(
            message=(
                "Uploaded file could not be verified in Supabase Storage. "
                "Please retry the upload."
            ),
            code="STORAGE_OBJECT_NOT_FOUND",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    with get_db_connection(settings) as conn:
        repo = SourceDocumentRepository(conn)
        existing = repo.find_by_sha256(sha256_hash)
        if existing is not None:
            raise AppError(
                message=(
                    f"This exact file has already been uploaded as '{existing.title}' "
                    f"(ID: {existing.id})."
                ),
                code="DUPLICATE_DOCUMENT",
                status_code=status.HTTP_409_CONFLICT,
                details={"existing_document_id": str(existing.id), "existing_title": existing.title},
            )
        record = repo.create(
            document_id=payload.document_id,
            title=normalized_title,
            author=payload.author.strip() if payload.author and payload.author.strip() else None,
            publisher=payload.publisher.strip() if payload.publisher and payload.publisher.strip() else None,
            publication_year=payload.publication_year,
            edition=payload.edition.strip() if payload.edition and payload.edition.strip() else None,
            document_type=payload.document_type,
            language=(payload.language or "en").strip().lower(),
            description=payload.description.strip() if payload.description and payload.description.strip() else None,
            file_name=original_name,
            mime_type=mime_type,
            file_size_bytes=payload.file_size_bytes,
            sha256_hash=sha256_hash,
            storage_bucket=storage_client.bucket,
            storage_path=payload.storage_path,
            metadata_json={"original_content_type": payload.mime_type, "upload_mode": "direct_signed_url"},
        )

    logger.info(
        "Registered directly uploaded document %s (%s, %d bytes) -> %s/%s",
        record.id,
        record.file_name,
        record.file_size_bytes,
        record.storage_bucket,
        record.storage_path,
    )
    return _to_response(record)


async def upload_source_document(
    settings: Settings,
    *,
    file: UploadFile,
    title: str,
    document_type: DocumentType,
    author: str | None = None,
    publisher: str | None = None,
    publication_year: int | None = None,
    edition: str | None = None,
    language: str = "en",
    description: str | None = None,
) -> SourceDocumentResponse:
    """Validate, deduplicate, immutably store, and register an original source document."""
    original_name = Path(file.filename or "document").name
    content = await file.read()
    _validate_upload(settings, original_name, content)

    normalized_title = title.strip()
    if not normalized_title:
        raise AppError(
            message="Document title is required.",
            code="VALIDATION_ERROR",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    sha256_hash = hashlib.sha256(content).hexdigest()
    mime_type = _resolve_mime_type(original_name, file.content_type)

    # Check duplicate before uploading to storage
    with get_db_connection(settings) as conn:
        repo = SourceDocumentRepository(conn)
        existing = repo.find_by_sha256(sha256_hash)
        if existing is not None:
            raise AppError(
                message=(
                    f"This exact file has already been uploaded as '{existing.title}' "
                    f"(ID: {existing.id})."
                ),
                code="DUPLICATE_DOCUMENT",
                status_code=status.HTTP_409_CONFLICT,
                details={"existing_document_id": str(existing.id), "existing_title": existing.title},
            )

    document_id = uuid4()
    now = datetime.now(timezone.utc)
    safe_name = _sanitize_filename(original_name)
    storage_path = f"originals/{now.year:04d}/{now.month:02d}/{document_id}/{safe_name}"

    storage_client = SupabaseStorageClient(settings)
    await storage_client.upload_immutable_object(
        object_path=storage_path,
        content=content,
        content_type=mime_type,
    )

    try:
        with get_db_connection(settings) as conn:
            repo = SourceDocumentRepository(conn)
            record = repo.create(
                document_id=document_id,
                title=normalized_title,
                author=author.strip() if author and author.strip() else None,
                publisher=publisher.strip() if publisher and publisher.strip() else None,
                publication_year=publication_year,
                edition=edition.strip() if edition and edition.strip() else None,
                document_type=document_type,
                language=(language or "en").strip().lower(),
                description=description.strip() if description and description.strip() else None,
                file_name=original_name,
                mime_type=mime_type,
                file_size_bytes=len(content),
                sha256_hash=sha256_hash,
                storage_bucket=storage_client.bucket,
                storage_path=storage_path,
                metadata_json={"original_content_type": file.content_type},
            )
    except Exception:
        logger.warning(
            "Database insert failed after storage upload; rolling back object %s",
            storage_path,
        )
        try:
            await storage_client.delete_object(storage_path)
        except Exception as cleanup_exc:
            logger.exception(
                "Rollback delete failed for %s (manual cleanup may be needed): %s",
                storage_path,
                cleanup_exc,
            )
        raise

    logger.info(
        "Uploaded source document %s (%s, %d bytes) -> %s/%s",
        record.id,
        record.file_name,
        record.file_size_bytes,
        record.storage_bucket,
        record.storage_path,
    )
    return _to_response(record)


def list_source_documents(
    settings: Settings,
    *,
    search: str | None = None,
    document_type: str | None = None,
    status_filter: str | None = None,
    limit: int = 25,
    offset: int = 0,
) -> SourceDocumentListResponse:
    with get_db_connection(settings) as conn:
        repo = SourceDocumentRepository(conn)
        items, total = repo.list_documents(
            search=search,
            document_type=document_type,
            status_filter=status_filter,
            limit=limit,
            offset=offset,
        )
    return SourceDocumentListResponse(
        items=[_to_response(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


def get_source_document(settings: Settings, document_id: UUID) -> SourceDocumentResponse:
    with get_db_connection(settings) as conn:
        repo = SourceDocumentRepository(conn)
        record = repo.get_by_id(document_id)
    if record is None:
        raise AppError(
            message="Source document not found.",
            code="DOCUMENT_NOT_FOUND",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    return _to_response(record)


def update_source_document_metadata(
    settings: Settings,
    document_id: UUID,
    payload: SourceDocumentUpdateRequest,
) -> SourceDocumentResponse:
    updates = payload.model_dump(exclude_unset=True)
    for key in ("title", "author", "publisher", "edition", "language", "description"):
        if key in updates and isinstance(updates[key], str):
            trimmed = updates[key].strip()
            updates[key] = trimmed if trimmed else None

    if "title" in updates and not updates["title"]:
        raise AppError(
            message="Title cannot be empty.",
            code="VALIDATION_ERROR",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    with get_db_connection(settings) as conn:
        repo = SourceDocumentRepository(conn)
        record = repo.update_metadata(document_id, updates)
    if record is None:
        raise AppError(
            message="Source document not found.",
            code="DOCUMENT_NOT_FOUND",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    return _to_response(record)


async def get_signed_download_url(
    settings: Settings,
    document_id: UUID,
    expires_in_seconds: int = 300,
) -> SignedDownloadUrlResponse:
    record = get_source_document(settings, document_id)
    storage_client = SupabaseStorageClient(settings)
    signed_url = await storage_client.create_signed_download_url(
        object_path=record.storage_path,
        expires_in_seconds=expires_in_seconds,
    )
    return SignedDownloadUrlResponse(
        document_id=record.id,
        file_name=record.file_name,
        download_url=signed_url,
        expires_in_seconds=expires_in_seconds,
    )
