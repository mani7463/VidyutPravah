"""Idempotent CSV loader importing the Kurnool synthetic dataset into SQLite.

Per README.txt:
- Scenario_F12_* rows are loaded into isolated scenario_f12_* tables and NEVER
  mixed into baseline totals or ML training datasets.
- DT_Telemetry_Daily.csv is kept distinct from Transformer_Load_Daily.csv.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import pandas as pd

from app.config import PROJECT_ROOT
from app.database.connection import get_db

logger = logging.getLogger(__name__)

DEFAULT_KURNOOL_DIR = PROJECT_ROOT / "data" / "kurnool"


def _read_csv(path: Path) -> pd.DataFrame:
    return pd.read_csv(path, dtype=str, keep_default_na=False)


def _to_float(val: str, default: float | None = 0.0) -> float | None:
    s = (val or "").strip()
    if s == "":
        return default
    return float(s)


def _to_int(val: str, default: int | None = 0) -> int | None:
    s = (val or "").strip()
    if s == "":
        return default
    return int(float(s))


def load_kurnool_dataset(
    data_dir: Path | None = None,
    db_path: str | None = None,
    force: bool = False,
) -> dict[str, int]:
    """Load all Kurnool CSV tables idempotently into SQLite."""
    base = data_dir or DEFAULT_KURNOOL_DIR
    if not base.exists():
        logger.warning("Kurnool data dir not found at %s; skipping load.", base)
        return {"skipped": 1}

    with get_db(db_path) as conn:
        existing = conn.execute("SELECT COUNT(*) AS cnt FROM feeders").fetchone()["cnt"]
        if existing > 0 and not force:
            return {"skipped": 1}

        counts: dict[str, int] = {}

        # Substations
        df = _read_csv(base / "Substations.csv")
        conn.executemany(
            """INSERT OR REPLACE INTO substations VALUES (?,?,?,?,?,?,?,?)""",
            [
                (
                    r["substation_id"], r["substation_name"], r["district"],
                    r["supply_level"], _to_int(r["feeder_count"]),
                    _to_int(r["transformer_count"]), _to_int(r["sample_consumers"]),
                    r["data_status"],
                )
                for _, r in df.iterrows()
            ],
        )
        counts["substations"] = len(df)

        # Feeders
        df = _read_csv(base / "Feeders.csv")
        conn.executemany(
            """INSERT OR REPLACE INTO feeders VALUES (?,?,?,?,?,?)""",
            [
                (
                    r["feeder_no"], r["substation_no"], _to_float(r["rated_capacity_kva"]),
                    _to_float(r["operating_limit_pct"]), r["network_status"], r["note"],
                )
                for _, r in df.iterrows()
            ],
        )
        counts["feeders"] = len(df)

        # Transformers
        df = _read_csv(base / "Transformers.csv")
        conn.executemany(
            """INSERT OR REPLACE INTO transformers VALUES (?,?,?,?,?,?,?)""",
            [
                (
                    r["transformer_id"], r["substation_id"], r["feeder_id"],
                    _to_float(r["rated_capacity_kva"]), _to_int(r["installation_year"]),
                    r["asset_condition"], r["network_status"],
                )
                for _, r in df.iterrows()
            ],
        )
        counts["transformers"] = len(df)

        # Consumers (400 records; masked at API/agent boundary!)
        df = _read_csv(base / "Consumers_400.csv")
        conn.executemany(
            """INSERT OR REPLACE INTO consumers VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            [
                (
                    r["customer_id"], r["customer_name"], r["meter_no"], r["phone_number"],
                    r["area"], r["substation_no"], r["transformer_no"], r["feeder_no"],
                    r["consumer_category"], r["tariff_category"], r["connection_phase"],
                    _to_float(r["sanctioned_load_kw"]), r["data_status"],
                )
                for _, r in df.iterrows()
            ],
        )
        counts["consumers"] = len(df)

        # Feeder_Load_Hourly (35,136 rows)
        df = _read_csv(base / "Feeder_Load_Hourly.csv")
        conn.executemany(
            """INSERT OR REPLACE INTO feeder_load_hourly VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            [
                (
                    r["timestamp_ist"], r["date"], _to_int(r["hour_ist"]),
                    _to_int(r["day_of_week_0mon"]), r["feeder_id"], r["substation_id"],
                    _to_float(r["load_kw"]), _to_float(r["load_kva"]),
                    _to_float(r["assumed_power_factor"]), _to_float(r["rated_capacity_kva"]),
                    _to_float(r["utilisation_pct"]), _to_float(r["temperature_c"]),
                    _to_float(r["rainfall_mm"]), r["holiday_event"] or None,
                    r["data_status"],
                )
                for r in df.to_dict("records")
            ],
        )
        counts["feeder_load_hourly"] = len(df)

        # DT_Telemetry_Daily (4,392 rows)
        df = _read_csv(base / "DT_Telemetry_Daily.csv")
        conn.executemany(
            """INSERT OR REPLACE INTO dt_telemetry_daily VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            [
                (
                    r["date"], r["transformer_id"], r["feeder_id"],
                    _to_float(r["rated_capacity_kva"]), _to_float(r["assumed_power_factor"]),
                    _to_float(r["energy_kwh"]), _to_float(r["peak_kw"]),
                    _to_float(r["peak_kva"]), _to_float(r["peak_utilisation_pct"]),
                    _to_int(r["peak_hour_ist"]), _to_float(r["temperature_c"]),
                    r["risk_label"], r["data_status"],
                )
                for r in df.to_dict("records")
            ],
        )
        counts["dt_telemetry_daily"] = len(df)

        # Daily_Usage_90D (73,200 rows; used strictly for meter anomaly investigation)
        df = _read_csv(base / "Daily_Usage_90D.csv")
        conn.executemany(
            """INSERT OR REPLACE INTO consumer_daily_usage VALUES (?,?,?,?,?,?,?,?,?)""",
            [
                (
                    r["reading_date"], r["meter_no"], r["customer_id"], r["area"],
                    r["transformer_no"], r["feeder_no"],
                    _to_float(r["daily_energy_kwh"]), _to_float(r["estimated_peak_demand_kw"]),
                    r["reading_type"],
                )
                for r in df.to_dict("records")
            ],
        )
        counts["consumer_daily_usage"] = len(df)

        # Weather_Daily
        df = _read_csv(base / "Weather_Daily.csv")
        conn.executemany(
            """INSERT OR REPLACE INTO weather_daily VALUES (?,?,?,?,?,?,?)""",
            [
                (
                    r["date"], r["area"], _to_float(r["temperature_c"]),
                    _to_float(r["rainfall_mm"]), _to_float(r["wind_speed_kmph"]),
                    r["lightning_reported"], r["weather_source"],
                )
                for r in df.to_dict("records")
            ],
        )
        counts["weather_daily"] = len(df)

        # Load_Alerts
        df = _read_csv(base / "Load_Alerts.csv")
        conn.executemany(
            """INSERT OR REPLACE INTO load_alerts VALUES (?,?,?,?,?,?,?,?)""",
            [
                (
                    r["alert_id"], r["observed_at_ist"], r["transformer_id"],
                    r["feeder_id"], _to_float(r["utilisation_pct"]), r["risk_label"],
                    r["interpretation"], r["data_status"],
                )
                for _, r in df.iterrows()
            ],
        )
        counts["load_alerts"] = len(df)

        # Complaints_500 joined with Complaint_Review
        cmp_df = _read_csv(base / "Complaints_500.csv")
        rev_df = _read_csv(base / "Complaint_Review.csv")
        rev_map: dict[str, dict[str, Any]] = {
            r["complaint_id"]: r for r in rev_df.to_dict("records")
        }
        conn.executemany(
            """INSERT OR REPLACE INTO kurnool_complaints VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            [
                (
                    r["complaint_id"], r["complaint_date"], r["customer_id"],
                    r["meter_no"], r["area"], r["transformer_no"], r["feeder_no"],
                    r["complaint_category"], r["language"], r["complaint_text"],
                    r["landmark"] or None, r["severity_reported"], r["status"],
                    r["linked_event_id"] or None, r["data_status"],
                    1 if str(rev_map.get(r["complaint_id"], {}).get("consumer_mapping_matches", "")).lower() == "true" else 0,
                    rev_map.get(r["complaint_id"], {}).get("event_mapping_status") or None,
                    rev_map.get(r["complaint_id"], {}).get("text_script") or None,
                    rev_map.get(r["complaint_id"], {}).get("cluster_status") or None,
                    rev_map.get(r["complaint_id"], {}).get("verification_rule") or None,
                )
                for r in cmp_df.to_dict("records")
            ],
        )
        counts["kurnool_complaints"] = len(cmp_df)

        # Outages_Faults
        df = _read_csv(base / "Outages_Faults.csv")
        conn.executemany(
            """INSERT OR REPLACE INTO outage_events VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            [
                (
                    r["event_id"], r["event_date"], r["area"], r["substation_no"],
                    r["transformer_no"], r["feeder_no"], r["event_type"],
                    r["weather_condition"] or None, _to_int(r["consumers_affected"]),
                    _to_float(r["duration_minutes"], None), r["root_cause_status"],
                    r["restoration_status"], r["data_status"],
                )
                for _, r in df.iterrows()
            ],
        )
        counts["outage_events"] = len(df)

        # Maintenance
        df = _read_csv(base / "Maintenance.csv")
        conn.executemany(
            """INSERT OR REPLACE INTO maintenance_records VALUES (?,?,?,?,?,?,?,?,?)""",
            [
                (
                    r["maintenance_id"], r["scheduled_or_actual_date"], r["substation_no"],
                    r["transformer_no"], r["feeder_no"], r["maintenance_type"],
                    r["maintenance_status"], r["findings"] or None, r["data_status"],
                )
                for _, r in df.iterrows()
            ],
        )
        counts["maintenance_records"] = len(df)

        # Staff merged with Crew_Skills, Roster_Current, and Staff_Area_Assignments
        staff_df = _read_csv(base / "Staff.csv")
        skills_map = {r["staff_id"]: r for r in _read_csv(base / "Crew_Skills.csv").to_dict("records")}
        roster_map = {r["staff_id"]: r for r in _read_csv(base / "Roster_Current.csv").to_dict("records")}
        assign_map = {r["staff_id"]: r for r in _read_csv(base / "Staff_Area_Assignments.csv").to_dict("records")}
        conn.executemany(
            """INSERT OR REPLACE INTO staff_members VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            [
                (
                    r["staff_id"], r["staff_name"], r["staff_role"], r["phone_number"],
                    r["home_substation_id"], r["primary_feeder_id"], r["employment_status"],
                    r["default_shift"], _to_int(r["qualification_level"], 1),
                    r["qualification_category"],
                    skills_map.get(r["staff_id"], {}).get("experience_years_band"),
                    skills_map.get(r["staff_id"], {}).get("scope"),
                    skills_map.get(r["staff_id"], {}).get("line_transformer_skill"),
                    skills_map.get(r["staff_id"], {}).get("voltage_authorisation_status"),
                    skills_map.get(r["staff_id"], {}).get("safety_training_status"),
                    skills_map.get(r["staff_id"], {}).get("restriction"),
                    roster_map.get(r["staff_id"], {}).get("availability_status", "Unknown"),
                    roster_map.get(r["staff_id"], {}).get("shift_start_ist"),
                    roster_map.get(r["staff_id"], {}).get("shift_end_ist"),
                    roster_map.get(r["staff_id"], {}).get("roster_date"),
                    assign_map.get(r["staff_id"], {}).get("replacement_staff_id"),
                    assign_map.get(r["staff_id"], {}).get("coverage_type"),
                    assign_map.get(r["staff_id"], {}).get("assigned_area"),
                    assign_map.get(r["staff_id"], {}).get("assigned_transformer_ids"),
                    r["mapped_area_labels"], r["data_status"],
                )
                for _, r in staff_df.iterrows()
            ],
        )
        counts["staff_members"] = len(staff_df)

        # Field_Inspection_Records (exact headers: source_event_id, asset_id, finding, supervisor_approval_status)
        fi_df = _read_csv(base / "Field_Inspection_Records.csv")
        conn.executemany(
            """INSERT OR REPLACE INTO field_inspections VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            [
                (
                    r["inspection_id"],
                    r["source_event_id"] or None,
                    r["asset_id"],
                    r["feeder_id"],
                    r["area"],
                    r["staff_id"],
                    _to_int(r["staff_level"], 1),
                    r["reported_at_ist"] or None,
                    r["recorded_at_ist"] or None,
                    r["inspection_status"],
                    r["finding"],
                    r["supervisor_approval_status"],
                    r["evidence_id"] or None,
                    r["data_status"],
                )
                for r in fi_df.to_dict("records")
            ],
        )
        counts["field_inspections"] = len(fi_df)

        # Evidence
        ev_df = _read_csv(base / "Evidence.csv")
        conn.executemany(
            """INSERT OR REPLACE INTO evidence_records VALUES (?,?,?,?,?,?,?,?,?)""",
            [
                (
                    r["evidence_id"], r["source_table"], r["source_record_id"],
                    r["related_event_or_case"] or None, r["asset_id"],
                    r["recorded_at_ist"] or None, r["last_verified_at_ist"] or None,
                    r["verification_status"], r["evidence_summary"],
                )
                for r in ev_df.to_dict("records")
            ],
        )
        counts["evidence_records"] = len(ev_df)

        # Policy rules (G01-G11 + POL01-POL07 stored as structured rules — NOT vector RAG)
        guide_df = _read_csv(base / "Staff_Inspection_Guidance.csv")
        conn.executemany(
            """INSERT OR REPLACE INTO policy_rules VALUES (?,?,?,?,?,?,?,?,?)""",
            [
                (
                    r["rule_id"], "staff_guidance", r["task_type"],
                    r["permitted_recommendation"], _to_int(r["minimum_level"], 1),
                    r["safety_gate"], "Staff_Inspection_Guidance.csv", 1,
                    "MOCK NOT OFFICIAL",
                )
                for _, r in guide_df.iterrows()
            ],
        )
        pol_df = _read_csv(base / "Mock_RAG_Rules.csv")
        conn.executemany(
            """INSERT OR REPLACE INTO policy_rules VALUES (?,?,?,?,?,?,?,?,?)""",
            [
                (
                    r["rule_id"], "policy_rule", r["topic"],
                    r["mock_policy_text"], None,
                    "Human approval required" if str(r["approval_required"]).lower() == "true" else "",
                    r["source_reference"],
                    1 if str(r["approval_required"]).lower() == "true" else 0,
                    r["verification_status"],
                )
                for _, r in pol_df.iterrows()
            ],
        )
        counts["policy_rules"] = len(guide_df) + len(pol_df)

        # Isolated Scenario F-12 fixtures
        s_meta = _read_csv(base / "Scenario_F12.csv")
        conn.executemany(
            """INSERT OR REPLACE INTO scenario_f12_meta VALUES (?,?,?,?,?,?,?,?,?,?)""",
            [
                (
                    r["scenario_id"], r["feeder_id"], _to_int(r["consumer_population"]),
                    _to_int(r["transformer_count"]), _to_float(r["usual_peak_pct"]),
                    _to_float(r["forecast_peak_pct"]), r["forecast_at_ist"],
                    r["risk_label"], r["status"], r["data_status"],
                )
                for _, r in s_meta.iterrows()
            ],
        )
        s_assets = _read_csv(base / "Scenario_F12_Assets.csv")
        conn.executemany(
            """INSERT OR REPLACE INTO scenario_f12_assets VALUES (?,?,?,?,?,?,?)""",
            [
                (
                    r["scenario_id"], r["transformer_id"], r["feeder_id"],
                    r["area"], _to_int(r["served_consumers"]),
                    _to_int(r["repeated_high_load_alerts"]), r["data_status"],
                )
                for _, r in s_assets.iterrows()
            ],
        )
        s_cmp = _read_csv(base / "Scenario_F12_Complaints.csv")
        conn.executemany(
            """INSERT OR REPLACE INTO scenario_f12_complaints VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            [
                (
                    r["complaint_id"], r["scenario_id"], r["masked_service_id"],
                    r["village"], r["transformer_id"], r["feeder_id"],
                    r["reported_at_ist"], r["landmark"], r["language"],
                    r["complaint_text"], r["category"], r["verification_status"],
                    r["expected_candidate_group"], r["data_status"],
                )
                for _, r in s_cmp.iterrows()
            ],
        )
        s_ev = _read_csv(base / "Scenario_F12_Evidence.csv")
        conn.executemany(
            """INSERT OR REPLACE INTO scenario_f12_evidence VALUES (?,?,?,?,?,?,?,?)""",
            [
                (
                    r["evidence_id"], r["scenario_id"], r["source_type"],
                    r["asset_id"], r["recorded_at_ist"], r["evidence_summary"],
                    r["verification_status"], r["expected_handling"],
                )
                for _, r in s_ev.iterrows()
            ],
        )
        counts["scenario_f12_complaints"] = len(s_cmp)
        counts["scenario_f12_evidence"] = len(s_ev)

    logger.info("Loaded Kurnool PS03 dataset: %s", counts)
    return counts


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    from migrations.migrate import run_migrations

    run_migrations()
    print(load_kurnool_dataset(force=True))
