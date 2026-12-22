"""Document approval guard enforcing tier separation, draft status, and [R]/[P] rule types.

Rules enforced:
1. Documents inside `documents/demo/` are never silently promoted to `approved`
   or `verified`; they are downgraded/annotated as `synthetic_demo` with a warning.
2. Preserves document `draft_status` (`draft`, `final`, `unspecified`) independently
   from `verification_status`.
3. Classifies inline `[R]` (published regulation/utility source) and `[P]`
   (proposed project rule) tags into `rule_type`:
     - `published_reference`
     - `proposed_project_rule`
     - `mixed_reference_and_proposed`
     - `unspecified`
4. Outdated/deprecated/superseded documents are excluded by default unless
   `include_outdated=True` is explicitly requested.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from app.config import get_settings
from app.schemas import LoadedDocument, SearchResult

APPROVED_STATUSES: Set[str] = {"approved", "verified"}
DEMO_STATUSES: Set[str] = {"synthetic_demo", "demo"}
OUTDATED_STATUSES: Set[str] = {"outdated", "deprecated", "superseded"}
UNVERIFIED_STATUSES: Set[str] = {"unverified", "pending_approval", "draft"}
ALLOWED_STATUSES: Set[str] = (
    APPROVED_STATUSES | DEMO_STATUSES | OUTDATED_STATUSES | UNVERIFIED_STATUSES
)

RULE_TYPES: Set[str] = {
    "published_reference",
    "proposed_project_rule",
    "mixed_reference_and_proposed",
    "unspecified",
}

_TAG_R_RE = re.compile(r"\[R\]", re.IGNORECASE)
_TAG_P_RE = re.compile(r"\[P\]", re.IGNORECASE)
_RP_LEGEND_RE = re.compile(
    r"\[R\]\s*published\s+regulation.*?\[P\]\s*proposed\s+project\s+rule",
    re.IGNORECASE | re.DOTALL,
)
_VERSION_RE = re.compile(r"\b(\d+\.\d+(?:\.\d+)?)\b")
_DRAFT_RE = re.compile(r"\b(draft|preliminary|prototype|needs\s+engineer\s+approval)\b", re.IGNORECASE)
_FINAL_RE = re.compile(r"\b(final|approved|released)\b", re.IGNORECASE)
_LONG_DATE_RE = re.compile(r"\b(\d{1,2}\s+[A-Za-z]+\s+\d{4})\b")
_ISO_DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")


def normalize_verification_status(raw_status: Optional[str], tier: str = "demo") -> str:
    """Normalize verification status and prevent invalid values."""
    if not raw_status or not raw_status.strip():
        return "approved" if tier == "approved" else "synthetic_demo"
    norm = raw_status.strip().lower()
    if norm not in ALLOWED_STATUSES:
        raise ValueError(
            f"Invalid verification_status '{raw_status}'. "
            f"Allowed: {', '.join(sorted(ALLOWED_STATUSES))}"
        )
    return norm


def resolve_tier_from_path(relative_path: str) -> str:
    """Identify whether a document belongs to the `approved/` or `demo/` tier."""
    norm = relative_path.replace("\\", "/").lstrip("/").lower()
    if norm.startswith("approved/"):
        return "approved"
    if norm.startswith("demo/"):
        return "demo"
    return "demo"


def classify_rule_type(section_title: str, content: str) -> str:
    """Classify a chunk's rule_type from inline `[R]` and `[P]` tags.

    Ignores the document metadata legend explaining what `[R]` and `[P]` mean so
    metadata header chunks are not mislabelled as mixed rules.
    """
    cleaned_content = _RP_LEGEND_RE.sub("", content or "")
    combined = f"{section_title or ''}\n{cleaned_content}"
    has_r = bool(_TAG_R_RE.search(combined))
    has_p = bool(_TAG_P_RE.search(combined))

    if has_r and has_p:
        return "mixed_reference_and_proposed"
    if has_r:
        return "published_reference"
    if has_p:
        return "proposed_project_rule"
    return "unspecified"


def _parse_date_to_iso(raw_text: str) -> Optional[str]:
    iso_match = _ISO_DATE_RE.search(raw_text)
    if iso_match:
        return iso_match.group(1)
    long_match = _LONG_DATE_RE.search(raw_text)
    if long_match:
        date_str = long_match.group(1)
        for fmt in ("%d %B %Y", "%d %b %Y"):
            try:
                return datetime.strptime(date_str, fmt).strftime("%Y-%m-%d")
            except ValueError:
                continue
    return None


def parse_pdf_metadata_table(rows: Sequence[Sequence[Optional[str]]]) -> Dict[str, Any]:
    """Extract document ID, version, draft_status, effective_date, and approval notes from PDF header table."""
    extracted: Dict[str, Any] = {}
    if not rows:
        return extracted

    for row in rows:
        if len(row) < 2:
            continue
        key = " ".join((row[0] or "").split()).strip().lower()
        val = " ".join((row[1] or "").split()).strip()
        if not key or not val:
            continue

        if key in {"document id", "doc id", "code"}:
            extracted["doc_code"] = val
        elif key == "version":
            v_match = _VERSION_RE.search(val)
            if v_match:
                extracted["version"] = v_match.group(1)
            if _DRAFT_RE.search(val):
                extracted["draft_status"] = "draft"
            elif _FINAL_RE.search(val):
                extracted["draft_status"] = "final"
            eff = _parse_date_to_iso(val)
            if eff:
                extracted["effective_date"] = eff
            extracted["version_raw"] = val
        elif key == "status":
            extracted["status_note"] = val
            if _DRAFT_RE.search(val):
                extracted.setdefault("draft_status", "draft")
            if "not an official" in val.lower() or "prototype" in val.lower():
                extracted["is_official"] = False
        elif key == "tags":
            if "[r]" in val.lower() and "[p]" in val.lower():
                extracted["has_rp_legend"] = True
            extracted["tags_legend"] = val

    return extracted


def validate_document_for_ingestion(document: LoadedDocument) -> Tuple[LoadedDocument, List[str]]:
    """Apply approval policy guards before embedding and storage."""
    warnings: List[str] = []
    tier = resolve_tier_from_path(document.relative_path)
    document.extra_metadata["document_tier"] = tier

    norm_status = normalize_verification_status(document.verification_status, tier=tier)
    if tier == "demo" and norm_status in APPROVED_STATUSES:
        warnings.append(
            f"Document '{document.relative_path}' is inside documents/demo/ but marked "
            f"'{norm_status}'. Guard downgraded status to 'synthetic_demo'. Move verified "
            f"official files into documents/approved/ instead."
        )
        norm_status = "synthetic_demo"

    document.verification_status = norm_status
    if norm_status in OUTDATED_STATUSES:
        document.is_active = False

    if document.draft_status == "unspecified":
        if norm_status == "draft" or _DRAFT_RE.search(str(document.extra_metadata.get("status_note", ""))):
            document.draft_status = "draft"

    return document, warnings


def is_document_retrievable(
    verification_status: str,
    extra_metadata: Optional[dict] = None,
    include_outdated: bool = False,
) -> bool:
    """Check whether a chunk passes the active document approval policy."""
    settings = get_settings()
    status_lower = (verification_status or "").strip().lower()
    is_active = True if not extra_metadata else extra_metadata.get("is_active", True)

    if (status_lower in OUTDATED_STATUSES or is_active is False) and not include_outdated:
        return False

    if status_lower in DEMO_STATUSES and not settings.rag_allow_demo_documents:
        return False

    if status_lower in UNVERIFIED_STATUSES and not settings.rag_allow_unverified_documents:
        return False

    return True


def get_approval_warnings(results: Sequence[SearchResult]) -> List[str]:
    """Generate transparent approval, draft, [R]/[P], and security warnings."""
    warnings: List[str] = []

    outdated_docs = sorted(
        {
            f"{r.document_name} (v{r.version})"
            for r in results
            if r.verification_status.lower() in OUTDATED_STATUSES
            or r.extra_metadata.get("is_active") is False
        }
    )
    if outdated_docs:
        warnings.append(
            f"Retrieved evidence includes outdated/superseded document(s): {', '.join(outdated_docs)}"
        )

    injection_docs = sorted(
        {
            f"{r.document_name} (p.{r.page_number})"
            for r in results
            if r.extra_metadata.get("untrusted_injection_signals")
        }
    )
    if injection_docs:
        warnings.append(
            f"Untrusted prompt-injection pattern(s) detected and isolated in: {', '.join(injection_docs)}"
        )

    draft_docs = sorted(
        {
            f"{r.document_name} (v{r.version})"
            for r in results
            if (r.draft_status or "").lower() == "draft"
        }
    )
    if draft_docs:
        warnings.append(
            f"Draft document(s) pending engineer approval included: {', '.join(draft_docs)}."
        )

    if any(r.rule_type == "proposed_project_rule" for r in results):
        warnings.append(
            "Retrieved evidence includes '[P]' proposed project rule(s); distinguish these from '[R]' published references."
        )

    if any(r.verification_status.lower() in DEMO_STATUSES for r in results):
        warnings.append(
            "One or more retrieved sources are labelled 'synthetic_demo' and are for demonstration only."
        )

    if any(r.verification_status.lower() in UNVERIFIED_STATUSES for r in results):
        warnings.append("One or more retrieved sources are unverified/pending approval.")

    return warnings
