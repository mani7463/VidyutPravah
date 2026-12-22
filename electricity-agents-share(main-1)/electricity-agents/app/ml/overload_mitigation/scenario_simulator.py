"""What-if mitigation scenario simulator using consistent kVA units and mock risk bands."""

from __future__ import annotations

from app.schemas.overload_mitigation import MitigationScenario, MockRiskBand


def classify_mock_risk_band(
    utilization_pct: float,
    medium_threshold_pct: float = 70.0,
    high_threshold_pct: float = 90.0,
) -> MockRiskBand:
    """Classify utilization using MOCK demonstration bands (NOT official utility limits)."""
    if utilization_pct >= high_threshold_pct:
        return MockRiskBand.HIGH
    if utilization_pct >= medium_threshold_pct:
        return MockRiskBand.MEDIUM
    return MockRiskBand.LOW


def _build_scenario(
    *,
    option_id: str,
    strategy_type: str,
    title: str,
    description: str,
    base_load_kva: float,
    base_effective_capacity_kva: float,
    demand_reduction_pct: float = 0.0,
    capacity_gain_kva: float = 0.0,
    implementation_horizon: str,
    disruption_level: str,
    cost_tier: str,
    safety_note: str,
    medium_threshold_pct: float,
    high_threshold_pct: float,
) -> MitigationScenario:
    reduction_kva = round(base_load_kva * (demand_reduction_pct / 100.0), 2)
    new_load = round(max(0.0, base_load_kva - reduction_kva), 2)
    new_cap = round(max(1.0, base_effective_capacity_kva + capacity_gain_kva), 2)
    new_util = round((new_load / new_cap) * 100.0, 2)
    shortfall = round(max(0.0, new_load - new_cap), 2)
    risk = classify_mock_risk_band(new_util, medium_threshold_pct, high_threshold_pct)
    eliminates = new_util < high_threshold_pct and shortfall == 0.0

    return MitigationScenario(
        option_id=option_id,
        strategy_type=strategy_type,
        title=title,
        description=description,
        demand_reduction_pct=round(demand_reduction_pct, 2),
        demand_reduction_kva=reduction_kva,
        effective_capacity_gain_kva=round(capacity_gain_kva, 2),
        resulting_load_kva=new_load,
        resulting_capacity_kva=new_cap,
        resulting_utilization_pct=new_util,
        remaining_shortfall_kva=shortfall,
        resulting_risk_level=risk,
        eliminates_overload=eliminates,
        implementation_horizon=implementation_horizon,
        disruption_level=disruption_level,
        cost_tier=cost_tier,
        safety_note=safety_note,
        requires_engineer_approval=True,
    )


