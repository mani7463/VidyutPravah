from pathlib import Path

from scripts.seed import CSV_LOAD_ORDER, run_seed
from scripts.validate_data import validate_raw_directory


def test_csv_inventory_lists_all_35_tables():
    assert len(CSV_LOAD_ORDER) == 35
    filenames = [item[0] for item in CSV_LOAD_ORDER]
    assert "Scenario_F12.csv" in filenames
    assert "Evaluation_Test_Cases.csv" in filenames
    assert "Feeder_Load_Hourly.csv" in filenames


def test_validate_and_seed_dry_run_handle_empty_raw_dir(tmp_path: Path):
    report = validate_raw_directory(tmp_path)
    assert report["status"] == "awaiting_dataset"
    assert report["present_files"] == 0
    assert report["expected_files"] == 35

    exit_code = run_seed(raw_dir=tmp_path, seed_version="test-v1", dry_run=True)
    assert exit_code == 0
