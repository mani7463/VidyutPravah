"""Tools for complaint triage, safety hazard detection, and cluster identification."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from app.database.repository import ElectricityRepository
from app.schemas.common import ComplaintCategory, ComplaintStatus, SEVERITY_RANK, Severity
from app.schemas.domain_schemas import Complaint

HAZARD_KEYWORDS: dict[str, tuple[str, Severity]] = {
    "spark": ("arcing/sparking conductor", Severity.CRITICAL),
    "fire": ("potential electrical fire", Severity.CRITICAL),
    "smoke": ("smoke emission", Severity.CRITICAL),
    "burning": ("burning insulation/oil odor", Severity.CRITICAL),
    "downed": ("downed power line", Severity.CRITICAL),
    "shock": ("electric shock hazard", Severity.CRITICAL),
    "live wire": ("exposed live wire", Severity.CRITICAL),
    "hospital": ("hospital facility impact", Severity.CRITICAL),
    "medical": ("medical equipment impact", Severity.HIGH),
    "data center": ("data center impact", Severity.HIGH),
    "blackout": ("supply interruption", Severity.HIGH),
    "outage": ("supply interruption", Severity.HIGH),
    "loud hum": ("abnormal transformer acoustics", Severity.HIGH),
    "voltage drop": ("voltage sag", Severity.HIGH),
    "imbalance": ("phase imbalance", Severity.HIGH),
    "flicker": ("voltage flicker", Severity.MEDIUM),
}


class ComplaintTools:
    def __init__(self, repo: ElectricityRepository | None = None) -> None:
        self.repo = repo or ElectricityRepository()

    def get_complaints(
        self,
        complaint_ids: list[str] | None = None,
        asset_id: str | None = None,
        include_resolved: bool = False,
    ) -> list[Complaint]:
        return self.repo.list_complaints(
            complaint_ids=complaint_ids,
            asset_id=asset_id,
            include_resolved=include_resolved,
        )

    def update_status(
        self,
        complaint_id: str,
        status: ComplaintStatus,
        priority: Severity | None = None,
    ) -> Complaint | None:
        return self.repo.update_complaint_status(complaint_id, status, priority)

    def classify_complaint(self, complaint: Complaint) -> dict[str, Any]:
        """Score urgency, detect electrical safety hazards, and recommend priority."""
        text = complaint.description.lower()
        detected_signals: list[str] = []
        inferred_sev = complaint.priority

        for keyword, (label, sev) in HAZARD_KEYWORDS.items():
            if keyword in text:
                detected_signals.append(label)
                if SEVERITY_RANK[sev] > SEVERITY_RANK[inferred_sev]:
                    inferred_sev = sev

        if complaint.has_critical_facility and SEVERITY_RANK[inferred_sev] < SEVERITY_RANK[Severity.HIGH]:
            inferred_sev = Severity.HIGH
            detected_signals.append("critical customer flag")

        if complaint.category == ComplaintCategory.SAFETY_HAZARD:
            inferred_sev = Severity.CRITICAL
            if "safety hazard category" not in detected_signals:
                detected_signals.append("safety hazard category")

        is_safety_hazard = (
            complaint.category == ComplaintCategory.SAFETY_HAZARD
            or any(k in text for k in ("spark", "fire", "smoke", "burning", "downed", "shock", "live wire"))
        )
        is_supply_issue = complaint.category in {
            ComplaintCategory.OUTAGE,
            ComplaintCategory.VOLTAGE_DROP,
            ComplaintCategory.TRANSFORMER_ISSUE,
            ComplaintCategory.FLICKERING,
        }

        return {
            "complaint_id": complaint.complaint_id,
            "asset_id": complaint.asset_id,
            "zone": complaint.zone,
            "category": complaint.category.value,
            "original_priority": complaint.priority.value,
            "recommended_priority": inferred_sev.value,
            "is_safety_hazard": is_safety_hazard,
            "is_supply_issue": is_supply_issue,
            "has_critical_facility": complaint.has_critical_facility,
            "signals": detected_signals,
        }

    def detect_clusters(self, complaints: list[Complaint]) -> list[dict[str, Any]]:
        """Group complaints sharing an asset (or zone) to surface probable hidden outages."""
        by_asset: dict[str, list[Complaint]] = defaultdict(list)
        for c in complaints:
            key = c.asset_id or f"ZONE:{c.zone}"
            by_asset[key].append(c)

        clusters: list[dict[str, Any]] = []
        for group_key, items in by_asset.items():
            if len(items) < 2:
                continue
            supply_count = sum(
                1
                for i in items
                if i.category
                in {
                    ComplaintCategory.OUTAGE,
                    ComplaintCategory.VOLTAGE_DROP,
                    ComplaintCategory.TRANSFORMER_ISSUE,
                    ComplaintCategory.FLICKERING,
                    ComplaintCategory.SAFETY_HAZARD,
                }
            )
            has_crit = any(i.has_critical_facility for i in items)
            clusters.append(
                {
                    "group_key": group_key,
                    "asset_id": None if group_key.startswith("ZONE:") else group_key,
                    "zone": items[0].zone,
                    "complaint_count": len(items),
                    "supply_issue_count": supply_count,
                    "has_critical_facility": has_crit,
                    "complaint_ids": [i.complaint_id for i in items],
                    "probable_outage": supply_count >= 2,
                }
            )
        clusters.sort(key=lambda c: (c["has_critical_facility"], c["complaint_count"]), reverse=True)
        return clusters
