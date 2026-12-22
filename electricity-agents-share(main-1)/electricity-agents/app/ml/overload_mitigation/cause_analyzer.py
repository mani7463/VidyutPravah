"""Identifies probable contributing factors for observed or predicted asset overloads."""

from __future__ import annotations

from app.schemas.overload_mitigation import ContributingFactor, OverloadTiming


def determine_overload_timing(
    current_utilization_pct: float,
    predicted_utilization_pct: float,
    high_threshold_pct: float = 90.0,
) -> OverloadTiming:
    obs_high = current_utilization_pct >= high_threshold_pct
    pred_high = predicted_utilization_pct >= high_threshold_pct
    if obs_high and pred_high:
        return OverloadTiming.BOTH_OBSERVED_AND_PREDICTED
    if obs_high:
        return OverloadTiming.OBSERVED_NOW
    if pred_high:
        return OverloadTiming.PREDICTED
    return OverloadTiming.NONE


def analyze_overload_causes(
    *,
    current_utilization_pct: float,
    predicted_utilization_pct: float,
    rated_capacity_kva: float,
    effective_capacity_kva: float,
    historical_overload_count: int = 0,
    planned_maintenance_derating_pct: float = 0.0,
    weather_temp_c: float | None = None,
    asset_condition: str | None = None,
    sibling_utilization_spread_pct: float | None = None,
    abnormal_consumption_flag: bool = False,
    long_term_growth_pct: float | None = None,
    high_threshold_pct: float = 90.0,
) -> list[ContributingFactor]:
    """Score probable contributing factors using deterministic, explainable evidence rules."""
    factors: list[ContributingFactor] = []

    # 1. Temporary peak demand
    if predicted_utilization_pct >= high_threshold_pct and (
        predicted_utilization_pct - current_utilization_pct >= 12.0
        or (weather_temp_c is not None and weather_temp_c >= 34.0)
    ):
        conf = min(0.95, 0.58 + max(0.0, predicted_utilization_pct - current_utilization_pct) / 60.0)
        temp_note = f", high ambient temperature ({weather_temp_c:.1f}°C)" if weather_temp_c else ""
        factors.append(
            ContributingFactor(
                factor_code="temporary_peak_demand",
                label="Temporary peak demand",
                confidence=round(conf, 2),
                contribution_weight=0.28,
                evidence=(
                    f"Forecast utilization rises from {current_utilization_pct:.1f}% to "
                    f"{predicted_utilization_pct:.1f}%{temp_note}."
                ),
            )
        )

    # 2. Uneven load distribution
    if sibling_utilization_spread_pct is not None and sibling_utilization_spread_pct >= 18.0:
        conf = min(0.92, 0.50 + sibling_utilization_spread_pct / 80.0)
        factors.append(
            ContributingFactor(
                factor_code="uneven_load_distribution",
                label="Uneven load distribution",
                confidence=round(conf, 2),
                contribution_weight=0.22,
                evidence=(
                    f"Sibling transformer/feeder utilization spread is {sibling_utilization_spread_pct:.1f} "
                    "percentage points, indicating potential phase or feeder imbalance."
                ),
            )
        )

    # 3. Repeated transformer/asset overload
    if historical_overload_count >= 2:
        conf = min(0.95, 0.55 + historical_overload_count * 0.08)
        factors.append(
            ContributingFactor(
                factor_code="repeated_transformer_overload",
                label="Repeated transformer overload",
                confidence=round(conf, 2),
                contribution_weight=0.24,
                evidence=(
                    f"{historical_overload_count} historical high-load/overload alert(s) recorded "
                    f"(asset condition: {asset_condition or 'unknown'})."
                ),
            )
        )

    # 4. Abnormal consumption patterns
    if abnormal_consumption_flag:
        factors.append(
            ContributingFactor(
                factor_code="abnormal_consumption_patterns",
                label="Abnormal consumption patterns",
                confidence=0.68,
                contribution_weight=0.14,
                evidence=(
                    "Upstream anomaly alerts or unusual demand spikes detected; requires technical "
                    "review (do NOT infer electricity theft from an anomaly alone)."
                ),
            )
        )

    # 5. Reduced capacity due to planned maintenance
    if planned_maintenance_derating_pct > 0.0:
        derated_kva = rated_capacity_kva - effective_capacity_kva
        conf = min(0.96, 0.65 + planned_maintenance_derating_pct / 100.0)
        factors.append(
            ContributingFactor(
                factor_code="reduced_capacity_planned_maintenance",
                label="Reduced capacity due to planned maintenance",
                confidence=round(conf, 2),
                contribution_weight=0.26,
                evidence=(
                    f"Planned maintenance temporarily reduces effective capacity by "
                    f"{planned_maintenance_derating_pct:.1f}% ({derated_kva:.1f} kVA unavailable)."
                ),
            )
        )

    # 6. Long-term demand growth
    if long_term_growth_pct is not None and long_term_growth_pct >= 5.0:
        conf = min(0.90, 0.52 + long_term_growth_pct / 40.0)
        factors.append(
            ContributingFactor(
                factor_code="long_term_demand_growth",
                label="Long-term demand growth",
                confidence=round(conf, 2),
                contribution_weight=0.18,
                evidence=f"Recent demand trend shows +{long_term_growth_pct:.1f}% growth vs prior period.",
            )
        )

    # Ensure elevated utilization always surfaces at least one honest factor
    if not factors and predicted_utilization_pct >= high_threshold_pct:
        factors.append(
            ContributingFactor(
                factor_code="temporary_peak_demand",
                label="Temporary peak demand",
                confidence=0.60,
                contribution_weight=0.25,
                evidence=(
                    f"Predicted utilization {predicted_utilization_pct:.1f}% exceeds the "
                    f"{high_threshold_pct:.0f}% demonstration threshold; additional telemetry needed to isolate root cause."
                ),
            )
        )

    factors.sort(key=lambda f: f.confidence * f.contribution_weight, reverse=True)
    return factors
