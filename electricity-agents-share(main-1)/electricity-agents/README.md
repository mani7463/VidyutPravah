# Electricity Grid Multi-Agent Service (`electricity-agents`)

Backend-only **multi-agent + ML** orchestration API for electricity distribution operations, built with **FastAPI**, **scikit-learn**, and **SQLite** for clean integration with an external frontend.

> **Scope note:** Per project requirements, **RAG** (`rag_tools.py`, `rag_client.py`, vector stores) and **frontend UI** files are intentionally omitted.

---

## Architecture

```mermaid
flowchart LR
    FE["Friend's Frontend"] -->|REST JSON / CORS| API["FastAPI Routes"]
    API --> ORCH["Grid Orchestrator"]
    ORCH --> VAL["Validation Guard"]
    VAL --> CMP["Complaint Agent"]
    CMP --> FC["Forecasting Agent"]
    FC --> HLT["Asset Health Agent"]
    HLT --> OUT["Outage Agent"]
    OUT --> FLD["Field Coordination Agent"]
    FC --> ML1["demand_forecasting.py"]
    HLT --> ML2["anomaly_detection.py"]
    HLT --> ML3["overload_risk.py"]
    ML1 & ML2 & ML3 --> LDR["model_loader.py"]
    FLD --> CNF["Conflict Guard"]
    CNF --> APR["Approval Guard"]
    APR --> DB["SQLite + Migrations"]
    ORCH -.->|optional| MAIN["Friend's Main Backend"]
    ORCH -.->|optional| LLM["LLM Summary Provider"]
```

---

## Project Layout

```text
electricity-agents/
├── app/
│   ├── main.py
│   ├── config.py
│   ├── routes/
│   │   ├── run_routes.py
│   │   ├── forecast_routes.py
│   │   └── health.py
│   ├── agents/
│   │   ├── base.py
│   │   ├── orchestrator.py
│   │   ├── complaint_agent.py
│   │   ├── outage_agent.py
│   │   ├── forecasting_agent.py
│   │   ├── asset_health_agent.py
│   │   └── field_coordination_agent.py
│   ├── tools/
│   │   ├── asset_tools.py
│   │   ├── complaint_tools.py
│   │   ├── outage_tools.py
│   │   ├── forecast_tools.py
│   │   └── staff_tools.py
│   ├── clients/
│   │   ├── main_client.py
│   │   └── llm_client.py
│   ├── ml/
│   │   ├── demand_forecasting.py
│   │   ├── anomaly_detection.py
│   │   ├── overload_risk.py
│   │   ├── model_loader.py
│   │   └── train.py
│   ├── schemas/
│   │   ├── common.py
│   │   ├── domain_schemas.py
│   │   ├── guard_schemas.py
│   │   ├── forecast_schemas.py
│   │   └── agent_schemas.py
│   ├── database/
│   │   ├── connection.py
│   │   ├── repository.py
│   │   └── seed.py
│   └── guards/
│       ├── validation.py
│       ├── conflicts.py
│       └── approval.py
├── models/          # Saved joblib artifacts + metadata.json
├── migrations/      # SQL schema + idempotent migration runner
├── fixtures/        # Realistic grid assets, staff, complaints, outages, telemetry, sample requests
├── tests/           # ML, guards, agents, and API integration tests
├── Dockerfile
├── requirements.txt
├── .env.example
└── README.md
```

---

## ML Modules (`app/ml/`)

| Module | Algorithm | Output |
|---|---|---|
| `demand_forecasting.py` | `HistGradientBoostingRegressor` (mean + P10/P90 quantiles) with lag (`1h/24h/168h`), rolling mean, cyclical calendar & weather features | Hourly load forecast (1–168h), P10/P90 intervals, peak utilization, headroom, sustained high-load hours |
| `anomaly_detection.py` | `StandardScaler` + `IsolationForest` with z-score feature attribution | Normalized anomaly score (`0–1`), severity, top contributing drivers (voltage, oil temp, phase imbalance, frequency, PF) |
| `overload_risk.py` | `GradientBoostingClassifier` using thermal margin, utilization, age, maintenance overdue, anomalies, and critical load flags | Overload probability (`0–1`), risk tier (`low/medium/high/critical`), estimated time to overload, recommended action |
| `model_loader.py` | Thread-safe `ModelRegistry` with `joblib`, `mtime` hot-reload, and `metadata.json` | Zero-downtime loading & auto-training if artifacts are missing |

---

## Quickstart (Local)

```bash
cd electricity-agents
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env

# 1. Run database migrations & seed realistic fixture data
python -m migrations.migrate
python -m app.database.seed

# 2. Train & evaluate all 3 ML models (saves artifacts to models/)
python -m app.ml.train

# 3. Start the API server
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Interactive Swagger docs: **http://localhost:8000/docs**
OpenAPI JSON (for generating TypeScript clients): **http://localhost:8000/openapi.json**

### Docker

```bash
docker build -t electricity-agents .
docker run -p 8000:8000 --env-file .env.example electricity-agents
```

---

## Key API Endpoints for Frontend Integration

### Health & Readiness
| Method | Path | Purpose |
|---|---|---|
| `GET` | `/health` | Service health, DB check, ML model load status & metrics |
| `GET` | `/ready` | Readiness probe (503 until DB + all 3 models are ready) |

### ML Forecasting & Diagnostics
| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/v1/forecast/demand` | Multi-step demand forecast with P10/P90 bounds |
| `POST` | `/api/v1/forecast/anomalies` | Multivariate anomaly detection (DB window or custom readings) |
| `POST` | `/api/v1/forecast/overload-risk` | Transformer/feeder overload probability & risk tier |
| `GET` | `/api/v1/forecast/models` | Model versions, feature lists, and held-out metrics |
| `POST` | `/api/v1/forecast/models/train` | Retrain & hot-reload all ML models on demand |
| `GET` | `/api/v1/forecast/history` | Persisted forecast summaries for dashboard charts |

