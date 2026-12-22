"""Evidence Intelligence and Traceability Engine.

Purpose:
    Provides strict provenance tracking for every generated alert, risk
    assessment, and anomaly observation so engineers and the backend API can
    trace any output back to its original CSV table and record ID.

Evidence classifications:
    - VERIFIED: Supported by an authorised, verified source record.
      (Note: None of the supplied CSVs represent real utility-verified field
      records; rows marked 'MOCK VERIFIED' in Evidence.csv are labeled
      SIMULATED with their original dataset status preserved.)
    - SIMULATED: Generated from the provided synthetic prototype datasets.
    - UNVERIFIED: Not yet confirmed by field inspection or authorisation.
    - MODEL INFERENCE: Output produced by an ML model rather than an
      independently verified operational event.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

import pandas as pd

from .data_preprocessing import (
    get_project_paths,
    load_complaints,
    load_dt_telemetry_daily,
    load_evidence_table,
    load_feeder_hourly,
    load_field_inspections,
    load_load_alerts,
    load_maintenance,
    load_outages_faults,
    load_transformers_metadata,
    safe_iso,
    to_json_safe,
)

VALID_CLASSIFICATIONS = {"VERIFIED", "SIMULATED", "UNVERIFIED", "MODEL INFERENCE"}

REQUIRED_ALERT_FIELDS = [
    "alert_id",
    "asset_id",
    "prediction_timestamp",
    "prediction_result",
    "risk_level",
    "model_name",
    "model_version",
    "supporting_evidence_ids",
    "original_source_table",
    "original_source_record_id",
    "evidence_date",
    "verification_status",
    "explanation",
    "recommended_investigation",
    "uncertainty_or_limitations",
]


def normalize_verification_status(raw_status: str) -> str:
    """Map raw dataset status strings onto the 4 canonical evidence classes.

    Crucially, synthetic 'MOCK VERIFIED' records are NEVER escalated to real
    'VERIFIED' status because the entire dataset is prototype/simulated data.
    """
    if not raw_status:
        return "UNVERIFIED"
    upper = str(raw_status).strip().upper()
    if upper == "MODEL INFERENCE":
        return "MODEL INFERENCE"
    if "UNVERIFIED" in upper or "PENDING" in upper or "REQUESTED" in upper:
        return "UNVERIFIED"
    if "MOCK VERIFIED" in upper or "SYNTHETIC" in upper or "MOCK" in upper:
        return "SIMULATED"
    if upper in VALID_CLASSIFICATIONS:
        return upper
    return "SIMULATED"


def build_alert_record(
    *,
    alert_id: str,
    asset_id: str,
    prediction_timestamp: str,
    prediction_result: dict[str, Any] | str,
    risk_level: str,
    model_name: str,
    model_version: str,
    supporting_evidence_ids: list[str],
    original_source_table: str,
    original_source_record_id: str,
    evidence_date: str,
    verification_status: str,
    explanation: str,
    recommended_investigation: str,
    uncertainty_or_limitations: str,
    extra: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Create a validated, traceable alert dictionary with all required fields."""
    if verification_status not in VALID_CLASSIFICATIONS:
        raise ValueError(
            f"Invalid verification_status '{verification_status}'. "
            f"Must be one of {sorted(VALID_CLASSIFICATIONS)}."
        )
    record: dict[str, Any] = {
        "alert_id": alert_id,
        "asset_id": asset_id,
        "prediction_timestamp": prediction_timestamp,
        "prediction_result": prediction_result,
        "risk_level": risk_level,
        "model_name": model_name,
        "model_version": model_version,
        "supporting_evidence_ids": list(dict.fromkeys(supporting_evidence_ids)),
        "original_source_table": original_source_table,
        "original_source_record_id": original_source_record_id,
        "evidence_date": evidence_date,
        "verification_status": verification_status,
        "explanation": explanation,
        "recommended_investigation": recommended_investigation,
        "uncertainty_or_limitations": uncertainty_or_limitations,
    }
    if extra:
        record.update(extra)
    return to_json_safe(record)


