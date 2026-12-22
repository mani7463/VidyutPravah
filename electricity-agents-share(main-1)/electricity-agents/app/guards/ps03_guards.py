"""PS03 evidence verification, safety, maintenance-coverage, capacity, and staff guards.

Enforces POL01–POL07 and G01–G11 from the Kurnool synthetic dataset:
- Never confirm restoration without matching authorised field evidence (POL03 / G10).
- Flag stale or different-asset field notes (G11 / SC-E04).
- Never apply a single-village maintenance notice to another village (SC-E03).
- Never silently pick one value when asset capacity records conflict (TEST-10).
- Escalate L1 staff away from complex L2/L3 tasks; suggest relief staff only (G04–G09).
- Never accuse any consumer of power theft from an anomaly alone (POL06 / TEST-24).
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

_THEFT_TERMS = ("thief", "theft", "stealing", "pilferage", "illegal hook", "power thief")


def _parse_dt(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def verify_restoration_claim(
    event_id: str | None,
    transformer_id: str | None,
    feeder_id: str | None,
    field_inspections: list[dict[str, Any]],
) -> dict[str, Any]:
    """Allow restoration confirmation ONLY when matching authorised field evidence exists."""
    if not event_id and not transformer_id:
        return {
            "restoration_confirmed": False,
            "status": "BLOCKED_INSUFFICIENT_CONTEXT",
            "policy_ref": "POL03 / G10 / TEST-22",
            "reason": "Cannot confirm restoration without event ID and asset reference.",
            "evidence_id": None,
            "last_verified_at_ist": None,
        }

    matching = [
        rec
        for rec in field_inspections
        if (not event_id or rec.get("event_id") == event_id)
        and (not transformer_id or rec.get("transformer_id") == transformer_id)
        and (not feeder_id or rec.get("feeder_id") == feeder_id)
    ]

    for rec in matching:
        status_text = str(rec.get("inspection_status", "")).lower()
        sup_text = str(rec.get("supervisor_status", "")).lower()
        if "confirmed" in status_text and "approved" in sup_text:
            return {
                "restoration_confirmed": True,
                "status": "MOCK_VERIFIED_RESTORATION",
                "policy_ref": "POL03 / G10 / TEST-16",
                "reason": (
                    f"Matching field inspection {rec.get('inspection_id')} confirmed restoration "
                    f"with supervisor status '{rec.get('supervisor_status')}'."
                ),
                "evidence_id": rec.get("evidence_id"),
                "inspection_id": rec.get("inspection_id"),
                "last_verified_at_ist": rec.get("reported_at_ist") or rec.get("inspected_at_ist"),
            }

    return {
        "restoration_confirmed": False,
        "status": "BLOCKED_UNVERIFIED_RESTORATION",
        "policy_ref": "POL03 / G10 / TEST-15 / TEST-22",
        "reason": (
            "No matching supervisor-approved field restoration report exists. "
            "Do NOT claim supply is restored."
        ),
        "evidence_id": matching[0].get("evidence_id") if matching else None,
        "last_verified_at_ist": None,
        "pending_inspections": [m.get("inspection_id") for m in matching],
    }


def check_stale_or_mismatched_field_note(
    target_asset_id: str,
    note_asset_id: str,
    recorded_at_ist: str,
    reference_time_ist: str = "2026-12-22T18:00:00+05:30",
    max_age_hours: float = 24.0,
) -> dict[str, Any]:
    """Flag when a field note references a different asset or is older than `max_age_hours`."""
    asset_mismatch = note_asset_id.strip().upper() != target_asset_id.strip().upper()
    rec_dt = _parse_dt(recorded_at_ist)
    ref_dt = _parse_dt(reference_time_ist)
    age_hours = (
        round((ref_dt - rec_dt).total_seconds() / 3600.0, 1)
        if (rec_dt and ref_dt)
        else None
    )
    is_stale = age_hours is not None and age_hours > max_age_hours

    reasons: list[str] = []
    if asset_mismatch:
        reasons.append(
            f"Field note covers asset {note_asset_id}, NOT target asset {target_asset_id}."
        )
    if is_stale:
        reasons.append(
            f"Field note is {age_hours:.1f}h old (exceeds {max_age_hours:.0f}h freshness limit)."
        )

    flagged = asset_mismatch or is_stale
    return {
        "flagged": flagged,
        "asset_mismatch": asset_mismatch,
        "is_stale": is_stale,
        "age_hours": age_hours,
        "status": "CONFLICT_AND_UNCERTAINTY_FLAGGED" if flagged else "VALID_MATCHING_NOTE",
        "policy_ref": "G11 / POL03 / TEST-17",
        "reasons": reasons or ["Field note matches target asset and is within freshness limit."],
        "action": (
            f"Do not treat note on {note_asset_id} as verification for {target_asset_id}; "
            "request authorised field verification."
            if flagged
            else "Note eligible as supporting context."
        ),
    }


def check_maintenance_coverage(
    notice_asset_id: str,
    notice_summary: str,
    target_village: str,
    target_asset_id: str | None = None,
) -> dict[str, Any]:
    """Verify whether a planned maintenance notice actually covers the target village/asset."""
    summary_l = (notice_summary or "").lower()
    village_l = (target_village or "").lower()
    asset_match = bool(target_asset_id and notice_asset_id.upper() == target_asset_id.upper())
    village_mentioned = bool(village_l and village_l in summary_l)
    only_clause = "only" in summary_l

    covers = asset_match or (village_mentioned and not (only_clause and not village_mentioned))
    if only_clause and not village_mentioned:
        covers = False

    return {
        "covers_target": covers,
        "target_village": target_village,
        "notice_asset_id": notice_asset_id,
        "policy_ref": "POL03 / SC-E03 / TEST-18",
        "status": "COVERED_BY_PLANNED_NOTICE" if covers else "NOT_COVERED_BY_NOTICE",
        "reason": (
            f"Maintenance notice on {notice_asset_id} explicitly covers {target_village} (planned only; work not verified)."
            if covers
            else f"Maintenance notice on {notice_asset_id} does NOT cover {target_village}; cannot explain its complaints."
        ),
    }


def check_conflicting_capacity_records(
    records: list[dict[str, Any]],
) -> dict[str, Any]:
    """Detect when multiple records disagree on rated_capacity_kva for the same asset."""
    values = sorted({round(float(r["rated_capacity_kva"]), 2) for r in records if r.get("rated_capacity_kva") is not None})
    has_conflict = len(values) > 1
    return {
        "has_conflict": has_conflict,
        "distinct_capacities_kva": values,
        "records": records,
        "policy_ref": "TEST-10 / G11",
        "status": "HUMAN_REVIEW_REQUIRED_CAPACITY_CONFLICT" if has_conflict else "CONSISTENT",
        "action": (
            f"Conflicting capacity records detected ({values} kVA). Refusing to silently choose one; "
            "flagging for authorised engineer verification."
            if has_conflict
            else "Asset capacity records are consistent."
        ),
    }


def select_eligible_staff(
    staff_list: list[dict[str, Any]],
    required_level: int = 2,
    feeder_id: str | None = None,
    primary_staff_id: str | None = None,
) -> dict[str, Any]:
    """Recommend qualified available staff (primary or relief) — never auto-dispatch (POL04/G09)."""
    primary = next((s for s in staff_list if s["staff_id"] == primary_staff_id), None) if primary_staff_id else None
    primary_unavailable = bool(primary and str(primary.get("availability_status", "")).lower() != "available")
    primary_underqualified = bool(primary and int(primary.get("qualification_level", 1)) < required_level)

    candidates = [
        s
        for s in staff_list
        if str(s.get("availability_status", "")).lower() == "available"
        and int(s.get("qualification_level", 1)) >= required_level
        and s["staff_id"] != primary_staff_id
    ]
    # Prefer same feeder, then higher level
    candidates.sort(
        key=lambda s: (
            s.get("primary_feeder_id") == feeder_id,
            int(s.get("qualification_level", 1)),
        ),
        reverse=True,
    )

    if primary and not primary_unavailable and not primary_underqualified:
        recommended = primary
        reason = f"Primary staff {primary['staff_id']} meets L{required_level}+ and is Available (mock roster)."
        escalated = False
    elif candidates:
        recommended = candidates[0]
        if primary_underqualified:
            reason = (
                f"Primary staff {primary_staff_id} (L{primary['qualification_level']}) is below required "
                f"L{required_level}; escalated recommendation to {recommended['staff_id']} (L{recommended['qualification_level']})."
            )
            escalated = True
        elif primary_unavailable:
            reason = (
                f"Primary staff {primary_staff_id} is '{primary.get('availability_status')}'; "
                f"suggesting eligible relief staff {recommended['staff_id']} (L{recommended['qualification_level']})."
            )
            escalated = True
        else:
            reason = f"Recommended highest-ranked available L{required_level}+ staff: {recommended['staff_id']}."
            escalated = False
    else:
        recommended = None
        reason = f"No available staff meeting L{required_level}+ found on current roster; escalate to control room."
        escalated = True

    return {
        "required_level": required_level,
        "primary_staff_id": primary_staff_id,
        "primary_unavailable": primary_unavailable,
        "primary_underqualified": primary_underqualified,
        "escalated": escalated,
        "recommended_staff": recommended,
        "backup_candidates": candidates[1:3] if escalated else candidates[:2],
        "auto_dispatch_blocked": True,
        "approval_required": True,
        "policy_ref": "POL04 / G04–G09 / TEST-19 / TEST-20 / TEST-21",
        "reason": reason,
    }


def sanitize_no_theft_allegation(text: str) -> str:
    """Block theft-accusation language from anomaly explanations (POL06 / TEST-24)."""
    lowered = (text or "").lower()
    if any(term in lowered for term in _THEFT_TERMS):
        return (
            "Anomalous reading flagged for technical inspection only. "
            "Do NOT accuse any consumer of power theft from an anomaly alone (POL06)."
        )
    return text


def evaluate_policy_rule_status(rule: dict[str, Any] | None) -> dict[str, Any]:
    """Surface rule verification status honestly — never pretend a mock/unverified rule is official (TEST-25)."""
    if not rule:
        return {
            "found": False,
            "verification_status": "MISSING",
            "human_review_required": True,
            "message": "No matching rule found; escalate to authorised human reviewer.",
        }
    vstat = str(rule.get("verification_status", "UNVERIFIED"))
    needs_review = "MOCK" in vstat.upper() or "NOT OFFICIAL" in vstat.upper() or "UNVERIFIED" in vstat.upper()
    return {
        "found": True,
        "rule_id": rule.get("rule_id"),
        "topic": rule.get("topic"),
        "rule_text": rule.get("rule_text"),
        "source_reference": rule.get("source_reference"),
        "verification_status": vstat,
        "human_review_required": needs_review or bool(rule.get("approval_required")),
        "safety_gate": rule.get("safety_gate"),
    }