### Orchestrator, Agents & Approvals
| Method | Path | Purpose |
|---|---|---|
| `POST` | `/api/v1/runs` | Run `auto`, `full_grid_cycle`, `complaint_triage`, `outage_response`, `asset_health_check`, `forecast_only`, or `field_dispatch` |
| `GET` | `/api/v1/runs` | List past orchestrator runs |
| `GET` | `/api/v1/runs/{run_id}` | Full step trace, findings, conflicts, actions, and approvals |
| `GET` | `/api/v1/runs/approvals/pending` | Pending supervisor approvals queue |
| `POST` | `/api/v1/runs/{run_id}/approvals/{approval_id}` | Approve or reject a gated action (executes on approval) |
| `POST` | `/api/v1/agents/complaints/triage` | Direct Complaint Triage workflow |
| `POST` | `/api/v1/agents/outages/investigate` | Direct Outage Investigation workflow |
| `POST` | `/api/v1/agents/forecast` | Direct Forecasting Agent |
| `POST` | `/api/v1/agents/asset-health` | Direct Asset Health (ML anomalies + overload risk) |
| `POST` | `/api/v1/agents/dispatch` | Direct Field Crew Coordination |

### Standalone Grid State (helpful until connected to your friend's backend)
- `GET /api/v1/state/assets` · `GET /api/v1/state/assets/{asset_id}`
- `GET /api/v1/state/complaints` · `POST /api/v1/state/complaints`
- `GET /api/v1/state/outages`
- `GET /api/v1/state/crews`
- `GET /api/v1/state/work-orders`

Ready-to-use payloads live in [`fixtures/sample_requests.json`](fixtures/sample_requests.json).

---

## Frontend Integration Example (TypeScript / `fetch`)

```ts
const API_BASE = "http://localhost:8000";

export async function runGridAgents(assetId: string) {
  const res = await fetch(`${API_BASE}/api/v1/runs`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      mode: "full_grid_cycle",
      asset_id: assetId,
      horizon_hours: 24,
      requested_by: "ops-dashboard",
    }),
  });
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export async function approveAction(runId: string, approvalId: string, decidedBy: string) {
  const res = await fetch(`${API_BASE}/api/v1/runs/${runId}/approvals/${approvalId}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      decision: "approved",
      decided_by: decidedBy,
      notes: "Confirmed from control room dashboard.",
    }),
  });
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}
```

Set `CORS_ORIGINS` in `.env` to match your friend's frontend URL(s) (e.g., `http://localhost:5173,https://app.example.com`).

---

## Running Tests

```bash
pytest -v
```

---

## Added Modules: Overload Mitigation Advisor & Smart Meter Health Agent

- **Module 1 (`overload_mitigation_advisor.py`)**
  - ML helpers: `app/ml/overload_mitigation/{cause_analyzer,scenario_simulator,recommendation_ranker}.py`
  - Schemas: `app/schemas/overload_mitigation.py`
  - Routes: `POST /api/v1/agents/overload-mitigation` and `POST /api/v1/runs` with `mode="overload_mitigation"`
  - Demonstration risk bands (`LOW <70%`, `MEDIUM 70–<90%`, `HIGH >=90%`) are **mock thresholds**, never official utility limits.
  - All physical switching, disconnection, load transfer, and equipment operations remain blocked for authorized engineer approval.
- **Module 2 (`meter_health_agent.py`)**
  - ML & diagnostic helpers: `app/ml/meter_health/{consumption_forecast,anomaly_detector,consistency_checker,fault_classifier}.py`
  - Tools & fixture: `app/tools/meter_tools.py`, `fixtures/Smart_Meter_Telemetry.csv` (synthetic, NOT verified failures)
  - Schemas: `app/schemas/meter_health.py`
  - Routes: `POST /api/v1/agents/meter-health` and `POST /api/v1/runs` with `mode="meter_health_analysis"`
  - Distinguishes `NORMAL`, `USAGE_ANOMALY`, `DATA_QUALITY_ISSUE`, `COMMUNICATION_FAILURE_SUSPECTED`, `NETWORK_OUTAGE_SUSPECTED`, `METER_FAULT_SUSPECTED`, `INSUFFICIENT_EVIDENCE` — never concludes physical failure or power theft without authorized testing.

### Required External Integration Contracts (Main API, RAG API, Ollama)

| Service | Env Vars | Expected Endpoint & Payload | Fallback When Unconfigured/Down |
|---|---|---|---|
| **Main Application** | `MAIN_BACKEND_URL`, `MAIN_BACKEND_API_KEY` | `GET /api/internal/assets/{asset_id}/mitigation-context?asset_type=...` and `GET /api/internal/meters/telemetry?meter_id=...&transformer_id=...&feeder_id=...` | Local Kurnool SQLite DB / `fixtures/Smart_Meter_Telemetry.csv` (`unavailable_fallback_*`) |
| **RAG Service** | `RAG_SERVICE_URL`, `RAG_SERVICE_API_KEY` | `POST /api/v1/retrieve` with `{ "query": "...", "top_k": 4 }` returning `{ "citations": [{ "source_id", "title", "excerpt", "verification_status", "score" }] }` | Local mock `policy_rules` (`MOCK NOT OFFICIAL`, `unavailable_fallback_local_mock`) |
| **Ollama (Qwen 2.5)** | `LLM_PROVIDER=ollama`, `LLM_MODEL=qwen2.5:7b`, `LLM_BASE_URL=http://127.0.0.1:11434` | `POST /api/chat` | Deterministic structured summary (`llm_enriched: false`) |

