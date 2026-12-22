"""Evidence fusion classifier assigning exact PS03 meter-health assessment categories."""

from __future__ import annotations

from typing import Any

from app.schemas.meter_health import (
    DiagnosticCheckResult,
    MeterAssessmentCategory,
)


def classify_meter_health(
    *,
    reading_count: int,
    ml_anomaly_score: float,
    checks: list[DiagnosticCheckResult],
    outage_event_count: int,
    neighbour_outage_count: int,
    neighbour_meter_count: int,
    linked_network_outage: bool = False,
) -> tuple[MeterAssessmentCategory, list[str], str, bool]:
    """Fuse ML scores, diagnostic rules, and neighbourhood correlation into a safe category.

    Returns: (category, probable_causes, recommended_next_action, human_verification_required)
    """
    triggered_names = {c.check_name for c in checks if c.triggered}

    # 1. Insufficient evidence (too few telemetry points)
    if reading_count < 6:
        return (
            MeterAssessmentCategory.INSUFFICIENT_EVIDENCE,
            [f"Only {reading_count} telemetry reading(s) available (minimum 6 required)."],
            "Collect additional meter intervals or request manual reading check before diagnosing.",
            True,
        )

    # 2. Network outage correlation (multiple neighbouring meters affected simultaneously!)
    if linked_network_outage or (outage_event_count >= 1 and neighbour_outage_count >= 2):
        return (
            MeterAssessmentCategory.NETWORK_OUTAGE_SUSPECTED,
            [
                f"Simultaneous supply interruption across {neighbour_outage_count} neighbouring "
                f"meter(s) on the same transformer/feeder (out of {neighbour_meter_count}).",
                "Correlate with Outage and Complaint agents instead of flagging individual meter failures.",
            ],
            "Investigate upstream transformer/feeder outage with authorised field staff; do NOT replace household meters.",
            True,
        )

    # 3. Communication failure
    if "communication_failure" in triggered_names and not (
        {"stuck_energy_register", "diagnostic_error_code"} & triggered_names
    ):
        return (
            MeterAssessmentCategory.COMMUNICATION_FAILURE_SUSPECTED,
            ["Intermittent or lost AMI/GPRS telemetry communication link."],
            "Check meter communication module, SIM/signal coverage, and head-end polling logs.",
            True,
        )

    # 4. Suspected physical meter fault (strong hardware/register/physics evidence)
    hardware_flags = {
        "stuck_energy_register",
        "diagnostic_error_code",
        "energy_power_duration_mismatch",
        "electrical_measurement_inconsistency",
    }
    matched_hw = hardware_flags & triggered_names
    if matched_hw:
        causes = [f"Triggered hardware/consistency check: {name}" for name in sorted(matched_hw)]
        if ml_anomaly_score >= 0.65:
            causes.append(f"Elevated IsolationForest anomaly score ({ml_anomaly_score:.2f}).")
        return (
            MeterAssessmentCategory.METER_FAULT_SUSPECTED,
            causes,
            (
                "Schedule authorised technician meter-accuracy & terminal test. "
                "Do NOT confirm meter failure or accuse electricity theft until field testing verifies it."
            ),
            True,
        )

    # 5. Data quality issue (missing/stale readings)
    if "missing_or_stale_readings" in triggered_names:
        return (
            MeterAssessmentCategory.DATA_QUALITY_ISSUE,
            ["Missing telemetry fields or large timestamp gaps prevented complete consistency checks."],
            "Validate data-ingestion pipeline, timestamp sync, and backfill missing intervals before fault diagnosis.",
            True,
        )

    # 6. Usage anomaly (sudden spike, persistent zero, or high ML score without hardware fault)
    if (
        "sudden_abnormal_consumption" in triggered_names
        or "persistent_zero_consumption" in triggered_names
        or ml_anomaly_score >= 0.72
    ):
        causes = []
        if "sudden_abnormal_consumption" in triggered_names:
            causes.append("Sudden consumption spike relative to GradientBoosting expected profile.")
        if "persistent_zero_consumption" in triggered_names:
            causes.append("Persistent zero consumption during OK non-outage intervals (could be vacant property or sensor issue).")
        if ml_anomaly_score >= 0.72:
            causes.append(f"IsolationForest outlier score ({ml_anomaly_score:.2f}).")
        return (
            MeterAssessmentCategory.USAGE_ANOMALY,
            causes,
            (
                "Review customer appliance/occupancy changes or request polite technical meter check. "
                "Do NOT accuse any consumer of electricity theft."
            ),
            True,
        )

    return (
        MeterAssessmentCategory.NORMAL,
        ["Consumption, electrical measurements, communication, and consistency checks are within tolerances."],
        "Continue routine automated monitoring.",
        False,
    )
