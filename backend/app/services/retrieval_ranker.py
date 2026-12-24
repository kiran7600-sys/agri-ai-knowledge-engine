"""Precision candidate ranking, deduplication, relevance filtering, and passage extraction."""

from dataclasses import dataclass
import re
from typing import Any

from app.repositories.retrieval_repository import _extract_query_terms

_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n+")
_TOKEN_RE = re.compile(r"[a-z0-9]+")
_BACKMATTER_STRONG_RE = re.compile(
    r"\b(?:bibliography|references|works\s+cited|internet\s+resources|index)\b",
    re.IGNORECASE,
)
_BACKMATTER_INDEX_LIST_RE = re.compile(r",\s*\d+(?:[–-]\d+)?\b.*,\s*\d+")
_GLOSSARY_OUTLINE_RE = re.compile(
    r"\b(?:glossary|abbreviations|chapter\s+outline)\b",
    re.IGNORECASE,
)
_GENERIC_QUESTION_TERMS = {
    "importance", "important", "role", "significance", "history", "historical",
    "development", "develop", "developed", "origin", "origins", "first",
    "begin", "began", "beginning", "started", "start", "called", "known",
    "belong", "belongs", "type", "types", "kind", "kinds", "main", "major",
    "cultivation", "cultivated", "cultivate", "grow", "growing", "grown",
    "grape", "grapes", "grapevine", "grapevines",
}


def _simple_stem(word: str) -> str:
    """Lightweight morphological stemmer for lexical overlap scoring (not a replacement for Postgres FTS)."""
    w = word.lower()
    # Normalize Greek/scientific -sis / -tic variants (e.g. photosynthesis <-> photosynthetic)
    for suffix, repl in (
        ("etically", "e"),
        ("etical", "e"),
        ("etic", "e"),
        ("esis", "e"),
        ("izing", "iz"),
        ("ized", "iz"),
        ("izes", "iz"),
        ("ize", "iz"),
        ("osis", "o"),
        ("otic", "o"),
        ("ysis", "y"),
        ("ytic", "y"),
    ):
        if len(w) >= len(suffix) + 2 and w.endswith(suffix):
            return w[: -len(suffix)] + repl
    for suffix, repl in (
        ("ies", "y"),
        ("ied", "y"),
    ):
        if len(w) > len(suffix) + 2 and w.endswith(suffix):
            return w[: -len(suffix)] + repl
    for suffix in ("ation", "ition", "ment", "ness", "ing", "ed", "es", "s"):
        if len(w) > len(suffix) + 3 and w.endswith(suffix):
            w = w[: -len(suffix)]
            break
    if len(w) > 5 and w.endswith("e"):
        w = w[:-1]
    return w


def extract_priority_terms(query: str) -> list[str]:
    """Return meaningful non-generic query terms (e.g. 'photosynthesis' without 'grapevine')."""
    return [t for t in _extract_query_terms(query) if t not in _GENERIC_QUESTION_TERMS]


def classify_content_tier(row: dict[str, Any]) -> int:
    """Classify record section priority: 0=main body, 1=glossary/outline, 2=bibliography/index."""
    title = str(row.get("title") or "")
    heading = str(row.get("section_heading") or "")
    content = str(row.get("content") or "")
    header_blob = f"{title} {heading}"
    if (
        _BACKMATTER_STRONG_RE.search(header_blob)
        or _BACKMATTER_INDEX_LIST_RE.search(title)
    ):
        return 2
    if (
        _GLOSSARY_OUTLINE_RE.search(header_blob)
        or re.match(r"^\s*chapter\s+outline\b", content, re.IGNORECASE)
    ):
        return 1
    return 0


def _token_set(text: str) -> set[str]:
    return {_simple_stem(t) for t in _TOKEN_RE.findall(text.lower()) if len(t) >= 2}


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    union = len(a | b)
    return len(a & b) / union if union else 0.0


def extract_best_supporting_sentence(
    query: str,
    content: str,
    llm_quote: str | None = None,
) -> str:
    """Return a verbatim supporting excerpt guaranteed to exist inside `content`."""
    if llm_quote:
        cleaned_quote = " ".join(llm_quote.split()).strip()
        normalized_content = " ".join(content.split())
        if cleaned_quote and len(cleaned_quote) >= 12 and cleaned_quote.lower() in normalized_content.lower():
            return cleaned_quote[:400]

    q_terms = {_simple_stem(t) for t in _extract_query_terms(query)}
    specific_terms = {
        _simple_stem(t)
        for t in _extract_query_terms(query)
        if t not in _GENERIC_QUESTION_TERMS
    }
    sentences = [s.strip() for s in _SENTENCE_SPLIT_RE.split(content) if len(s.strip()) >= 12]
    if not sentences:
        return content.strip()[:300]

    best_sentence = sentences[0]
    best_score = -1.0
    for sentence in sentences:
        s_tokens = _token_set(sentence)
        all_hits = len(q_terms & s_tokens)
        specific_hits = len(specific_terms & s_tokens)
        score = specific_hits * 2.5 + all_hits
        if score > best_score:
            best_score = score
            best_sentence = sentence
    return best_sentence[:400]


