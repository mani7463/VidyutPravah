from datetime import datetime, timezone
import hashlib
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def to_ist_iso(dt: Optional[datetime]) -> Optional[str]:
    """Normalize persisted timestamptz values to IST ISO string for display."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(IST).isoformat()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def compute_utilisation_pct(
    power_kva: float,
    rated_capacity_kva: float,
) -> Optional[float]:
    if rated_capacity_kva <= 0:
        return None
    return round((power_kva / rated_capacity_kva) * 100.0, 2)


def classify_overload_risk(
    utilisation_pct: Optional[float],
    medium_threshold: float = 70.0,
    high_threshold: float = 90.0,
) -> str:
    """Classify overload risk using configured synthetic seed bands (default 70%/90%)."""
    if utilisation_pct is None:
        return "UNKNOWN"
    if utilisation_pct >= high_threshold:
        return "HIGH"
    if utilisation_pct >= medium_threshold:
        return "MEDIUM"
    return "LOW"


def kw_to_kva(load_kw: float, power_factor: float = 0.92) -> float:
    """Convert active power (kW) to apparent power (kVA) using explicit PF assumption."""
    if power_factor <= 0 or power_factor > 1.0:
        raise ValueError("Power factor must be in (0, 1].")
    return round(load_kw / power_factor, 2)


def build_evidence_item(
    evidence_id: str,
    source: str,
    kind: str = "record",
    observed_at: Optional[datetime] = None,
    verified_at: Optional[datetime] = None,
    verification_status: str = "unverified",
    notes: Optional[str] = None,
) -> Dict[str, Any]:
    return {
        "kind": kind,
        "id": evidence_id,
        "source": source,
        "observed_at": to_ist_iso(observed_at),
        "last_verified_at": to_ist_iso(verified_at),
        "verification_status": verification_status,
        "notes": notes,
    }


def evaluate_review_flag(
    evidence: List[Dict[str, Any]],
    warnings: List[str],
    has_conflict: bool = False,
) -> bool:
    """Conservative human-review gate: missing, unverified, conflicting, or warned outputs require review."""
    if has_conflict or warnings:
        return True
    if not evidence:
        return True
    return any(item.get("verification_status") != "verified" for item in evidence)
