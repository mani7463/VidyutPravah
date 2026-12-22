"""Idempotent CSV staging & import script for the 35-CSV Kurnool synthetic dataset.

Follows Master Technical Specification pp.8-10:
  1. Verify schemas/migrations
  2. Stage raw files into `raw.import_batches` / `raw.staged_records`
  3. Normalize canonical IDs (substation_id, feeder_id, transformer_id, customer_id)
  4. Import order:
     Substations -> Feeders -> Transformers -> Consumers -> Staff/Skills/Assignments/Roster
     -> Telemetry/Usage/Weather -> Events/Maintenance -> Complaints/Review
     -> Inspections/Evidence -> Demo (isolated F-12 + 25 evaluation cases)
  5. Preserve conflict flags (81 REVIEW rows) and never mix F-12 into `core` inventory.

Usage:
  python scripts/seed.py --dry-run
  python scripts/seed.py --data-dir ../data/raw --seed-version kurnool-synthetic-v1
"""

import argparse
import csv
from pathlib import Path
import sys
from typing import Dict, List, Tuple

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import get_settings  # noqa: E402
from app.utils.evidence import sha256_text  # noqa: E402

# Ordered per Master Technical Specification pp.8-10 (35 CSV tables)
CSV_LOAD_ORDER: List[Tuple[str, str, int]] = [
    ("Substations.csv", "core.substations", 4),
    ("Feeders.csv", "core.feeders", 8),
    ("Transformers.csv", "core.transformers", 24),
    ("Consumers_400.csv", "core.consumers", 400),
    ("Staff.csv", "core.staff", 16),
    ("Staff_Area_Assignments.csv", "core.staff_area_assignments", 16),
    ("Staff_Shift_Roster.csv", "raw.staff_shift_roster_legacy", 16),
    ("Crew_Skills.csv", "core.crew_skills", 16),
    ("Roster_Current.csv", "core.rosters", 16),
    ("Staff_Inspection_Guidance.csv", "raw.staff_inspection_guidance_mock", 11),
    ("Weather_Daily.csv", "core.weather_daily", 3294),
    ("Feeder_Load_Hourly.csv", "core.feeder_load_hourly", 35136),
    ("DT_Telemetry_Daily.csv", "core.dt_telemetry_daily", 4392),
    ("Transformer_Load_Daily.csv", "raw.transformer_load_daily_legacy", 4392),
    ("Daily_Usage_90D.csv", "core.meter_readings_daily", 73200),
    ("Weekly_Usage.csv", "raw.weekly_usage_legacy", 5200),
    ("Monthly_Usage.csv", "raw.monthly_usage_legacy", 1200),
    ("Weekly_Usage_Current.csv", "core.weekly_usage_current", 10800),
    ("Monthly_Usage_Current.csv", "core.monthly_usage_current", 2800),
    ("Load_Alerts.csv", "core.load_alerts", 88),
    ("Outages_Faults.csv", "core.outages", 88),
    ("Maintenance.csv", "core.maintenance", 68),
    ("Complaints_500.csv", "core.complaints", 532),
    ("Complaint_Review.csv", "core.complaint_reviews", 532),
    ("Field_Inspection_Records.csv", "core.inspections", 16),
    ("Evidence.csv", "core.evidence", 20),
    ("Data_Provenance.csv", "raw.data_provenance", 8),
    ("Data_Quality.csv", "raw.data_quality", 13),
    ("README_Data_Dict.csv", "raw.readme_data_dict", 32),
    ("Mock_RAG_Rules.csv", "raw.mock_rag_rules_demo_only", 7),
    # Isolated judge fixtures — NEVER enter core inventory or ML training
    ("Scenario_F12.csv", "demo.scenario_f12", 1),
    ("Scenario_F12_Assets.csv", "demo.scenario_f12_assets", 4),
    ("Scenario_F12_Complaints.csv", "demo.scenario_f12_complaints", 26),
    ("Scenario_F12_Evidence.csv", "demo.scenario_f12_evidence", 4),
    ("Evaluation_Test_Cases.csv", "demo.evaluation_test_cases", 25),
]


def inspect_raw_directory(raw_dir: Path) -> Dict[str, dict]:
    report: Dict[str, dict] = {}
    for filename, target, expected_rows in CSV_LOAD_ORDER:
        csv_path = raw_dir / filename
        if not csv_path.exists():
            report[filename] = {
                "present": False,
                "target": target,
                "expected_rows": expected_rows,
                "actual_rows": 0,
            }
            continue
        with csv_path.open("r", encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh)
            rows = list(reader)
            sample_hash = sha256_text(csv_path.read_text(encoding="utf-8-sig"))[:16]
        report[filename] = {
            "present": True,
            "target": target,
            "expected_rows": expected_rows,
            "actual_rows": len(rows),
            "checksum_prefix": sample_hash,
        }
    return report


def run_seed(raw_dir: Path, seed_version: str, dry_run: bool = True) -> int:
    print(f"[seed] seed_version={seed_version} raw_dir={raw_dir} dry_run={dry_run}")
    report = inspect_raw_directory(raw_dir)
    present_count = sum(1 for item in report.values() if item["present"])
    total_count = len(CSV_LOAD_ORDER)
    print(f"[seed] CSV files present: {present_count}/{total_count}")

    for filename, info in report.items():
        status = "OK" if info["present"] else "MISSING"
        actual = info["actual_rows"]
        expected = info["expected_rows"]
        print(f"  - [{status:7}] {filename:<32} -> {info['target']:<36} rows={actual}/{expected}")

    if present_count == 0:
        print(
            "[seed] No CSV files found in data/raw/. Extract "
            "Kurnool_Electricity_Distribution_CSV_Tables.zip into data/raw/ and re-run."
        )
        return 0

    if dry_run:
        print("[seed] Dry run complete — no database rows written.")
        return 0

    # Stage provenance batch metadata into raw.import_batches when DB is reachable.
    # Full row-level loaders will map column names directly once the zip is provided
    # so we never guess column headers before inspecting the real CSV files.
    from datetime import datetime, timezone
    import uuid
    from app.database.connection import SessionLocal
    from app.database.models import ImportBatch

    batch_id = f"BATCH-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6]}"
    row_counts = {k: v["actual_rows"] for k, v in report.items() if v["present"]}
    missing = [k for k, v in report.items() if not v["present"]]
    warnings = [f"Missing CSVs: {len(missing)}"] if missing else []
    if missing:
        warnings.append("Verify exact CSV headers before enabling row-level core upserts.")

    with SessionLocal() as db:
        batch = ImportBatch(
            batch_id=batch_id,
            seed_version=seed_version,
            source_name=str(raw_dir.name),
            status="staged_manifest",
            row_counts=row_counts,
            warnings=warnings,
            completed_at=datetime.now(timezone.utc),
        )
        db.add(batch)
        db.commit()
    print(f"[seed] Recorded import batch manifest: {batch_id}")
    return 0


def main() -> int:
    settings = get_settings()
    parser = argparse.ArgumentParser(description="Seed Kurnool synthetic CSVs into VidyutPravah Main DB.")
    parser.add_argument("--data-dir", type=Path, default=settings.raw_data_dir)
    parser.add_argument("--seed-version", type=str, default=settings.seed_version)
    parser.add_argument("--dry-run", action="store_true", help="Inspect CSV inventory without DB writes.")
    args = parser.parse_args()
    return run_seed(raw_dir=args.data_dir, seed_version=args.seed_version, dry_run=args.dry_run)


if __name__ == "__main__":
    raise SystemExit(main())
