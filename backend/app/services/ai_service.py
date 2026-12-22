"""Business logic for configurable AI provider status, pgvector indexing, precision retrieval, and verified citation generation."""

import asyncio
from collections import OrderedDict
from dataclasses import dataclass
import json
import logging
import re
import threading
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
    ConceptEvidence,
    IndexEmbeddingsRequest,
    IndexEmbeddingsResponse,
    RejectedCandidate,
    RetrievalTestLogItem,
    RetrievalTestLogListResponse,
    RetrievalTestRequest,
    RetrievalTestResponse,
    RetrievedChunk,
)
from app.services.query_decomposer import QueryPlan, decompose_query
from app.services.retrieval_ranker import (
    RankedCandidate,
    RejectedInfo,
    extract_best_supporting_sentence,
    rank_and_filter_candidates,
)

logger = logging.getLogger(__name__)

# Short-lived in-memory caches (zero impact on retrieval accuracy, thresholds, or citations)
_EMBED_COUNT_TTL_SECONDS = 45.0
_TRANSLATION_CACHE_TTL_SECONDS = 1800.0
_TRANSLATION_CACHE_MAX_SIZE = 256
_cache_lock = threading.Lock()
_embed_count_cache: dict[tuple[str | None, str | None], tuple[float, int]] = {}
_translation_cache: OrderedDict[str, tuple[float, str]] = OrderedDict()


def invalidate_embedding_count_cache() -> None:
    with _cache_lock:
        _embed_count_cache.clear()


def _get_cached_indexed_count(settings: Settings, provider: str | None, model_name: str | None) -> int:
    key = (provider, model_name)
    now = time.monotonic()
    with _cache_lock:
        cached = _embed_count_cache.get(key)
        if cached is not None and (now - cached[0]) < _EMBED_COUNT_TTL_SECONDS:
            return cached[1]
    with get_db_connection(settings) as conn:
        counts = RetrievalRepository(conn).get_embedding_counts(
            provider=provider,
            model_name=model_name,
        )
    indexed = int(counts["indexed_embeddings_count"])
    with _cache_lock:
        _embed_count_cache[key] = (time.monotonic(), indexed)
    return indexed


def _get_cached_translation(original_query: str) -> str | None:
    key = " ".join(original_query.split())
    now = time.monotonic()
    with _cache_lock:
        entry = _translation_cache.get(key)
        if entry is None:
            return None
        ts, translated = entry
        if (now - ts) >= _TRANSLATION_CACHE_TTL_SECONDS:
            _translation_cache.pop(key, None)
            return None
        _translation_cache.move_to_end(key)
        return translated


def _store_cached_translation(original_query: str, translated: str) -> None:
    key = " ".join(original_query.split())
    with _cache_lock:
        _translation_cache[key] = (time.monotonic(), translated)
        _translation_cache.move_to_end(key)
        while len(_translation_cache) > _TRANSLATION_CACHE_MAX_SIZE:
            _translation_cache.popitem(last=False)

_JSON_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)
_BRACKET_INDEX_RE = re.compile(r"\[(\d+)\]")
# Detect non-Latin scripts (Devanagari/Marathi/Hindi, Tamil, Telugu, Kannada, Malayalam, Bengali, Gujarati, etc.)
_NON_LATIN_SCRIPT_RE = re.compile(
    r"[\u0900-\u0D7F\u0600-\u06FF\u4E00-\u9FFF\u3040-\u30FF\uAC00-\uD7AF\u0400-\u04FF]"
)

_TRANSLATE_SYSTEM_PROMPT = (
    "You are a precise agricultural search-query translator. "
    "Translate the user's question into concise, natural English suitable for searching "
    "an English agricultural knowledge base. Preserve scientific names, crop names, proper nouns, "
    "and numbers accurately. Return ONLY the translated English question with no quotes, "
    "no explanation, and no markdown."
)

