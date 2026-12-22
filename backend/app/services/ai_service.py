"""Business logic for configurable AI provider status, pgvector indexing, and grounded retrieval testing."""

import logging
import time
from typing import Any
from uuid import UUID

from fastapi import status

from app.ai.factory import (
    SCHEMA_VECTOR_DIMENSIONS,
    create_embedding_provider,
    create_llm_provider,
)
from app.core.config import Settings
from app.core.database import get_db_connection
from app.core.errors import AppError
from app.repositories.retrieval_repository import RetrievalRepository
from app.schemas.ai import (
    AIStatusResponse,
    IndexEmbeddingsRequest,
    IndexEmbeddingsResponse,
    RetrievalTestLogItem,
    RetrievalTestLogListResponse,
    RetrievalTestRequest,
    RetrievalTestResponse,
    RetrievedChunk,
)

logger = logging.getLogger(__name__)

_SYSTEM_PROMPT = (
    "You are an agricultural knowledge verification assistant for the Agri AI Knowledge Engine. "
    "Answer the question strictly using ONLY the provided reference excerpts. "
    "Cite every claim inline using the format [Source Title, p. X] (or [Source Title] if page is unavailable). "
    "If the provided excerpts do not contain enough information to answer accurately, say so clearly "
    "and do not invent facts or recommendations."
)


def _format_page_label(start: int | None, end: int | None) -> str:
    if start is None and end is None:
        return "page n/a"
    if start is not None and (end is None or end == start):
        return f"p. {start}"
    return f"pp. {start or '?'}-{end or '?'}"


def _merge_hybrid_results(
    vector_rows: list[dict[str, Any]],
    keyword_rows: list[dict[str, Any]],
    top_k: int,
) -> list[RetrievedChunk]:
    """Combine vector and keyword rankings via Reciprocal Rank Fusion (RRF)."""
    rrf_k = 60.0
    scores: dict[str, float] = {}
    items: dict[str, dict[str, Any]] = {}
    methods: dict[str, set[str]] = {}

    for rank, row in enumerate(vector_rows, start=1):
        rid = str(row["knowledge_record_id"])
        scores[rid] = scores.get(rid, 0.0) + 1.0 / (rrf_k + rank)
        items[rid] = row
        methods.setdefault(rid, set()).add("vector")

    for rank, row in enumerate(keyword_rows, start=1):
        rid = str(row["knowledge_record_id"])
        scores[rid] = scores.get(rid, 0.0) + 1.0 / (rrf_k + rank)
        if rid not in items:
            items[rid] = row
        methods.setdefault(rid, set()).add("keyword")

    ranked_ids = sorted(scores, key=lambda key: scores[key], reverse=True)[:top_k]
    output: list[RetrievedChunk] = []
    for rid in ranked_ids:
        row = items[rid]
        m_set = methods[rid]
        match_method = "hybrid" if len(m_set) > 1 else next(iter(m_set))
        output.append(
            RetrievedChunk(
                **{k: v for k, v in row.items() if k != "score"},
                match_method=match_method,  # type: ignore[arg-type]
                score=round(scores[rid], 4),
            )
        )
    return output


def get_ai_status(settings: Settings) -> AIStatusResponse:
    emb_provider = settings.effective_embedding_provider or None
    emb_model = settings.embedding_model.strip() or None
    counts = {
        "indexed_embeddings_count": 0,
        "approved_records_count": 0,
        "eligible_records_count": 0,
    }
    if settings.is_database_configured:
        try:
            with get_db_connection(settings) as conn:
                counts = RetrievalRepository(conn).get_embedding_counts(
                    provider=emb_provider,
                    model_name=emb_model,
                )
        except Exception as exc:
            logger.warning("Could not query embedding counts: %s", exc)

    return AIStatusResponse(
        llm_configured=settings.is_ai_configured,
        llm_provider=settings.ai_provider.strip().lower() or None,
        llm_model=settings.ai_model.strip() or None,
        embedding_configured=settings.is_embedding_configured,
        embedding_provider=emb_provider,
        embedding_model=emb_model,
        embedding_dimensions=settings.embedding_dimensions_int,
        schema_vector_dimensions=SCHEMA_VECTOR_DIMENSIONS,
        indexed_embeddings_count=counts["indexed_embeddings_count"],
        approved_records_count=counts["approved_records_count"],
        eligible_records_count=counts["eligible_records_count"],
        supported_llm_providers=["openai", "openai_compatible", "gemini", "anthropic"],
        supported_embedding_providers=["openai", "openai_compatible", "gemini"],
    )


