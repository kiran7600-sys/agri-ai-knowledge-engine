from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Query, UploadFile, status

from app.core.config import Settings, get_settings
from app.models.documents import DocumentStatus, DocumentType
from app.schemas.documents import (
    RegisterUploadedDocumentRequest,
    SignedDownloadUrlResponse,
    SignedUploadUrlRequest,
    SignedUploadUrlResponse,
    SourceDocumentListResponse,
    SourceDocumentResponse,
    SourceDocumentUpdateRequest,
)
from app.schemas.processing import ProcessingJobResponse
from app.services.document_service import (
    create_direct_upload_url,
    get_signed_download_url,
    get_source_document,
    list_source_documents,
    register_uploaded_document,
    update_source_document_metadata,
    upload_source_document,
)
from app.services.processing_service import enqueue_document_processing

router = APIRouter(prefix="/documents", tags=["Source Documents"])


@router.post(
    "/upload-url",
    response_model=SignedUploadUrlResponse,
    summary="Issue a short-lived signed URL for direct browser-to-Supabase upload (bypasses 4.5 MB proxy limits)",
)
async def request_upload_url(
    payload: SignedUploadUrlRequest,
    settings: Settings = Depends(get_settings),
) -> SignedUploadUrlResponse:
    return await create_direct_upload_url(settings, payload)


@router.post(
    "/register",
    response_model=SourceDocumentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Verify a directly uploaded object in Supabase Storage and register its source metadata",
)
async def register_document(
    payload: RegisterUploadedDocumentRequest,
    settings: Settings = Depends(get_settings),
) -> SourceDocumentResponse:
    return await register_uploaded_document(settings, payload)


@router.post(
    "/upload",
    response_model=SourceDocumentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload and register an immutable original source document",
)
async def upload_document(
    file: UploadFile = File(...),
    title: str = Form(..., min_length=1, max_length=300),
    document_type: DocumentType = Form("other"),
    author: str | None = Form(None),
    publisher: str | None = Form(None),
    publication_year: int | None = Form(None, ge=1800, le=2200),
    edition: str | None = Form(None),
    language: str = Form("en"),
    description: str | None = Form(None),
    settings: Settings = Depends(get_settings),
) -> SourceDocumentResponse:
    return await upload_source_document(
        settings,
        file=file,
        title=title,
        document_type=document_type,
        author=author,
        publisher=publisher,
        publication_year=publication_year,
        edition=edition,
        language=language,
        description=description,
    )


@router.get(
    "",
    response_model=SourceDocumentListResponse,
    summary="List registered source documents",
)
def list_documents(
    search: str | None = Query(default=None, max_length=200),
    document_type: DocumentType | None = Query(default=None),
    status_filter: DocumentStatus | None = Query(default=None, alias="status"),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    settings: Settings = Depends(get_settings),
) -> SourceDocumentListResponse:
    return list_source_documents(
        settings,
        search=search,
        document_type=document_type,
        status_filter=status_filter,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{document_id}",
    response_model=SourceDocumentResponse,
    summary="Get source document metadata",
)
def get_document(
    document_id: UUID,
    settings: Settings = Depends(get_settings),
) -> SourceDocumentResponse:
    return get_source_document(settings, document_id)


@router.patch(
    "/{document_id}",
    response_model=SourceDocumentResponse,
    summary="Update source document metadata (preserves original file)",
)
def patch_document(
    document_id: UUID,
    payload: SourceDocumentUpdateRequest,
    settings: Settings = Depends(get_settings),
) -> SourceDocumentResponse:
    return update_source_document_metadata(settings, document_id, payload)


@router.get(
    "/{document_id}/download-url",
    response_model=SignedDownloadUrlResponse,
    summary="Generate short-lived signed download URL for original document",
)
async def download_url(
    document_id: UUID,
    expires_in: int = Query(default=300, ge=60, le=3600),
    settings: Settings = Depends(get_settings),
) -> SignedDownloadUrlResponse:
    return await get_signed_download_url(settings, document_id, expires_in_seconds=expires_in)


@router.post(
    "/{document_id}/process",
    response_model=ProcessingJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Queue a source document for Docling parsing and knowledge extraction",
)
def process_document(
    document_id: UUID,
    background_tasks: BackgroundTasks,
    settings: Settings = Depends(get_settings),
) -> ProcessingJobResponse:
    return enqueue_document_processing(settings, document_id, background_tasks)