# Explicit response-language request patterns (checked before script/language detection)
_SUPPORTED_LANG_NAMES = (
    "english|marathi|hindi|tamil|telugu|kannada|malayalam|bengali|gujarati|"
    "punjabi|spanish|french|german|arabic|japanese|chinese"
)
_EXPLICIT_LANG_EN_RE = re.compile(
    rf"(?:\b(?:answer|respond|reply|explain|write|translate|give(?:\s+(?:the\s+)?answer)?)\s+in\s+({_SUPPORTED_LANG_NAMES})\b)"
    rf"|(?:\bin\s+({_SUPPORTED_LANG_NAMES})\s*(?:please|only|[?.!]|$))",
    re.IGNORECASE,
)
_EXPLICIT_LANG_MR_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"मराठी(?:त|मध्ये)(?:\s|$|[.,!?])"), "Marathi"),
    (re.compile(r"इंग्रजी(?:त|मध्ये)(?:\s|$|[.,!?])"), "English"),
    (re.compile(r"हिंदी(?:त|मध्ये)(?:\s|$|[.,!?])"), "Hindi"),
)
_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
_MARATHI_MARKERS = {
    "आहे", "आहेत", "होते", "होती", "झाली", "झाला", "झाले", "काय", "कशी", "कसा", "कसे",
    "कधी", "कोणते", "कोणत्या", "कोणता", "कोणती", "कुठे", "कोठे", "कशामुळे", "फरक", "यात",
    "यातील", "साठी", "मध्ये", "द्या", "सांगा", "लिहा", "करा", "असावे", "असते", "द्राक्ष",
    "द्राक्षाचे", "द्राक्षाची", "लागवड", "लागवडीचा", "लागवडीची", "लागवडीच्या", "बटाट्यावरील",
    "बुरशीनाशकाचे", "नाही", "आणि", "किंवा",
}
_HINDI_MARKERS = {
    "है", "हैं", "था", "थी", "थे", "हुआ", "हुई", "क्या", "कैसे", "कैसा", "कैसी", "कब",
    "कौन", "कहाँ", "कहां", "क्यों", "अंतर", "इसमें", "के", "की", "का", "में", "लिए",
    "बताएं", "बताइए", "दें", "लिखें", "चाहिए", "होता", "होती", "नहीं", "और", "या",
}
_OTHER_SCRIPT_LANGUAGES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"[\u0B80-\u0BFF]"), "Tamil"),
    (re.compile(r"[\u0C00-\u0C7F]"), "Telugu"),
    (re.compile(r"[\u0C80-\u0CFF]"), "Kannada"),
    (re.compile(r"[\u0D00-\u0D7F]"), "Malayalam"),
    (re.compile(r"[\u0980-\u09FF]"), "Bengali"),
    (re.compile(r"[\u0A80-\u0AFF]"), "Gujarati"),
    (re.compile(r"[\u0A00-\u0A7F]"), "Punjabi"),
    (re.compile(r"[\u0600-\u06FF]"), "Arabic"),
    (re.compile(r"[\u3040-\u30FF]"), "Japanese"),
    (re.compile(r"[\uAC00-\uD7AF]"), "Korean"),
    (re.compile(r"[\u4E00-\u9FFF]"), "Chinese"),
    (re.compile(r"[\u0400-\u04FF]"), "Russian"),
)


@dataclass(slots=True)
class ResponseLanguage:
    """Resolved target response language for answer generation."""

    name: str
    source: str  # "explicit_request" | "detected"

    @property
    def instruction(self) -> str:
        if self.source == "explicit_request":
            return f"{self.name} (explicitly requested by the user)"
        return f"{self.name} (detected from the user's question)"


def _detect_response_language(query_text: str) -> ResponseLanguage:
    """Determine response language: explicit request first, then script/language detection."""
    text = query_text.strip()

    # 1. Explicit user language request in English
    en_match = _EXPLICIT_LANG_EN_RE.search(text)
    if en_match:
        lang_name = (en_match.group(1) or en_match.group(2) or "").strip().capitalize()
        if lang_name:
            return ResponseLanguage(name=lang_name, source="explicit_request")

    # 2. Explicit user language request in Marathi/Devanagari
    for pattern, lang_name in _EXPLICIT_LANG_MR_PATTERNS:
        if pattern.search(text):
            return ResponseLanguage(name=lang_name, source="explicit_request")

    # 3. Devanagari script detection (distinguish Marathi vs Hindi)
    if _DEVANAGARI_RE.search(text):
        tokens = re.findall(r"[\u0900-\u097F]+", text)
        mr_score = sum(1 for tok in tokens if tok in _MARATHI_MARKERS) + (2 if "ळ" in text else 0)
        hi_score = sum(1 for tok in tokens if tok in _HINDI_MARKERS)
        if hi_score > mr_score:
            return ResponseLanguage(name="Hindi", source="detected")
        return ResponseLanguage(name="Marathi", source="detected")

    # 4. Other non-Latin scripts
    for pattern, lang_name in _OTHER_SCRIPT_LANGUAGES:
        if pattern.search(text):
            return ResponseLanguage(name=lang_name, source="detected")

    # 5. Default Latin script -> English
    return ResponseLanguage(name="English", source="detected")


