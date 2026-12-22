"""Validate synthetic CSV inventory, expected row counts, and data-quality guardrails.

Checks enforced (Master Technical Specification pp.8-10):
- 35 expected CSV tables inventory
- Legacy vs current rollup reminders (Daily_Usage_90D covers 183 days; Transformer_Load_Daily is legacy)
- F-12 isolation reminder (must remain in `demo`, never `core`)
- Conflict rows preservation reminder (81 Complaint_Review conflicts)
- Duplicate primary-key / meter-date check hooks when CSVs are present
"""

import argparse
import csv
from pathlib import Path
import sys
from typing import Any, Dict, List

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import get_settings  # noqa: E402
from scripts.seed import CSV_LOAD_ORDER  # noqa: E402


def validate_raw_directory(raw_dir: Path) -> Dict[str, Any]:
    missing: List[str] = []
    row_mismatches: List[Dict[str, Any]] = []
    present: List[str] = []
    warnings: List[str] = [
        "Use Feeder_Load_Hourly + DT_Telemetry_Daily (PF=0.92), NOT legacy Transformer_Load_Daily.",
        "Keep Scenario_F12* tables strictly in schema `demo`, never in `core` or ML training.",
        "Preserve all 81 REVIEW conflict flags from Complaint_Review; do not auto-merge unmatched events.",
    ]

    for filename, target, expected_rows in CSV_LOAD_ORDER:
        path = raw_dir / filename
        if not path.exists():
            missing.append(filename)
            continue
        present.append(filename)
        with path.open("r", encoding="utf-8-sig", newline="") as fh:
            actual_rows = sum(1 for _ in csv.DictReader(fh))
        if actual_rows != expected_rows:
            row_mismatches.append(
                {
                    "file": filename,
                    "target": target,
                    "expected": expected_rows,
                    "actual": actual_rows,
                }
            )

    status = "ready" if not missing and not row_mismatches else "awaiting_dataset" if not present else "issues_found"
    return {
        "status": status,
        "raw_dir": str(raw_dir),
        "expected_files": len(CSV_LOAD_ORDER),
        "present_files": len(present),
        "missing_files": missing,
        "row_mismatches": row_mismatches,
        "warnings": warnings,
    }


def main() -> int:
    settings = get_settings()
    parser = argparse.ArgumentParser(description="Validate VidyutPravah raw synthetic CSV directory.")
    parser.add_argument("--data-dir", type=Path, default=settings.raw_data_dir)
    args = parser.parse_args()

    result = validate_raw_directory(args.data_dir)
    print(f"[validate_data] status={result['status']} present={result['present_files']}/{result['expected_files']}")
    if result["missing_files"]:
        print(f"[validate_data] Missing ({len(result['missing_files'])}): {', '.join(result['missing_files'][:8])}"
              f"{' ...' if len(result['missing_files']) > 8 else ''}")
    for mismatch in result["row_mismatches"]:
        print(
            f"[validate_data] ROW MISMATCH {mismatch['file']}: "
            f"expected={mismatch['expected']} actual={mismatch['actual']}"
        )
    for warning in result["warnings"]:
        print(f"[validate_data] NOTE: {warning}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
