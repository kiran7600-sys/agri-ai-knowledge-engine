"""Deterministic query decomposition for comparative / multi-concept questions."""

from dataclasses import dataclass
import re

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


@dataclass(slots=True)
class QueryPlan:
    is_comparative: bool
    concepts: list[str]


def _clean_concept(text: str) -> str:
    cleaned = re.sub(r"^(?:the|a|an)\s+", "", text.strip(), flags=re.IGNORECASE)
    cleaned = cleaned.strip(" .,?!;:")
    return cleaned


def decompose_query(query: str) -> QueryPlan:
    """Split comparative questions into distinct concepts without calling an LLM."""
    raw = query.strip()
    for pattern in _COMPARATIVE_PATTERNS:
        match = pattern.search(raw)
        if not match:
            continue
        left = _clean_concept(match.group(1))
        right = _clean_concept(match.group(2))
        if len(left) >= 3 and len(right) >= 3 and left.lower() != right.lower():
            return QueryPlan(is_comparative=True, concepts=[left, right])
    return QueryPlan(is_comparative=False, concepts=[raw])
