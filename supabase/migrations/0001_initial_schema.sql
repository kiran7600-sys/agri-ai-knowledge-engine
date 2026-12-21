-- ==============================================================================
-- Agri AI Knowledge Engine — Migration 0001: Initial Schema (PostgreSQL + pgvector)
-- ==============================================================================
-- Designed for Supabase PostgreSQL.
-- Preserves immutable original documents and maintains full source/page provenance
-- on every extracted knowledge record.
--
-- Apply via Supabase SQL Editor OR `supabase db push`.
-- ==============================================================================

-- 1. Extensions (installed into dedicated `extensions` schema per Supabase best practices)
CREATE EXTENSION IF NOT EXISTS pgcrypto WITH SCHEMA extensions;
CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA extensions;

-- 2. Shared updated_at trigger function (immutable search_path)
CREATE OR REPLACE FUNCTION public.set_updated_at()
RETURNS TRIGGER
LANGUAGE plpgsql
SET search_path = ''
AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$;

-- 3. Source Documents (immutable originals registry)
CREATE TABLE IF NOT EXISTS public.source_documents (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    title             TEXT NOT NULL,
    author            TEXT,
    publisher         TEXT,
    publication_year  INTEGER CHECK (publication_year IS NULL OR (publication_year >= 1800 AND publication_year <= 2200)),
    edition           TEXT,
    document_type     TEXT NOT NULL DEFAULT 'other'
                      CHECK (document_type IN ('book', 'research_paper', 'technical_publication', 'article', 'manual', 'report', 'dataset', 'image_diagram', 'other')),
    language          TEXT NOT NULL DEFAULT 'en',
    description       TEXT,
    file_name         TEXT NOT NULL,
    mime_type         TEXT NOT NULL,
    file_size_bytes   BIGINT NOT NULL CHECK (file_size_bytes > 0),
    sha256_hash       CHAR(64) NOT NULL,
    storage_bucket    TEXT NOT NULL,
    storage_path      TEXT NOT NULL UNIQUE,
    page_count        INTEGER CHECK (page_count IS NULL OR page_count >= 0),
    status            TEXT NOT NULL DEFAULT 'uploaded'
                      CHECK (status IN ('uploaded', 'queued', 'processing', 'processed', 'failed', 'archived')),
    metadata_json     JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at        TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Enforce duplicate prevention by SHA-256 content hash
CREATE UNIQUE INDEX IF NOT EXISTS idx_source_documents_sha256
    ON public.source_documents (sha256_hash);

CREATE INDEX IF NOT EXISTS idx_source_documents_status
    ON public.source_documents (status);

CREATE INDEX IF NOT EXISTS idx_source_documents_document_type
    ON public.source_documents (document_type);

CREATE INDEX IF NOT EXISTS idx_source_documents_created_at
    ON public.source_documents (created_at DESC);

DROP TRIGGER IF EXISTS trg_source_documents_updated_at ON public.source_documents;
CREATE TRIGGER trg_source_documents_updated_at
    BEFORE UPDATE ON public.source_documents
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

-- 4. Agricultural Taxonomy Tags
CREATE TABLE IF NOT EXISTS public.document_tags (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name        TEXT NOT NULL UNIQUE,
    category    TEXT NOT NULL DEFAULT 'general',
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.source_document_tags (
    source_document_id  UUID NOT NULL REFERENCES public.source_documents(id) ON DELETE CASCADE,
    tag_id              UUID NOT NULL REFERENCES public.document_tags(id) ON DELETE CASCADE,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (source_document_id, tag_id)
);

CREATE INDEX IF NOT EXISTS idx_source_document_tags_tag_id
    ON public.source_document_tags (tag_id);

-- 5. Processing Jobs (for future Docling pipeline runs)
CREATE TABLE IF NOT EXISTS public.processing_jobs (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    source_document_id  UUID NOT NULL REFERENCES public.source_documents(id) ON DELETE CASCADE,
    job_status          TEXT NOT NULL DEFAULT 'queued'
                        CHECK (job_status IN ('queued', 'running', 'completed', 'failed', 'cancelled')),
    current_stage       TEXT NOT NULL DEFAULT 'queued',
    attempt_count       INTEGER NOT NULL DEFAULT 0 CHECK (attempt_count >= 0),
    progress_percent    INTEGER NOT NULL DEFAULT 0 CHECK (progress_percent >= 0 AND progress_percent <= 100),
    pipeline_version    TEXT,
    error_code          TEXT,
    error_message       TEXT,
    started_at          TIMESTAMPTZ,
    completed_at        TIMESTAMPTZ,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_processing_jobs_source_document
    ON public.processing_jobs (source_document_id);

CREATE INDEX IF NOT EXISTS idx_processing_jobs_status
    ON public.processing_jobs (job_status, created_at DESC);

DROP TRIGGER IF EXISTS trg_processing_jobs_updated_at ON public.processing_jobs;
CREATE TRIGGER trg_processing_jobs_updated_at
    BEFORE UPDATE ON public.processing_jobs
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

-- 6. Processing Job Logs (no silent failures)
CREATE TABLE IF NOT EXISTS public.processing_job_logs (
    id                 BIGSERIAL PRIMARY KEY,
    processing_job_id  UUID NOT NULL REFERENCES public.processing_jobs(id) ON DELETE CASCADE,
    stage              TEXT NOT NULL,
    level              TEXT NOT NULL DEFAULT 'INFO'
                       CHECK (level IN ('DEBUG', 'INFO', 'WARNING', 'ERROR')),
    message            TEXT NOT NULL,
    details_json       JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at         TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_processing_job_logs_job_id
    ON public.processing_job_logs (processing_job_id, created_at ASC);

-- 7. Document Pages (page-level extraction metadata)
CREATE TABLE IF NOT EXISTS public.document_pages (
    id                     UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    source_document_id     UUID NOT NULL REFERENCES public.source_documents(id) ON DELETE CASCADE,
    page_number            INTEGER NOT NULL CHECK (page_number >= 1),
    ocr_applied            BOOLEAN NOT NULL DEFAULT FALSE,
    has_tables             BOOLEAN NOT NULL DEFAULT FALSE,
    has_images             BOOLEAN NOT NULL DEFAULT FALSE,
    extracted_text_length  INTEGER NOT NULL DEFAULT 0 CHECK (extracted_text_length >= 0),
    created_at             TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (source_document_id, page_number)
);

-- 8. Knowledge Records (always retains source_document_id + page provenance)
CREATE TABLE IF NOT EXISTS public.knowledge_records (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    source_document_id  UUID NOT NULL REFERENCES public.source_documents(id) ON DELETE RESTRICT,
    processing_job_id   UUID REFERENCES public.processing_jobs(id) ON DELETE SET NULL,
    record_type         TEXT NOT NULL
                        CHECK (record_type IN ('chunk', 'table', 'figure_caption', 'fact')),
    title               TEXT,
    content             TEXT NOT NULL,
    structured_json     JSONB,
    page_start          INTEGER CHECK (page_start IS NULL OR page_start >= 1),
    page_end            INTEGER CHECK (page_end IS NULL OR page_end >= 1),
    section_heading     TEXT,
    bounding_box_json   JSONB,
    review_status       TEXT NOT NULL DEFAULT 'pending'
                        CHECK (review_status IN ('pending', 'approved', 'rejected', 'needs_edit')),
    version             INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1),
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (page_end IS NULL OR page_start IS NULL OR page_end >= page_start)
);

CREATE INDEX IF NOT EXISTS idx_knowledge_records_source_document
    ON public.knowledge_records (source_document_id, page_start);

CREATE INDEX IF NOT EXISTS idx_knowledge_records_processing_job
    ON public.knowledge_records (processing_job_id);

CREATE INDEX IF NOT EXISTS idx_knowledge_records_review_status
    ON public.knowledge_records (review_status);

CREATE INDEX IF NOT EXISTS idx_knowledge_records_record_type
    ON public.knowledge_records (record_type);

DROP TRIGGER IF EXISTS trg_knowledge_records_updated_at ON public.knowledge_records;
CREATE TRIGGER trg_knowledge_records_updated_at
    BEFORE UPDATE ON public.knowledge_records
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

-- 9. Knowledge Embeddings (pgvector; default 1536 dims — adjust if your embedding model differs)
CREATE TABLE IF NOT EXISTS public.knowledge_embeddings (
    id                   UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    knowledge_record_id  UUID NOT NULL REFERENCES public.knowledge_records(id) ON DELETE CASCADE,
    embedding            extensions.vector(1536) NOT NULL,
    provider             TEXT NOT NULL,
    model_name           TEXT NOT NULL,
    dimensions           INTEGER NOT NULL DEFAULT 1536 CHECK (dimensions > 0),
    created_at           TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_knowledge_embeddings_record_id
    ON public.knowledge_embeddings (knowledge_record_id);

-- HNSW cosine similarity index for fast semantic retrieval
CREATE INDEX IF NOT EXISTS idx_knowledge_embeddings_hnsw_cosine
    ON public.knowledge_embeddings
    USING hnsw (embedding extensions.vector_cosine_ops);

-- 10. Document Assets (extracted images, diagrams, table snapshots)
CREATE TABLE IF NOT EXISTS public.document_assets (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    source_document_id  UUID NOT NULL REFERENCES public.source_documents(id) ON DELETE CASCADE,
    processing_job_id   UUID REFERENCES public.processing_jobs(id) ON DELETE SET NULL,
    page_number         INTEGER CHECK (page_number IS NULL OR page_number >= 1),
    asset_type          TEXT NOT NULL
                        CHECK (asset_type IN ('image', 'diagram', 'table_snapshot', 'chart')),
    storage_bucket      TEXT NOT NULL,
    storage_path        TEXT NOT NULL UNIQUE,
    caption             TEXT,
    metadata_json       JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_document_assets_source_document
    ON public.document_assets (source_document_id, page_number);

CREATE INDEX IF NOT EXISTS idx_document_assets_processing_job
    ON public.document_assets (processing_job_id);

-- 11. Knowledge Reviews (audit trail for human-in-the-loop curation)
CREATE TABLE IF NOT EXISTS public.knowledge_reviews (
    id                   UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    knowledge_record_id  UUID NOT NULL REFERENCES public.knowledge_records(id) ON DELETE CASCADE,
    reviewer_id          TEXT,
    decision             TEXT NOT NULL
                         CHECK (decision IN ('approved', 'rejected', 'needs_edit', 'edited')),
    previous_content     TEXT,
    updated_content      TEXT,
    comments             TEXT,
    reviewed_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_knowledge_reviews_record_id
    ON public.knowledge_reviews (knowledge_record_id, reviewed_at DESC);

-- 12. AI Retrieval Test Logs (for future AI Knowledge Testing module)
CREATE TABLE IF NOT EXISTS public.retrieval_test_logs (
    id               UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    query_text       TEXT NOT NULL,
    provider         TEXT,
    model_name       TEXT,
    retrieved_ids    JSONB NOT NULL DEFAULT '[]'::jsonb,
    response_text    TEXT,
    latency_ms       INTEGER CHECK (latency_ms IS NULL OR latency_ms >= 0),
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 13. System Settings (non-secret runtime configuration only)
CREATE TABLE IF NOT EXISTS public.system_settings (
    key          TEXT PRIMARY KEY,
    value_json   JSONB NOT NULL DEFAULT '{}'::jsonb,
    description  TEXT,
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

DROP TRIGGER IF EXISTS trg_system_settings_updated_at ON public.system_settings;
CREATE TRIGGER trg_system_settings_updated_at
    BEFORE UPDATE ON public.system_settings
    FOR EACH ROW EXECUTE FUNCTION public.set_updated_at();

-- 14. Row Level Security (RLS)
-- Enable RLS on all tables so the public anon/publishable key has NO direct table access.
-- All privileged operations go through the FastAPI backend using the server-side
-- secret/service-role key or direct PostgreSQL connection.
ALTER TABLE public.source_documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.document_tags ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.source_document_tags ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.processing_jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.processing_job_logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.document_pages ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.knowledge_records ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.knowledge_embeddings ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.document_assets ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.knowledge_reviews ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.retrieval_test_logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.system_settings ENABLE ROW LEVEL SECURITY;