class EvidenceRegistry:
    """In-memory and JSON-persisted evidence store for full ID-based traceability."""

    def __init__(self, records: Optional[dict[str, dict[str, Any]]] = None) -> None:
        self._records: dict[str, dict[str, Any]] = records or {}

    def register(
        self,
        evidence_id: str,
        *,
        source_table: str,
        source_record_id: str,
        asset_id: str,
        evidence_date: Optional[str],
        verification_status: str,
        dataset_original_status: str,
        summary: str,
        payload: Optional[dict[str, Any]] = None,
        is_scenario_fixture: bool = False,
    ) -> str:
        """Register a single evidence item and return its canonical evidence_id."""
        canonical_status = (
            verification_status
            if verification_status in VALID_CLASSIFICATIONS
            else normalize_verification_status(verification_status)
        )
        self._records[evidence_id] = to_json_safe(
            {
                "evidence_id": evidence_id,
                "source_table": source_table,
                "source_record_id": source_record_id,
                "asset_id": asset_id,
                "evidence_date": evidence_date,
                "verification_status": canonical_status,
                "dataset_original_status": dataset_original_status,
                "summary": summary,
                "is_scenario_fixture": bool(is_scenario_fixture),
                "payload": payload or {},
            }
        )
        return evidence_id

    def get(self, evidence_id: str) -> Optional[dict[str, Any]]:
        """Retrieve an evidence record by exact evidence ID."""
        return self._records.get(evidence_id)

    def __len__(self) -> int:
        return len(self._records)

    def register_anomaly_sources(
        self,
        feeder_alerts_path: Path | str,
        transformer_alerts_path: Path | str,
    ) -> int:
        """Register exact telemetry evidence IDs cited by historical anomaly records."""
        added = 0
        for fpath in (Path(feeder_alerts_path), Path(transformer_alerts_path)):
            if not fpath.exists():
                continue
            data = json.loads(fpath.read_text(encoding="utf-8"))
            for item in data.get("anomalies", []):
                pr = item.get("prediction_result", {})
                for ev_id in item.get("supporting_evidence_ids", []):
                    if ev_id in self._records:
                        continue
                    self.register(
                        ev_id,
                        source_table=str(item.get("original_source_table", "")),
                        source_record_id=str(item.get("original_source_record_id", "")),
                        asset_id=str(item.get("asset_id", "")),
                        evidence_date=str(item.get("evidence_date", "")),
                        verification_status="SIMULATED",
                        dataset_original_status="SYNTHETIC TELEMETRY OBSERVATION",
                        summary=str(item.get("explanation", "")),
                        payload=pr,
                    )
                    added += 1
        return added

    def save(self, filepath: Optional[Path | str] = None) -> Path:
        """Persist the registry to outputs/evidence_reports/evidence_registry.json."""
        if filepath is None:
            filepath = get_project_paths()["evidence_reports"] / "evidence_registry.json"
        path = Path(filepath)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8") as fh:
            json.dump(
                {
                    "schema_version": "1.0.0",
                    "data_disclaimer": (
                        "All source records originate from synthetic prototype CSVs; "
                        "no real utility-verified field records are present."
                    ),
                    "record_count": len(self._records),
                    "records": self._records,
                },
                fh,
                indent=2,
            )
        return path

    @classmethod
    def load(cls, filepath: Optional[Path | str] = None) -> "EvidenceRegistry":
        """Load a previously saved registry JSON file."""
        if filepath is None:
            filepath = get_project_paths()["evidence_reports"] / "evidence_registry.json"
        path = Path(filepath)
        if not path.exists():
            raise FileNotFoundError(f"Evidence registry not found at '{path}'.")
        with path.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
        return cls(records=data.get("records", {}))

    @classmethod
    def build_from_datasets(cls, data_dir: Optional[Path | str] = None) -> "EvidenceRegistry":
        """Index original source records across the Kurnool prototype CSV tables."""
        registry = cls()

        # 1. Official prototype Evidence.csv rows (keep Scenario_F12 flagged)
        ev_df = load_evidence_table(data_dir)
        for _, row in ev_df.iterrows():
            raw_status = str(row.get("verification_status", ""))
            canonical = normalize_verification_status(raw_status)
            registry.register(
                str(row["evidence_id"]),
                source_table=str(row["source_table"]),
                source_record_id=str(row["source_record_id"]),
                asset_id=str(row["asset_id"]),
                evidence_date=safe_iso(row.get("recorded_at_ist")),
                verification_status=canonical,
                dataset_original_status=raw_status,
                summary=str(row.get("evidence_summary", "")),
                is_scenario_fixture=bool(row.get("is_scenario_fixture", False)),
                payload={
                    "related_event_or_case": safe_iso(row.get("related_event_or_case")),
                    "last_verified_at_ist": safe_iso(row.get("last_verified_at_ist")),
                },
            )

        # 2. Load_Alerts.csv
        la_df = load_load_alerts(data_dir)
        for _, row in la_df.iterrows():
            aid = str(row["alert_id"])
            registry.register(
                f"EV-LA-{aid}",
                source_table="Load_Alerts.csv",
                source_record_id=aid,
                asset_id=str(row["transformer_id"]),
                evidence_date=safe_iso(row["observed_at_ist"]),
                verification_status="SIMULATED",
                dataset_original_status=str(row.get("data_status", "SYNTHETIC")),
                summary=(
                    f"Historical simulated {row['risk_label']} load alert: "
                    f"{row['utilisation_pct']:.2f}% utilisation on {row['transformer_id']}"
                ),
                payload={
                    "feeder_id": str(row["feeder_id"]),
                    "utilisation_pct": float(row["utilisation_pct"]),
                    "risk_label": str(row["risk_label"]),
                    "interpretation": str(row.get("interpretation", "")),
                },
            )

        # 3. Maintenance.csv
        mn_df = load_maintenance(data_dir)
        for _, row in mn_df.iterrows():
            mid = str(row["maintenance_id"])
            registry.register(
                f"EV-{mid}",
                source_table="Maintenance.csv",
                source_record_id=mid,
                asset_id=str(row["transformer_no"]),
                evidence_date=safe_iso(row["scheduled_or_actual_date"]),
                verification_status="SIMULATED",
                dataset_original_status=str(row.get("data_status", "SYNTHETIC")),
                summary=(
                    f"{row['maintenance_type']} ({row['maintenance_status']}): "
                    f"{row['findings']}"
                ),
                payload={
                    "substation_no": str(row.get("substation_no", "")),
                    "feeder_no": str(row["feeder_no"]),
                    "maintenance_type": str(row["maintenance_type"]),
                    "maintenance_status": str(row["maintenance_status"]),
                    "findings": str(row["findings"]),
                },
            )

        # 4. Field_Inspection_Records.csv
        ins_df = load_field_inspections(data_dir)
        for _, row in ins_df.iterrows():
            iid = str(row["inspection_id"])
            sup_status = str(row.get("supervisor_approval_status", ""))
            insp_status = str(row.get("inspection_status", ""))
            canonical = "UNVERIFIED" if ("unverified" in insp_status.lower() or "pending" in sup_status.lower()) else "SIMULATED"
            registry.register(
                f"EV-{iid}",
                source_table="Field_Inspection_Records.csv",
                source_record_id=iid,
                asset_id=str(row["asset_id"]),
                evidence_date=safe_iso(row["recorded_at_ist"]),
                verification_status=canonical,
                dataset_original_status=f"{insp_status} | Supervisor: {sup_status} | {row.get('data_status', 'SYNTHETIC')}",
                summary=f"{insp_status}: {row['finding']}",
                payload={
                    "source_event_id": str(row["source_event_id"]),
                    "feeder_id": str(row["feeder_id"]),
                    "area": str(row.get("area", "")),
                    "staff_id": str(row.get("staff_id", "")),
                    "staff_level": int(row["staff_level"]) if pd.notna(row.get("staff_level")) else None,
                    "reported_at_ist": safe_iso(row["reported_at_ist"]),
                    "linked_evidence_id": str(row.get("evidence_id", "")),
                    "supervisor_approval_status": sup_status,
                },
            )

        # 5. Outages_Faults.csv
        of_df = load_outages_faults(data_dir)
        for _, row in of_df.iterrows():
            eid = str(row["event_id"])
            rcs = str(row["root_cause_status"])
            canonical = "SIMULATED" if rcs == "Confirmed" else "UNVERIFIED"
            registry.register(
                f"EV-{eid}",
                source_table="Outages_Faults.csv",
                source_record_id=eid,
                asset_id=str(row["transformer_no"]),
                evidence_date=safe_iso(row["event_date"]),
                verification_status=canonical,
                dataset_original_status=f"root_cause={rcs} | {row.get('data_status', 'SYNTHETIC')}",
                summary=(
                    f"{row['event_type']} (root_cause={rcs}, "
                    f"restoration={row['restoration_status']}) on {row['transformer_no']}"
                ),
                payload={
                    "area": str(row["area"]),
                    "substation_no": str(row["substation_no"]),
                    "feeder_no": str(row["feeder_no"]),
                    "event_type": str(row["event_type"]),
                    "weather_condition": str(row["weather_condition"]),
                    "consumers_affected": int(row["consumers_affected"]) if pd.notna(row["consumers_affected"]) else None,
                    "duration_minutes": float(row["duration_minutes"]) if pd.notna(row["duration_minutes"]) else None,
                    "root_cause_status": rcs,
                    "restoration_status": str(row["restoration_status"]),
                },
            )

        # 6. Complaints_500.csv (consumer PII masked)
        cmp_df = load_complaints(data_dir)
        for _, row in cmp_df.iterrows():
            cid = str(row["complaint_id"])
            registry.register(
                f"EV-{cid}",
                source_table="Complaints_500.csv",
                source_record_id=cid,
                asset_id=str(row["transformer_no"]),
                evidence_date=safe_iso(row["complaint_date"]),
                verification_status="UNVERIFIED",
                dataset_original_status=str(row.get("data_status", "SYNTHETIC")),
                summary=(
                    f"{row['complaint_category']} (severity={row['severity_reported']}, "
                    f"status={row['status']}) in {row['area']}"
                ),
                payload={
                    "feeder_no": str(row["feeder_no"]),
                    "area": str(row["area"]),
                    "complaint_category": str(row["complaint_category"]),
                    "severity_reported": str(row["severity_reported"]),
                    "status": str(row["status"]),
                    "linked_event_id": safe_iso(row.get("linked_event_id")),
                    "pii_note": "Customer name, meter number, and phone omitted for privacy (POL06).",
                },
            )

        # 7. Transformers.csv metadata
        tr_df = load_transformers_metadata(data_dir)
        for _, row in tr_df.iterrows():
            tid = str(row["transformer_id"])
            registry.register(
                f"EV-TRF-{tid}",
                source_table="Transformers.csv",
                source_record_id=tid,
                asset_id=tid,
                evidence_date="2026-12-22",
                verification_status="SIMULATED",
                dataset_original_status="SYNTHETIC ASSET REGISTRY",
                summary=(
                    f"Transformer {tid}: {row['rated_capacity_kva']:.0f} kVA, "
                    f"installed {int(row['installation_year'])}, condition={row['asset_condition']}"
                ),
                payload=row.to_dict(),
            )

        # 8. Latest DT_Telemetry_Daily snapshots (all 24 transformers)
        dt_df = load_dt_telemetry_daily(data_dir)
        latest_dt = dt_df.sort_values("date").groupby("transformer_id").tail(1)
        for _, row in latest_dt.iterrows():
            tid = str(row["transformer_id"])
            date_str = row["date"].strftime("%Y-%m-%d")
            registry.register(
                f"EV-DT-{tid}-{date_str}",
                source_table="DT_Telemetry_Daily.csv",
                source_record_id=f"{tid}|{date_str}",
                asset_id=tid,
                evidence_date=date_str,
                verification_status="SIMULATED",
                dataset_original_status=str(row.get("data_status", "SYNTHETIC")),
                summary=(
                    f"Daily simulated peak {row['peak_kva']:.2f} kVA "
                    f"({row['peak_utilisation_pct']:.2f}% of {row['rated_capacity_kva']:.0f} kVA)"
                ),
                payload={
                    "peak_kw": float(row["peak_kw"]),
                    "peak_kva": float(row["peak_kva"]),
                    "assumed_power_factor": float(row["assumed_power_factor"]),
                    "rated_capacity_kva": float(row["rated_capacity_kva"]),
                    "peak_utilisation_pct": float(row["peak_utilisation_pct"]),
                    "temperature_c": float(row["temperature_c"]),
                    "risk_label": str(row["risk_label"]),
                },
            )

        # 9. Latest Feeder_Load_Hourly snapshots (all 8 feeders)
        fl_df = load_feeder_hourly(data_dir)
        latest_fl = fl_df.sort_values("timestamp_ist").groupby("feeder_id").tail(1)
        for _, row in latest_fl.iterrows():
            fid = str(row["feeder_id"])
            ts_str = row["timestamp_ist"].strftime("%Y%m%dT%H%M")
            registry.register(
                f"EV-FL-{fid}-{ts_str}",
                source_table="Feeder_Load_Hourly.csv",
                source_record_id=f"{fid}|{row['timestamp_ist'].isoformat()}",
                asset_id=fid,
                evidence_date=safe_iso(row["timestamp_ist"]),
                verification_status="SIMULATED",
                dataset_original_status=str(row.get("data_status", "SYNTHETIC")),
                summary=(
                    f"Hourly simulated feeder load {row['load_kva']:.2f} kVA "
                    f"({row['utilisation_pct']:.2f}% of {row['rated_capacity_kva']:.0f} kVA)"
                ),
                payload={
                    "load_kw": float(row["load_kw"]),
                    "load_kva": float(row["load_kva"]),
                    "assumed_power_factor": float(row["assumed_power_factor"]),
                    "rated_capacity_kva": float(row["rated_capacity_kva"]),
                    "utilisation_pct": float(row["utilisation_pct"]),
                    "temperature_c": float(row["temperature_c"]),
                    "rainfall_mm": float(row["rainfall_mm"]),
                },
            )

        return registry