_SYSTEM_PROMPT = (
    "You are an agricultural knowledge verification assistant for the Agri AI Knowledge Engine.\n"
    "You will receive a Question, a Required Response Language, and numbered Reference Excerpts [1], [2], ...\n"
    "Answer STRICTLY using ONLY the facts explicitly stated in the provided excerpts.\n"
    "Return ONLY valid JSON (no markdown fences, no extra prose) with this exact shape:\n"
    "{\n"
    '  "sufficient_evidence": true or false,\n'
    '  "answer": "Concise grounded answer citing inline bracket numbers like [1] or [1][2]. Empty string if insufficient_evidence is false.",\n'
    '  "cited_indices": [1],\n'
    '  "supporting_quotes": {"1": "Short verbatim quote copied from excerpt 1"},\n'
    '  "rejected_reasons": {"2": "Brief reason why excerpt 2 does not directly support answering the question"}\n'
    "}\n"
    "Strict language & grounding rules:\n"
    "- Write the \"answer\" field strictly in the specified Required Response Language (an explicit language request from the user always overrides the question's language).\n"
    "- When responding in Marathi or another non-English language, preserve technical agricultural terms in English (or include the English term in parentheses) whenever translation could cause confusion or change meaning.\n"
    "- DO NOT translate source citations, document titles, page numbers, scientific names (e.g., Vitis vinifera L.), chemical/product names, proper nouns, or numbers.\n"
    "- Keep \"supporting_quotes\" strictly verbatim in the original excerpt language so citations remain verifiable against the source document.\n"
    "- NEVER add, infer, assume, or introduce unsupported information during translation or answer generation; state ONLY facts explicitly supported by the excerpts.\n"
    "- Include ONLY excerpt indices that DIRECTLY support a specific statement in your answer.\n"
    "- Read each excerpt in its ENTIRETY from start to finish (never judge only by its opening sentence).\n"
    "- If an excerpt states a historical account, definition, or fact that answers the question anywhere inside it, set sufficient_evidence to true and cite that excerpt.\n"
    "- NEVER cite an excerpt just because it is about the same crop or topic.\n"
    "- If no excerpt directly answers the question, set sufficient_evidence to false, answer to \"\", and cited_indices to [].\n"
    "- Keep quotes verbatim from the referenced excerpt."
)

_COMPARATIVE_SYSTEM_PROMPT = (
    "You are an agricultural knowledge verification assistant for the Agri AI Knowledge Engine.\n"
    "You will receive a comparative Question, a Required Response Language, the separate Concepts being compared, and numbered Reference Excerpts [1], [2], ...\n"
    "Evidence for each concept MAY appear in DIFFERENT excerpts — do NOT require any single excerpt to mention both concepts or state the difference explicitly.\n"
    "Answer STRICTLY using ONLY facts explicitly stated in the provided excerpts.\n"
    "Return ONLY valid JSON (no markdown fences, no extra prose) with this exact shape:\n"
    "{\n"
    '  "sufficient_evidence": true or false,\n'
    '  "concept_coverage": [\n'
    '    {"concept": "exact concept name", "supported": true, "supporting_indices": [1], "missing_note": null}\n'
    "  ],\n"
    '  "answer": "Structured comparison grounded ONLY in the supported facts, citing inline bracket numbers [1], [2] for every claim. Empty string if sufficient_evidence is false.",\n'
    '  "cited_indices": [1, 2],\n'
    '  "supporting_quotes": {"1": "Short verbatim quote from excerpt 1", "2": "Short verbatim quote from excerpt 2"},\n'
    '  "rejected_reasons": {"3": "Brief reason why excerpt 3 was not needed"}\n'
    "}\n"
    "Strict language & grounding rules:\n"
    "- Write the \"answer\" field (and any \"missing_note\") strictly in the specified Required Response Language (an explicit language request from the user always overrides the question's language).\n"
    "- When responding in Marathi or another non-English language, preserve technical agricultural terms in English (or include the English term in parentheses) whenever translation could cause confusion or change meaning.\n"
    "- DO NOT translate source citations, document titles, page numbers, scientific names, chemical/product names, proper nouns, or numbers.\n"
    "- Keep \"supporting_quotes\" strictly verbatim in the original excerpt language so citations remain verifiable against the source document.\n"
    "- NEVER add, infer, assume, or introduce unsupported information during translation or answer generation; state ONLY facts explicitly supported by the excerpts.\n"
    "- Evaluate EACH listed concept independently by reading every excerpt in FULL.\n"
    "- Set sufficient_evidence to true ONLY when ALL listed concepts have at least one supporting excerpt with concrete facts.\n"
    "- If ANY concept is unsupported, set sufficient_evidence to false, explain what is missing in missing_note, set answer to \"\", and set cited_indices to [].\n"
    "- When synthesizing the comparison, contrast only facts supported by the excerpts (e.g., time period, region, purpose, scale, characteristics, practices).\n"
    "- Include ONLY excerpt indices actually used in the answer; keep quotes verbatim."
)


def _has_non_latin_script(text: str) -> bool:
    return bool(_NON_LATIN_SCRIPT_RE.search(text))


async def _translate_query_for_retrieval(settings: Settings, original_query: str) -> str | None:
    """Translate a non-Latin query (e.g. Marathi) to English strictly for retrieval."""
    if not _has_non_latin_script(original_query) or not settings.is_ai_configured:
        return None
    cached = _get_cached_translation(original_query)
    if cached is not None:
        logger.info("Cross-lingual query translation cache hit: %r -> %r", original_query, cached)
        return cached
    try:
        llm = create_llm_provider(settings)
        res = await llm.generate_answer(
            system_prompt=_TRANSLATE_SYSTEM_PROMPT,
            user_prompt=original_query,
            timeout_seconds=12.0,
            max_output_tokens=128,
        )
        translated = res.text.strip().strip('"').strip("'")
        if translated and len(translated) >= 2:
            _store_cached_translation(original_query, translated)
            logger.info("Translated cross-lingual query for retrieval: %r -> %r", original_query, translated)
            return translated
    except Exception as exc:
        logger.warning("Cross-lingual query translation failed; falling back to direct vector query: %s", exc)
    return None