@dataclass(slots=True)
class RankedCandidate:
    row: dict[str, Any]
    match_method: str
    vector_score: float | None
    keyword_score: float | None
    term_coverage: float
    specific_coverage: float
    combined_score: float


@dataclass(slots=True)
class RejectedInfo:
    row: dict[str, Any]
    score: float
    vector_score: float | None
    keyword_score: float | None
    reason: str


def rank_and_filter_candidates(
    *,
    query: str,
    vector_rows: list[dict[str, Any]],
    keyword_rows: list[dict[str, Any]],
    top_k: int,
    min_vector_score: float = 0.50,
    relative_vector_gap: float = 0.12,
    jaccard_dedupe_threshold: float = 0.82,
    rerank_mode: str = "hybrid",
) -> tuple[list[RankedCandidate], list[RejectedInfo]]:
    """Combine, score, deduplicate, and threshold-filter vector + keyword candidates."""
    q_terms = _extract_query_terms(query)
    q_stems = {_simple_stem(t) for t in q_terms}
    specific_stems = {_simple_stem(t) for t in q_terms if t not in _GENERIC_QUESTION_TERMS}

    merged: dict[str, dict[str, Any]] = {}
    vec_scores: dict[str, float] = {}
    kw_scores: dict[str, float] = {}
    methods: dict[str, set[str]] = {}

    for row in vector_rows:
        rid = str(row["knowledge_record_id"])
        merged[rid] = row
        vec_scores[rid] = float(row.get("score") or 0.0)
        methods.setdefault(rid, set()).add("vector")

    for row in keyword_rows:
        rid = str(row["knowledge_record_id"])
        merged.setdefault(rid, row)
        kw_scores[rid] = float(row.get("score") or 0.0)
        methods.setdefault(rid, set()).add("keyword")

    if not merged:
        return [], []

    top_vec = max(vec_scores.values()) if vec_scores else 0.0
    max_kw = max(kw_scores.values()) if kw_scores else 0.0
    has_tier1_kw = max_kw >= 2.0
    has_vector_candidates = bool(vec_scores)

    scored_candidates: list[RankedCandidate] = []
    for rid, row in merged.items():
        v_score = vec_scores.get(rid)
        k_score = kw_scores.get(rid)
        m_set = methods[rid]
        match_method = "hybrid" if len(m_set) > 1 else next(iter(m_set))

        doc_text = " ".join(
            part
            for part in (row.get("title") or "", row.get("section_heading") or "", row.get("content") or "")
            if part
        )
        d_stems = _token_set(doc_text)
        term_cov = (len(q_stems & d_stems) / len(q_stems)) if q_stems else 0.0
        specific_cov = (len(specific_stems & d_stems) / len(specific_stems)) if specific_stems else term_cov

        # Normalize keyword score onto [0, 1] preserving Tier-1 > Tier-2 > Tier-3 ordering
        if k_score is None:
            k_norm = 0.0
        elif k_score >= 2.0:
            k_norm = min(1.0, 0.78 + (k_score - 2.0) * 0.22)
        elif k_score >= 0.6:
            k_norm = 0.40 + min(0.35, (k_score - 0.6) * 0.55)
        else:
            k_norm = min(0.38, k_score * 0.45)

        content_tier = classify_content_tier(row)
        is_strong_vec = (
            v_score is not None
            and v_score >= (min_vector_score + 0.20)
            and (top_vec == 0 or (top_vec - v_score) <= relative_vector_gap)
        )
        lexical_score = 0.55 * k_norm + 0.30 * specific_cov + 0.15 * term_cov

        if rerank_mode == "lexical" or v_score is None:
            # In hybrid search where vector candidates exist, a keyword-only hit that missed vector
            # top-N (or lacks an embedding) ranks cleanly behind confirmed Vector+Keyword hits.
            combined = lexical_score * (0.90 if (has_vector_candidates and rerank_mode != "lexical") else 1.0)
        elif not q_stems:
            # Non-Latin / script-mismatched query without lexical tokens: do not halve cosine similarity
            combined = v_score
        elif k_score is not None:
            # Confirmed Hybrid (both Vector + Keyword matched): reward dual agreement monotonically
            hybrid_core = 0.48 * v_score + 0.24 * k_norm + 0.20 * specific_cov + 0.08 * term_cov
            dual_agreement_bonus = 0.10 if v_score >= min_vector_score else 0.0
            combined = min(0.99, hybrid_core + dual_agreement_bonus)
        else:
            # Vector-only hit
            combined = 0.60 * v_score + 0.28 * specific_cov + 0.12 * term_cov
            if content_tier == 0 and is_strong_vec:
                combined = max(combined, 0.88 * v_score + 0.12 * specific_cov)

        # Prevent Bibliography/Index/Glossary chunks from crowding out main instructional chapters
        if content_tier == 2:
            combined *= 0.60
        elif content_tier == 1:
            combined *= 0.85

        scored_candidates.append(
            RankedCandidate(
                row=row,
                match_method=match_method,
                vector_score=round(v_score, 4) if v_score is not None else None,
                keyword_score=round(k_score, 4) if k_score is not None else None,
                term_coverage=round(term_cov, 3),
                specific_coverage=round(specific_cov, 3),
                combined_score=round(combined, 4),
            )
        )

    scored_candidates.sort(key=lambda c: c.combined_score, reverse=True)
    top_combined = scored_candidates[0].combined_score

    selected: list[RankedCandidate] = []
    rejected: list[RejectedInfo] = []
    selected_token_sets: list[set[str]] = []

    for cand in scored_candidates:
        cand_tier = classify_content_tier(cand.row)
        is_exact_kw = cand.keyword_score is not None and cand.keyword_score >= 2.0 and cand_tier == 0
        reason: str | None = None

        # 1. Hard minimum vector threshold when vector-only
        if cand.match_method == "vector" and cand.vector_score is not None:
            if cand.vector_score < min_vector_score:
                reason = f"Vector similarity {cand.vector_score:.3f} below threshold {min_vector_score:.2f}."
            elif top_vec > 0 and (top_vec - cand.vector_score) > relative_vector_gap:
                reason = f"Vector similarity {cand.vector_score:.3f} lags top match ({top_vec:.3f}) by >{relative_vector_gap:.2f}."
            elif specific_stems and cand.specific_coverage == 0.0 and cand.vector_score < (min_vector_score + 0.20):
                reason = "Missing key question entity/term and semantic similarity is marginal."

        is_strong_vector = (
            cand.vector_score is not None
            and cand.vector_score >= (min_vector_score + 0.20)
            and (top_vec == 0 or (top_vec - cand.vector_score) <= relative_vector_gap)
        )

        # 2. If exact Tier-1 body keyword matches exist, drop vector-only candidates missing specific terms
        #    unless they are strong semantic matches (>= min_vector_score + 0.20 within relative gap)
        if reason is None and has_tier1_kw and not is_exact_kw and not (is_strong_vector and cand_tier == 0):
            if specific_stems and cand.specific_coverage < 0.5 and (cand.vector_score or 0.0) < (top_vec - 0.02):
                reason = "Lower relevance than exact keyword match(es); missing key question term(s)."

        # 3. Relative combined score cut-off against top candidate (protect strong semantic body matches
        #    from being pushed out purely because a lower-cosine passing mention got a Tier-1 keyword boost)
        if reason is None and len(selected) >= 1 and (top_combined - cand.combined_score) > 0.22 and not (is_strong_vector and cand_tier == 0):
            reason = f"Combined score {cand.combined_score:.3f} is well below top candidate ({top_combined:.3f})."

        # 4. Minimum absolute combined score floor (prevents returning junk on unrelated queries)
        if reason is None and not is_exact_kw and cand.combined_score < 0.34:
            reason = f"Combined relevance score {cand.combined_score:.3f} below minimum floor (0.34)."

        # 5. Deduplicate near-identical passages
        tok_set = _token_set(cand.row.get("content") or "")
        if reason is None:
            for existing_set in selected_token_sets:
                if _jaccard(tok_set, existing_set) >= jaccard_dedupe_threshold:
                    reason = "Near-duplicate of a higher-ranked passage."
                    break

        # 6. Respect top_k cap
        if reason is None and len(selected) >= top_k:
            reason = f"Exceeded maximum citation limit (top_k={top_k})."

        if reason is not None:
            rejected.append(
                RejectedInfo(
                    row=cand.row,
                    score=cand.combined_score,
                    vector_score=cand.vector_score,
                    keyword_score=cand.keyword_score,
                    reason=reason,
                )
            )
        else:
            selected.append(cand)
            selected_token_sets.append(tok_set)

    return selected, rejected
