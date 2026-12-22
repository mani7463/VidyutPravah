"""Rule-based physics & data-quality consistency checker for smart meter telemetry.

Validates:
- Cumulative energy delta vs average active power * duration (e.g. 2 kW * 0.25h ≈ 0.5 kWh).
- Handles register resets, missing intervals, timestamp gaps, and measurement tolerances.
- Detects stuck energy registers, persistent zero usage, communication failures,
  missing/stale readings, diagnostic error codes, and V*I*PF vs active power mismatch.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import pandas as pd

from app.schemas.meter_health import DiagnosticCheckResult


def run_meter_consistency_checks(
    meter_df: pd.DataFrame,
    stale_gap_hours: float = 1.0,
) -> list[DiagnosticCheckResult]:
    """Run deterministic diagnostic rules over chronologically sorted telemetry for one meter."""
    checks: list[DiagnosticCheckResult] = []
    if meter_df.empty:
        return [
            DiagnosticCheckResult(
                check_name="missing_telemetry",
                triggered=True,
                severity="HIGH",
                details="No telemetry records available for this meter.",
            )
        ]

    df = meter_df.sort_values("timestamp").reset_index(drop=True)
    n = len(df)
    dt = pd.to_datetime(df["timestamp"])

    # 1. Missing telemetry fields & timestamp gaps (stale readings)
    missing_power = int(df["active_power_kw"].isna().sum())
    missing_energy = int(df["cumulative_energy_kwh"].isna().sum())
    missing_voltage = int(df["voltage_v"].isna().sum())
    gaps_h = dt.diff().dt.total_seconds().div(3600.0).dropna()
    max_gap_h = float(gaps_h.max()) if not gaps_h.empty else 0.0
    missing_total = missing_power + missing_energy + missing_voltage
    if missing_total > 0 or max_gap_h > stale_gap_hours:
        checks.append(
            DiagnosticCheckResult(
                check_name="missing_or_stale_readings",
                triggered=True,
                severity="MEDIUM" if missing_total <= 2 else "HIGH",
                details=(
                    f"Missing values detected (power={missing_power}, energy={missing_energy}, "
                    f"voltage={missing_voltage}) or max interval gap {max_gap_h:.2f}h."
                ),
                metrics={"missing_total": missing_total, "max_gap_hours": round(max_gap_h, 2)},
            )
        )

    # 2. Communication failure check
    comm_bad = df["communication_status"].fillna("OK").str.upper().isin(
        {"FAIL", "FAILED", "OFFLINE", "TIMEOUT", "ERROR", "DISCONNECTED"}
    )
    comm_bad_count = int(comm_bad.sum())
    if comm_bad_count > 0:
        checks.append(
            DiagnosticCheckResult(
                check_name="communication_failure",
                triggered=True,
                severity="HIGH" if comm_bad_count >= 3 else "MEDIUM",
                details=f"Communication failure/offline reported in {comm_bad_count}/{n} readings.",
                metrics={"failed_readings": comm_bad_count, "total_readings": n},
            )
        )

    # 3. Diagnostic error codes
    err_series = df["diagnostic_error_code"].fillna("NONE").astype(str).str.upper()
    active_errs = sorted({e for e in err_series if e not in {"", "NONE", "OK", "0", "NAN"}})
    if active_errs:
        checks.append(
            DiagnosticCheckResult(
                check_name="diagnostic_error_code",
                triggered=True,
                severity="HIGH",
                details=f"Meter diagnostic error code(s) active: {', '.join(active_errs)}.",
                metrics={"error_codes": active_errs},
            )
        )

    # 4. Energy increment vs avg(power) * duration, register resets & stuck registers
    energy_mismatch_count = 0
    stuck_register_count = 0
    reset_count = 0
    power_mismatch_count = 0

    for i in range(1, n):
        p_prev, p_curr = df.loc[i - 1, "active_power_kw"], df.loc[i, "active_power_kw"]
        e_prev, e_curr = df.loc[i - 1, "cumulative_energy_kwh"], df.loc[i, "cumulative_energy_kwh"]
        dt_h = float((dt.iloc[i] - dt.iloc[i - 1]).total_seconds() / 3600.0)
        if dt_h <= 0 or dt_h > stale_gap_hours:
            continue  # Skip mismatched/missing intervals cleanly
        if pd.isna(p_prev) or pd.isna(p_curr) or pd.isna(e_prev) or pd.isna(e_curr):
            continue

        actual_delta = float(e_curr - e_prev)
        avg_kw = float((p_prev + p_curr) / 2.0)
        expected_delta = avg_kw * dt_h

        # Register reset edge case (not a fault mismatch!)
        if actual_delta < -0.01:
            reset_count += 1
            continue

        # Stuck register: zero cumulative change despite meaningful active power
        if abs(actual_delta) <= 0.005 and avg_kw >= 0.20:
            stuck_register_count += 1
            continue

        tol = max(0.08, 0.25 * expected_delta)
        if abs(actual_delta - expected_delta) > tol:
            energy_mismatch_count += 1

    # 5. Instantaneous V * I * PF / 1000 vs active_power_kw
    for i in range(n):
        v, a, pf, kw = (
            df.loc[i, "voltage_v"], df.loc[i, "current_a"],
            df.loc[i, "power_factor"], df.loc[i, "active_power_kw"],
        )
        if pd.isna(v) or pd.isna(a) or pd.isna(pf) or pd.isna(kw):
            continue
        if float(kw) < 0.05 and float(a) < 0.2:
            continue
        calc_kw = (float(v) * float(a) * float(pf)) / 1000.0
        tol_kw = max(0.15, 0.25 * max(calc_kw, float(kw)))
        if abs(float(kw) - calc_kw) > tol_kw:
            power_mismatch_count += 1

    if reset_count > 0:
        checks.append(
            DiagnosticCheckResult(
                check_name="register_reset_detected",
                triggered=False,  # Informational only — excluded from fault mismatches
                severity="LOW",
                details=f"Detected {reset_count} cumulative register reset(s); handled separately from fault mismatches.",
                metrics={"reset_count": reset_count},
            )
        )

    if stuck_register_count >= 2:
        checks.append(
            DiagnosticCheckResult(
                check_name="stuck_energy_register",
                triggered=True,
                severity="HIGH",
                details=(
                    f"Cumulative energy register did not advance across {stuck_register_count} intervals "
                    "despite non-zero active power (>=0.20 kW)."
                ),
                metrics={"stuck_intervals": stuck_register_count},
            )
        )

    if energy_mismatch_count >= 2:
        checks.append(
            DiagnosticCheckResult(
                check_name="energy_power_duration_mismatch",
                triggered=True,
                severity="HIGH",
                details=(
                    f"Persistent discrepancy between cumulative kWh increments and average power × duration "
                    f"across {energy_mismatch_count} interval(s)."
                ),
                metrics={"mismatch_intervals": energy_mismatch_count},
            )
        )

    if power_mismatch_count >= 2:
        checks.append(
            DiagnosticCheckResult(
                check_name="electrical_measurement_inconsistency",
                triggered=True,
                severity="HIGH",
                details=(
                    f"Active power (kW) disagrees with V × I × PF / 1000 across {power_mismatch_count} reading(s)."
                ),
                metrics={"mismatch_readings": power_mismatch_count},
            )
        )

    # 6. Persistent zero consumption (exclude confirmed outage intervals & comm failures)
    ok_non_outage = df[
        (df["communication_status"].fillna("OK").str.upper() == "OK")
        & (~df["outage_event"].fillna(False).astype(bool))
        & df["active_power_kw"].notna()
    ]
    if len(ok_non_outage) >= 6:
        zero_ratio = float((ok_non_outage["active_power_kw"] <= 0.01).mean())
        if zero_ratio >= 0.80:
            checks.append(
                DiagnosticCheckResult(
                    check_name="persistent_zero_consumption",
                    triggered=True,
                    severity="MEDIUM",
                    details=(
                        f"{zero_ratio:.0%} of OK non-outage readings show ~0 kW consumption. "
                        "Could be vacant premises, meter bypass, open breaker, or CT/sensor fault — never assume theft."
                    ),
                    metrics={"zero_ratio": round(zero_ratio, 3)},
                )
            )

    # 7. Sudden consumption spike vs expected
    if "prediction_residual_kwh" in df.columns and "expected_interval_kwh" in df.columns:
        valid_res = df.dropna(subset=["prediction_residual_kwh", "expected_interval_kwh"])
        if not valid_res.empty:
            max_idx = valid_res["prediction_residual_kwh"].idxmax()
            res_val = float(valid_res.loc[max_idx, "prediction_residual_kwh"])
            exp_val = max(0.05, float(valid_res.loc[max_idx, "expected_interval_kwh"]))
            if res_val >= max(0.9, exp_val * 2.2):
                checks.append(
                    DiagnosticCheckResult(
                        check_name="sudden_abnormal_consumption",
                        triggered=True,
                        severity="MEDIUM",
                        details=(
                            f"Observed consumption spiked +{res_val:.2f} kWh above expected "
                            f"({exp_val:.2f} kWh) at {valid_res.loc[max_idx, 'timestamp']}."
                        ),
                        metrics={"max_residual_kwh": round(res_val, 3), "expected_kwh": round(exp_val, 3)},
                    )
                )

    return checks
