"""Database repository for pgvector embeddings, 3-tier keyword/fuzzy retrieval, and retrieval test logs."""

import re
from typing import Any
from uuid import UUID

from psycopg.types.json import Jsonb

_WORD_RE = re.compile(r"[A-Za-z0-9]+")
_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "could", "did", "do",
    "does", "for", "from", "had", "has", "have", "how", "in", "into", "is", "it",
    "its", "may", "might", "must", "of", "on", "or", "should", "that", "the",
    "their", "them", "then", "there", "these", "this", "those", "to", "was",
    "were", "what", "when", "where", "which", "who", "whom", "why", "will", "with",
    "would", "about", "tell", "me", "give", "please", "explain", "describe",
}
_FUZZY_SIM_THRESHOLD = 0.55
# Exclude confirmed extraction-noise records (stored in structured_json->'quality_audit')
# from embedding eligibility and AI retrieval while keeping suspicious & ok records intact.
_NOT_NOISE_SQL = "COALESCE(k.structured_json->'quality_audit'->>'quality_status', 'ok') <> 'noise'"

# Domain-safe query-time synonym groups (used ONLY to expand retrieval tsquery; never mutates records).
_CARBOHYDRATE_SYNONYMS = ("carbohydrate", "carbohydrates", "assimilate", "assimilates", "photosynthate", "photosynthates", "sucrose")
_WATER_SURPLUS_PHRASE_RE = re.compile(
    r"\b(?:excessive\s+irrigation|over[\s-]?irrigation|water\s+surplus|waterlogging|waterlogged|flooding)\b",
    re.IGNORECASE,
)
_WATER_SURPLUS_EXPANSION_TERMS = ("waterlogging", "waterlogged", "flooding", "hypoxia")
_WATER_SURPLUS_TSQUERY = "(waterlog | flooding | hypoxia | (water <-> surplus) | (excess <-> irrig))"


def expand_query_tsquery_groups(query_text: str, terms: list[str]) -> tuple[str | None, list[str]]:
    """Build optional synonym-expanded Tier-1/Tier-2 tsquery clauses for strictly scoped viticulture concepts."""
    raw_lower = query_text.lower()
    extra_or_terms: list[str] = []
    has_carb = any(t in _CARBOHYDRATE_SYNONYMS for t in terms)
    has_surplus = bool(_WATER_SURPLUS_PHRASE_RE.search(raw_lower))

    if has_carb:
        for syn in ("assimilates", "photosynthates", "sucrose"):
            if syn not in terms:
                extra_or_terms.append(syn)
    if has_surplus:
        for syn in _WATER_SURPLUS_EXPANSION_TERMS:
            if syn not in terms:
                extra_or_terms.append(syn)

    if not has_carb and not has_surplus:
        return None, []

    and_parts: list[str] = []
    skip_surplus_tokens = {"excessive", "over", "irrigation", "water", "surplus", "waterlogging", "waterlogged", "flooding"}
    added_surplus = False
    added_carb = False

    for term in terms:
        if has_carb and term in _CARBOHYDRATE_SYNONYMS:
            if not added_carb:
                and_parts.append("(carbohydrate | assimilate | photosynthate | sucrose)")
                added_carb = True
            continue
        if has_surplus and term in skip_surplus_tokens:
            if not added_surplus:
                and_parts.append(_WATER_SURPLUS_TSQUERY)
                added_surplus = True
            continue
        and_parts.append(term)

    if has_surplus and not added_surplus:
        and_parts.append(_WATER_SURPLUS_TSQUERY)

    synonym_and_tsq = " & ".join(and_parts) if and_parts else None
    return synonym_and_tsq, extra_or_terms
# 0 = primary instructional chapters/sections, 1 = glossary/abbreviations/outline, 2 = bibliography/references/index
_CONTENT_TIER_SQL = r"""
    CASE
        WHEN COALESCE(k.title, '') ~* '\y(bibliography|references|works\s+cited|internet\s+resources|index)\y'
          OR COALESCE(k.section_heading, '') ~* '\y(bibliography|references|works\s+cited|internet\s+resources|index)\y'
          OR COALESCE(k.title, '') ~ ',\s*\d+([–-]\d+)?\y.*,\s*\d+'
        THEN 2
        WHEN COALESCE(k.title, '') ~* '\y(glossary|abbreviations|chapter\s+outline)\y'
          OR COALESCE(k.section_heading, '') ~* '\y(glossary|abbreviations|chapter\s+outline)\y'
          OR k.content ~* '^\s*chapter\s+outline\y'
        THEN 1
        ELSE 0
    END
"""


