"""Explainable ranking for overload mitigation scenarios."""

from __future__ import annotations

from app.schemas.overload_mitigation import MitigationScenario

_SPEED_SCORE = {
    "immediate (hours)": 95.0,
    "immediate (scheduling)": 96.0,
    "immediate (24–48h)": 90.0,
    "short-term (days)": 75.0,
    "medium-term (weeks–months)": 45.0,
    "long-term (6–24 months)": 22.0,
}

_COST_SCORE = {
    "low": 95.0,
    "low_medium": 78.0,
    "medium": 58.0,
    "high": 32.0,
    "very_high": 16.0,
}

_DISRUPTION_SCORE = {
    "none": 100.0,
    "low": 88.0,
    "medium": 55.0,
    "high": 25.0,
}


def rank_mitigation_scenarios(
    scenarios: list[MitigationScenario],
    *,
    is_overload: bool,
) -> list[MitigationScenario]:
    """Rank options using weighted impact, overload elimination, speed, cost, and disruption."""
    ranked: list[MitigationScenario] = []
    for s in scenarios:
        impact_score = min(
            100.0,
            (s.demand_reduction_kva + s.effective_capacity_gain_kva) * 0.45
            + (35.0 if s.eliminates_overload else 0.0)
            + (20.0 if s.remaining_shortfall_kva == 0.0 else 0.0),
        )
        if not is_overload and s.strategy_type == "prioritized_asset_inspection":
            impact_score = 72.0

        speed = _SPEED_SCORE.get(s.implementation_horizon, 50.0)
        cost = _COST_SCORE.get(s.cost_tier, 50.0)
        disruption = _DISRUPTION_SCORE.get(s.disruption_level, 50.0)

        # Favor safe, fast, effective, low-disruption mitigations first
        total = round(
            0.36 * impact_score + 0.28 * speed + 0.20 * cost + 0.16 * disruption,
            2,
        )
        ranked.append(s.model_copy(update={"ranking_score": min(100.0, max(0.0, total))}))

    ranked.sort(key=lambda x: (x.ranking_score, x.eliminates_overload, -x.remaining_shortfall_kva), reverse=True)
    return [item.model_copy(update={"rank": idx}) for idx, item in enumerate(ranked, start=1)]
