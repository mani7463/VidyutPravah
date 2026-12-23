"""Structured RAG-Assisted Field Inspection Guidance builder & safety sanitizer.

Reuses `rag_presenter.py` sanitization helpers so zero internal metadata, chunk IDs,
embedding values, similarity scores, raw filenames, prompts, or secrets reach the UI.

Strict grounding rules:
- NEVER invents procedures, causes, citations, or thresholds.
- Clearly labels possible causes as unverified hypotheses requiring field inspection.
- Excludes internal-only and outdated/superseded documents from recommendations.
- Flags/blocks unsafe switching, load-transfer, or unverified restoration phrasing.
- Honest generation mode: 'llm' | 'grounded_summary' | 'insufficient_evidence' | 'unavailable'.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from app.utils.rag_presenter import (
    _clean_excerpt,
    _scrub_prose,
    convert_warnings_to_notices,
    friendly_category,
    friendly_doc_title,
    friendly_rule_badge,
    friendly_status_label,
    is_internal_doc,
)

SAFETY_DISCLAIMER = (
    "AI-assisted recommendations support inspection preparation only. They do NOT "
    "authorize electrical switching, physical load transfers, disconnection, or "
    "supply restoration without authorized field verification and approval."
)

_UNSAFE_ACTION_RE = re.compile(
    r"\b(automatically\s+switch|perform\s+switching|transfer\s+load\s+now|de-?energize\s+now|"
    r"close\s+breaker|open\s+breaker|open\s+transformer\s+enclosure|restore\s+without\s+verification)\b",
    re.IGNORECASE,
)
_PROHIBITION_CONTEXT_RE = re.compile(
    r"\b(do\s+not|must\s+not|never|prohibited|cannot|without|only\s+authori[sz]ed|blocked|requires?)\b",
    re.IGNORECASE,
)

_PRIORITY_KW = ("inspect", "check", "review", "measure", "assess", "priorit", "investigat", "monitor", "visit", "meter", "voltage", "feeder", "transformer", "load", "phase", "connection", "service", "line")
_CAUSE_KW = ("cause", "fault", "overload", "loose", "damage", "aging", "ageing", "thermal", "trip", "short", "broken", "failed", "failure", "imbalance", "flicker", "sag", "drop", "leak", "defective", "defect", "outage", "tamper", "zero reading", "stale")
_SAFETY_KW = ("safety", "ppe", "protective", "danger", "shock", "fire", "spark", "smoke", "burn", "arc", "untrained", "authori", "never ", "do not ", "must not ", "live ", "enclosure", "hazard", "earth lead", "switching", "high voltage")
_VERIFY_KW = ("verif", "confirm", "record", "photo", "timestamp", "log ", "reading", "evidence", "checklist", "test ", "sign-off", "before clos", "restor", "gps", "location", "field report", "document ")
_ESCALATE_KW = ("escalat", "p1", "p2", "p3", "priority", "supervisor", "engineer", "immediate", "urgent", "acknowledge", "notify", "inform", "communicate", "ticket", "sla", "within ", "hours", "minutes", "control room")

_OUTDATED_STATUSES = {"outdated", "deprecated", "superseded"}
_SENTENCE_SPLIT_RE = re.compile(
    r"(?<!\be\.g)(?<!\bi\.e)(?<!\betc)(?<!\bvs)(?<!\bNo)(?<!\bp)(?<=[.!?])\s+|\s+-\s+|\n+",
    re.IGNORECASE,
)


def build_complaint_rag_query(
    *,
    complaint_text: str,
    category: str,
    language: Optional[str] = None,
    feeder_id: Optional[str] = None,
    transformer_id: Optional[str] = None,
    substation_id: Optional[str] = None,
    area: Optional[str] = None,
    landmark: Optional[str] = None,
    dt_snapshot: Optional[str] = None,
) -> Tuple[str, str]:
    """Construct a complaint-specific RAG query + PII-free display summary."""
    cat_human = (category or "general").replace("_", " ").lower()
    asset_parts = [
        f"transformer {transformer_id}" if transformer_id else "",
        f"feeder {feeder_id}" if feeder_id else "",
        f"substation {substation_id}" if substation_id else "",
    ]
    asset_str = ", ".join(p for p in asset_parts if p) or "distribution network asset"
    loc_parts = [p for p in (area, landmark) if p]
    loc_str = f" Location: {', '.join(loc_parts)}." if loc_parts else ""
    extra = f" Latest telemetry: {dt_snapshot}." if dt_snapshot else ""
    lang_hint = f" (Language: {language})" if language and language.lower() != "english" else ""

    rag_query = (
        f"{complaint_text.strip()}{lang_hint} "
        f"Complaint category: {cat_human}. Asset: {asset_str}.{loc_str}{extra} "
        f"Provide field inspection priorities, possible causes, safety precautions, "
        f"required field verification steps, and escalation rules."
    )
    query_summary = (
        f"{cat_human.title()} issue on {asset_str}"
        + (f" ({', '.join(loc_parts)})" if loc_parts else "")
    )
    return rag_query, query_summary


def _clean_sentence(raw: str) -> str:
    s = re.sub(r"^\s*>\s*\*?\*?NOTICE:?\*?\*?\s*", "", raw or "", flags=re.I)
    s = re.sub(r"^#{1,6}\s*", "", s)
    s = re.sub(r"^\s*[-*•]\s*", "", s)
    s = re.sub(r"^\s*\d+(?:\.\d+)*\.?\s*(\[(?:R|P)\]\s*)?", "", s)
    s = re.sub(r"\[(?:R|P)\]", "", s)
    s = re.sub(r"\*{1,2}([^*]+)\*{1,2}", r"\1", s)
    s = _scrub_prose(s)
    s = re.sub(r"\s+", " ", s).strip(" _*-")
    # Drop lines that still contain unbalanced markdown tokens
    if s.count("**") % 2 == 1:
        s = s.replace("**", "")
    return s.strip()


def _is_unsafe_affirmative_instruction(sentence: str) -> bool:
    """Block sentences that appear to affirmatively instruct unauthorized switching/restoration."""
    if _UNSAFE_ACTION_RE.search(sentence) and not _PROHIBITION_CONTEXT_RE.search(sentence):
        return True
    return False


def _add_unique(bucket: List[str], seen: set[str], text: str, max_items: int = 6) -> None:
    if len(bucket) >= max_items:
        return
    key = re.sub(r"[^a-z0-9]+", "", text.lower())
    if len(key) < 12 or key in seen:
        return
    seen.add(key)
    bucket.append(text)


def _extract_llm_sections(markdown_text: str) -> Dict[str, List[str]]:
    """Best-effort parse of grounded LLM markdown into structured inspection sections."""
    buckets: Dict[str, List[str]] = {
        "inspection_priorities": [],
        "possible_causes": [],
        "safety_precautions": [],
        "required_verification": [],
        "escalation_guidance": [],
    }
    current: Optional[str] = None
    for raw_line in (markdown_text or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("#") or (line.startswith("**") and line.endswith("**")):
            hl = line.lower()
            if any(k in hl for k in ("cause", "hypoth")):
                current = "possible_causes"
            elif any(k in hl for k in ("safety", "precaution", "hazard", "warning")):
                current = "safety_precautions"
            elif any(k in hl for k in ("verif", "checklist", "field report")):
                current = "required_verification"
            elif any(k in hl for k in ("escalat", "priority matrix")):
                current = "escalation_guidance"
            elif any(k in hl for k in ("inspect", "recommend", "next step", "guidance", "fact", "priorit")):
                current = "inspection_priorities"
            else:
                current = None
            continue
        if current and re.match(r"^[-*•]\s+|\d+\.\s+", line):
            item = _clean_sentence(line)
            if item and len(item) >= 16 and not _is_unsafe_affirmative_instruction(item):
                if len(buckets[current]) < 6 and item not in buckets[current]:
                    buckets[current].append(item)
    return buckets


def _summarize_verification(sources: List[Dict[str, Any]]) -> str:
    if not sources:
        return "No Active Evidence"
    labels = {s.get("status_label", "") for s in sources}
    if all(l == "Approved Utility Guideline" for l in labels):
        return "Approved Utility Guideline"
    if "Draft — Pending Engineer Approval" in labels:
        return "Draft — Pending Engineer Approval"
    if "Demonstration Document" in labels:
        return "Demonstration Document"
    return "Reference Document"


def _build_sources_and_passages(
    raw_chunks: List[Dict[str, Any]],
    raw_citations: List[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], List[Tuple[int, str]], List[Dict[str, Any]], int]:
    """Filter internal/outdated/unverified passages and return sanitized sources + text tuples."""
    sources: List[Dict[str, Any]] = []
    passages: List[Tuple[int, str]] = []
    kept_meta: List[Dict[str, Any]] = []
    seen_keys: set[tuple] = set()
    doc_ref_map: Dict[tuple, int] = {}
    filtered_out = 0

    for idx, ch in enumerate(raw_chunks):
        meta = raw_citations[idx] if idx < len(raw_citations) else {}
        doc_name = ch.get("source") or meta.get("document_name") or ""
        content = ch.get("content") or ""
        ver_status = str(ch.get("verification_status") or meta.get("verification_status") or "").lower()
        draft_status = str(ch.get("draft_status") or meta.get("draft_status") or "").lower()

        if is_internal_doc(doc_name, content):
            filtered_out += 1
            continue
        if ver_status in _OUTDATED_STATUSES or ver_status == "unverified":
            filtered_out += 1
            continue

        page = ch.get("page") if ch.get("page") is not None else meta.get("page_number")
        section = re.sub(r"\[(?:R|P)\]", "", str(ch.get("section") or meta.get("section") or "General")).strip()
        title = friendly_doc_title(doc_name)
        key = (title, page, section)

        if key in doc_ref_map:
            ref_num = doc_ref_map[key]
        else:
            ref_num = len(sources) + 1
            doc_ref_map[key] = ref_num
            seen_keys.add(key)
            kept_meta.append(meta or ch)
            sources.append(
                {
                    "ref": ref_num,
                    "title": title,
                    "category_label": friendly_category(ch.get("category") or meta.get("category") or ""),
                    "page": page,
                    "section": section,
                    "status_label": friendly_status_label(ver_status, draft_status),
                    "rule_badge": friendly_rule_badge(ch.get("rule_type") or meta.get("rule_type") or ""),
                    "excerpt": _clean_excerpt(content),
                }
            )
        if content:
            passages.append((ref_num, content))

    return sources, passages, kept_meta, filtered_out


def build_inspection_guidance(
    *,
    complaint_id: str,
    raw_rag: Dict[str, Any],
    query_summary: str,
    category: str = "",
) -> Dict[str, Any]:
    """Transform a live/failover RAG response into structured, grounded Staff Inspection Guidance."""
    now_iso = datetime.now(timezone.utc).isoformat()
    raw_warnings = list(raw_rag.get("warnings") or [])
    raw_chunks = list(raw_rag.get("retrieved_chunks") or [])
    raw_citations = list(raw_rag.get("citations") or [])
    raw_status = str(raw_rag.get("status") or "").lower()

    # Determine honest generation mode
    answer_mode = "grounded_summary"
    for w in raw_warnings:
        if "ANSWER_MODE=llm" in w:
            answer_mode = "llm"
            break
        if "ANSWER_MODE=grounded_summary" in w:
            answer_mode = "grounded_summary"

    base_payload: Dict[str, Any] = {
        "complaint_id": complaint_id,
        "generated_at_utc": now_iso,
        "query_summary": query_summary,
        "possible_causes_label": "Unverified — Field Inspection Required",
        "safety_disclaimer": SAFETY_DISCLAIMER,
        "inspection_priorities": [],
        "possible_causes": [],
        "safety_precautions": [],
        "required_verification": [],
        "escalation_guidance": [],
        "summary_markdown": "",
        "sources": [],
        "notices": [],
        "filtered_outdated_or_unverified": 0,
        "has_draft_or_demo_docs": False,
        "verification_summary": "No Active Evidence",
    }

    # Case 1: Service unavailable / timeout / error
    if raw_status == "error" or raw_rag.get("service_mode") == "failover":
        base_payload.update(
            {
                "answer_mode": "unavailable",
                "evidence_available": False,
                "notices": [
                    "The knowledge guidance service is temporarily unavailable. "
                    "The complaint has been saved safely — follow standard utility SOPs or click Refresh Guidelines later."
                ],
                "summary_markdown": (
                    "Knowledge guidance could not be retrieved right now. "
                    "No recommendations have been invented. Please proceed with authorized staff review."
                ),
            }
        )
        return base_payload

    sources, passages, kept_meta, filtered_out = _build_sources_and_passages(raw_chunks, raw_citations)
    base_payload["filtered_outdated_or_unverified"] = filtered_out

    # Case 2: Insufficient evidence (or all candidates filtered as outdated/unverified/internal)
    if not sources or raw_status == "insufficient_evidence" or not raw_rag.get("evidence_found", False):
        notices = [
            "No sufficiently relevant approved guidance documents matched this complaint. "
            "Do not improvise unverified limits or switching steps — consult a supervisor."
        ]
        if filtered_out > 0:
            notices.append(
                f"{filtered_out} outdated, unverified, or internal-only document passage(s) were excluded automatically."
            )
        base_payload.update(
            {
                "answer_mode": "insufficient_evidence",
                "evidence_available": False,
                "notices": notices,
                "summary_markdown": (
                    "Insufficient evidence was found in the active knowledge base for this complaint. "
                    "No procedures, causes, or limits have been fabricated."
                ),
            }
        )
        return base_payload

    # Case 3: Evidence available — extract structured sections strictly from LLM output or retrieved chunks
    priorities: List[str] = []
    causes: List[str] = []
    safety: List[str] = []
    verification: List[str] = []
    escalation: List[str] = []
    blocked_unsafe = 0

    if answer_mode == "llm" and raw_rag.get("answer"):
        parsed = _extract_llm_sections(str(raw_rag.get("answer")))
        priorities = parsed["inspection_priorities"]
        causes = parsed["possible_causes"]
        safety = parsed["safety_precautions"]
        verification = parsed["required_verification"]
        escalation = parsed["escalation_guidance"]

    # Fill any empty sections strictly from real retrieved passage sentences (no hallucination!)
    seen_p: set[str] = {re.sub(r"[^a-z0-9]+", "", x.lower()) for x in priorities}
    seen_c: set[str] = {re.sub(r"[^a-z0-9]+", "", x.lower()) for x in causes}
    seen_s: set[str] = {re.sub(r"[^a-z0-9]+", "", x.lower()) for x in safety}
    seen_v: set[str] = {re.sub(r"[^a-z0-9]+", "", x.lower()) for x in verification}
    seen_e: set[str] = {re.sub(r"[^a-z0-9]+", "", x.lower()) for x in escalation}

    for ref_num, content in passages:
        for piece in _SENTENCE_SPLIT_RE.split(content):
            cleaned = _clean_sentence(piece)
            if len(cleaned) < 20 or len(cleaned) > 280 or cleaned.endswith(":"):
                continue
            if cleaned[0] in "%)]},.;:":
                continue
            if "notice:" in cleaned.lower() and "hackathon" in cleaned.lower():
                continue
            if "synthetic demonstration placeholder" in cleaned.lower():
                continue
            if "do not represent official electrical standards" in cleaned.lower():
                continue
            if _is_unsafe_affirmative_instruction(cleaned):
                blocked_unsafe += 1
                continue
            low = cleaned.lower()
            cited = f"{cleaned} [{ref_num}]"

            # Route each sentence to its single best-fit card to avoid duplicating text across panels
            if any(kw in low for kw in _SAFETY_KW):
                _add_unique(safety, seen_s, cited)
            elif any(kw in low for kw in _ESCALATE_KW):
                _add_unique(escalation, seen_e, cited)
            elif any(kw in low for kw in _VERIFY_KW):
                _add_unique(verification, seen_v, cited)
            elif any(kw in low for kw in _CAUSE_KW):
                _add_unique(causes, seen_c, cited)
            elif any(kw in low for kw in _PRIORITY_KW):
                _add_unique(priorities, seen_p, cited)
            else:
                _add_unique(priorities, seen_p, cited)

    # Ensure strictly grounded notices preserving draft/demo/outdated/safety context
    notices = convert_warnings_to_notices(raw_warnings, kept_meta)
    if filtered_out > 0:
        notices.append(
            f"{filtered_out} outdated, unverified, or internal-only passage(s) were excluded automatically."
        )
    if blocked_unsafe > 0:
        notices.append(
            "One or more unsafe action phrases were filtered out. Authorized engineer approval is required before switching."
        )

    ver_summary = _summarize_verification(sources)
    has_draft_or_demo = any(
        s.get("status_label") in {"Draft — Pending Engineer Approval", "Demonstration Document"}
        for s in sources
    )

    clean_summary = _scrub_prose(str(raw_rag.get("answer") or ""))
    if not clean_summary and priorities:
        clean_summary = f"Retrieved {len(sources)} relevant guidance reference(s) for this {(category or 'distribution').replace('_', ' ').lower()} complaint."

    base_payload.update(
        {
            "answer_mode": answer_mode,
            "evidence_available": True,
            "verification_summary": ver_summary,
            "has_draft_or_demo_docs": has_draft_or_demo,
            "inspection_priorities": priorities,
            "possible_causes": causes,
            "safety_precautions": safety,
            "required_verification": verification,
            "escalation_guidance": escalation,
            "summary_markdown": clean_summary,
            "sources": sources,
            "notices": notices,
        }
    )
    return base_payload