def _format_pgvector(values: list[float]) -> str:
    return "[" + ",".join(f"{v:.8f}" for v in values) + "]"


def _clean_query_text(query_text: str) -> str:
    """Collapse punctuation/repeated symbols into clean space-separated tokens."""
    return " ".join(_WORD_RE.findall(query_text)).strip()


def _extract_query_terms(query_text: str) -> list[str]:
    """Return ordered, unique, meaningful query terms with stopwords removed."""
    seen: set[str] = set()
    terms: list[str] = []
    for raw in _WORD_RE.findall(query_text.lower()):
        if len(raw) < 2 or raw in _STOPWORDS or raw in seen:
            continue
        seen.add(raw)
        terms.append(raw)
    return terms


class RetrievalRepository:
    def __init__(self, conn: Any) -> None:
        self._conn = conn

    def get_embedding_counts(self, *, provider: str | None, model_name: str | None) -> dict[str, int]:
        with self._conn.cursor() as cur:
            cur.execute(
                f"""
                SELECT
                    (SELECT COUNT(*) FROM public.knowledge_records k WHERE k.review_status = 'approved' AND {_NOT_NOISE_SQL}) AS approved_records_count,
                    (SELECT COUNT(*) FROM public.knowledge_records k WHERE k.review_status <> 'rejected' AND {_NOT_NOISE_SQL}) AS eligible_records_count,
                    (SELECT COUNT(*) FROM public.knowledge_embeddings) AS total_embeddings_count
                """
            )
            row = cur.fetchone()
            indexed = int(row["total_embeddings_count"])
            indexed_eligible = indexed
            if provider and model_name:
                cur.execute(
                    f"""
                    SELECT
                        COUNT(*) AS cnt,
                        COUNT(DISTINCT e.knowledge_record_id) FILTER (WHERE k.review_status <> 'rejected' AND {_NOT_NOISE_SQL}) AS eligible_cnt
                    FROM public.knowledge_embeddings e
                    JOIN public.knowledge_records k ON k.id = e.knowledge_record_id
                    WHERE e.provider = %s AND e.model_name = %s
                    """,
                    (provider, model_name),
                )
                cnt_row = cur.fetchone()
                indexed = int(cnt_row["cnt"])
                indexed_eligible = int(cnt_row["eligible_cnt"])
        return {
            "indexed_embeddings_count": indexed,
            "indexed_eligible_count": indexed_eligible,
            "approved_records_count": int(row["approved_records_count"]),
            "eligible_records_count": int(row["eligible_records_count"]),
        }

    def find_records_missing_embeddings(
        self,
        *,
        provider: str,
        model_name: str,
        approved_only: bool,
        limit: int,
    ) -> list[dict[str, Any]]:
        status_clause = (
            f"k.review_status = 'approved' AND {_NOT_NOISE_SQL}"
            if approved_only
            else f"k.review_status <> 'rejected' AND {_NOT_NOISE_SQL}"
        )
        with self._conn.cursor() as cur:
            cur.execute(
                f"""
                SELECT k.id, k.title, k.section_heading, k.content, d.title AS source_title
                FROM public.knowledge_records k
                JOIN public.source_documents d ON d.id = k.source_document_id
                WHERE {status_clause}
                  AND NOT EXISTS (
                      SELECT 1
                      FROM public.knowledge_embeddings e
                      WHERE e.knowledge_record_id = k.id
                        AND e.provider = %s
                        AND e.model_name = %s
                  )
                ORDER BY ({_CONTENT_TIER_SQL}) ASC, k.created_at ASC, k.page_start ASC NULLS LAST
                LIMIT %s
                """,
                (provider, model_name, limit),
            )
            return list(cur.fetchall())

    def upsert_embeddings_batch(
        self,
        items: list[tuple[UUID, list[float]]],
        *,
        provider: str,
        model_name: str,
    ) -> None:
        if not items:
            return
        record_ids = [item[0] for item in items]
        insert_rows = [
            (rid, _format_pgvector(vec), provider, model_name, len(vec))
            for rid, vec in items
        ]
        with self._conn.cursor() as cur:
            cur.execute(
                """
                DELETE FROM public.knowledge_embeddings
                WHERE knowledge_record_id = ANY(%s::uuid[])
                  AND provider = %s
                  AND model_name = %s
                """,
                (record_ids, provider, model_name),
            )
            cur.executemany(
                """
                INSERT INTO public.knowledge_embeddings (
                    knowledge_record_id, embedding, provider, model_name, dimensions
                )
                VALUES (%s, %s::extensions.vector, %s, %s, %s)
                """,
                insert_rows,
            )

    def upsert_embedding(
        self,
        *,
        knowledge_record_id: UUID,
        embedding: list[float],
        provider: str,
        model_name: str,
    ) -> None:
        self.upsert_embeddings_batch(
            [(knowledge_record_id, embedding)],
            provider=provider,
            model_name=model_name,
        )

    def _base_search_select(self) -> str:
        return """
            k.id AS knowledge_record_id,
            k.source_document_id,
            d.title AS source_title,
            d.file_name AS source_file_name,
            k.record_type,
            k.title,
            k.section_heading,
            k.content,
            k.page_start,
            k.page_end,
            k.review_status
        """

    def search_keyword(
        self,
        *,
        query_text: str,
        approved_only: bool,
        limit: int,
        priority_terms: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        """3-tier ranked lexical retrieval: strict FTS AND -> supplemental FTS OR -> fuzzy pg_trgm/ILIKE."""
        status_clause = (
            f"k.review_status = 'approved' AND {_NOT_NOISE_SQL}"
            if approved_only
            else f"k.review_status <> 'rejected' AND {_NOT_NOISE_SQL}"
        )
        cleaned = _clean_query_text(query_text)
        terms = _extract_query_terms(query_text)
        if not cleaned and not terms:
            return []

        results_by_id: dict[str, dict[str, Any]] = {}
        ordered_results: list[dict[str, Any]] = []

        def add_rows(rows: list[dict[str, Any]], tier_weights: tuple[float, float, float]) -> None:
            for row in rows:
                if len(ordered_results) >= limit:
                    break
                rid = str(row["knowledge_record_id"])
                if rid in results_by_id:
                    continue
                raw_score = float(row.pop("raw_score", 0.0) or 0.0)
                content_tier = int(row.pop("content_tier", 0) or 0)
                weight = tier_weights[min(max(content_tier, 0), 2)]
                # Scale back-matter raw contribution so Bibliography/Index never falsely beat primary chapters
                adjusted_raw = raw_score if content_tier == 0 else raw_score * (0.5 if content_tier == 1 else 0.35)
                row["score"] = round(weight + adjusted_raw, 4)
                results_by_id[rid] = row
                ordered_results.append(row)

        tsv_expr = (
            "to_tsvector('english', COALESCE(k.title, '') || ' ' || "
            "COALESCE(k.section_heading, '') || ' ' || k.content)"
        )
        heading_tsv_expr = (
            "to_tsvector('english', COALESCE(k.title, '') || ' ' || COALESCE(k.section_heading, ''))"
        )

        with self._conn.cursor() as cur:
            synonym_and_tsq, extra_or_terms = expand_query_tsquery_groups(query_text, terms)

            # Tier 1: Strict stemmed AND query; primary body chapters score >= 2.0,
            # while Glossary (1.15+) and Bibliography/Index (0.35+) are pushed below body content.
            cur.execute(
                f"""
                WITH query_data AS (
                    SELECT plainto_tsquery('english', %s) AS tsq
                )
                SELECT {self._base_search_select()},
                       ({_CONTENT_TIER_SQL}) AS content_tier,
                       LEAST(
                           COALESCE(ts_rank_cd({tsv_expr}, q.tsq), 0.0)::float8
                           + (CASE WHEN {heading_tsv_expr} @@ q.tsq THEN 0.08 ELSE 0.0 END),
                           0.99
                       ) AS raw_score
                FROM public.knowledge_records k
                JOIN public.source_documents d ON d.id = k.source_document_id
                CROSS JOIN query_data q
                WHERE {status_clause}
                  AND q.tsq <> ''::tsquery
                  AND {tsv_expr} @@ q.tsq
                ORDER BY content_tier ASC, raw_score DESC, k.page_start ASC NULLS LAST
                LIMIT %s
                """,
                (cleaned or query_text, limit),
            )
            add_rows(list(cur.fetchall()), tier_weights=(2.0, 1.15, 0.35))

            # Tier 1b: Domain-safe synonym AND query (e.g., carbohydrates<->assimilates/photosynthates/sucrose,
            # excessive irrigation<->water surplus/waterlogging/flooding). Keeps strict AND requirement.
            if synonym_and_tsq and len(ordered_results) < limit:
                cur.execute(
                    f"""
                    WITH query_data AS (
                        SELECT to_tsquery('english', %s) AS tsq
                    )
                    SELECT {self._base_search_select()},
                           ({_CONTENT_TIER_SQL}) AS content_tier,
                           LEAST(
                               COALESCE(ts_rank_cd({tsv_expr}, q.tsq), 0.0)::float8
                               + (CASE WHEN {heading_tsv_expr} @@ q.tsq THEN 0.08 ELSE 0.0 END),
                               0.99
                           ) AS raw_score
                    FROM public.knowledge_records k
                    JOIN public.source_documents d ON d.id = k.source_document_id
                    CROSS JOIN query_data q
                    WHERE {status_clause}
                      AND q.tsq <> ''::tsquery
                      AND {tsv_expr} @@ q.tsq
                    ORDER BY content_tier ASC, raw_score DESC, k.page_start ASC NULLS LAST
                    LIMIT %s
                    """,
                    (synonym_and_tsq, limit),
                )
                add_rows(list(cur.fetchall()), tier_weights=(2.0, 1.15, 0.35))

            # Tier 2: Partial-match FTS OR fallback (supplements Tier 1 when fewer than limit rows matched)
            if len(ordered_results) < limit and terms:
                expanded_terms = [*terms, *extra_or_terms]
                or_query_expr = " | ".join(expanded_terms)
                term_hit_parts = [f"({tsv_expr} @@ plainto_tsquery('english', %s))::int" for _ in expanded_terms]
                term_hit_sql = " + ".join(term_hit_parts)
                # Prioritize non-generic domain terms (e.g. "photosynthesis" ahead of "grapevine")
                prio_clean = [t for t in (priority_terms or []) if t in terms]
                for syn in extra_or_terms:
                    if syn not in prio_clean:
                        prio_clean.append(syn)
                if prio_clean:
                    prio_hit_sql = " + ".join(
                        f"({tsv_expr} @@ plainto_tsquery('english', %s))::int" for _ in prio_clean
                    )
                    prio_params: list[Any] = list(prio_clean)
                else:
                    prio_hit_sql = "0"
                    prio_params = []
                # Require at least 2 terms for longer natural-language questions to cut noise
                min_hits = 2 if len(terms) >= 3 else 1
                remaining = limit - len(ordered_results)
                fetch_limit = min(limit + len(ordered_results), limit * 2) if ordered_results else remaining
                cur.execute(
                    f"""
                    WITH query_data AS (
                        SELECT to_tsquery('english', %s) AS tsq
                    ),
                    scored AS (
                        SELECT {self._base_search_select()},
                               ({_CONTENT_TIER_SQL}) AS content_tier,
                               ({term_hit_sql}) AS matched_terms,
                               ({prio_hit_sql}) AS priority_hits,
                               (CASE WHEN {heading_tsv_expr} @@ q.tsq THEN 1 ELSE 0 END) AS heading_hit,
                               COALESCE(ts_rank_cd({tsv_expr}, q.tsq), 0.0)::float8 AS ft_rank
                        FROM public.knowledge_records k
                        JOIN public.source_documents d ON d.id = k.source_document_id
                        CROSS JOIN query_data q
                        WHERE {status_clause}
                          AND q.tsq <> ''::tsquery
                          AND {tsv_expr} @@ q.tsq
                    )
                    SELECT knowledge_record_id, source_document_id, source_title, source_file_name,
                           record_type, title, section_heading, content, page_start, page_end, review_status,
                           content_tier,
                           ((matched_terms::float8 / %s::float8) * 0.5 + LEAST(ft_rank, 1.0) * 0.1 + heading_hit * 0.05) AS raw_score
                    FROM scored
                    WHERE matched_terms >= %s
                    ORDER BY content_tier ASC, priority_hits DESC, matched_terms DESC, heading_hit DESC, ft_rank DESC, page_start ASC NULLS LAST
                    LIMIT %s
                    """,
                    (or_query_expr, *expanded_terms, *prio_params, len(expanded_terms), min_hits, fetch_limit),
                )
                add_rows(list(cur.fetchall()), tier_weights=(0.6, 0.45, 0.15))

            # Tier 3: Typo-tolerant pg_trgm fallback (ONLY when Tier 1 & Tier 2 return 0 rows; max score < 1.0)
            # Uses MATERIALIZED unnest so word_similarity is evaluated strictly ONCE per (row, term)
            # instead of twice in duplicated SELECT expressions.
            fuzzy_terms = [t for t in terms if len(t) >= 4]
            if not ordered_results and fuzzy_terms:
                # Require stronger evidence on multi-word queries to keep unrelated queries at 0
                min_fuzzy_hits = 2 if len(fuzzy_terms) >= 3 else 1

                cur.execute(
                    f"""
                    WITH term_scores AS MATERIALIZED (
                        SELECT
                            k.id,
                            CASE
                                WHEN k.content ILIKE ('%%' || t.term || '%%')
                                  OR COALESCE(k.title, '') ILIKE ('%%' || t.term || '%%')
                                  OR COALESCE(k.section_heading, '') ILIKE ('%%' || t.term || '%%')
                                THEN 1.0::float8
                                ELSE extensions.word_similarity(t.term, k.content)::float8
                            END AS sim
                        FROM public.knowledge_records k
                        CROSS JOIN unnest(%s::text[]) AS t(term)
                        WHERE {status_clause}
                    ),
                    agg AS (
                        SELECT
                            id,
                            COUNT(*) FILTER (WHERE sim >= %s)::int AS fuzzy_hits,
                            (SUM(sim) / %s::float8)::float8 AS avg_sim
                        FROM term_scores
                        GROUP BY id
                        HAVING COUNT(*) FILTER (WHERE sim >= %s) >= %s
                    )
                    SELECT {self._base_search_select()},
                           ({_CONTENT_TIER_SQL}) AS content_tier,
                           a.avg_sim AS raw_score
                    FROM agg a
                    JOIN public.knowledge_records k ON k.id = a.id
                    JOIN public.source_documents d ON d.id = k.source_document_id
                    ORDER BY content_tier ASC, a.fuzzy_hits DESC, a.avg_sim DESC, k.page_start ASC NULLS LAST
                    LIMIT %s
                    """,
                    (
                        fuzzy_terms,
                        _FUZZY_SIM_THRESHOLD,
                        len(fuzzy_terms),
                        _FUZZY_SIM_THRESHOLD,
                        min_fuzzy_hits,
                        limit,
                    ),
                )
                add_rows(list(cur.fetchall()), tier_weights=(0.0, 0.0, 0.0))

        return ordered_results[:limit]

    def search_vector(
        self,
        *,
        query_embedding: list[float],
        provider: str,
        model_name: str,
        approved_only: bool,
        limit: int,
    ) -> list[dict[str, Any]]:
        status_clause = (
            f"k.review_status = 'approved' AND {_NOT_NOISE_SQL}"
            if approved_only
            else f"k.review_status <> 'rejected' AND {_NOT_NOISE_SQL}"
        )
        vec_literal = _format_pgvector(query_embedding)
        with self._conn.cursor() as cur:
            cur.execute(
                f"""
                SELECT
                    {self._base_search_select()},
                    (1 - (e.embedding <=> %s::extensions.vector))::float8 AS score
                FROM public.knowledge_embeddings e
                JOIN public.knowledge_records k ON k.id = e.knowledge_record_id
                JOIN public.source_documents d ON d.id = k.source_document_id
                WHERE {status_clause}
                  AND e.provider = %s
                  AND e.model_name = %s
                ORDER BY e.embedding <=> %s::extensions.vector ASC
                LIMIT %s
                """,
                (vec_literal, provider, model_name, vec_literal, limit),
            )
            rows = list(cur.fetchall())
        for row in rows:
            row["score"] = round(float(row.get("score") or 0.0), 4)
        return rows

    def log_retrieval_test(
        self,
        *,
        query_text: str,
        provider: str | None,
        model_name: str | None,
        retrieved_ids: list[str],
        response_text: str | None,
        latency_ms: int,
    ) -> UUID:
        with self._conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO public.retrieval_test_logs (
                    query_text, provider, model_name, retrieved_ids, response_text, latency_ms
                )
                VALUES (%s, %s, %s, %s, %s, %s)
                RETURNING id
                """,
                (query_text, provider, model_name, Jsonb(retrieved_ids), response_text, latency_ms),
            )
            return cur.fetchone()["id"]

    def list_retrieval_test_logs(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, query_text, provider, model_name, retrieved_ids, response_text, latency_ms, created_at
                FROM public.retrieval_test_logs
                ORDER BY created_at DESC
                LIMIT %s
                """,
                (limit,),
            )
            return list(cur.fetchall())
