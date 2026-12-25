"""Non-destructive extraction quality classifier for knowledge chunks.

Classifies extracted records into:
- "noise": confirmed empty, bare figure/table labels, page-number/symbol-only,
           "Chapter outline" stubs, or running page-header-only lines.
           Excluded from embedding eligibility and AI retrieval while remaining
           preserved in the database for full audit trail.
- "suspicious": diagram/chemical-pathway label clusters, very short fragments
                without a descriptive sentence, or malformed chart-as-table rows.
                Flagged for human review and NOT auto-excluded.
- "ok": meaningful scientific text, headings, valid tables, and short descriptive
        captions (e.g., "Chardonnay leaf (left) and Merlot leaf (right).").
"""

from dataclasses import dataclass
from datetime import datetime, timezone
import re
from typing import Any, Literal

QualityStatus = Literal["ok", "suspicious", "noise"]
QUALITY_CLASSIFIER_VERSION = "quality-v1"

_ALPHA_NUM_RE = re.compile(r"[A-Za-z0-9]")
_ALPHA_RE = re.compile(r"[A-Za-z]")
_WORD_RE = re.compile(r"[A-Za-z]{2,}")
_BARE_LABEL_RE = re.compile(
    r"^(?:fig\.?|figure|table|box|plate)\s+\d+(?:\.\d+)*[a-z]?\.?$",
    re.IGNORECASE,
)
_CHAPTER_OUTLINE_ONLY_RE = re.compile(r"^chapter\s+outline\s*[:.]?$", re.IGNORECASE)
_RUNNING_HEADER_SECTION_RE = re.compile(
    r"^\d{1,4}\s+\d+(?:\.\d+){1,3}\s+[A-Z][^.!?\n]{2,90}$"
)
_RUNNING_HEADER_CHAPTER_RE = re.compile(
    r"^\d{1,4}\s+chapter\s+\d+\s+[A-Z][^.!?\n]{2,90}$",
    re.IGNORECASE,
)
_SYMBOL_OR_NUMBER_ONLY_RE = re.compile(r"^[\d\s.,;:!?()\[\]{}<>+\-–—=_/\\|•·*%°×µμΨΔ#@^~`\"']+$")
_EQUATION_LINE_RE = re.compile(r"[=–-]\s*-?\d+(?:\.\d+)?")


@dataclass(slots=True)
class QualityAssessment:
    status: QualityStatus
    reasons: list[str]
    char_count: int
    word_count: int

    def to_audit_dict(self, audited_at: str | None = None) -> dict[str, Any]:
        return {
            "quality_status": self.status,
            "reasons": self.reasons,
            "char_count": self.char_count,
            "word_count": self.word_count,
            "classifier_version": QUALITY_CLASSIFIER_VERSION,
            "audited_at": audited_at or datetime.now(timezone.utc).isoformat(),
        }


def _looks_like_descriptive_caption(text: str, words: list[str]) -> bool:
    """Protect short, meaningful captions/statements from being flagged as noise."""
    if len(words) < 4:
        return False
    # Ends like a caption or complete sentence, or has normal lowercase prose words
    has_lowercase_prose = any(w.islower() and len(w) >= 3 for w in words)
    return has_lowercase_prose and (text.endswith((".", ")")) or len(words) >= 6)


