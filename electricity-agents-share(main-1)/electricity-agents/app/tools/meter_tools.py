"""Tools for loading Smart_Meter_Telemetry.csv and computing neighbourhood outage correlation."""

from __future__ import annotations

import csv
import math
import random
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from app.config import PROJECT_ROOT

DEFAULT_FIXTURE_CSV = PROJECT_ROOT / "fixtures" / "Smart_Meter_Telemetry.csv"


def generate_smart_meter_fixture(output_path: Path | None = None, seed: int = 42) -> Path:
    """Create deterministic synthetic Smart_Meter_Telemetry.csv covering every fault class."""
    path = output_path or DEFAULT_FIXTURE_CSV
    path.parent.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)

    start = datetime(2026, 12, 21, 0, 0, tzinfo=timezone.utc)
    intervals = 48  # 12 hours at 15-min intervals (plus extra for richer ML splits)
    intervals = 64  # 16 hours at 15-min intervals

    meters = [
        ("MTR-NORM-01", "KUR-F01", "KUR-F01-T01", "Residential", "normal"),
        ("MTR-NORM-02", "KUR-F01", "KUR-F01-T01", "Residential", "normal"),
        ("MTR-SPIKE-01", "KUR-F01", "KUR-F01-T02", "Residential", "spike"),
        ("MTR-ZERO-01", "KUR-F01", "KUR-F01-T02", "Residential", "zero"),
        ("MTR-STUCK-01", "KUR-F04", "KUR-F04-T02", "Commercial", "stuck"),
        ("MTR-COMM-01", "KUR-F04", "KUR-F04-T02", "Residential", "comm_fail"),
        ("MTR-MISS-01", "KUR-F04", "KUR-F04-T01", "Residential", "missing"),
        ("MTR-INCON-01", "KUR-F04", "KUR-F04-T01", "Residential", "inconsistent"),
        ("MTR-ERR-01", "KUR-F05", "KUR-F05-T03", "Commercial", "diag_error"),
        ("MTR-RESET-01", "KUR-F05", "KUR-F05-T01", "Residential", "reset"),
        ("MTR-OUT-01", "KUR-F02", "KUR-F02-T01", "Residential", "net_outage"),
        ("MTR-OUT-02", "KUR-F02", "KUR-F02-T01", "Residential", "net_outage"),
        ("MTR-OUT-03", "KUR-F02", "KUR-F02-T01", "Residential", "net_outage"),
        ("MTR-INSUF-01", "KUR-F03", "KUR-F03-T01", "Residential", "insufficient"),
    ]

    fieldnames = [
        "meter_id", "timestamp", "voltage_v", "current_a", "active_power_kw",
        "power_factor", "cumulative_energy_kwh", "communication_status",
        "diagnostic_error_code", "outage_event", "historical_consumption_kwh",
        "feeder_id", "transformer_id", "temperature_c", "consumer_category",
        "scenario_label",
    ]
    rows: list[dict[str, Any]] = []

    for mid, fid, tid, cat, mode in meters:
        cum = 1200.0 + rng.uniform(0.0, 800.0)
        count = 2 if mode == "insufficient" else intervals
        for i in range(count):
            ts = start + timedelta(minutes=15 * i)
            hr = ts.hour + ts.minute / 60.0
            temp = round(25.0 + 6.0 * math.sin((hr - 9) * math.pi / 12.0) + rng.gauss(0, 0.4), 1)
            base_kw = (2.2 if cat == "Commercial" else 1.2) + 0.55 * math.sin((hr - 8) * math.pi / 12.0)
            kw = max(0.25, base_kw + rng.gauss(0, 0.08))
            voltage = 230.0 + rng.gauss(0, 2.0)
            pf = min(0.99, max(0.86, 0.94 + rng.gauss(0, 0.015)))
            current = (kw * 1000.0) / (voltage * pf)
            comm = "OK"
            err = "NONE"
            outage = False
            delta_kwh = kw * 0.25

            if mode == "spike" and i >= count - 4:
                kw = 8.4 + rng.gauss(0, 0.2)
                current = (kw * 1000.0) / (voltage * pf)
                delta_kwh = kw * 0.25
            elif mode == "zero":
                kw = 0.0
                current = 0.0
                delta_kwh = 0.0
            elif mode == "stuck" and i >= count - 10:
                # Register stops moving while active power stays high
                delta_kwh = 0.0
            elif mode == "comm_fail" and i >= count - 10:
                comm = "TIMEOUT"
            elif mode == "missing" and i in {20, 21, 22, 40, 41}:
                rows.append({
                    "meter_id": mid, "timestamp": ts.isoformat(),
                    "voltage_v": "", "current_a": "", "active_power_kw": "",
                    "power_factor": "", "cumulative_energy_kwh": "",
                    "communication_status": "OK", "diagnostic_error_code": "NONE",
                    "outage_event": "False", "historical_consumption_kwh": round(base_kw * 0.25, 3),
                    "feeder_id": fid, "transformer_id": tid, "temperature_c": temp,
                    "consumer_category": cat, "scenario_label": "SYNTHETIC_MISSING_TELEMETRY",
                })
                continue
            elif mode == "inconsistent" and i >= count - 8:
                # Report active_power_kw much higher than V*I*PF and inconsistent with cumulative delta
                kw = 5.5
                delta_kwh = 0.12
            elif mode == "diag_error" and i >= count - 6:
                err = "ERR-E04-REG"
            elif mode == "reset" and i == 30:
                cum = 0.0
                delta_kwh = kw * 0.25
            elif mode == "net_outage" and count - 8 <= i <= count - 3:
                voltage = 0.0
                current = 0.0
                kw = 0.0
                delta_kwh = 0.0
                outage = True

            cum += delta_kwh
            rows.append({
                "meter_id": mid,
                "timestamp": ts.isoformat(),
                "voltage_v": round(voltage, 2),
                "current_a": round(current, 2),
                "active_power_kw": round(kw, 3),
                "power_factor": round(pf, 3),
                "cumulative_energy_kwh": round(cum, 3),
                "communication_status": comm,
                "diagnostic_error_code": err,
                "outage_event": str(outage),
                "historical_consumption_kwh": round(max(0.05, base_kw * 0.25), 3),
                "feeder_id": fid,
                "transformer_id": tid,
                "temperature_c": temp,
                "consumer_category": cat,
                "scenario_label": f"SYNTHETIC_{mode.upper()}_NOT_VERIFIED",
            })

    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    return path


