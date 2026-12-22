-- ==============================================================================
-- Agri AI Knowledge Engine — Migration 0003: Search & Fuzzy Matching Indexes
-- ==============================================================================
-- Enables pg_trgm (in `extensions` schema) for typo-tolerant retrieval and adds
-- GIN indexes for fast full-text and trigram search on knowledge_records.
-- ==============================================================================

CREATE EXTENSION IF NOT EXISTS pg_trgm WITH SCHEMA extensions;

CREATE INDEX IF NOT EXISTS idx_knowledge_records_fts_gin
    ON public.knowledge_records
    USING gin (
        to_tsvector(
            'english',
            COALESCE(title, '') || ' ' || COALESCE(section_heading, '') || ' ' || content
        )
    );

CREATE INDEX IF NOT EXISTS idx_knowledge_records_content_trgm
    ON public.knowledge_records
    USING gin (content extensions.gin_trgm_ops);