async def index_missing_embeddings(
    settings: Settings,
    payload: IndexEmbeddingsRequest,
) -> IndexEmbeddingsResponse:
    provider = create_embedding_provider(settings)

    with get_db_connection(settings) as conn:
        repo = RetrievalRepository(conn)
        pending = repo.find_records_missing_embeddings(
            provider=provider.provider_name,
            model_name=provider.model_name,
            approved_only=payload.approved_only,
            limit=payload.limit,
        )

    if not pending:
        return IndexEmbeddingsResponse(
            indexed_count=0,
            skipped_count=0,
            provider=provider.provider_name,
            model=provider.model_name,
            dimensions=provider.dimensions,
        )

    texts = [
        "\n".join(
            part
            for part in [
                row.get("source_title") or "",
                row.get("section_heading") or row.get("title") or "",
                row["content"],
            ]
            if part
        )
        for row in pending
    ]

    vectors = await provider.embed_texts(texts)
    if len(vectors) != len(pending):
        raise AppError(
            message="Embedding provider returned an unexpected number of vectors.",
            code="EMBEDDING_COUNT_MISMATCH",
            status_code=status.HTTP_502_BAD_GATEWAY,
        )

    for vec in vectors:
        if len(vec) != SCHEMA_VECTOR_DIMENSIONS:
            raise AppError(
                message=(
                    f"Embedding model returned {len(vec)} dimensions, but the database schema "
                    f"expects {SCHEMA_VECTOR_DIMENSIONS}. Set EMBEDDING_DIMENSIONS=1536 or "
                    "choose a 1536-dimension model."
                ),
                code="EMBEDDING_DIMENSION_MISMATCH",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

    with get_db_connection(settings) as conn:
        repo = RetrievalRepository(conn)
        for row, vec in zip(pending, vectors):
            repo.upsert_embedding(
                knowledge_record_id=row["id"],
                embedding=vec,
                provider=provider.provider_name,
                model_name=provider.model_name,
            )

    return IndexEmbeddingsResponse(
        indexed_count=len(pending),
        skipped_count=0,
        provider=provider.provider_name,
        model=provider.model_name,
        dimensions=SCHEMA_VECTOR_DIMENSIONS,
    )


async def run_retrieval_test(
    settings: Settings,
    payload: RetrievalTestRequest,
) -> RetrievalTestResponse:
    started = time.perf_counter()
    query_text = payload.query.strip()
    vector_rows: list[dict[str, Any]] = []
    keyword_rows: list[dict[str, Any]] = []
    mode_used = payload.mode

    use_vector = payload.mode in ("vector", "hybrid", "auto")
    use_keyword = payload.mode in ("keyword", "hybrid", "auto")

    if payload.mode == "vector" and not settings.is_embedding_configured:
        raise AppError(
            message="Vector search requires EMBEDDING_PROVIDER, EMBEDDING_API_KEY, and EMBEDDING_MODEL in backend/.env.",
            code="EMBEDDING_NOT_CONFIGURED",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    if use_vector and settings.is_embedding_configured:
        emb_provider = create_embedding_provider(settings)
        q_vecs = await emb_provider.embed_texts([query_text])
        if q_vecs and len(q_vecs[0]) == SCHEMA_VECTOR_DIMENSIONS:
            with get_db_connection(settings) as conn:
                vector_rows = RetrievalRepository(conn).search_vector(
                    query_embedding=q_vecs[0],
                    provider=emb_provider.provider_name,
                    model_name=emb_provider.model_name,
                    approved_only=payload.approved_only,
                    limit=payload.top_k,
                )

    if use_keyword:
        with get_db_connection(settings) as conn:
            keyword_rows = RetrievalRepository(conn).search_keyword(
                query_text=query_text,
                approved_only=payload.approved_only,
                limit=payload.top_k,
            )

    if vector_rows and keyword_rows:
        mode_used = "hybrid"
        citations = _merge_hybrid_results(vector_rows, keyword_rows, payload.top_k)
    elif vector_rows:
        mode_used = "vector"
        citations = [
            RetrievedChunk(
                **{k: v for k, v in row.items() if k != "score"},
                match_method="vector",
                score=row["score"],
            )
            for row in vector_rows
        ]
    else:
        mode_used = "keyword"
        citations = [
            RetrievedChunk(
                **{k: v for k, v in row.items() if k != "score"},
                match_method="keyword",
                score=row["score"],
            )
            for row in keyword_rows
        ]

    answer: str | None = None
    answer_provider: str | None = None
    answer_model: str | None = None
    answer_status_note: str | None = None

    if not payload.generate_answer:
        answer_status_note = "Retrieval-only mode selected (LLM answer generation skipped)."
    elif not citations:
        answer_status_note = "No matching knowledge records found — LLM generation skipped to avoid ungrounded output."
    elif not settings.is_ai_configured:
        answer_status_note = (
            "Hosted LLM is not configured yet. Showing retrieved source excerpts only. "
            "Set AI_PROVIDER, AI_API_KEY, and AI_MODEL in backend/.env to enable grounded answers."
        )
    else:
        llm = create_llm_provider(settings)
        context_blocks = []
        for idx, ch in enumerate(citations, start=1):
            label = f"{ch.source_title or ch.source_file_name or 'Source'}, {_format_page_label(ch.page_start, ch.page_end)}"
            context_blocks.append(f"[{idx}] ({label})\n{ch.content}")
        user_prompt = (
            f"Question: {query_text}\n\n"
            f"Reference excerpts:\n" + "\n\n---\n\n".join(context_blocks)
        )
        result = await llm.generate_answer(system_prompt=_SYSTEM_PROMPT, user_prompt=user_prompt)
        answer = result.text
        answer_provider = result.provider
        answer_model = result.model

    latency_ms = int((time.perf_counter() - started) * 1000)

    log_id: UUID | None = None
    try:
        with get_db_connection(settings) as conn:
            log_id = RetrievalRepository(conn).log_retrieval_test(
                query_text=query_text,
                provider=answer_provider or (settings.effective_embedding_provider if mode_used == "vector" else "postgres-keyword"),
                model_name=answer_model or (settings.embedding_model.strip() or None if mode_used == "vector" else "fts+ilike"),
                retrieved_ids=[str(c.knowledge_record_id) for c in citations],
                response_text=answer,
                latency_ms=latency_ms,
            )
    except Exception as exc:
        logger.warning("Failed to record retrieval test log: %s", exc)

    return RetrievalTestResponse(
        query=query_text,
        mode_used=mode_used,
        answer=answer,
        answer_provider=answer_provider,
        answer_model=answer_model,
        answer_status_note=answer_status_note,
        citations=citations,
        latency_ms=latency_ms,
        log_id=log_id,
    )


def list_test_logs(settings: Settings, limit: int = 20) -> RetrievalTestLogListResponse:
    with get_db_connection(settings) as conn:
        rows = RetrievalRepository(conn).list_retrieval_test_logs(limit=limit)
    items = [
        RetrievalTestLogItem(
            id=row["id"],
            query_text=row["query_text"],
            provider=row.get("provider"),
            model_name=row.get("model_name"),
            retrieved_count=len(row.get("retrieved_ids") or []),
            response_text=row.get("response_text"),
            latency_ms=row.get("latency_ms"),
            created_at=row["created_at"],
        )
        for row in rows
    ]
    return RetrievalTestLogListResponse(items=items, total=len(items))
