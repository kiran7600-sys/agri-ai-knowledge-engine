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
from app.services.query_decomposer import QueryPlan, decompose_query, is_likely_compound_query
from app.services.retrieval_ranker import (
    RankedCandidate,
    RejectedInfo,
    extract_best_supporting_sentence,
    extract_priority_terms,
    rank_and_filter_candidates,
)

logger = logging.getLogger(__name__)

# Short-lived in-memory caches (zero impact on retrieval accuracy, thresholds, or citations)
_EMBED_COUNT_TTL_SECONDS = 45.0
_TRANSLATION_CACHE_TTL_SECONDS = 1800.0
_TRANSLATION_CACHE_MAX_SIZE = 256
_cache_lock = threading.Lock()
_embed_count_cache: dict[tuple[str | None, str | None], tuple[float, dict[str, int]]] = {}
_translation_cache: OrderedDict[str, tuple[float, str]] = OrderedDict()


def invalidate_embedding_count_cache() -> None:
    with _cache_lock:
        _embed_count_cache.clear()


def _get_cached_embedding_counts(
    settings: Settings, provider: str | None, model_name: str | None
) -> dict[str, int]:
    key = (provider, model_name)
    now = time.monotonic()
    with _cache_lock:
        cached = _embed_count_cache.get(key)
        if cached is not None and (now - cached[0]) < _EMBED_COUNT_TTL_SECONDS:
            return dict(cached[1])
    with get_db_connection(settings) as conn:
        counts = RetrievalRepository(conn).get_embedding_counts(
            provider=provider,
            model_name=model_name,
        )
    normalized = {
        "indexed_embeddings_count": int(counts["indexed_embeddings_count"]),
        "indexed_eligible_count": int(counts.get("indexed_eligible_count", counts["indexed_embeddings_count"])),
        "eligible_records_count": int(counts["eligible_records_count"]),
    }
    with _cache_lock:
        _embed_count_cache[key] = (time.monotonic(), normalized)
    return dict(normalized)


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
_BRACKET_INDEX_RE = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")
# Detect non-Latin scripts (Devanagari/Marathi/Hindi, Tamil, Telugu, Kannada, Malayalam, Bengali, Gujarati, etc.)
_NON_LATIN_SCRIPT_RE = re.compile(
    r"[\u0900-\u0D7F\u0600-\u06FF\u4E00-\u9FFF\u3040-\u30FF\uAC00-\uD7AF\u0400-\u04FF]"
)

_TRANSLATE_SYSTEM_PROMPT = (
    "You are a precise agricultural search-query translator. "
    "Translate the user's question into concise, natural English suitable for searching "
    "an English viticulture/agricultural knowledge base. Preserve scientific names, crop names, "
    "proper nouns, and numbers accurately. "
    "Apply these Marathi viticulture terminology rules carefully: "
    "- When 'अन्नद्रव्ये' refers to organic food/substances produced in leaves (e.g., पानांमध्ये तयार होणारी अन्नद्रव्ये), translate it as 'photosynthates (assimilates/carbohydrates)', NOT 'nutrients'. "
    "- When 'अन्नद्रव्ये' refers to soil or fertilizer elements (e.g., जमिनीतील/खतांमधील अन्नद्रव्ये), translate it as 'mineral nutrients'. "
    "- Translate 'जास्त सिंचन' as 'excessive irrigation' (water surplus), NOT 'over-irrigation'. "
    "Return ONLY the translated English question with no quotes, no explanation, and no markdown."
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
    '  "partial_evidence": true or false,\n'
    '  "concept_coverage": [\n'
    '    {"concept": "exact concept name", "supported": true or false, "supporting_indices": [1], "missing_note": null or "brief explanation of what is missing"}\n'
    "  ],\n"
    '  "answer": "Structured comparison grounded ONLY in the supported facts, citing inline bracket numbers [1], [2] for every claim. If one concept is unsupported, summarize ONLY the supported concept and add a brief final note clearly stating which comparison side lacked supporting evidence. Empty string ONLY if ZERO concepts are supported.",\n'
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
    "- Set sufficient_evidence=true and partial_evidence=false ONLY when ALL listed concepts have at least one supporting excerpt with concrete facts.\n"
    "- If ONE concept is supported and another concept is unsupported, set sufficient_evidence=false, partial_evidence=true, present ONLY the supported side with inline citations, and explicitly identify the unsupported side in missing_note and in a brief final note.\n"
    "- If ZERO concepts are supported, set sufficient_evidence=false, partial_evidence=false, explain what is missing in missing_note, set answer to \"\", and set cited_indices to [].\n"
    "- When synthesizing the comparison, contrast only facts supported by the excerpts (e.g., time period, region, purpose, scale, characteristics, practices).\n"
    "- Include ONLY excerpt indices actually used in the answer; keep quotes verbatim."
)

