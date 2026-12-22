"""Idempotent PostgreSQL seeder for `D:\\VidyutPravah\\correct datasets\\`.

Loads ALL 15 canonical CSVs into isolated Main schemas (`raw`, `core`, `demo`):
- Hashes passwords with scrypt (never stores raw/blank plaintext passwords!)
- Streams 112,448 rows from `telemetry.csv` efficiently using bulk insert batches
- Keeps `scenarios_rules_tests.csv` (incl. F-12) strictly in schema `demo`
- Masks phone numbers in `tasks` and shared views
"""

from __future__ import annotations

import csv
from datetime import date, datetime, timezone
from pathlib import Path
import sys
import uuid
from typing import Any, Dict, List, Optional

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import text  # noqa: E402
from sqlalchemy.dialects.postgresql import insert as pg_insert  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.database.connection import Base, SessionLocal, engine  # noqa: E402
from app.database import models  # noqa: F401, E402
from app.utils.auth import hash_password  # noqa: E402
from app.utils.logging import mask_name, mask_phone  # noqa: E402


def _clean(val: Optional[str]) -> Optional[str]:
    if val is None:
        return None
    s = val.strip()
    return s if s != "" else None


def _to_int(val: Optional[str]) -> Optional[int]:
    s = _clean(val)
    if s is None:
        return None
    try:
        return int(float(s))
    except ValueError:
        return None


def _to_float(val: Optional[str]) -> Optional[float]:
    s = _clean(val)
    if s is None:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _to_date(val: Optional[str]) -> Optional[date]:
    s = _clean(val)
    if s is None:
        return None
    try:
        return date.fromisoformat(s[:10])
    except ValueError:
        return None


def _to_dt(val: Optional[str]) -> Optional[datetime]:
    s = _clean(val)
    if s is None:
        return None
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return None