def _format_page_label(start: int | None, end: int | None) -> str:
    if start is None and end is None:
        return "page n/a"
    if start is not None and (end is None or end == start):
        return f"p. {start}"
    return f"pp. {start or '?'}-{end or '?'}"


def _format_source_citation(row: dict[str, Any]) -> str:
    title = row.get("source_title") or row.get("source_file_name") or "Source"
    return f"[{title}, {_format_page_label(row.get('page_start'), row.get('page_end'))}]"


def _to_rejected_schema(info: RejectedInfo) -> RejectedCandidate:
    row = info.row
    preview = " ".join((row.get("content") or "").split())[:220]
    return RejectedCandidate(
        knowledge_record_id=row["knowledge_record_id"],
        source_document_id=row["source_document_id"],
        source_title=row.get("source_title"),
        page_start=row.get("page_start"),
        page_end=row.get("page_end"),
        section_heading=row.get("section_heading"),
        preview=preview,
        score=info.score,
        vector_score=info.vector_score,
        keyword_score=info.keyword_score,
        reason=info.reason,
    )


def _to_chunk_schema(
    cand: RankedCandidate,
    *,
    query: str,
    used_in_answer: bool = False,
    llm_quote: str | None = None,
) -> RetrievedChunk:
    row = cand.row
    return RetrievedChunk(
        knowledge_record_id=row["knowledge_record_id"],
        source_document_id=row["source_document_id"],
        source_title=row.get("source_title"),
        source_file_name=row.get("source_file_name"),
        record_type=row["record_type"],
        title=row.get("title"),
        section_heading=row.get("section_heading"),
        content=row["content"],
        supporting_passage=extract_best_supporting_sentence(query, row["content"], llm_quote),
        page_start=row.get("page_start"),
        page_end=row.get("page_end"),
        review_status=row["review_status"],
        match_method=cand.match_method,  # type: ignore[arg-type]
        score=cand.combined_score,
        vector_score=cand.vector_score,
        keyword_score=cand.keyword_score,
        term_coverage=cand.term_coverage,
        used_in_answer=used_in_answer,
    )


def _parse_structured_llm_output(raw_text: str) -> dict[str, Any] | None:
    cleaned = _JSON_FENCE_RE.sub("", raw_text.strip()).strip()
    try:
        parsed = json.loads(cleaned)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end > start:
            try:
                parsed = json.loads(cleaned[start : end + 1])
                return parsed if isinstance(parsed, dict) else None
            except json.JSONDecodeError:
                return None
    return None


