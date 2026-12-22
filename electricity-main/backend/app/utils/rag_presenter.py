"""Backend presentation sanitizer for RAG answers & citations.

Strictly enforces presentation-boundary hygiene at the backend (not CSS):
- Removes internal retrieval metadata (status, evidence_found, passage counts,
  similarity scores, chunk IDs, raw filenames, internal version/dev tokens).
- Filters out internal developer/integration docs.
- Converts technical warnings into understandable user-facing notices while
  preserving draft-document pending-approval and safety disclaimers.
- Never leaks prompts, API keys, credentials, or stack traces.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List

_INTERNAL_DOC_RE = re.compile(
    r"(integration[-_ ]?guide|architecture[-_ ]?and[-_ ]?workflow|readme|openapi|agents[-_ ]?share|code[-_ ]?spec)",
    re.IGNORECASE,
)
_INTERNAL_CONTENT_RE = re.compile(
    r"(\b\w+\.py\b|/api/v1/|pydantic|uvicorn|fastapi|sqlalchemy|sqlite|\.joblib|pytest|OPENAI_API_KEY)",
    re.IGNORECASE,
)
_SECRET_RE = re.compile(r"(sk-[A-Za-z0-9_-]{12,}|Bearer\s+[A-Za-z0-9._-]{12,}|postgresql\+psycopg://\S+)")

_DOC_TITLE_MAP = {
    "PS03-DOC-01_Feeder_Transformer_Mapping.pdf": "Feeder & Transformer Mapping Guide",
    "PS03-DOC-02_Operating_Limits_Safety.pdf": "Operating Limits & Safety Guidelines",
    "PS03-DOC-03_Maintenance_Inspection.pdf": "Maintenance & Inspection Procedures",
    "PS03-DOC-04_Fault_Outage_Management.pdf": "Fault & Outage Management Standards",
    "PS03-DOC-05_Escalation_Prioritisation.pdf": "Escalation & Prioritisation Matrix",
    "PS03-DOC-06_Consumer_Communication.pdf": "Consumer Communication Templates",
    "PS03-DOC-07_Field_Reporting_Verification.pdf": "Field Reporting & Verification Checklist",
    "transformer_feeder_operating_limits_demo.md": "Transformer & Feeder Operating Limits",
    "legacy_operating_limits_v0_demo.md": "Archived Operating Limits Reference",
}

_CATEGORY_LABEL_MAP = {
    "network_mapping": "Feeder & Network Operations",
    "operating_limits": "Operating Limits & Safety",
    "maintenance": "Maintenance & Preventive Measures",
    "fault_outage": "Outage & Fault Management",
    "escalation": "Escalation & Priority Rules",
    "communication": "Consumer Communication",
    "field_verification": "Field Verification & Procedures",
}


def is_internal_doc(name: str, content: str = "") -> bool:
    if _INTERNAL_DOC_RE.search(name or ""):
        return True
    if content and len(_INTERNAL_CONTENT_RE.findall(content)) >= 2:
        return True
    return False


def friendly_doc_title(filename: str) -> str:
    if filename in _DOC_TITLE_MAP:
        return _DOC_TITLE_MAP[filename]
    base = re.sub(r"\.(pdf|md|docx|txt)$", "", filename or "Knowledge Document", flags=re.I)
    base = re.sub(r"^PS\d+-DOC-\d+[_-]?", "", base, flags=re.I)
    base = re.sub(r"[_-]+", " ", base).strip()
    return base.title() if base else "Electricity Distribution Document"


def friendly_category(category: str) -> str:
    return _CATEGORY_LABEL_MAP.get((category or "").lower(), (category or "General").replace("_", " ").title())


def friendly_status_label(verification_status: str, draft_status: str) -> str:
    vs = (verification_status or "").lower()
    ds = (draft_status or "").lower()
    if vs == "approved" and ds != "draft":
        return "Approved Utility Guideline"
    if ds == "draft":
        return "Draft — Pending Engineer Approval"
    if vs == "synthetic_demo":
        return "Demonstration Document"
    if vs == "outdated":
        return "Archived Reference"
    return "Reference Document"


def friendly_rule_badge(rule_type: str) -> str:
    rt = (rule_type or "").lower()
    if rt == "published_reference":
        return "Published Reference"
    if rt == "proposed_project_rule":
        return "Proposed Guideline"
    if rt == "mixed_reference_and_proposed":
        return "Mixed Reference & Proposed"
    return ""


def _scrub_prose(text: str) -> str:
    """Remove secrets, raw filenames, and noisy internal markers from displayed prose."""
    out = _SECRET_RE.sub("[redacted]", text or "")
    for raw_name, clean_name in _DOC_TITLE_MAP.items():
        out = out.replace(raw_name, clean_name)
    out = re.sub(r"\[Source:\s*[^|\]]+\|\s*Page\s*([^|\]]+)\|\s*Section:\s*([^\]]+)\]", r"(Page \1, \2)", out)
    out = re.sub(r"\b[A-Za-z0-9_]+\.py\b", "", out)
    out = re.sub(r"\bscore\s*[:=]?\s*0?\.\d+\b", "", out, flags=re.I)
    return out.strip()


def _clean_excerpt(text: str, max_len: int = 280) -> str:
    cleaned = re.sub(r"^\s*>\s*\*?\*?NOTICE:?\*?\*?\s*", "", text or "", flags=re.I | re.M)
    cleaned = re.sub(r"^#{1,6}\s*", "", cleaned, flags=re.M)
    cleaned = re.sub(r"\*{1,2}([^*]+)\*{1,2}", r"\1", cleaned)
    cleaned = re.sub(r"^\s*\d+(\.\d+)?\s*(\[(?:R|P)\]\s*)?", "", cleaned)
    cleaned = re.sub(r"\[(?:R|P)\]", "", cleaned)
    cleaned = re.sub(r"\s+", " ", _scrub_prose(cleaned)).strip(" _")
    if len(cleaned) > max_len:
        cleaned = cleaned[: max_len - 1].rsplit(" ", 1)[0] + "…"
    return cleaned


def convert_warnings_to_notices(raw_warnings: List[str], citations: List[Dict[str, Any]]) -> List[str]:
    """Translate technical warnings into crisp, plain-English user-facing notices."""
    notices: List[str] = []
    seen = set()

    def _add(msg: str) -> None:
        if msg and msg not in seen:
            seen.add(msg)
            notices.append(msg)

    for w in raw_warnings or []:
        wl = (w or "").lower()
        if "answer_mode=" in wl or "local_tfidf" in wl or "rag_storage_backend=memory" in wl:
            continue
        if "draft document" in wl:
            _add("Some referenced guidance is in draft status and awaits formal engineer approval before operational use.")
        elif "proposed project rule" in wl or "[p]" in wl:
            _add("Includes proposed operational guidance — verify binding limits against official utility regulations.")
        elif "synthetic_demo" in wl or "demonstration only" in wl:
            _add("Demonstration guidance is included for prototype review and is not an official utility standard.")
        elif "conflict" in wl:
            _add("Conflicting statements were detected across guidance documents. Authorized engineer review is recommended.")
        elif "unavailable" in wl or "unreachable" in wl or "timeout" in wl or "error" in wl:
            _add("The knowledge service is temporarily unavailable. Please try again shortly or consult an authorized engineer.")
        elif "minimum relevance" in wl or "no chunks" in wl:
            _add("No sufficiently relevant guidance was found for this question in the approved knowledge library.")

    if any((c.get("draft_status") or "").lower() == "draft" for c in citations):
        _add("Some referenced guidance is in draft status and awaits formal engineer approval before operational use.")
    if any((c.get("verification_status") or "").lower() == "synthetic_demo" for c in citations):
        _add("Demonstration guidance is included for prototype review and is not an official utility standard.")

    return notices


def present_rag_response(raw: Dict[str, Any]) -> Dict[str, Any]:
    """Transform a raw RAG API response into a clean, presentation-safe payload."""
    raw_warnings = list(raw.get("warnings") or [])
    raw_citations = list(raw.get("citations") or [])
    raw_chunks = list(raw.get("retrieved_chunks") or [])

    # Determine honest answer mode (external LLM vs grounded deterministic summary vs unavailable/insufficient)
    answer_mode = "unavailable"
    for w in raw_warnings:
        if "ANSWER_MODE=llm" in w:
            answer_mode = "llm"
            break
        if "ANSWER_MODE=grounded_summary" in w:
            answer_mode = "grounded_summary"

    # Filter out any internal-only documents at the backend boundary
    clean_sources: List[Dict[str, Any]] = []
    seen_source_keys = set()
    filtered_citations_for_notices: List[Dict[str, Any]] = []

    for idx, ch in enumerate(raw_chunks):
        meta = raw_citations[idx] if idx < len(raw_citations) else {}
        doc_name = ch.get("source") or meta.get("document_name") or ""
        content = ch.get("content") or ""
        if is_internal_doc(doc_name, content):
            continue
        filtered_citations_for_notices.append(meta or ch)
        page = ch.get("page") if ch.get("page") is not None else meta.get("page_number")
        section = re.sub(r"\[(?:R|P)\]", "", str(ch.get("section") or meta.get("section") or "General")).strip()
        title = friendly_doc_title(doc_name)
        key = (title, page, section)
        if key in seen_source_keys:
            continue
        seen_source_keys.add(key)
        clean_sources.append(
            {
                "ref": len(clean_sources) + 1,
                "title": title,
                "category_label": friendly_category(ch.get("category") or meta.get("category") or ""),
                "page": page,
                "section": section,
                "status_label": friendly_status_label(
                    ch.get("verification_status") or meta.get("verification_status") or "",
                    ch.get("draft_status") or meta.get("draft_status") or "",
                ),
                "rule_badge": friendly_rule_badge(ch.get("rule_type") or meta.get("rule_type") or ""),
                "excerpt": _clean_excerpt(content),
            }
        )

    raw_status = str(raw.get("status") or "").lower()
    raw_answer = _scrub_prose(str(raw.get("answer") or ""))

    if raw_status == "error" or raw.get("service_mode") == "failover":
        return {
            "answer_markdown": (
                "The knowledge assistant could not reach the document service at the moment. "
                "No guidance has been generated. Please try again shortly or consult an authorized engineer."
            ),
            "answer_mode": "unavailable",
            "evidence_available": False,
            "notices": ["The knowledge service is temporarily unavailable. Operational decisions remain under authorized staff review."],
            "sources": [],
        }

    if not clean_sources or raw_status == "insufficient_evidence" or not raw.get("evidence_found", False):
        return {
            "answer_markdown": (
                "### No Matching Guidance Found\n\n"
                "I could not find sufficiently relevant approved documentation to answer this question reliably. "
                "No procedures, operating limits, or safety rules have been invented.\n\n"
                "- Try rephrasing the question using clearer equipment or issue terms.\n"
                "- Ask an administrator to upload the relevant approved utility guideline if it is missing."
            ),
            "answer_mode": "insufficient_evidence",
            "evidence_available": False,
            "notices": ["Always follow authorized utility procedures when documentation is unavailable."],
            "sources": [],
        }

    if not raw_answer:
        raw_answer = (
            "### Relevant Guidance\n\n"
            + "\n".join(f"- {s['excerpt']} [{s['ref']}]" for s in clean_sources[:5] if s["excerpt"])
        )
        answer_mode = "grounded_summary"
    elif answer_mode == "unavailable":
        answer_mode = "grounded_summary"

    notices = convert_warnings_to_notices(raw_warnings, filtered_citations_for_notices)
    return {
        "answer_markdown": raw_answer,
        "answer_mode": answer_mode,
        "evidence_available": True,
        "notices": notices,
        "sources": clean_sources,
    }