def _read_csv(path: Path) -> List[Dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def _ensure_schemas_and_tables() -> None:
    with engine.begin() as conn:
        for schema in ("raw", "core", "ai", "rag", "demo"):
            conn.execute(text(f"CREATE SCHEMA IF NOT EXISTS {schema}"))
    Base.metadata.create_all(bind=engine, checkfirst=True)


def seed_all(dataset_dir: Path) -> Dict[str, int]:
    settings = get_settings()
    if not dataset_dir.exists():
        raise FileNotFoundError(f"Dataset directory not found: {dataset_dir}")

    print(f"[seed] Initializing Main schemas (raw/core/demo) on {engine.url.render_as_string(hide_password=True)}")
    _ensure_schemas_and_tables()

    # Pre-compute salted scrypt hashes ONCE per role class so 400 consumer rows seed in <0.5s
    consumer_pw_hash = hash_password(settings.default_consumer_password)
    employee_pw_hash = hash_password(settings.default_employee_password)
    admin_pw_hash = hash_password(settings.default_admin_password)

    counts: Dict[str, int] = {}

    with SessionLocal() as db:
        # 1. Substations
        rows = _read_csv(dataset_dir / "substations.csv")
        for r in rows:
            stmt = pg_insert(models.Substation).values(
                substation_id=r["substation_id"],
                substation_area=r["substation_area"],
                latitude=_to_float(r.get("latitude")),
                longitude=_to_float(r.get("longitude")),
                active_feeders=_to_int(r.get("active_feeders")),
                active_transformers=_to_int(r.get("active_transformers")),
                consumer_count=_to_int(r.get("consumer_count")),
                supply_voltage=_clean(r.get("supply_voltage")),
                status=_clean(r.get("status")) or "ACTIVE",
                data_status=_clean(r.get("data_status")),
            ).on_conflict_do_nothing(index_elements=["substation_id"])
            db.execute(stmt)
        db.commit()
        counts["substations"] = len(rows)

        # 2. Feeders
        rows = _read_csv(dataset_dir / "feeders.csv")
        for r in rows:
            stmt = pg_insert(models.Feeder).values(
                feeder_id=r["feeder_id"],
                feeder_name=r["feeder_name"],
                substation_id=r["substation_id"],
                rated_capacity_kva=_to_float(r.get("rated_capacity_kva")) or 0.0,
                nominal_voltage_kv=_to_float(r.get("nominal_voltage_kv")),
                baseline_consumer_count=_to_int(r.get("baseline_consumer_count")),
                assumed_power_factor=settings.assumed_power_factor,
                status=_clean(r.get("status")) or "ACTIVE",
                data_status=_clean(r.get("data_status")),
            ).on_conflict_do_nothing(index_elements=["feeder_id"])
            db.execute(stmt)
        db.commit()
        counts["feeders"] = len(rows)

        # 3. Transformers
        rows = _read_csv(dataset_dir / "transformers.csv")
        for r in rows:
            stmt = pg_insert(models.Transformer).values(
                transformer_id=r["transformer_id"],
                substation_id=r["substation_id"],
                primary_feeder_id=r["primary_feeder_id"],
                latitude=_to_float(r.get("latitude")),
                longitude=_to_float(r.get("longitude")),
                rated_capacity_kva=_to_float(r.get("rated_capacity_kva")) or 0.0,
                secondary_voltage_kv=_to_float(r.get("secondary_voltage_kv")),
                consumer_count=_to_int(r.get("consumer_count")),
                installation_year=_to_int(r.get("installation_year")),
                status=_clean(r.get("status")) or "ACTIVE",
                data_status=_clean(r.get("data_status")),
            ).on_conflict_do_nothing(index_elements=["transformer_id"])
            db.execute(stmt)
        db.commit()
        counts["transformers"] = len(rows)

        # 4. Feeder-Transformer Links
        rows = _read_csv(dataset_dir / "feeder_transformer_links.csv")
        for r in rows:
            stmt = pg_insert(models.FeederTransformerLink).values(
                transformer_id=r["transformer_id"],
                feeder_id=r["feeder_id"],
                substation_id=_clean(r.get("substation_id")),
                link_type=_clean(r.get("link_type")) or "PRIMARY",
                is_active=(_clean(r.get("is_active")) or "YES").upper() in {"YES", "TRUE", "1"},
                approval_status=_clean(r.get("approval_status")),
            ).on_conflict_do_nothing(constraint="uq_ft_link")
            db.execute(stmt)
        db.commit()
        counts["feeder_transformer_links"] = len(rows)

        # 5. Network connections & contingency assessments (from network_assets.csv)
        rows = _read_csv(dataset_dir / "network_assets.csv")
        conn_count = 0
        cont_count = 0
        for r in rows:
            rtype = _clean(r.get("record_type"))
            if rtype == "network_connection":
                db.execute(
                    pg_insert(models.NetworkConnection).values(
                        source_record_id=_clean(r.get("source_record_id")),
                        from_asset_id=_clean(r.get("from_asset_id")),
                        to_asset_id=_clean(r.get("to_asset_id")),
                        connection_type=_clean(r.get("connection_type")),
                        normally_open_status=_clean(r.get("normally_open_status")),
                        approved_transfer=_clean(r.get("approved_transfer")),
                        maximum_transfer_capacity_kva=_to_float(r.get("maximum_transfer_capacity_kva")),
                        data_status=_clean(r.get("data_status")),
                    ).on_conflict_do_nothing(index_elements=["source_record_id"])
                )
                conn_count += 1
            elif rtype == "contingency_assessment":
                db.execute(
                    pg_insert(models.ContingencyAssessment).values(
                        source_record_id=_clean(r.get("source_record_id")),
                        failed_asset_id=_clean(r.get("failed_asset_id")),
                        alternative_asset_id=_clean(r.get("alternative_asset_id")),
                        current_load_kva=_to_float(r.get("current_load_kva")),
                        spare_capacity_kva=_to_float(r.get("spare_capacity_kva")),
                        proposed_transfer_kva=_to_float(r.get("proposed_transfer_kva")),
                        topology_check=_clean(r.get("topology_check")),
                        protection_check=_clean(r.get("protection_check")),
                        assessment_result=_clean(r.get("assessment_result")),
                        engineer_approval_status=_clean(r.get("engineer_approval_status")),
                    ).on_conflict_do_nothing(index_elements=["source_record_id"])
                )
                cont_count += 1
        db.commit()
        counts["network_connections"] = conn_count
        counts["contingency_assessments"] = cont_count

        # 6. Administrators (single admin credential, hashed!)
        rows = _read_csv(dataset_dir / "administrators.csv")
        for r in rows:
            db.execute(
                pg_insert(models.Administrator).values(
                    admin_id=r["admin_id"],
                    name=r["name"],
                    email="admin@vidyutpravah.in",
                    phone=_clean(r.get("phone")),
                    password_hash=admin_pw_hash,
                    role=_clean(r.get("role")) or "ADMIN",
                    account_status="ACTIVE",
                    data_status=_clean(r.get("data_status")),
                ).on_conflict_do_nothing(index_elements=["admin_id"])
            )
        db.commit()
        counts["administrators"] = len(rows)

        # 7. Employees (32 staff, hashed shared demo password)
        rows = _read_csv(dataset_dir / "employees.csv")
        for r in rows:
            db.execute(
                pg_insert(models.Employee).values(
                    employee_id=r["employee_id"],
                    name=r["name"],
                    phone=_clean(r.get("phone")),
                    substation_id=_clean(r.get("substation_id")),
                    password_hash=employee_pw_hash,
                    role=_clean(r.get("role")) or "Technician",
                    qualification_level=_clean(r.get("qualification_level")) or "L1",
                    availability_status=_clean(r.get("availability_status")) or "AVAILABLE",
                    shift=_clean(r.get("shift")),
                    data_status=_clean(r.get("data_status")),
                ).on_conflict_do_nothing(index_elements=["employee_id"])
            )
        db.commit()
        counts["employees"] = len(rows)

        # 8. Consumers (400 service numbers, hashed shared demo password, masked_name stored!)
        rows = _read_csv(dataset_dir / "consumers.csv")
        for r in rows:
            raw_name = r["name"]
            db.execute(
                pg_insert(models.Consumer).values(
                    service_number=r["service_number"],
                    name=raw_name,
                    masked_name=mask_name(raw_name),
                    mobile_number=_clean(r.get("mobile_number")),
                    latitude=_to_float(r.get("latitude")),
                    longitude=_to_float(r.get("longitude")),
                    password_hash=consumer_pw_hash,
                    substation_id=_clean(r.get("substation_id")),
                    transformer_id=_clean(r.get("transformer_id")),
                    baseline_feeder_id=_clean(r.get("baseline_feeder_id")),
                    area=_clean(r.get("area")),
                    consumer_category=_clean(r.get("consumer_category")),
                    connection_phase=_clean(r.get("connection_phase")),
                    sanctioned_load_kw=_to_float(r.get("sanctioned_load_kw")),
                    connection_status=_clean(r.get("connection_status")) or "ACTIVE",
                    data_status=_clean(r.get("data_status")),
                ).on_conflict_do_nothing(index_elements=["service_number"])
            )
        db.commit()
        counts["consumers"] = len(rows)

        # 9. Weather Calendar (1,460 rows)
        rows = _read_csv(dataset_dir / "weather_calendar.csv")
        weather_batch = [
            {
                "weather_date": _to_date(r["date"]),
                "substation_id": r["substation_id"],
                "temperature_c": _to_float(r.get("temperature_c")),
                "rainfall_mm": _to_float(r.get("rainfall_mm")),
                "local_event_flag": _to_int(r.get("local_event_flag")),
                "day_type": _clean(r.get("day_type")),
                "data_status": _clean(r.get("data_status")),
            }
            for r in rows
            if _to_date(r.get("date")) is not None
        ]
        if weather_batch:
            db.execute(
                pg_insert(models.WeatherCalendar).values(weather_batch).on_conflict_do_nothing(
                    constraint="uq_weather_ss_date"
                )
            )
        db.commit()
        counts["weather_calendar"] = len(weather_batch)

        # 10. Incidents, Complaints, Evidence & Load Alerts (354 rows)
        rows = _read_csv(dataset_dir / "incidents_complaints_evidence.csv")
        seen_events = set()
        seen_evidence = set()
        seen_alerts = set()
        for r in rows:
            evt_id = _clean(r.get("event_id"))
            if evt_id and evt_id not in seen_events:
                seen_events.add(evt_id)
                db.execute(
                    pg_insert(models.OutageEvent).values(
                        event_id=evt_id,
                        reported_at_ist=_to_dt(r.get("reported_at_ist")),
                        substation_id=_clean(r.get("substation_id")),
                        feeder_id=_clean(r.get("feeder_id")),
                        transformer_id=_clean(r.get("transformer_id")),
                        area=_clean(r.get("area")),
                        event_type=_clean(r.get("event_type")) or "UNKNOWN",
                        affected_consumer_count=_to_int(r.get("affected_consumer_count")),
                        duration_minutes=_to_int(r.get("duration_minutes")),
                        outage_confirmation=_clean(r.get("outage_confirmation")),
                        restoration_status=_clean(r.get("restoration_status")) or "UNVERIFIED",
                        verified_by_employee_id=_clean(r.get("verified_by_employee_id")),
                        last_verified_at_ist=_to_dt(r.get("last_verified_at_ist")),
                        verification_state=_clean(r.get("verification_state")),
                        field_note=_clean(r.get("field_note")),
                        data_status=_clean(r.get("data_status")),
                    ).on_conflict_do_nothing(index_elements=["event_id"])
                )
            cmp_id = _clean(r.get("complaint_id"))
            if cmp_id:
                db.execute(
                    pg_insert(models.Complaint).values(
                        complaint_id=cmp_id,
                        service_number=_clean(r.get("service_number")),
                        substation_id=_clean(r.get("substation_id")),
                        feeder_id=_clean(r.get("feeder_id")),
                        transformer_id=_clean(r.get("transformer_id")),
                        event_id=evt_id,
                        candidate_event_id=_clean(r.get("candidate_event_id")),
                        link_status=_clean(r.get("link_status")),
                        area=_clean(r.get("area")),
                        landmark=_clean(r.get("landmark")),
                        latitude=_to_float(r.get("latitude")),
                        longitude=_to_float(r.get("longitude")),
                        category=_clean(r.get("category")) or "OTHER",
                        language=_clean(r.get("language")) or "English",
                        complaint_text=_clean(r.get("complaint_text")) or "",
                        priority=_clean(r.get("priority")) or "MEDIUM",
                        status=_clean(r.get("status")) or "OPEN",
                        assigned_employee_id=_clean(r.get("verified_by_employee_id")),
                        reported_at_ist=_to_dt(r.get("reported_at_ist")) or datetime.now(timezone.utc),
                        data_status=_clean(r.get("data_status")),
                    ).on_conflict_do_nothing(index_elements=["complaint_id"])
                )
            ev_id = _clean(r.get("evidence_id"))
            if ev_id and ev_id not in seen_evidence:
                seen_evidence.add(ev_id)
                db.execute(
                    pg_insert(models.Evidence).values(
                        evidence_id=ev_id,
                        evidence_type=_clean(r.get("evidence_type")),
                        evidence_status=_clean(r.get("evidence_status")),
                        linked_asset_id=_clean(r.get("linked_asset_id")),
                        linked_event_id=_clean(r.get("linked_event_id")),
                        evidence_note=_clean(r.get("evidence_note")),
                        is_synthetic=(_clean(r.get("is_synthetic")) or "YES").upper() == "YES",
                    ).on_conflict_do_nothing(index_elements=["evidence_id"])
                )
            al_id = _clean(r.get("alert_id"))
            if al_id and al_id not in seen_alerts:
                seen_alerts.add(al_id)
                db.execute(
                    pg_insert(models.LoadAlert).values(
                        alert_id=al_id,
                        alert_type=_clean(r.get("alert_type")),
                        severity=_clean(r.get("severity")),
                        feeder_id=_clean(r.get("feeder_id")),
                        transformer_id=_clean(r.get("transformer_id")),
                        description=_clean(r.get("description")),
                        generated_at_ist=_to_dt(r.get("generated_at_ist")),
                        alert_status=_clean(r.get("alert_status")),
                        reviewed_by=_clean(r.get("reviewed_by")),
                    ).on_conflict_do_nothing(index_elements=["alert_id"])
                )
        db.commit()
        counts["outages"] = len(seen_events)
        counts["complaints"] = len(rows)
        counts["evidence"] = len(seen_evidence)
        counts["load_alerts"] = len(seen_alerts)

        # 11. Maintenance operations
        rows = _read_csv(dataset_dir / "maintenance_operations.csv")
        for r in rows:
            db.execute(
                pg_insert(models.MaintenanceOperation).values(
                    source_record_id=r["source_record_id"],
                    record_type=_clean(r.get("record_type")) or "maintenance_record",
                    maintenance_id=_clean(r.get("maintenance_id")),
                    substation_id=_clean(r.get("substation_id")),
                    transformer_id=_clean(r.get("transformer_id")),
                    feeder_id=_clean(r.get("feeder_id")),
                    start_at_ist=_to_dt(r.get("start_at_ist")),
                    end_at_ist=_to_dt(r.get("end_at_ist")),
                    coverage_area=_clean(r.get("coverage_area")),
                    maintenance_type=_clean(r.get("maintenance_type")),
                    status=_clean(r.get("status")),
                    linked_event_id=_clean(r.get("linked_event_id")),
                    assigned_employee_id=_clean(r.get("assigned_employee_id")),
                    priority=_clean(r.get("priority")),
                    verification_status=_clean(r.get("verification_status")),
                    data_status=_clean(r.get("data_status")),
                ).on_conflict_do_nothing(index_elements=["source_record_id"])
            )
        db.commit()
        counts["maintenance_operations"] = len(rows)

        # 12. Scenarios / Rules / Evaluation Test Cases -> isolated `demo` schema
        rows = _read_csv(dataset_dir / "scenarios_rules_tests.csv")
        for r in rows:
            db.execute(
                pg_insert(models.ScenarioRuleTest).values(
                    source_record_id=_clean(r.get("source_record_id")),
                    scenario_id=_clean(r.get("scenario_id")),
                    test_id=_clean(r.get("test_id")),
                    category=_clean(r.get("category")),
                    payload={k: v for k, v in r.items() if _clean(v) is not None},
                ).on_conflict_do_nothing(index_elements=["source_record_id"])
            )
        db.commit()
        counts["demo_scenarios_rules_tests"] = len(rows)

        # 13. Source catalog -> `raw.source_catalog` (idempotent by resetting only if empty)
        existing_cat = db.execute(text("SELECT COUNT(*) FROM raw.source_catalog")).scalar() or 0
        rows = _read_csv(dataset_dir / "source_catalog.csv")
        if existing_cat == 0 and rows:
            db.bulk_insert_mappings(
                models.SourceCatalog,
                [
                    {
                        "record_type": _clean(r.get("record_type")) or "note",
                        "source_id": _clean(r.get("source_id")),
                        "source_name": _clean(r.get("source_name")),
                        "url_or_reference": _clean(r.get("url_or_reference")),
                        "source_scope": _clean(r.get("source_scope")),
                        "useful_attributes": _clean(r.get("useful_attributes")),
                        "use_in_this_dataset": _clean(r.get("use_in_this_dataset")),
                        "raw_data_imported": _clean(r.get("raw_data_imported")),
                        "source_rows": _clean(r.get("source_rows")),
                    }
                    for r in rows
                ],
            )
            db.commit()
        counts["source_catalog"] = len(rows)

        # 14. Tasks (empty schema ready; loads any rows if present)
        rows = _read_csv(dataset_dir / "tasks.csv")
        for r in rows:
            tid = _clean(r.get("task_id"))
            if not tid:
                continue
            db.execute(
                pg_insert(models.Task).values(
                    task_id=tid,
                    substation_id=_clean(r.get("substation_id")),
                    issue=_clean(r.get("issue")) or "",
                    latitude=_to_float(r.get("latitude")),
                    longitude=_to_float(r.get("longitude")),
                    consumer_mobile_masked=mask_phone(r.get("consumer_mobile")),
                    status=_clean(r.get("status")) or "OPEN",
                    assigned_employee_id=_clean(r.get("assigned_employee_id")),
                    service_number=_clean(r.get("service_number")),
                    asset_id=_clean(r.get("asset_id")),
                    priority=_clean(r.get("priority")) or "MEDIUM",
                    created_at_ist=_to_dt(r.get("created_at_ist")) or datetime.now(timezone.utc),
                    approved_by=_clean(r.get("approved_by")),
                ).on_conflict_do_nothing(index_elements=["task_id"])
            )
        db.commit()
        counts["tasks"] = len(rows)

        # 15. Telemetry.csv (112,448 rows — skip if already loaded!)
        existing_fh = db.execute(text("SELECT COUNT(*) FROM core.feeder_hourly_readings")).scalar() or 0
        existing_dt = db.execute(text("SELECT COUNT(*) FROM core.transformer_daily_readings")).scalar() or 0
        fh_total = 0
        dt_total = 0
        pred_total = 0

        if existing_fh < 100000 or existing_dt < 5000:
            print("[seed] Streaming telemetry.csv (112k rows) in batches...")
            fh_buf: List[Dict[str, Any]] = []
            dt_buf: List[Dict[str, Any]] = []
            pred_buf: List[Dict[str, Any]] = []

            with (dataset_dir / "telemetry.csv").open("r", encoding="utf-8-sig", newline="") as fh:
                reader = csv.DictReader(fh)
                for r in reader:
                    rtype = r.get("record_type")
                    if rtype == "feeder_hourly_reading" and existing_fh < 100000:
                        ts = _to_dt(r.get("timestamp_ist"))
                        fid = _clean(r.get("feeder_id"))
                        if ts and fid:
                            fh_buf.append(
                                {
                                    "source_record_id": _clean(r.get("source_record_id")),
                                    "feeder_id": fid,
                                    "substation_id": _clean(r.get("substation_id")),
                                    "timestamp_ist": ts,
                                    "reading_date": _to_date(r.get("date")),
                                    "load_kw": _to_float(r.get("load_kw")),
                                    "load_kva": _to_float(r.get("load_kva")),
                                    "energy_kwh": _to_float(r.get("energy_kwh")),
                                    "assumed_power_factor": _to_float(r.get("assumed_power_factor")) or 0.92,
                                    "utilisation_pct": _to_float(r.get("utilisation_pct")),
                                    "risk_band": _clean(r.get("risk_band")),
                                    "temperature_c": _to_float(r.get("temperature_c")),
                                    "rainfall_mm": _to_float(r.get("rainfall_mm")),
                                    "local_event_flag": _to_int(r.get("local_event_flag")),
                                    "day_type": _clean(r.get("day_type")),
                                    "split": _clean(r.get("split")),
                                    "data_status": _clean(r.get("data_status")),
                                }
                            )
                            if len(fh_buf) >= 2000:
                                db.execute(
                                    pg_insert(models.FeederHourlyReading).values(fh_buf).on_conflict_do_nothing(
                                        constraint="uq_feeder_hourly_ts"
                                    )
                                )
                                db.commit()
                                fh_total += len(fh_buf)
                                fh_buf.clear()
                    elif rtype == "transformer_daily_reading" and existing_dt < 5000:
                        dt_date = _to_date(r.get("date"))
                        tid = _clean(r.get("transformer_id"))
                        if dt_date and tid and tid.startswith("KUR-"):
                            dt_buf.append(
                                {
                                    "source_record_id": _clean(r.get("source_record_id")),
                                    "transformer_id": tid,
                                    "feeder_id": _clean(r.get("feeder_id")),
                                    "substation_id": _clean(r.get("substation_id")),
                                    "reading_date": dt_date,
                                    "energy_kwh": _to_float(r.get("energy_kwh")),
                                    "peak_kw": _to_float(r.get("peak_kw")),
                                    "peak_kva": _to_float(r.get("peak_kva")),
                                    "peak_hour_ist": _clean(r.get("peak_hour_ist")),
                                    "peak_utilisation_pct": _to_float(r.get("peak_utilisation_pct")),
                                    "assumed_power_factor": _to_float(r.get("assumed_power_factor")) or 0.92,
                                    "risk_band": _clean(r.get("risk_band")),
                                    "estimated_oil_temperature_c": _to_float(r.get("estimated_oil_temperature_c")),
                                    "secondary_voltage_v": _to_float(r.get("secondary_voltage_v")),
                                    "split": _clean(r.get("split")),
                                    "data_status": _clean(r.get("data_status")),
                                }
                            )
                            if len(dt_buf) >= 2000:
                                db.execute(
                                    pg_insert(models.TransformerDailyReading).values(dt_buf).on_conflict_do_nothing(
                                        constraint="uq_dt_daily_date"
                                    )
                                )
                                db.commit()
                                dt_total += len(dt_buf)
                                dt_buf.clear()
                    elif rtype == "ml_prediction":
                        pred_buf.append(
                            {
                                "source_record_id": _clean(r.get("source_record_id")),
                                "asset_id": _clean(r.get("asset_id")),
                                "forecast_for_ist": _clean(r.get("forecast_for_ist")),
                                "model_name": _clean(r.get("model_name")),
                                "model_version": _clean(r.get("model_version")),
                                "prediction_type": _clean(r.get("prediction_type")),
                                "predicted_load_kva": _to_float(r.get("predicted_load_kva")),
                                "rated_capacity_kva": _to_float(r.get("rated_capacity_kva")),
                                "predicted_utilisation_pct": _to_float(r.get("predicted_utilisation_pct")),
                                "risk_band": _clean(r.get("risk_band")),
                                "confidence_or_uncertainty": _clean(r.get("confidence_or_uncertainty")),
                            }
                        )

            if fh_buf:
                db.execute(
                    pg_insert(models.FeederHourlyReading).values(fh_buf).on_conflict_do_nothing(
                        constraint="uq_feeder_hourly_ts"
                    )
                )
                fh_total += len(fh_buf)
            if dt_buf:
                db.execute(
                    pg_insert(models.TransformerDailyReading).values(dt_buf).on_conflict_do_nothing(
                        constraint="uq_dt_daily_date"
                    )
                )
                dt_total += len(dt_buf)
            if pred_buf:
                for p in pred_buf:
                    db.execute(
                        pg_insert(models.MlPrediction).values(**p).on_conflict_do_nothing(
                            index_elements=["source_record_id"]
                        )
                    )
                pred_total = len(pred_buf)
            db.commit()

        counts["feeder_hourly_readings"] = int(
            db.execute(text("SELECT COUNT(*) FROM core.feeder_hourly_readings")).scalar() or 0
        )
        counts["transformer_daily_readings"] = int(
            db.execute(text("SELECT COUNT(*) FROM core.transformer_daily_readings")).scalar() or 0
        )
        counts["ml_predictions"] = int(
            db.execute(text("SELECT COUNT(*) FROM core.ml_predictions")).scalar() or 0
        )

        # Record provenance batch
        batch_id = f"BATCH-CORRECT-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6]}"
        db.add(
            models.ImportBatch(
                batch_id=batch_id,
                seed_version=settings.seed_version,
                source_name=str(dataset_dir),
                status="completed",
                row_counts=counts,
                warnings=[
                    "All passwords hashed with scrypt using configurable dev defaults; raw CSV passwords never stored.",
                    "Scenario F-12 and 25 evaluation tests isolated in schema `demo`.",
                ],
                completed_at=datetime.now(timezone.utc),
            )
        )
        db.commit()
        print(f"[seed] Completed batch {batch_id}: {counts}")
    return counts


if __name__ == "__main__":
    cfg = get_settings()
    seed_all(cfg.correct_datasets_dir)