def _replace_index_markers(answer: str, index_to_candidate: dict[int, RankedCandidate]) -> str:
    """Replace inline [1] markers deterministically with [Source Title, p. X] from DB metadata."""
    def repl(match: re.Match[str]) -> str:
        idx = int(match.group(1))
        cand = index_to_candidate.get(idx)
        if cand is None:
            return ""
        return _format_source_citation(cand.row)

    replaced = _BRACKET_INDEX_RE.sub(repl, answer)
    # Collapse duplicate adjacent identical citations (e.g. [Doc, p. 1], [Doc, p. 1])
    replaced = re.sub(r"(\[[^\]]+\])(?:[\s,;]*\1)+", r"\1", replaced)
    return re.sub(r"\s{2,}", " ", replaced).strip()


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
        counts = repo.get_embedding_counts(
            provider=provider.provider_name,
            model_name=provider.model_name,
        )

    if not pending:
        note = "All eligible records already have embeddings for this model."
        if (
            payload.approved_only
            and counts["approved_records_count"] == 0
            and counts["eligible_records_count"] > 0
        ):
            note = (
                f"0 approved records found to index, while {counts['eligible_records_count']} "
                "non-rejected record(s) are still pending review. Approve them in Knowledge "
                "Review Centre or uncheck 'Approved records only' before indexing."
            )
        return IndexEmbeddingsResponse(
            indexed_count=0,
            skipped_count=0,
            provider=provider.provider_name,
            model=provider.model_name,
            dimensions=provider.dimensions,
            message=note,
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

    invalidate_embedding_count_cache()

    return IndexEmbeddingsResponse(
        indexed_count=len(pending),
        skipped_count=0,
        provider=provider.provider_name,
        model=provider.model_name,
        dimensions=SCHEMA_VECTOR_DIMENSIONS,
        message=f"Indexed {len(pending)} knowledge record(s) with {provider.provider_name}/{provider.model_name}.",
    )


def _search_keyword_sync(
    settings: Settings,
    *,
    query_text: str,
    approved_only: bool,
    limit: int,
) -> list[dict[str, Any]]:
    with get_db_connection(settings) as conn:
        return RetrievalRepository(conn).search_keyword(
            query_text=query_text,
            approved_only=approved_only,
            limit=limit,
        )


def _search_vector_sync(
    settings: Settings,
    *,
    query_embedding: list[float],
    provider: str,
    model_name: str,
    approved_only: bool,
    limit: int,
) -> list[dict[str, Any]]:
    with get_db_connection(settings) as conn:
        return RetrievalRepository(conn).search_vector(
            query_embedding=query_embedding,
            provider=provider,
            model_name=model_name,
            approved_only=approved_only,
            limit=limit,
        )


async def _retrieve_for_query(
    settings: Settings,
    *,
    query_text: str,
    mode: str,
    approved_only: bool,
    top_k: int,
    candidate_limit: int,
    indexed_count: int,
    use_vector: bool,
    use_keyword: bool,
) -> tuple[list[RankedCandidate], list[RejectedCandidate], set[str], str]:
    """Run vector + keyword retrieval concurrently and apply strict threshold ranking."""
    vector_rows: list[dict[str, Any]] = []
    keyword_rows: list[dict[str, Any]] = []
    should_embed = use_vector and settings.is_embedding_configured and indexed_count > 0

    emb_provider = create_embedding_provider(settings) if should_embed else None

    if use_keyword and emb_provider is not None:
        kw_task = asyncio.to_thread(
            _search_keyword_sync,
            settings,
            query_text=query_text,
            approved_only=approved_only,
            limit=candidate_limit,
        )
        emb_task = emb_provider.embed_texts([query_text])
        keyword_rows, q_vecs = await asyncio.gather(kw_task, emb_task)
    elif use_keyword:
        keyword_rows = await asyncio.to_thread(
            _search_keyword_sync,
            settings,
            query_text=query_text,
            approved_only=approved_only,
            limit=candidate_limit,
        )
        q_vecs = []
    elif emb_provider is not None:
        q_vecs = await emb_provider.embed_texts([query_text])
    else:
        q_vecs = []

    if emb_provider is not None and q_vecs and len(q_vecs[0]) == SCHEMA_VECTOR_DIMENSIONS:
        vector_rows = await asyncio.to_thread(
            _search_vector_sync,
            settings,
            query_embedding=q_vecs[0],
            provider=emb_provider.provider_name,
            model_name=emb_provider.model_name,
            approved_only=approved_only,
            limit=candidate_limit,
        )

    selected, rejected_infos = rank_and_filter_candidates(
        query=query_text,
        vector_rows=vector_rows,
        keyword_rows=keyword_rows,
        top_k=top_k,
        min_vector_score=settings.retrieval_min_vector_score,
        relative_vector_gap=settings.retrieval_relative_vector_gap,
        rerank_mode=settings.retrieval_rerank_mode,
    )

    candidate_ids = {
        *(str(r["knowledge_record_id"]) for r in vector_rows),
        *(str(r["knowledge_record_id"]) for r in keyword_rows),
    }
    mode_used = "hybrid" if (vector_rows and keyword_rows) else ("vector" if vector_rows else "keyword")
    return selected, [_to_rejected_schema(info) for info in rejected_infos], candidate_ids, mode_used


async def _retrieve_and_rank(
    settings: Settings,
    payload: RetrievalTestRequest,
    plan: QueryPlan,
    retrieval_query: str,
) -> tuple[list[RankedCandidate], list[RejectedCandidate], str, int, str | None, list[ConceptEvidence]]:
    """Component 1 (Retrieval & Ranking): single-query OR per-concept comparative retrieval."""
    query_text = retrieval_query.strip()
    candidate_limit = max(payload.top_k * 2, 10)
    retrieval_note: str | None = None

    use_vector = payload.mode in ("vector", "hybrid", "auto")
    use_keyword = payload.mode in ("keyword", "hybrid", "auto")

    if payload.mode == "vector" and not settings.is_embedding_configured:
        raise AppError(
            message="Vector search requires EMBEDDING_PROVIDER, EMBEDDING_API_KEY, and EMBEDDING_MODEL in backend/.env.",
            code="EMBEDDING_NOT_CONFIGURED",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    indexed_count = 0
    if use_vector and settings.is_embedding_configured:
        indexed_count = await asyncio.to_thread(
            _get_cached_indexed_count,
            settings,
            settings.effective_embedding_provider,
            settings.embedding_model.strip(),
        )
        if indexed_count == 0:
            retrieval_note = (
                "0 vector embeddings are indexed for the active model. "
                "Click 'Index Embeddings' on AI Knowledge Testing first."
                if payload.mode == "vector"
                else "No vector embeddings indexed yet — skipped embedding API call and used "
                "3-tier keyword/fuzzy search. Click 'Index Embeddings' to enable hybrid semantic search."
            )
    elif use_vector and not settings.is_embedding_configured and payload.mode != "keyword":
        retrieval_note = "Embedding provider not configured — using 3-tier keyword/fuzzy search."

    if not plan.is_comparative:
        selected, rejected, candidate_ids, mode_used = await _retrieve_for_query(
            settings,
            query_text=query_text,
            mode=payload.mode,
            approved_only=payload.approved_only,
            top_k=payload.top_k,
            candidate_limit=candidate_limit,
            indexed_count=indexed_count,
            use_vector=use_vector,
            use_keyword=use_keyword,
        )
        return selected, rejected, mode_used, len(candidate_ids), retrieval_note, []

    # Comparative multi-concept retrieval: retrieve each concept under the SAME strict thresholds
    per_concept_k = max(3, (payload.top_k + 1) // 2)
    merged_selected: dict[str, RankedCandidate] = {}
    merged_rejected: dict[str, RejectedCandidate] = {}
    all_candidate_ids: set[str] = set()
    modes_seen: set[str] = set()
    concept_evidences: list[ConceptEvidence] = []

    for concept in plan.concepts:
        c_sel, c_rej, c_ids, c_mode = await _retrieve_for_query(
            settings,
            query_text=concept,
            mode=payload.mode,
            approved_only=payload.approved_only,
            top_k=per_concept_k,
            candidate_limit=candidate_limit,
            indexed_count=indexed_count,
            use_vector=use_vector,
            use_keyword=use_keyword,
        )
        all_candidate_ids.update(c_ids)
        modes_seen.add(c_mode)

        supported_ids: list[UUID] = []
        for cand in c_sel:
            rid = str(cand.row["knowledge_record_id"])
            supported_ids.append(cand.row["knowledge_record_id"])
            existing = merged_selected.get(rid)
            if existing is None or cand.combined_score > existing.combined_score:
                merged_selected[rid] = cand
            merged_rejected.pop(rid, None)

        for rej in c_rej:
            rid = str(rej.knowledge_record_id)
            if rid not in merged_selected and rid not in merged_rejected:
                merged_rejected[rid] = rej

        concept_evidences.append(
            ConceptEvidence(
                concept=concept,
                supported=len(supported_ids) > 0,
                supporting_record_ids=supported_ids,
                missing_note=None
                if supported_ids
                else f"No sufficiently relevant passages found for '{concept}'.",
            )
        )

    combined_selected = sorted(
        merged_selected.values(),
        key=lambda c: c.combined_score,
        reverse=True,
    )
    mode_used = (
        "hybrid"
        if "hybrid" in modes_seen or ("vector" in modes_seen and "keyword" in modes_seen)
        else ("vector" if "vector" in modes_seen else "keyword")
    )
    return (
        combined_selected,
        list(merged_rejected.values()),
        mode_used,
        len(all_candidate_ids),
        retrieval_note,
        concept_evidences,
    )


async def _generate_verified_answer(
    settings: Settings,
    *,
    query_text: str,
    quote_query_text: str,
    candidates: list[RankedCandidate],
    plan: QueryPlan,
) -> tuple[
    str,
    str | None,
    str | None,
    str | None,
    list[RetrievedChunk],
    list[RejectedCandidate],
    list[ConceptEvidence] | None,
]:
    """Component 2 (Grounded Generation & Multi-Passage Synthesis): return only evidence-backed citations."""
    llm = create_llm_provider(settings)
    index_map: dict[int, RankedCandidate] = {}
    context_blocks: list[str] = []

    for idx, cand in enumerate(candidates, start=1):
        index_map[idx] = cand
        label = (
            f"{cand.row.get('source_title') or cand.row.get('source_file_name') or 'Source'}, "
            f"{_format_page_label(cand.row.get('page_start'), cand.row.get('page_end'))}"
        )
        context_blocks.append(f"[{idx}] ({label})\n{cand.row['content']}")

    response_language = _detect_response_language(query_text)
    logger.info(
        "Resolved response language: %s (%s)",
        response_language.name,
        response_language.source,
    )
    system_prompt = _COMPARATIVE_SYSTEM_PROMPT if plan.is_comparative else _SYSTEM_PROMPT
    concept_block = (
        f"Concepts to compare: {', '.join(plan.concepts)}\n\n"
        if plan.is_comparative
        else ""
    )
    user_prompt = (
        f"Question: {query_text}\n"
        f"Required Response Language: {response_language.instruction}\n\n"
        f"{concept_block}"
        f"Reference Excerpts:\n" + "\n\n---\n\n".join(context_blocks)
    )
    llm_result = await llm.generate_answer(system_prompt=system_prompt, user_prompt=user_prompt)
    parsed = _parse_structured_llm_output(llm_result.text)
    verified_concepts: list[ConceptEvidence] | None = None

    if parsed is None:
        cited_indices = sorted({int(m) for m in _BRACKET_INDEX_RE.findall(llm_result.text) if int(m) in index_map})
        if not cited_indices:
            rejected = [
                _to_rejected_schema(
                    RejectedInfo(
                        row=c.row,
                        score=c.combined_score,
                        vector_score=c.vector_score,
                        keyword_score=c.keyword_score,
                        reason="Model response did not reference this excerpt as supporting evidence.",
                    )
                )
                for c in candidates
            ]
            return (
                "insufficient_evidence",
                None,
                llm_result.provider,
                llm_result.model,
                [],
                rejected,
                None,
            )
        answer_text = _replace_index_markers(llm_result.text, index_map)
        supporting_quotes: dict[str, Any] = {}
        rejected_reasons: dict[str, Any] = {}
        sufficient = True
    else:
        sufficient = bool(parsed.get("sufficient_evidence"))
        raw_indices = parsed.get("cited_indices") or []
        cited_indices = []
        seen_idx: set[int] = set()
        for raw_i in raw_indices:
            try:
                i = int(raw_i)
            except (TypeError, ValueError):
                continue
            if i in index_map and i not in seen_idx:
                seen_idx.add(i)
                cited_indices.append(i)
        supporting_quotes = parsed.get("supporting_quotes") if isinstance(parsed.get("supporting_quotes"), dict) else {}
        rejected_reasons = parsed.get("rejected_reasons") if isinstance(parsed.get("rejected_reasons"), dict) else {}
        raw_answer = str(parsed.get("answer") or "").strip()
        answer_text = _replace_index_markers(raw_answer, index_map) if raw_answer else ""

        if plan.is_comparative and isinstance(parsed.get("concept_coverage"), list):
            verified_concepts = []
            for entry in parsed["concept_coverage"]:
                if not isinstance(entry, dict):
                    continue
                c_name = str(entry.get("concept") or "").strip()
                if not c_name:
                    continue
                c_indices = []
                for raw_ci in entry.get("supporting_indices") or []:
                    try:
                        ci = int(raw_ci)
                    except (TypeError, ValueError):
                        continue
                    if ci in index_map:
                        c_indices.append(ci)
                is_sup = bool(entry.get("supported")) and len(c_indices) > 0
                verified_concepts.append(
                    ConceptEvidence(
                        concept=c_name,
                        supported=is_sup,
                        supporting_record_ids=[index_map[ci].row["knowledge_record_id"] for ci in c_indices],
                        missing_note=None
                        if is_sup
                        else str(entry.get("missing_note") or f"No direct evidence found for '{c_name}'."),
                    )
                )
            if verified_concepts and not all(vc.supported for vc in verified_concepts):
                sufficient = False

    if not sufficient or not cited_indices or not answer_text:
        rejected = [
            _to_rejected_schema(
                RejectedInfo(
                    row=cand.row,
                    score=cand.combined_score,
                    vector_score=cand.vector_score,
                    keyword_score=cand.keyword_score,
                    reason=str(
                        rejected_reasons.get(str(idx))
                        or "Did not provide sufficient direct evidence to answer the question."
                    ),
                )
            )
            for idx, cand in index_map.items()
        ]
        return (
            "insufficient_evidence",
            None,
            llm_result.provider,
            llm_result.model,
            [],
            rejected,
            verified_concepts,
        )

    used_citations: list[RetrievedChunk] = []
    uncited_rejected: list[RejectedCandidate] = []
    cited_set = set(cited_indices)

    for idx in cited_indices:
        cand = index_map[idx]
        quote_raw = supporting_quotes.get(str(idx))
        used_citations.append(
            _to_chunk_schema(
                cand,
                query=quote_query_text,
                used_in_answer=True,
                llm_quote=str(quote_raw) if quote_raw else None,
            )
        )

    for idx, cand in index_map.items():
        if idx not in cited_set:
            uncited_rejected.append(
                _to_rejected_schema(
                    RejectedInfo(
                        row=cand.row,
                        score=cand.combined_score,
                        vector_score=cand.vector_score,
                        keyword_score=cand.keyword_score,
                        reason=str(
                            rejected_reasons.get(str(idx))
                            or "Retrieved candidate did not directly support the generated answer."
                        ),
                    )
                )
            )

    return (
        "answered",
        answer_text,
        llm_result.provider,
        llm_result.model,
        used_citations,
        uncited_rejected,
        verified_concepts,
    )


def _persist_retrieval_test_log(
    settings: Settings,
    *,
    query_text: str,
    provider: str | None,
    model_name: str | None,
    retrieved_ids: list[str],
    response_text: str | None,
    latency_ms: int,
) -> UUID | None:
    try:
        with get_db_connection(settings) as conn:
            return RetrievalRepository(conn).log_retrieval_test(
                query_text=query_text,
                provider=provider,
                model_name=model_name,
                retrieved_ids=retrieved_ids,
                response_text=response_text,
                latency_ms=latency_ms,
            )
    except Exception as exc:
        logger.warning("Failed to record retrieval test log: %s", exc)
        return None


async def run_retrieval_test(
    settings: Settings,
    payload: RetrievalTestRequest,
    background_tasks: Any | None = None,
) -> RetrievalTestResponse:
    started = time.perf_counter()
    query_text = payload.query.strip()
    translated_query = await _translate_query_for_retrieval(settings, query_text)
    retrieval_query = translated_query or query_text
    plan = decompose_query(retrieval_query)

    # Step 1: Retrieve, rank, deduplicate, and threshold-filter candidates (per concept if comparative)
    (
        selected_candidates,
        rejected_candidates,
        mode_used,
        candidate_count,
        retrieval_note,
        concepts_evaluated,
    ) = await _retrieve_and_rank(settings, payload, plan, retrieval_query)

    if translated_query and not retrieval_note:
        retrieval_note = (
            f"Non-English query translated for English document retrieval: \"{translated_query}\". "
            "Original source passages, page numbers, and citations are preserved."
        )

    response_status = "retrieval_only"
    answer: str | None = None
    answer_provider: str | None = None
    answer_model: str | None = None
    answer_status_note: str | None = None
    final_citations: list[RetrievedChunk] = []

    missing_concepts = [c.concept for c in concepts_evaluated if not c.supported]

    # Step 2: Enforce combined sufficiency check before grounded generation
    if not selected_candidates:
        response_status = "insufficient_evidence"
        answer_status_note = (
            "Insufficient evidence: no sufficiently relevant passages were found in the knowledge base "
            "for this question. No document-grounded answer was generated."
        )
    elif plan.is_comparative and missing_concepts:
        response_status = "insufficient_evidence"
        answer_status_note = (
            f"Insufficient evidence for comparison: missing supporting passages for "
            f"{', '.join(repr(c) for c in missing_concepts)}. "
            "No speculative comparison was generated."
        )
        # Keep any passages from the supported concept in rejected_candidates with clear explanation
        for cand in selected_candidates:
            rejected_candidates.insert(
                0,
                _to_rejected_schema(
                    RejectedInfo(
                        row=cand.row,
                        score=cand.combined_score,
                        vector_score=cand.vector_score,
                        keyword_score=cand.keyword_score,
                        reason=f"Comparison incomplete: missing evidence for {', '.join(missing_concepts)}.",
                    )
                ),
            )
    elif not payload.generate_answer:
        response_status = "retrieval_only"
        answer_status_note = "Retrieval-only mode selected (LLM answer generation skipped)."
        final_citations = [_to_chunk_schema(c, query=retrieval_query) for c in selected_candidates]
    elif not settings.is_ai_configured:
        response_status = "retrieval_only"
        answer_status_note = (
            "Hosted LLM is not configured yet. Showing filtered supporting excerpts only. "
            "Set AI_PROVIDER, AI_API_KEY, and AI_MODEL in backend/.env to enable grounded answers."
        )
        final_citations = [_to_chunk_schema(c, query=retrieval_query) for c in selected_candidates]
    else:
        (
            response_status,
            answer,
            answer_provider,
            answer_model,
            final_citations,
            llm_rejected,
            llm_concepts,
        ) = await _generate_verified_answer(
            settings,
            query_text=query_text,
            quote_query_text=retrieval_query,
            candidates=selected_candidates,
            plan=plan,
        )
        if llm_concepts is not None:
            concepts_evaluated = llm_concepts
        rejected_candidates = [*llm_rejected, *rejected_candidates]
        if response_status == "insufficient_evidence":
            llm_missing = [c.concept for c in concepts_evaluated if not c.supported]
            if llm_missing:
                answer_status_note = (
                    f"Insufficient evidence for comparison: missing supporting evidence for "
                    f"{', '.join(repr(c) for c in llm_missing)}."
                )
            else:
                answer_status_note = (
                    "Insufficient evidence: retrieved passages did not directly answer this question. "
                    "No document-grounded answer or unrelated citations were returned."
                )

    latency_ms = int((time.perf_counter() - started) * 1000)

    log_provider = answer_provider or (
        settings.effective_embedding_provider if mode_used == "vector" else "postgres-keyword"
    )
    log_model = answer_model or (
        settings.embedding_model.strip() or None if mode_used == "vector" else "fts+trgm"
    )
    log_retrieved_ids = [str(c.knowledge_record_id) for c in final_citations]
    log_id: UUID | None = None

    if background_tasks is not None:
        background_tasks.add_task(
            _persist_retrieval_test_log,
            settings,
            query_text=query_text,
            provider=log_provider,
            model_name=log_model,
            retrieved_ids=log_retrieved_ids,
            response_text=answer,
            latency_ms=latency_ms,
        )
    else:
        log_id = _persist_retrieval_test_log(
            settings,
            query_text=query_text,
            provider=log_provider,
            model_name=log_model,
            retrieved_ids=log_retrieved_ids,
            response_text=answer,
            latency_ms=latency_ms,
        )

    return RetrievalTestResponse(
        query=query_text,
        retrieval_query=translated_query,
        status=response_status,  # type: ignore[arg-type]
        query_type="comparative" if plan.is_comparative else "single",
        mode_used=mode_used,
        answer=answer,
        answer_provider=answer_provider,
        answer_model=answer_model,
        answer_status_note=answer_status_note,
        retrieval_note=retrieval_note,
        candidate_count=candidate_count,
        concepts_evaluated=concepts_evaluated,
        citations=final_citations,
        rejected_candidates=rejected_candidates,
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