_DECOMPOSE_SYSTEM_PROMPT = (
    "You split complex agricultural questions into 2 to 5 standalone, concise, factual sub-questions "
    "for document retrieval. Resolve pronouns (e.g., replace 'those carbohydrates' with 'carbohydrates') "
    "and keep crop context (e.g., 'in grapevines') in each sub-question. "
    'Return ONLY valid JSON: {"subclaims": ["...", "..."]}.'
)

_COMPOUND_SYNTHESIS_SYSTEM_PROMPT = (
    "You are an agricultural knowledge verification assistant for the Agri AI Knowledge Engine.\n"
    "You will receive a multi-part Question, a Required Response Language, a list of factual Subclaims, "
    "and numbered Reference Excerpts [1], [2], ...\n"
    "Evidence for DIFFERENT subclaims MAY appear in DIFFERENT excerpts — do NOT require any single excerpt "
    "to answer the entire question.\n"
    "Answer STRICTLY using ONLY facts explicitly stated in the provided excerpts.\n"
    "Return ONLY valid JSON (no markdown fences, no extra prose) with this exact shape:\n"
    "{\n"
    '  "sufficient_evidence": true or false,\n'
    '  "partial_evidence": true or false,\n'
    '  "concept_coverage": [\n'
    '    {"concept": "exact subclaim text", "supported": true or false, "supporting_indices": [1], "missing_note": null or "brief explanation of what is missing"}\n'
    "  ],\n"
    '  "answer": "Concise synthesis covering ONLY the supported subclaims, citing inline bracket numbers [1], [2] for EVERY factual claim. If some subclaims are unsupported, include a brief final note stating clearly which parts were not supported by the retrieved passages. Empty string ONLY if zero subclaims are supported.",\n'
    '  "cited_indices": [1, 2],\n'
    '  "supporting_quotes": {"1": "Short verbatim quote copied from excerpt 1", "2": "Short verbatim quote copied from excerpt 2"},\n'
    '  "rejected_reasons": {"3": "Brief reason why excerpt 3 does not directly support any subclaim"}\n'
    "}\n"
    "Strict language & grounding rules:\n"
    "- Write the \"answer\" field (and any \"missing_note\") strictly in the specified Required Response Language (an explicit language request from the user always overrides the question's language).\n"
    "- When responding in Marathi or another non-English language, preserve technical agricultural terms in English (or include the English term in parentheses) whenever translation could cause confusion or change meaning.\n"
    "- DO NOT translate source citations, document titles, page numbers, scientific names (e.g., Vitis vinifera L.), chemical/product names, proper nouns, or numbers.\n"
    "- Keep \"supporting_quotes\" strictly verbatim in the original excerpt language so citations remain verifiable against the source document.\n"
    "- Evaluate EACH listed subclaim independently by reading EVERY excerpt in FULL.\n"
    "- Mark a subclaim supported=true whenever the excerpts state concrete facts directly addressing that relationship or role (e.g., stored carbohydrate reserves supporting initial shoot or root growth, phloem assimilate transport supplying sink organs for respiration/construction, or berries importing and converting sucrose), even if finer biochemical steps are omitted; report ONLY what is explicitly stated and note any unstated details.\n"
    "- NEVER invent, assume, or bridge missing causal or scientific relationships between excerpts; if a subclaim has no direct supporting facts, mark that subclaim supported=false and explain what is missing in missing_note.\n"
    "- Set sufficient_evidence=true and partial_evidence=false ONLY when ALL listed subclaims have direct supporting excerpts.\n"
    "- If AT LEAST ONE subclaim is supported and AT LEAST ONE is unsupported, set sufficient_evidence=false, partial_evidence=true, answer ONLY the supported subclaims with inline citations, and clearly identify the unsupported parts.\n"
    "- If ZERO subclaims are supported, set sufficient_evidence=false, partial_evidence=false, answer=\"\", and cited_indices=[].\n"
    "- Never mark a subclaim supported=true if it has no supporting excerpt index.\n"
    "- Include ONLY excerpt indices that directly support a specific factual claim in your answer; keep quotes verbatim."
)