def simulate_mitigation_scenarios(
    *,
    asset_id: str,
    predicted_load_kva: float,
    rated_capacity_kva: float,
    effective_capacity_kva: float,
    demand_reduction_targets_pct: list[float] | None = None,
    planned_maintenance_derating_pct: float = 0.0,
    sibling_spread_pct: float | None = None,
    medium_threshold_pct: float = 70.0,
    high_threshold_pct: float = 90.0,
) -> list[MitigationScenario]:
    """Generate comparable what-if mitigation options in consistent kVA units."""
    targets = sorted({float(t) for t in (demand_reduction_targets_pct or [5.0, 10.0, 15.0, 20.0]) if 0 < t <= 60})
    scenarios: list[MitigationScenario] = []

    # 1. Voluntary demand reduction / shifting tiers (exact what-if percentages)
    for idx, pct in enumerate(targets, start=1):
        scenarios.append(
            _build_scenario(
                option_id=f"OPT-DR-{idx}",
                strategy_type="voluntary_demand_reduction_or_shifting",
                title=f"Voluntary demand reduction / peak shifting ({pct:.0f}%)",
                description=(
                    f"Request voluntary shifting of flexible agricultural/commercial/HVAC loads on {asset_id} "
                    f"to reduce projected peak by {pct:.0f}% ({predicted_load_kva * pct / 100.0:.1f} kVA)."
                ),
                base_load_kva=predicted_load_kva,
                base_effective_capacity_kva=effective_capacity_kva,
                demand_reduction_pct=pct,
                implementation_horizon="immediate (hours)",
                disruption_level="low",
                cost_tier="low",
                safety_note="Voluntary consumer advisory draft only; NO forced disconnection.",
                medium_threshold_pct=medium_threshold_pct,
                high_threshold_pct=high_threshold_pct,
            )
        )

    # 2. Engineer-led load balancing assessment (simulated ~8% relief if imbalance exists, else 5%)
    lb_pct = 10.0 if (sibling_spread_pct or 0.0) >= 18.0 else 6.0
    scenarios.append(
        _build_scenario(
            option_id="OPT-LB-1",
            strategy_type="engineer_led_load_balancing_assessment",
            title="Engineer-led load balancing assessment",
            description=(
                f"Evaluate phase balancing or shifting ~{lb_pct:.0f}% load onto lightly loaded neighbouring "
                f"segments during an authorized engineering study on {asset_id}."
            ),
            base_load_kva=predicted_load_kva,
            base_effective_capacity_kva=effective_capacity_kva,
            demand_reduction_pct=lb_pct,
            implementation_horizon="short-term (days)",
            disruption_level="low",
            cost_tier="low_medium",
            safety_note="Assessment only — NO automatic load transfer or switching.",
            medium_threshold_pct=medium_threshold_pct,
            high_threshold_pct=high_threshold_pct,
        )
    )

    # 3. Maintenance schedule review (restores derated capacity when maintenance is active)
    recovered_kva = max(0.0, rated_capacity_kva - effective_capacity_kva)
    if planned_maintenance_derating_pct > 0.0 and recovered_kva > 0.0:
        scenarios.append(
            _build_scenario(
                option_id="OPT-MNT-1",
                strategy_type="maintenance_schedule_review",
                title="Reschedule planned maintenance outside peak window",
                description=(
                    f"Defer non-urgent maintenance on {asset_id} to restore {recovered_kva:.1f} kVA "
                    f"of derated capacity during the forecast peak."
                ),
                base_load_kva=predicted_load_kva,
                base_effective_capacity_kva=effective_capacity_kva,
                capacity_gain_kva=recovered_kva,
                implementation_horizon="immediate (scheduling)",
                disruption_level="low",
                cost_tier="low",
                safety_note="Requires maintenance planner and safety officer sign-off.",
                medium_threshold_pct=medium_threshold_pct,
                high_threshold_pct=high_threshold_pct,
            )
        )

    # 4. Prioritized asset inspection (preserves reliability; no assumed capacity increase)
    scenarios.append(
        _build_scenario(
            option_id="OPT-INS-1",
            strategy_type="prioritized_asset_inspection",
            title="Prioritized thermal & diagnostic asset inspection",
            description=(
                f"Schedule qualified field engineers to inspect connections, bushings, oil temperature, "
                f"and load-balance readings on {asset_id} prior to peak demand."
            ),
            base_load_kva=predicted_load_kva,
            base_effective_capacity_kva=effective_capacity_kva,
            implementation_horizon="immediate (24–48h)",
            disruption_level="none",
            cost_tier="low",
            safety_note="No live switching; follow L2/L3 safety clearance and supervisor approval.",
            medium_threshold_pct=medium_threshold_pct,
            high_threshold_pct=high_threshold_pct,
        )
    )

    # 5. Transformer / asset capacity upgrade assessment (+25% rated capacity)
    upgrade_gain_kva = round(rated_capacity_kva * 0.25, 2)
    scenarios.append(
        _build_scenario(
            option_id="OPT-UPG-1",
            strategy_type="transformer_capacity_upgrade_assessment",
            title=f"Transformer / feeder capacity upgrade assessment (+{upgrade_gain_kva:.0f} kVA)",
            description=(
                f"Initiate engineering feasibility study to uprate {asset_id} from {rated_capacity_kva:.0f} kVA "
                f"to ~{rated_capacity_kva + upgrade_gain_kva:.0f} kVA to absorb peak and near-term growth."
            ),
            base_load_kva=predicted_load_kva,
            base_effective_capacity_kva=effective_capacity_kva,
            capacity_gain_kva=upgrade_gain_kva,
            implementation_horizon="medium-term (weeks–months)",
            disruption_level="medium",
            cost_tier="high",
            safety_note="Capital planning proposal only; requires formal utility engineering review.",
            medium_threshold_pct=medium_threshold_pct,
            high_threshold_pct=high_threshold_pct,
        )
    )

    # 6. Long-term infrastructure expansion (+50% corridor/feeder expansion)
    exp_gain_kva = round(rated_capacity_kva * 0.50, 2)
    scenarios.append(
        _build_scenario(
            option_id="OPT-EXP-1",
            strategy_type="long_term_infrastructure_expansion",
            title=f"Long-term infrastructure expansion study (+{exp_gain_kva:.0f} kVA)",
            description=(
                f"Evaluate feeder bifurcation or additional distribution transformer corridor for {asset_id} "
                f"to address sustained demand growth with N-1 headroom."
            ),
            base_load_kva=predicted_load_kva,
            base_effective_capacity_kva=effective_capacity_kva,
            capacity_gain_kva=exp_gain_kva,
            implementation_horizon="long-term (6–24 months)",
            disruption_level="medium",
            cost_tier="very_high",
            safety_note="Strategic investment study; requires utility DPR and regulatory approval.",
            medium_threshold_pct=medium_threshold_pct,
            high_threshold_pct=high_threshold_pct,
        )
    )

    return scenarios
