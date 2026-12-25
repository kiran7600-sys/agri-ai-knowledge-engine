"""Deterministic query decomposition for comparative and compound multi-part questions."""

from dataclasses import dataclass
import re
from typing import Literal

QueryType = Literal["single", "comparative", "compound"]

_MAX_SUBCLAIMS = 5

_COMPARATIVE_PATTERNS = [
    re.compile(
        r"difference(?:s)?\s+between\s+(.+?)\s+and\s+(.+?)\s*\??$",
        re.IGNORECASE,
    ),
    re.compile(
        r"compare\s+(.+?)\s+(?:and|with|to|vs\.?|versus)\s+(.+?)\s*\??$",
        re.IGNORECASE,
    ),
    re.compile(
        r"contrast\s+(.+?)\s+(?:and|with)\s+(.+?)\s*\??$",
        re.IGNORECASE,
    ),
    re.compile(
        r"how\s+(?:does|do|is|are)\s+(.+?)\s+differ(?:ent)?\s+from\s+(.+?)\s*\??$",
        re.IGNORECASE,
    ),
    re.compile(
        r"^(.+?)\s+(?:vs\.?|versus)\s+(.+?)\s*\??$",
        re.IGNORECASE,
    ),
]

_COMPOUND_CLAUSE_SPLIT_RE = re.compile(
    r"\s+(?:and\s+(?=(?:how|what|why|when|where|which|explain|describe)\b)|as\s+well\s+as\s+(?=(?:how|what|why)\b))\s*|;\s+",
    re.IGNORECASE,
)
_LEADING_DIRECTIVE_RE = re.compile(
    r"^(?:please\s+)?(?:explain|describe|outline|discuss|summarize|summarise|tell\s+me)\s+",
    re.IGNORECASE,
)
_TRAILING_QUALIFIER_RE = re.compile(
    r"(\s+(?:in|of|for|on|during)\s+(?:the\s+)?[a-z][a-z\s-]{2,30})\s*[.?!]?$",
    re.IGNORECASE,
)
_LIST_OBJECT_CLAUSE_RE = re.compile(
    r"^(how\s+(?:(?:does|do|can|may|will)\s+)?(?:those|these|such|the|its|their)?\s*[a-z][a-z\s-]{1,40}?\s+(?:support|supports|affect|affects|influence|influences|regulate|regulates|control|controls|promote|promotes|drive|drives|fuel|fuels|contribute\s+to|impact|impacts|benefit|benefits|reduce|reduces|increase|increases|limit|limits)\s+)(.+)$",
    re.IGNORECASE,
)
_PASSIVE_LIST_CLAUSE_RE = re.compile(
    r"^(how\s+(?:is|are|was|were)\s+(?:those|these|such|the|its|their)?\s*[a-z][a-z\s-]{1,40}?\s+(?:distributed|transported|translocated|allocated|partitioned|moved|delivered|supplied|exported)\s+(?:between|among|to|into|across)\s+)(.+)$",
    re.IGNORECASE,
)
_COMPARATIVE_SHARED_ASPECT_RE = re.compile(
    r"^(.+?)\s+(?:on|regarding|with\s+respect\s+to)\s+(.+)$",
    re.IGNORECASE,
)
_COMPARATIVE_INCLUDING_RE = re.compile(
    r"^(.+?)(?:,\s*|\s+)including\s+.+$",
    re.IGNORECASE,
)
_EFFECTS_PREFIX_RE = re.compile(
    r"^((?:the\s+)?(?:effects?|impacts?|roles?|benefits?|risks?|symptoms?)\s+(?:of|from)\s+)(.+)$",
    re.IGNORECASE,
)
_COMPOUND_SIGNAL_RE = re.compile(
    r"\band\s+(?:how|what|why|when|where|which|explain|describe)\b|\bas\s+well\s+as\b|;",
    re.IGNORECASE,
)
_DEMONSTRATIVE_RE = re.compile(r"\b(?:those|these|such)\s+", re.IGNORECASE)
_QUESTION_SPLIT_RE = re.compile(r"\?\s+(?=[A-Za-z])")