def load_smart_meter_telemetry(csv_path: Path | None = None) -> list[dict[str, Any]]:
    """Load Smart_Meter_Telemetry.csv into typed dicts (auto-generates fixture if missing)."""
    path = csv_path or DEFAULT_FIXTURE_CSV
    if not path.exists():
        generate_smart_meter_fixture(path)

    df = pd.read_csv(path)
    records: list[dict[str, Any]] = []
    for r in df.to_dict("records"):
        out_raw = r.get("outage_event", False)
        out_bool = str(out_raw).strip().lower() in {"true", "1", "yes"}
        records.append({
            "meter_id": str(r["meter_id"]),
            "timestamp": str(r["timestamp"]),
            "voltage_v": None if pd.isna(r.get("voltage_v")) else float(r["voltage_v"]),
            "current_a": None if pd.isna(r.get("current_a")) else float(r["current_a"]),
            "active_power_kw": None if pd.isna(r.get("active_power_kw")) else float(r["active_power_kw"]),
            "power_factor": None if pd.isna(r.get("power_factor")) else float(r["power_factor"]),
            "cumulative_energy_kwh": None if pd.isna(r.get("cumulative_energy_kwh")) else float(r["cumulative_energy_kwh"]),
            "communication_status": "OK" if pd.isna(r.get("communication_status")) else str(r["communication_status"]),
            "diagnostic_error_code": "NONE" if pd.isna(r.get("diagnostic_error_code")) else str(r["diagnostic_error_code"]),
            "outage_event": out_bool,
            "historical_consumption_kwh": None if pd.isna(r.get("historical_consumption_kwh")) else float(r["historical_consumption_kwh"]),
            "feeder_id": "UNKNOWN" if pd.isna(r.get("feeder_id")) else str(r["feeder_id"]),
            "transformer_id": "UNKNOWN" if pd.isna(r.get("transformer_id")) else str(r["transformer_id"]),
            "temperature_c": 29.0 if pd.isna(r.get("temperature_c")) else float(r["temperature_c"]),
            "consumer_category": "Residential" if pd.isna(r.get("consumer_category")) else str(r["consumer_category"]),
        })
    return records


def compute_neighbourhood_outage_clusters(df: pd.DataFrame) -> dict[str, dict[str, Any]]:
    """Correlate simultaneous outage_event flags across meters sharing a transformer/feeder."""
    by_tx: dict[str, list[str]] = defaultdict(list)
    by_tx_outage: dict[str, set[str]] = defaultdict(set)
    outage_ts_by_tx: dict[str, set[str]] = defaultdict(set)

    for tx_id, group in df.groupby("transformer_id"):
        tx_key = str(tx_id)
        by_tx[tx_key] = sorted(group["meter_id"].astype(str).unique().tolist())
        out_rows = group[group["outage_event"].fillna(False).astype(bool)]
        if not out_rows.empty:
            by_tx_outage[tx_key] = set(out_rows["meter_id"].astype(str).unique().tolist())
            outage_ts_by_tx[tx_key] = set(out_rows["timestamp"].astype(str).unique().tolist())

    return {
        tx_key: {
            "transformer_id": tx_key,
            "total_meters": len(meters),
            "meters_with_outage": sorted(by_tx_outage.get(tx_key, set())),
            "outage_meter_count": len(by_tx_outage.get(tx_key, set())),
            "outage_timestamp_count": len(outage_ts_by_tx.get(tx_key, set())),
            "suspected_network_outage": len(by_tx_outage.get(tx_key, set())) >= 2,
        }
        for tx_key, meters in by_tx.items()
    }
