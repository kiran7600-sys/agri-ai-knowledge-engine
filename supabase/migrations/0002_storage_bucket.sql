-- ==============================================================================
-- Agri AI Knowledge Engine — Migration 0002: Storage Bucket
-- ==============================================================================
-- Creates a PRIVATE bucket for immutable original agricultural documents.
-- Access is brokered strictly by the FastAPI backend via signed URLs.
-- ==============================================================================

INSERT INTO storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
VALUES (
    'agri-source-documents',
    'agri-source-documents',
    FALSE,
    52428800, -- 50 MiB limit (keep aligned with backend MAX_UPLOAD_SIZE_MB)
    ARRAY[
        'application/pdf',
        'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
        'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        'text/plain',
        'text/markdown',
        'text/csv',
        'image/png',
        'image/jpeg',
        'image/webp'
    ]
)
ON CONFLICT (id) DO UPDATE SET
    public = EXCLUDED.public,
    file_size_limit = EXCLUDED.file_size_limit,
    allowed_mime_types = EXCLUDED.allowed_mime_types;