@dataclass(slots=True)
class QueryPlan:
    is_comparative: bool
    concepts: list[str]
    query_type: QueryType = "single"

    @property
    def is_compound(self) -> bool:
        return self.query_type == "compound"

    @property
    def is_multi_part(self) -> bool:
        return self.query_type in ("comparative", "compound")


def _clean_concept(text: str) -> str:
    cleaned = re.sub(r"^(?:the|a|an)\s+", "", text.strip(), flags=re.IGNORECASE)
    cleaned = cleaned.strip(" .,?!;:")
    return cleaned


def _clean_subclaim(text: str) -> str:
    cleaned = re.sub(r"\s+", " ", text).strip(" .,?!;:")
    cleaned = _DEMONSTRATIVE_RE.sub("", cleaned)
    return cleaned.strip()


def _split_list_items(raw_list: str) -> list[str]:
    """Split 'A, B and C' or 'A, B, and C' into ['A', 'B', 'C']."""
    if "," not in raw_list and not re.search(r"\s+and\s+", raw_list, re.IGNORECASE):
        return [raw_list.strip()]
    normalized = re.sub(r",?\s+\band\b\s+", ", ", raw_list, flags=re.IGNORECASE)
    parts = [p.strip(" .,?!;:") for p in normalized.split(",")]
    return [p for p in parts if len(p) >= 3]


def _append_qualifier_if_missing(clause: str, qualifier: str) -> str:
    if not qualifier:
        return clause
    q_clean = qualifier.strip()
    if not q_clean:
        return clause
    # Avoid duplicating trailing context like "in grapevines"
    q_tail = q_clean.lower().split()[-1]
    if q_clean.lower() in clause.lower() or re.search(rf"\b(?:in|of|for)\b.*\b{re.escape(q_tail)}\b", clause.lower()):
        return clause
    return f"{clause} {q_clean}"


def _dedupe_subclaims(items: list[str], limit: int = _MAX_SUBCLAIMS) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for item in items:
        cleaned = _clean_subclaim(item)
        if len(cleaned) < 5:
            continue
        key = cleaned.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(cleaned)
        if len(out) >= limit:
            break
    return out


def _expand_list_clause(clause_body: str, shared_qualifier: str) -> list[str]:
    """Expand active or passive multi-target clauses like 'affect A and B' or 'distributed between A, B and C'."""
    for regex in (_PASSIVE_LIST_CLAUSE_RE, _LIST_OBJECT_CLAUSE_RE):
        match = regex.match(clause_body)
        if not match:
            continue
        prefix, target_blob = match.group(1), match.group(2)
        items = _split_list_items(target_blob)
        if len(items) >= 2:
            return [_append_qualifier_if_missing(f"{prefix}{item}", shared_qualifier) for item in items]
    return []


def _split_comparative_concepts(left_raw: str, right_raw: str) -> tuple[str, str]:
    """Normalize comparative concept pairs by stripping shared trailing qualifiers from concept 2."""
    left = _clean_concept(left_raw)
    right = _clean_concept(right_raw)

    # Strip trailing ", including ..." shared elaboration clauses from concept 2
    inc_match = _COMPARATIVE_INCLUDING_RE.match(right)
    if inc_match:
        right = _clean_concept(inc_match.group(1))

    # Strip shared aspect clause like "on root activity, nutrient uptake, canopy growth and berry quality"
    # so concept 2 is not overloaded with 8-12 extra tokens during keyword/vector retrieval.
    aspect_match = _COMPARATIVE_SHARED_ASPECT_RE.match(right)
    if aspect_match:
        candidate_right = _clean_concept(aspect_match.group(1))
        if len(candidate_right) >= 3:
            right = candidate_right

    # Preserve shared trailing crop context like "in grapevines" when present only on right
    crop_match = re.search(r"(\s+in\s+(?:the\s+)?[a-z][a-z\s-]{2,25})$", right, re.IGNORECASE)
    if crop_match:
        crop_qual = crop_match.group(1).strip()
        left = _append_qualifier_if_missing(left, crop_qual)

    # Mirror leading frame like "effects of " onto right side if absent for symmetric retrieval
    prefix_match = _EFFECTS_PREFIX_RE.match(left)
    if prefix_match and not _EFFECTS_PREFIX_RE.match(right):
        prefix = prefix_match.group(1).strip()
        right = f"{prefix} {right}"

    return left, right