async def _decompose_compound_with_llm(settings: Settings, query: str) -> QueryPlan | None:
    """Fallback LLM subclaim splitter used only when heuristics detect a compound query."""
    if not settings.is_ai_configured:
        return None
    try:
        llm = create_llm_provider(settings)
        res = await llm.generate_answer(
            system_prompt=_DECOMPOSE_SYSTEM_PROMPT,
            user_prompt=query,
            timeout_seconds=10.0,
            max_output_tokens=256,
            json_mode=True,
        )
        parsed = _parse_structured_llm_output(res.text)
        if not parsed or not isinstance(parsed.get("subclaims"), list):
            return None
        subclaims = [str(s).strip() for s in parsed["subclaims"] if isinstance(s, str) and len(s.strip()) >= 5][:5]
        if len(subclaims) >= 2:
            logger.info("LLM decomposed compound query into %d subclaims: %r", len(subclaims), subclaims)
            return QueryPlan(is_comparative=False, concepts=subclaims, query_type="compound")
    except Exception as exc:
        logger.warning("LLM compound query decomposition failed; using single-query path: %s", exc)
    return None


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


def _extract_bracket_indices(text: str) -> list[int]:
    """Extract excerpt indices from [1] or comma-separated [1, 3, 6] bracket citations."""
    indices: list[int] = []
    for group in _BRACKET_INDEX_RE.findall(text):
        for raw_num in group.split(","):
            num_str = raw_num.strip()
            if num_str.isdigit():
                indices.append(int(num_str))
    return indices


def _coerce_excerpt_indices(raw_values: Any, index_map: dict[int, RankedCandidate]) -> list[int]:
    """Normalize LLM index lists handling ints, '[1]' strings, or nested lists like [[1], [4]]."""
    out: list[int] = []
    seen: set[int] = set()

    def _walk(item: Any) -> None:
        if isinstance(item, (list, tuple)):
            for sub in item:
                _walk(sub)
        elif isinstance(item, bool):
            return
        elif isinstance(item, int):
            if item in index_map and item not in seen:
                seen.add(item)
                out.append(item)
        elif isinstance(item, str):
            cleaned = item.strip()
            if cleaned.isdigit():
                idx = int(cleaned)
                if idx in index_map and idx not in seen:
                    seen.add(idx)
                    out.append(idx)
            else:
                for idx in _extract_bracket_indices(cleaned):
                    if idx in index_map and idx not in seen:
                        seen.add(idx)
                        out.append(idx)

    if isinstance(raw_values, (list, tuple)):
        _walk(raw_values)
    elif raw_values is not None:
        _walk(raw_values)
    return out