def _is_diagram_label_cluster(text: str) -> bool:
    """Detect diagram/pathway fragments composed mostly of newline-separated labels or abbreviations."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if len(lines) >= 2:
        short_lines = sum(1 for ln in lines if len(ln.split()) <= 3)
        # No sentence punctuation across the whole short block
        has_sentence = any("." in ln and len(ln.split()) >= 5 for ln in lines)
        if not has_sentence and short_lines / len(lines) >= 0.75 and len(text) <= 140:
            return True
    # High density of equation fragments like "Y = –1.0 P = 0.6 p = 1.6"
    if len(text) <= 140 and len(_EQUATION_LINE_RE.findall(text)) >= 3 and "." not in text.replace("0.", "").replace("1.", ""):
        return True
    return False


def _is_suspicious_table(content: str, structured_json: dict[str, Any] | None) -> bool:
    """Flag charts misdetected as tables (many empty cells or broken word fragments)."""
    if not structured_json or not isinstance(structured_json.get("rows"), list):
        return False
    headers = structured_json.get("headers") or []
    rows = structured_json.get("rows") or []
    all_cells = [str(c).strip() for c in headers]
    for r in rows:
        if isinstance(r, list):
            all_cells.extend(str(c).strip() for c in r)
    if not all_cells:
        return True
    empty_ratio = sum(1 for c in all_cells if not c) / len(all_cells)
    # Count suspicious broken lowercase fragments like "assium", "fur", "lcium" in chart cells
    fragment_tokens = sum(
        1
        for c in all_cells
        if c and c.islower() and 3 <= len(c) <= 8 and c.isalpha() and c in {"assium", "fur", "lcium"}
    )
    if empty_ratio >= 0.60 and len(all_cells) >= 12:
        return True
    if fragment_tokens >= 2:
        return True
    return False


def classify_chunk_quality(
    *,
    content: str | None,
    record_type: str = "chunk",
    structured_json: dict[str, Any] | None = None,
) -> QualityAssessment:
    """Classify a single knowledge record non-destructively."""
    raw = (content or "").strip()
    char_count = len(raw)
    words = _WORD_RE.findall(raw)
    word_count = len(words)

    # --- Confirmed NOISE (auto-excluded from embedding & retrieval, never deleted) ---
    if char_count == 0:
        return QualityAssessment("noise", ["empty_content"], char_count, word_count)

    if _SYMBOL_OR_NUMBER_ONLY_RE.match(raw) or len(_ALPHA_RE.findall(raw)) == 0:
        return QualityAssessment("noise", ["symbols_or_numbers_only"], char_count, word_count)

    if _BARE_LABEL_RE.match(raw):
        return QualityAssessment("noise", ["bare_figure_or_table_label"], char_count, word_count)

    if _CHAPTER_OUTLINE_ONLY_RE.match(raw):
        return QualityAssessment("noise", ["chapter_outline_stub"], char_count, word_count)

    if _RUNNING_HEADER_SECTION_RE.match(raw) or _RUNNING_HEADER_CHAPTER_RE.match(raw):
        return QualityAssessment("noise", ["running_header_only"], char_count, word_count)

    # --- Valid tables vs chart-as-table check ---
    if record_type == "table":
        if _is_suspicious_table(raw, structured_json):
            return QualityAssessment("suspicious", ["malformed_or_chart_table"], char_count, word_count)
        return QualityAssessment("ok", [], char_count, word_count)

    # --- Protect meaningful short scientific statements & descriptive captions ---
    if _looks_like_descriptive_caption(raw, words):
        return QualityAssessment("ok", [], char_count, word_count)

    # --- SUSPICIOUS (flagged for human review; NOT auto-excluded) ---
    reasons: list[str] = []
    if _is_diagram_label_cluster(raw):
        reasons.append("diagram_label_fragment")
    if char_count < 40 and not reasons:
        reasons.append("very_short_fragment")
    elif word_count < 4 and char_count < 80 and not reasons:
        reasons.append("low_word_count_fragment")

    if reasons:
        return QualityAssessment("suspicious", reasons, char_count, word_count)

    return QualityAssessment("ok", [], char_count, word_count)


def merge_quality_audit(
    existing_structured_json: dict[str, Any] | None,
    assessment: QualityAssessment,
    *,
    audited_at: str | None = None,
) -> dict[str, Any]:
    """Attach quality_audit inside structured_json without overwriting existing table/metadata keys."""
    merged = dict(existing_structured_json) if isinstance(existing_structured_json, dict) else {}
    merged["quality_audit"] = assessment.to_audit_dict(audited_at=audited_at)
    return merged
