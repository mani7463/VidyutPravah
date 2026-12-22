"""Plug-and-Play Agent Tool Wrappers for Kurnool Electricity ML Intelligence.

Copy/import this file directly inside your agent architecture (LangGraph,
CrewAI, AutoGen, Gemini/OpenAI function calling, or plain Python).

Two modes supported automatically:
    1. HTTP mode (`mode="api"`): calls running FastAPI server (`api/app.py`).
    2. Local JSON mode (`mode="local"`, default): reads pre-computed outputs
       directly from `outputs/` with ZERO server setup and ZERO scikit-learn
       version dependency!

Note: All returned outputs come from synthetic prototype data (cutoff
2026-12-22 IST) and MUST be treated as SIMULATED / MODEL INFERENCE, never
verified utility measurements or switching instructions.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

DEFAULT_ROOT = Path(__file__).resolve().parent
DEFAULT_API_URL = "http://127.0.0.1:8000"


def _load_local_json(rel_path: str, base_dir: Path = DEFAULT_ROOT) -> dict[str, Any]:
    path = base_dir / rel_path
    if not path.exists():
        raise FileNotFoundError(
            f"Artifact not found: {path}. Either extract the full export ZIP "
            "or run `python run_all.py` to generate outputs."
        )
    return json.loads(path.read_text(encoding="utf-8"))


def _http_get(endpoint: str, params: Optional[dict[str, Any]] = None, api_url: str = DEFAULT_API_URL) -> dict[str, Any]:
    import httpx  # imported lazily so local mode has zero extra dependencies

    resp = httpx.get(f"{api_url.rstrip('/')}{endpoint}", params=params or {}, timeout=15.0)
    resp.raise_for_status()
    return resp.json()


def get_feeder_forecast(
    feeder_id: Optional[str] = None,
    *,
    mode: str = "local",
    api_url: str = DEFAULT_API_URL,
) -> dict[str, Any]:
    """Model 1: Next-hour feeder demand forecast (kVA) for all or one feeder."""
    if mode == "api":
        params = {"feeder_id": feeder_id} if feeder_id else {}
        return _http_get("/api/feeder-forecast", params, api_url)
    data = _load_local_json("outputs/predictions/feeder_next_hour_forecast.json")
    if feeder_id:
        items = [x for x in data.get("forecasts", []) if x.get("feeder_id") == feeder_id]
        return {**data, "forecast_count": len(items), "forecasts": items}
    return data


def get_transformer_forecast(
    transformer_id: Optional[str] = None,
    feeder_id: Optional[str] = None,
    *,
    mode: str = "local",
    api_url: str = DEFAULT_API_URL,
) -> dict[str, Any]:
    """Model 2: Next-day transformer peak demand forecast (kVA)."""
    if mode == "api":
        params = {k: v for k, v in {"transformer_id": transformer_id, "feeder_id": feeder_id}.items() if v}
        return _http_get("/api/transformer-forecast", params, api_url)
    data = _load_local_json("outputs/predictions/transformer_next_day_forecast.json")
    items = data.get("forecasts", [])
    if transformer_id:
        items = [x for x in items if x.get("transformer_id") == transformer_id]
    if feeder_id:
        items = [x for x in items if x.get("feeder_id") == feeder_id]
    return {**data, "forecast_count": len(items), "forecasts": items}


def get_overload_alerts(
    risk_level: Optional[str] = None,
    transformer_id: Optional[str] = None,
    *,
    mode: str = "local",
    api_url: str = DEFAULT_API_URL,
) -> dict[str, Any]:
    """Model 3: Evidence-backed overload risk assessments (POL01 kVA/kVA thresholds)."""
    if mode == "api":
        params = {k: v for k, v in {"risk_level": risk_level, "transformer_id": transformer_id}.items() if v}
        return _http_get("/api/overload-alerts", params, api_url)
    data = _load_local_json("outputs/alerts/overload_alerts.json")
    alerts = data.get("alerts", [])
    if risk_level:
        alerts = [a for a in alerts if a.get("risk_level") == risk_level.strip().upper()]
    if transformer_id:
        alerts = [a for a in alerts if a.get("asset_id") == transformer_id]
    return {**data, "filtered_count": len(alerts), "alerts": alerts}


def get_anomalies(
    asset_type: Optional[str] = None,
    asset_id: Optional[str] = None,
    limit: int = 25,
    *,
    mode: str = "local",
    api_url: str = DEFAULT_API_URL,
) -> dict[str, Any]:
    """Model 4: Isolation Forest anomalies (statistical outliers, NOT proof of failure)."""
    if mode == "api":
        params: dict[str, Any] = {"limit": limit}
        if asset_type:
            params["asset_type"] = asset_type
        if asset_id:
            params["asset_id"] = asset_id
        return _http_get("/api/anomalies", params, api_url)

    summary = _load_local_json("outputs/alerts/anomalies_summary.json")
    items: list[dict[str, Any]] = []
    if asset_type in (None, "feeder"):
        items.extend(_load_local_json("outputs/alerts/anomalies_feeders.json").get("anomalies", []))
    if asset_type in (None, "transformer"):
        items.extend(_load_local_json("outputs/alerts/anomalies_transformers.json").get("anomalies", []))
    if asset_id:
        items = [a for a in items if a.get("asset_id") == asset_id]
    items.sort(key=lambda a: float(a.get("prediction_result", {}).get("anomaly_score", 0.0)), reverse=True)
    return {
        "disclaimer": summary.get("disclaimer"),
        "summary": summary,
        "returned_count": min(len(items), limit),
        "total_matching_stored": len(items),
        "anomalies": items[:limit],
    }


def get_outage_risks(
    risk_level: Optional[str] = None,
    transformer_id: Optional[str] = None,
    *,
    mode: str = "local",
    api_url: str = DEFAULT_API_URL,
) -> dict[str, Any]:
    """Model 5: Qualitative evidence-based outage risk (NO calibrated probabilities)."""
    if mode == "api":
        params = {k: v for k, v in {"risk_level": risk_level, "transformer_id": transformer_id}.items() if v}
        return _http_get("/api/outage-risks", params, api_url)
    data = _load_local_json("outputs/alerts/outage_risks.json")
    items = data.get("assessments", [])
    if risk_level:
        items = [a for a in items if a.get("risk_level") == risk_level.strip().upper()]
    if transformer_id:
        items = [a for a in items if a.get("asset_id") == transformer_id]
    return {**data, "filtered_count": len(items), "assessments": items}


def get_evidence(
    evidence_id: str,
    *,
    mode: str = "local",
    api_url: str = DEFAULT_API_URL,
) -> dict[str, Any]:
    """Trace any supporting_evidence_id back to its original source table & record."""
    if mode == "api":
        return _http_get(f"/api/evidence/{evidence_id}", None, api_url)
    reg = _load_local_json("outputs/evidence_reports/evidence_registry.json")
    rec = reg.get("records", {}).get(evidence_id)
    if rec is None:
        raise KeyError(f"Evidence ID '{evidence_id}' not found in evidence_registry.json.")
    return {"disclaimer": reg.get("data_disclaimer"), "evidence": rec}


def get_model_performance(
    *,
    mode: str = "local",
    api_url: str = DEFAULT_API_URL,
) -> dict[str, Any]:
    """Return consolidated metrics, versions, splits, and disclaimers for all 5 models."""
    if mode == "api":
        return _http_get("/api/model-performance", None, api_url)
    return _load_local_json("models/model_metadata.json")