def _replace_index_markers(answer: str, index_to_candidate: dict[int, RankedCandidate]) -> str:
    """Replace inline [1] or [1, 2] markers deterministically with [Source Title, p. X] from DB metadata."""
    def repl(match: re.Match[str]) -> str:
        formatted: list[str] = []
        seen_cites: set[str] = set()
        for raw_num in match.group(1).split(","):
            num_str = raw_num.strip()
            if not num_str.isdigit():
                continue
            cand = index_to_candidate.get(int(num_str))
            if cand is None:
                continue
            cite = _format_source_citation(cand.row)
            if cite not in seen_cites:
                seen_cites.add(cite)
                formatted.append(cite)
        return " ".join(formatted)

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
        RetrievalRepository(conn).upsert_embeddings_batch(
            [(row["id"], vec) for row, vec in zip(pending, vectors)],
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
    priority_terms = extract_priority_terms(query_text)
    with get_db_connection(settings) as conn:
        return RetrievalRepository(conn).search_keyword(
            query_text=query_text,
            approved_only=approved_only,
            limit=limit,
            priority_terms=priority_terms or None,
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

    async def _embed_query_safe() -> list[list[float]]:
        assert emb_provider is not None
        try:
            return await emb_provider.embed_texts([query_text])
        except AppError as exc:
            if use_keyword:
                logger.warning("Query embedding failed (%s); continuing with keyword retrieval.", exc.message)
                return []
            raise

    if use_keyword and emb_provider is not None:
        kw_task = asyncio.to_thread(
            _search_keyword_sync,
            settings,
            query_text=query_text,
            approved_only=approved_only,
            limit=candidate_limit,
        )
        keyword_rows, q_vecs = await asyncio.gather(kw_task, _embed_query_safe())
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
        emb_counts = await asyncio.to_thread(
            _get_cached_embedding_counts,
            settings,
            settings.effective_embedding_provider,
            settings.embedding_model.strip(),
        )
        indexed_count = emb_counts["indexed_embeddings_count"]
        indexed_eligible = emb_counts["indexed_eligible_count"]
        eligible_total = emb_counts["eligible_records_count"]
        if indexed_count == 0:
            retrieval_note = (
                "0 vector embeddings are indexed for the active model. "
                "Click 'Index Embeddings' on AI Knowledge Testing first."
                if payload.mode == "vector"
                else "No vector embeddings indexed yet — skipped embedding API call and used "
                "3-tier keyword/fuzzy search. Click 'Index Embeddings' to enable hybrid semantic search."
            )
        elif eligible_total > 0 and indexed_eligible < eligible_total:
            retrieval_note = (
                f"Partial vector coverage: {indexed_eligible}/{eligible_total} eligible records have "
                "vector embeddings for the active model. Click 'Index Embeddings' on AI Knowledge Testing "
                "to index remaining documents for full semantic search."
            )
    elif use_vector and not settings.is_embedding_configured and payload.mode != "keyword":
        retrieval_note = "Embedding provider not configured — using 3-tier keyword/fuzzy search."

    if not plan.is_multi_part:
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

    # Multi-part retrieval (comparative OR compound): retrieve each concept/subclaim concurrently
    # under the EXACT SAME strict thresholds so focused passages are not diluted by the full sentence.
    per_concept_k = (
        max(3, min(4, (payload.top_k + 1) // 2 + 1))
        if plan.is_compound
        else max(3, (payload.top_k + 1) // 2)
    )
    concept_tasks = [
        _retrieve_for_query(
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
        for concept in plan.concepts
    ]
    concept_results = await asyncio.gather(*concept_tasks)

    merged_selected: dict[str, RankedCandidate] = {}
    merged_rejected: dict[str, RejectedCandidate] = {}
    all_candidate_ids: set[str] = set()
    modes_seen: set[str] = set()
    concept_evidences: list[ConceptEvidence] = []
    per_concept_ordered_ids: list[list[str]] = []

    for concept, (c_sel, c_rej, c_ids, c_mode) in zip(plan.concepts, concept_results):
        all_candidate_ids.update(c_ids)
        modes_seen.add(c_mode)

        supported_ids: list[UUID] = []
        ordered_rids: list[str] = []
        for cand in c_sel:
            rid = str(cand.row["knowledge_record_id"])
            supported_ids.append(cand.row["knowledge_record_id"])
            ordered_rids.append(rid)
            existing = merged_selected.get(rid)
            if existing is None or cand.combined_score > existing.combined_score:
                merged_selected[rid] = cand
            merged_rejected.pop(rid, None)
        per_concept_ordered_ids.append(ordered_rids)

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

    # Round-robin selection across subclaims up to max_merged_k so every supported subclaim gets
    # representation even if another subclaim has higher raw keyword scores.
    max_merged_k = max(payload.top_k, min(len(plan.concepts) * 3, 12)) if plan.is_compound else len(merged_selected)
    if len(merged_selected) > max_merged_k:
        chosen_rids: list[str] = []
        chosen_set: set[str] = set()
        max_depth = max((len(ids) for ids in per_concept_ordered_ids), default=0)
        for depth in range(max_depth):
            for ids in per_concept_ordered_ids:
                if depth < len(ids):
                    rid = ids[depth]
                    if rid not in chosen_set and rid in merged_selected:
                        chosen_set.add(rid)
                        chosen_rids.append(rid)
                        if len(chosen_rids) >= max_merged_k:
                            break
            if len(chosen_rids) >= max_merged_k:
                break
        for rid, cand in list(merged_selected.items()):
            if rid not in chosen_set:
                merged_rejected[rid] = _to_rejected_schema(
                    RejectedInfo(
                        row=cand.row,
                        score=cand.combined_score,
                        vector_score=cand.vector_score,
                        keyword_score=cand.keyword_score,
                        reason=f"Exceeded merged multi-part candidate cap ({max_merged_k}).",
                    )
                )
        combined_selected = sorted(
            (merged_selected[rid] for rid in chosen_rids),
            key=lambda c: c.combined_score,
            reverse=True,
        )
        # Update supporting_record_ids to reflect only passages actually forwarded
        kept_ids = {c.row["knowledge_record_id"] for c in combined_selected}
        for ce in concept_evidences:
            ce.supporting_record_ids = [rid for rid in ce.supporting_record_ids if rid in kept_ids]
            ce.supported = len(ce.supporting_record_ids) > 0
            if not ce.supported and ce.missing_note is None:
                ce.missing_note = f"No sufficiently relevant passages retained for '{ce.concept}'."
    else:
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


def _normalize_concept_key(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower()).rstrip("?.!,:;")


def _resolve_retrieved_support(
    llm_concept: str,
    retrieved_support_by_name: dict[str, bool],
) -> tuple[str, bool]:
    """Match an LLM-returned concept label back to its canonical planned subclaim when possible."""
    c_key = _normalize_concept_key(llm_concept)
    if c_key in retrieved_support_by_name:
        return c_key, retrieved_support_by_name[c_key]
    c_tokens = {tok for tok in re.findall(r"[a-z0-9]+", c_key) if len(tok) >= 3}
    if c_tokens and retrieved_support_by_name:
        best_key: str | None = None
        best_score = 0.0
        for planned_key in retrieved_support_by_name:
            p_tokens = {tok for tok in re.findall(r"[a-z0-9]+", planned_key) if len(tok) >= 3}
            if not p_tokens:
                continue
            overlap = len(c_tokens & p_tokens) / max(len(c_tokens), len(p_tokens))
            if overlap > best_score:
                best_score = overlap
                best_key = planned_key
        if best_key is not None and best_score >= 0.70:
            return best_key, retrieved_support_by_name[best_key]
    return c_key, True


def _verify_quote_in_content(quote: str | None, content: str) -> bool:
    if not quote:
        return False
    cleaned_quote = " ".join(quote.split()).strip().lower()
    if len(cleaned_quote) < 12:
        return False
    normalized_content = " ".join(content.split()).lower()
    return cleaned_quote in normalized_content


async def _generate_verified_answer(
    settings: Settings,
    *,
    query_text: str,
    quote_query_text: str,
    candidates: list[RankedCandidate],
    plan: QueryPlan,
    retrieved_concepts: list[ConceptEvidence] | None = None,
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
        "Resolved response language: %s (%s) [query_type=%s, candidates=%d]",
        response_language.name,
        response_language.source,
        plan.query_type,
        len(candidates),
    )

    retrieved_support_by_name: dict[str, bool] = {
        _normalize_concept_key(c.concept): c.supported for c in (retrieved_concepts or [])
    }

    if plan.is_compound:
        system_prompt = _COMPOUND_SYNTHESIS_SYSTEM_PROMPT
        subclaim_lines = []
        for idx, subclaim in enumerate(plan.concepts, start=1):
            has_ret = retrieved_support_by_name.get(_normalize_concept_key(subclaim), True)
            suffix = "" if has_ret else " (NO RETRIEVED PASSAGES — mark supported=false)"
            subclaim_lines.append(f"{idx}. {subclaim}{suffix}")
        concept_block = "Subclaims to evaluate independently:\n" + "\n".join(subclaim_lines) + "\n\n"
    elif plan.is_comparative:
        system_prompt = _COMPARATIVE_SYSTEM_PROMPT
        comp_lines = []
        for idx, concept in enumerate(plan.concepts, start=1):
            has_ret = retrieved_support_by_name.get(_normalize_concept_key(concept), True)
            suffix = "" if has_ret else " (NO RETRIEVED PASSAGES — mark supported=false)"
            comp_lines.append(f"{idx}. {concept}{suffix}")
        concept_block = "Concepts to compare:\n" + "\n".join(comp_lines) + "\n\n"
    else:
        system_prompt = _SYSTEM_PROMPT
        concept_block = ""

    user_prompt = (
        f"Question: {query_text}\n"
        f"Required Response Language: {response_language.instruction}\n\n"
        f"{concept_block}"
        f"Reference Excerpts:\n" + "\n\n---\n\n".join(context_blocks)
    )
    llm_result = await llm.generate_answer(
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        max_output_tokens=3072 if plan.is_multi_part else 2048,
        json_mode=True,
    )
    parsed = _parse_structured_llm_output(llm_result.text)
    verified_concepts: list[ConceptEvidence] | None = None
    is_partial = False

    if parsed is None:
        logger.warning(
            "Structured JSON parse failed for provider=%s model=%s lang=%s query_type=%s len=%d preview=%r",
            llm_result.provider,
            llm_result.model,
            response_language.name,
            plan.query_type,
            len(llm_result.text),
            llm_result.text[:300],
        )
        cited_indices = sorted({m for m in _extract_bracket_indices(llm_result.text) if m in index_map})
        if not cited_indices:
            rejected = [
                _to_rejected_schema(
                    RejectedInfo(
                        row=c.row,
                        score=c.combined_score,
                        vector_score=c.vector_score,
                        keyword_score=c.keyword_score,
                        reason="Model response did not return valid structured evidence citations.",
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
        partial_flag = bool(parsed.get("partial_evidence"))
        cited_indices = _coerce_excerpt_indices(parsed.get("cited_indices"), index_map)
        seen_idx: set[int] = set(cited_indices)
        supporting_quotes = parsed.get("supporting_quotes") if isinstance(parsed.get("supporting_quotes"), dict) else {}
        rejected_reasons = parsed.get("rejected_reasons") if isinstance(parsed.get("rejected_reasons"), dict) else {}
        raw_answer = str(parsed.get("answer") or "").strip()
        # Keep only inline bracket markers referencing valid retrieved excerpts
        if raw_answer:
            for m_int in _extract_bracket_indices(raw_answer):
                if m_int in index_map and m_int not in seen_idx:
                    seen_idx.add(m_int)
                    cited_indices.append(m_int)
        answer_text = _replace_index_markers(raw_answer, index_map) if raw_answer else ""

        if plan.is_multi_part and isinstance(parsed.get("concept_coverage"), list):
            verified_concepts = []
            seen_concept_keys: set[str] = set()
            for entry in parsed["concept_coverage"]:
                if not isinstance(entry, dict):
                    continue
                c_name = str(entry.get("concept") or "").strip()
                if not c_name:
                    continue
                canonical_key, retrieval_had_support = _resolve_retrieved_support(c_name, retrieved_support_by_name)
                seen_concept_keys.add(canonical_key)
                c_indices = _coerce_excerpt_indices(entry.get("supporting_indices"), index_map)
                is_sup = bool(entry.get("supported")) and len(c_indices) > 0 and retrieval_had_support
                if is_sup:
                    for ci in c_indices:
                        if ci not in seen_idx:
                            seen_idx.add(ci)
                            cited_indices.append(ci)
                verified_concepts.append(
                    ConceptEvidence(
                        concept=c_name,
                        supported=is_sup,
                        supporting_record_ids=[index_map[ci].row["knowledge_record_id"] for ci in c_indices]
                        if is_sup
                        else [],
                        missing_note=None
                        if is_sup
                        else str(
                            entry.get("missing_note")
                            or (
                                f"No sufficiently relevant passages found for '{c_name}'."
                                if not retrieval_had_support
                                else f"No direct evidence found for '{c_name}'."
                            )
                        ),
                    )
                )

            # Ensure any planned subclaims omitted by the LLM appear explicitly as unsupported
            if plan.is_compound:
                for subclaim in plan.concepts:
                    if _normalize_concept_key(subclaim) not in seen_concept_keys:
                        verified_concepts.append(
                            ConceptEvidence(
                                concept=subclaim,
                                supported=False,
                                supporting_record_ids=[],
                                missing_note=f"No direct evidence found for '{subclaim}'.",
                            )
                        )

            if verified_concepts:
                supported_count = sum(1 for vc in verified_concepts if vc.supported)
                all_supported = supported_count == len(verified_concepts)
                if all_supported:
                    sufficient = True
                    is_partial = False
                elif supported_count > 0:
                    sufficient = False
                    is_partial = True
                else:
                    sufficient = False
                    is_partial = False
        elif plan.is_multi_part and partial_flag and cited_indices and answer_text:
            is_partial = True
            sufficient = False

    can_answer = (sufficient or is_partial) and bool(cited_indices) and bool(answer_text)

    if not can_answer:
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
        quote_str = str(quote_raw) if quote_raw else None
        if quote_str and not _verify_quote_in_content(quote_str, cand.row["content"]):
            logger.debug(
                "LLM quote for excerpt [%d] (page %s) was not verbatim; falling back to extracted sentence.",
                idx,
                cand.row.get("page_start"),
            )
        used_citations.append(
            _to_chunk_schema(
                cand,
                query=quote_query_text,
                used_in_answer=True,
                llm_quote=quote_str,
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

    final_status = "partial_evidence" if is_partial else "answered"
    return (
        final_status,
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
    is_non_latin = _has_non_latin_script(query_text)
    translated_query = await _translate_query_for_retrieval(settings, query_text)
    retrieval_query = translated_query or query_text
    plan = decompose_query(retrieval_query)
    if (
        plan.query_type == "single"
        and settings.is_ai_configured
        and is_likely_compound_query(retrieval_query)
    ):
        llm_plan = await _decompose_compound_with_llm(settings, retrieval_query)
        if llm_plan is not None:
            plan = llm_plan

    # Step 1: Retrieve, rank, deduplicate, and threshold-filter candidates
    # (concurrently per concept/subclaim for comparative and compound questions)
    (
        selected_candidates,
        rejected_candidates,
        mode_used,
        candidate_count,
        retrieval_note,
        concepts_evaluated,
    ) = await _retrieve_and_rank(settings, payload, plan, retrieval_query)

    if translated_query:
        trans_note = (
            f"Non-English query translated for English document retrieval: \"{translated_query}\". "
            "Original source passages, page numbers, and citations are preserved."
        )
        retrieval_note = f"{trans_note} {retrieval_note}" if retrieval_note else trans_note
    elif is_non_latin and not translated_query:
        err_note = (
            "Cross-lingual translation to English failed for this non-Latin query; "
            "English keyword search cannot match non-Latin text directly. "
            "Verify LLM provider configuration and retry."
        )
        retrieval_note = f"{err_note} {retrieval_note}" if retrieval_note else err_note

    response_status = "retrieval_only"
    answer: str | None = None
    answer_provider: str | None = None
    answer_model: str | None = None
    answer_status_note: str | None = None
    final_citations: list[RetrievedChunk] = []

    missing_concepts = [c.concept for c in concepts_evaluated if not c.supported]

    # Step 2: Enforce sufficiency checks before grounded generation
    if not selected_candidates:
        response_status = "insufficient_evidence"
        answer_status_note = (
            "Insufficient evidence: no sufficiently relevant passages were found in the knowledge base "
            "for this question. No document-grounded answer was generated."
        )
    elif plan.is_comparative and len(missing_concepts) == len(concepts_evaluated) and concepts_evaluated:
        response_status = "insufficient_evidence"
        answer_status_note = (
            f"Insufficient evidence for comparison: missing supporting passages for "
            f"{', '.join(repr(c) for c in missing_concepts)}. "
            "No speculative comparison was generated."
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
            retrieved_concepts=concepts_evaluated if plan.is_multi_part else None,
        )
        if llm_concepts is not None:
            concepts_evaluated = llm_concepts
        rejected_candidates = [*llm_rejected, *rejected_candidates]
        if response_status == "partial_evidence":
            llm_missing = [c.concept for c in concepts_evaluated if not c.supported]
            if plan.is_comparative:
                answer_status_note = (
                    "Partial comparison evidence: summarized only the supported comparison side(s). "
                    + (
                        f"Unsupported side(s): {', '.join(repr(c) for c in llm_missing)}."
                        if llm_missing
                        else "One side of the comparison lacked direct supporting evidence."
                    )
                )
            else:
                answer_status_note = (
                    "Partial evidence: answered only the subclaims directly supported by the retrieved passages. "
                    + (
                        f"Unsupported subclaim(s): {', '.join(repr(c) for c in llm_missing)}."
                        if llm_missing
                        else "Some parts of the question lacked direct supporting evidence."
                    )
                )
        elif response_status == "insufficient_evidence":
            llm_missing = [c.concept for c in concepts_evaluated if not c.supported]
            if llm_missing:
                label = "comparison" if plan.is_comparative else "compound question"
                answer_status_note = (
                    f"Insufficient evidence for {label}: missing supporting evidence for "
                    f"{', '.join(repr(c) for c in llm_missing)}."
                )
            else:
                answer_status_note = (
                    "Insufficient evidence: retrieved passages did not directly answer this question. "
                    "No document-grounded answer or unrelated citations were returned."
                )

    latency_ms = int((time.perf_counter() - started) * 1000)

    logger.info(
        "Retrieval test complete: query_type=%s mode=%s status=%s candidates=%d selected=%d citations=%d latency_ms=%d translated=%r",
        plan.query_type,
        mode_used,
        response_status,
        candidate_count,
        len(selected_candidates),
        len(final_citations),
        latency_ms,
        translated_query,
    )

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
        query_type=plan.query_type,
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