def is_likely_compound_query(query: str) -> bool:
    """Heuristic check for multi-part explanatory questions without calling an LLM."""
    raw = query.strip()
    if len(raw.split()) < 7:
        return False
    if _COMPOUND_SIGNAL_RE.search(raw):
        return True
    if len(_QUESTION_SPLIT_RE.findall(raw)) >= 1:
        return True
    if "," in raw and re.search(r"\band\b", raw, re.IGNORECASE) and len(raw.split()) >= 10:
        return True
    # Catch coordinated active/passive target pairs without commas, e.g. "How does X affect A and B in grapevines?"
    stripped = _LEADING_DIRECTIVE_RE.sub("", raw.rstrip("?.!").strip()).strip()
    q_match = _TRAILING_QUALIFIER_RE.search(stripped)
    clause_no_qual = stripped[: q_match.start()].strip() if q_match else stripped
    if _expand_list_clause(clause_no_qual, ""):
        return True
    return False


def _decompose_compound_deterministic(query: str) -> list[str]:
    """Deterministically split compound multi-clause / multi-target questions into subclaims."""
    raw = query.strip().rstrip("?.!").strip()
    stripped = _LEADING_DIRECTIVE_RE.sub("", raw).strip()

    # Preserve shared trailing crop/context qualifier such as "in grapevines"
    shared_qualifier = ""
    q_match = _TRAILING_QUALIFIER_RE.search(stripped)
    if q_match:
        shared_qualifier = q_match.group(1).strip()

    # Multi-question input separated by '?'
    q_parts = [p.strip() for p in _QUESTION_SPLIT_RE.split(raw) if len(p.strip()) >= 6]
    if len(q_parts) >= 2:
        return _dedupe_subclaims(q_parts)

    # Split on explicit clause connectors like "and how", "and what", "; "
    raw_clauses = [c.strip() for c in _COMPOUND_CLAUSE_SPLIT_RE.split(stripped) if c.strip()]
    if len(raw_clauses) < 2:
        # Check for single clause with list targets (active or passive)
        clause_no_qual = stripped[: q_match.start()].strip() if q_match else stripped
        list_expanded = _expand_list_clause(clause_no_qual, shared_qualifier)
        if list_expanded:
            return _dedupe_subclaims(list_expanded)
        return []

    expanded: list[str] = []
    for idx, clause in enumerate(raw_clauses):
        clause_body = clause.strip(" ,.;?!")
        if idx == len(raw_clauses) - 1 and shared_qualifier and clause_body.lower().endswith(shared_qualifier.lower()):
            clause_body = clause_body[: -len(shared_qualifier)].strip()

        list_expanded = _expand_list_clause(clause_body, shared_qualifier)
        if list_expanded:
            expanded.extend(list_expanded)
            continue

        expanded.append(_append_qualifier_if_missing(clause_body, shared_qualifier))

    deduped = _dedupe_subclaims(expanded)
    return deduped if len(deduped) >= 2 else []


def decompose_query(query: str) -> QueryPlan:
    """Split comparative or compound questions into distinct retrievable subclaims without calling an LLM."""
    raw = query.strip()
    for pattern in _COMPARATIVE_PATTERNS:
        match = pattern.search(raw)
        if not match:
            continue
        left, right = _split_comparative_concepts(match.group(1), match.group(2))
        if len(left) >= 3 and len(right) >= 3 and left.lower() != right.lower():
            return QueryPlan(
                is_comparative=True,
                concepts=[left, right],
                query_type="comparative",
            )

    if is_likely_compound_query(raw):
        subclaims = _decompose_compound_deterministic(raw)
        if len(subclaims) >= 2:
            return QueryPlan(
                is_comparative=False,
                concepts=subclaims,
                query_type="compound",
            )

    return QueryPlan(is_comparative=False, concepts=[raw], query_type="single")
