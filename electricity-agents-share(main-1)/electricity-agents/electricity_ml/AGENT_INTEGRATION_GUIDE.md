# Agent Integration & Export Guide (For Importing on Another Laptop)

## What Is Included in This Export
- `datasets/original_csv_files/` — All 36 Kurnool prototype CSV/text files
- `models/` — Trained `.joblib` pipelines (Models 1, 2, 4A, 4B) + `model_metadata.json`
- `outputs/` — Pre-computed JSON/CSV predictions, alerts, graphs, and `evidence_registry.json` (1,150 indexed records)
- `src/` — Complete ML training, evaluation, and evidence source code
- `api/app.py` — Read-only FastAPI server
- `agent_tools.py` — Zero-config tool wrappers (works in **local JSON mode** OR **FastAPI HTTP mode**)
- `notebooks/` — 5 runnable Jupyter notebooks
- `tests/` — 12 passing pytest unit & integration tests
- `run_all.py` — Retrains/rebuilds all 5 models & outputs in ~35 seconds

---

## Fast Setup on Your Friend's Laptop

1. Unzip `electricity_ml_export.zip` inside your friend's project folder so you have `<friend_project>/electricity_ml/`.
2. Install dependencies:
   ```cmd
   cd electricity_ml
   pip install -r requirements.txt
   ```

> **Important Note on `.joblib` Files (scikit-learn Version Compatibility):**
> These `.joblib` files were trained using **Python 3.14.6 / scikit-learn 1.10.0 / numpy 2.5.2**.
> - If your friend uses a **different Python/scikit-learn version**, **do not worry**:
>   - **Option A (Instant, zero compatibility issues):** Use `agent_tools.py` in `mode="local"` or start `api/app.py` — both serve the pre-computed JSON artifacts directly without loading `.joblib` pickles.
>   - **Option B (Regenerate matching `.joblib` models):** Run `python run_all.py` once (~35s) on your friend's laptop to rebuild `.joblib` files for their exact scikit-learn version.

---

## Two Ways to Plug Into Your Friend's Agent Architecture

### Option 1: Direct Tool Import (No Server Needed — Easiest)
```python
from electricity_ml.agent_tools import (
    get_feeder_forecast,
    get_transformer_forecast,
    get_overload_alerts,
    get_anomalies,
    get_outage_risks,
    get_evidence,
    get_model_performance,
)

# Example: inspect risk & trace its exact source record
risk = get_outage_risks(transformer_id="KUR-F04-T01")
ev_ids = risk["assessments"][0]["supporting_evidence_ids"]
print(get_evidence(ev_ids[0]))
```

### Option 2: FastAPI Microservice (Separate Process / Any Language)
Start the server on your friend's laptop:
```cmd
cd electricity_ml
python -m uvicorn api.app:app --reload --port 8000
```
Call the exact same wrappers with `mode="api"`:
```python
from electricity_ml.agent_tools import get_overload_alerts
alerts = get_overload_alerts(risk_level="LOW", mode="api", api_url="http://127.0.0.1:8000")
```
Or point any HTTP tool (LangGraph, CrewAI, n8n, Node.js, frontend dashboard) to:
- `GET http://127.0.0.1:8000/api/health`
- `GET http://127.0.0.1:8000/api/feeder-forecast`
- `GET http://127.0.0.1:8000/api/transformer-forecast`
- `GET http://127.0.0.1:8000/api/overload-alerts`
- `GET http://127.0.0.1:8000/api/anomalies?limit=25`
- `GET http://127.0.0.1:8000/api/outage-risks`
- `GET http://127.0.0.1:8000/api/evidence/{evidence_id}`
- `GET http://127.0.0.1:8000/api/model-performance`

---

## Mandatory Agent Guardrails (Do Not Skip)
1. Label outputs as **SIMULATED DEMONSTRATION** (synthetic prototype data, cutoff `2026-12-22 IST`).
2. Never present `MODEL INFERENCE` or `MOCK VERIFIED` as real utility-verified fact.
3. Never treat Model 4 anomalies as proof of an equipment fault or outage (`POL06`).
4. Never fabricate outage probabilities — Model 5 provides qualitative risk only.
5. Require human supervisor review before dispatch, restoration confirmation, or switching (`POL03`, `POL04`, `POL07`).
6. Keep `Scenario_F12_*` fixtures excluded from baseline metrics/training.

## Verify After Unzipping
```cmd
python -m pytest -v -c pytest.ini
```
