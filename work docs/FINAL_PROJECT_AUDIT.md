# VidyutPravah — Final Comprehensive System Audit

**Audit Date:** 2026-12-23 (IST)  
**Project Root:** `D:\VidyutPravah\`  
**Problem Statement:** PS-03 — Smart Electricity Distribution, Demand Forecasting & Consumer Service Assistant (Kurnool Prototype)  
**Security Note:** No passwords, API keys, JWT secrets, tokens, or complete database connection strings are included in this report.

---

## 1. Complete Project Architecture

VidyutPravah uses a **4-component decoupled microservice architecture**:

```text
[Browser / React 19 + Vite :5173]
         │  (/api/v1/* proxied via Vite dev server)
         ▼
[Main Backend Gateway — FastAPI :8000]  (electricity-main/backend)
   ├── Owned PostgreSQL schemas: raw, core, demo  (127.0.0.1:5436)
   ├── Read/Compat contracts for Agents: /internal/v1/* and /api/*
   ├── REST client ──► [Multi-Agent & ML Service — FastAPI :8001]
   │                      ├── Local SQLite DB: electricity_agents.db (WAL)
   │                      ├── Trained ML Suites: models/correct/, electricity_ml/, models/v6/
   │                      └── Outbound REST back to Main (:8000) & RAG (:8002/api/rag/retrieve)
   └── REST client ──► [Centralized RAG Service — FastAPI :8002]
                          ├── Shared PostgreSQL schema: rag (pgvector HNSW 384d)
                          └── Embedding model: intfloat/multilingual-e5-small
```

- **Strict separation of concerns:** The React frontend communicates **only** with the Main Backend (`/api/v1/*`). It never calls Agents (`:8001`), RAG (`:8002`), or PostgreSQL directly.
- **No automatic switching / dispatch:** Safety gates enforce human engineer approval for switching, load transfers, crew dispatch (`POL07` / `TEST-21`), and supply restoration confirmation (`POL03` / `TEST-22`).
- **Workspace hygiene:** Separate unrelated project (`d:\Edzul working team\Edzul working team`) and its Docker PostgreSQL containers (`:5434`, `:5435`) are completely isolated from VidyutPravah (`:5436`).

---

## 2. Actual Technology Stack

| Layer | Technology | Declared Versions / Details |
|-------|------------|-----------------------------|
| **Frontend** | React, Vite, Leaflet, Leaflet.markercluster, `react-markdown`, `remark-gfm` | React `^19.0.0`, Vite `^6.0.0`, Leaflet `^1.9.4`, MarkerCluster `^2.0.0`, `react-markdown` `^10.1.0`, `remark-gfm` `^4.0.1` |
| **Main Backend (`:8000`)** | Python 3.12.16, FastAPI, Uvicorn, Pydantic v2, SQLAlchemy 2, Psycopg 3, Alembic, HTTPX | `fastapi>=0.115.0`, `sqlalchemy>=2.0.35`, `psycopg[binary]>=3.2.0`, `httpx>=0.27.0`, `python-multipart>=0.0.9` |
| **Multi-Agent & ML (`:8001`)** | Python 3.12.16, FastAPI, Uvicorn, NumPy, Pandas, scikit-learn, Joblib, Matplotlib, Seaborn, SQLite3 | `scikit-learn>=1.5.0`, `pandas>=2.2.0`, `numpy>=1.26.0`, `joblib>=1.4.0` |
| **Centralized RAG (`:8002`)** | Python 3.12.16, FastAPI, SQLAlchemy 2, pgvector, PyMuPDF, python-docx, sentence-transformers, OpenAI SDK | `pgvector>=0.3.0`, `PyMuPDF>=1.24.0,<2.0`, `sentence-transformers>=3.0.0`, `openai>=1.40.0`, `reportlab>=4.0.0` |
| **Primary Database** | PostgreSQL 16.16 (Debian, Docker) + `pgvector` 1.0.0 | Image `pgvector/pgvector:pg16`, container `vidyutpravah-postgres` (healthy) |
| **Agent Local DB** | SQLite 3 (WAL mode, `PRAGMA foreign_keys = ON`) | File `electricity_agents.db` (25,747,456 bytes) |
| **Authentication** | Salted `scrypt` (`n=16384, r=8, p=1`) + HS256 JWT (stdlib HMAC-SHA256) | `exp=86400s`; stored in browser `sessionStorage` |

---

## 3. Database Architecture & Table Relationships

### 3.1 Runtime Configuration (Redacted)
| Service | Deployment | Dialect | Host & Port | Database / File | Schemas Owned |
|---------|------------|---------|-------------|-----------------|---------------|
| Main Backend (`:8000`) | **Docker** (`vidyutpravah-postgres`, local) | `postgresql+psycopg` | `localhost:5436` (container `:5432`) | `vidyutpravah` | `raw`, `core`, `demo` |
| RAG Service (`:8002`) | **Same Docker container** (shared DB) | `postgresql+psycopg` | `localhost:5436` (container `:5432`) | `vidyutpravah` | `rag` |
| Agent Service (`:8001`) | **Local file** (separate DB) | `sqlite` | local filesystem | `./electricity_agents.db` | default SQLite |
| Frontend (`:5173`) | Browser only | None | N/A | `sessionStorage` (JWT only) | N/A |

- **Extensions in PostgreSQL:** `plpgsql 1.0`, `vector 1.0.0`.
- **Shared vs separate:** Main Backend and RAG Service share **one** Docker PostgreSQL 16.16 database (`vidyutpravah`, NOT Supabase and NOT host-installed PG). **The Multi-Agent Service uses a separate local SQLite database** (`electricity_agents.db`) and fetches live operational records from Main Backend via HTTP (`MAIN_BACKEND_URL=http://localhost:8000`) and RAG via HTTP (`RAG_SERVICE_URL=http://localhost:8002`).
- **Vector storage:** PostgreSQL `pgvector` table `rag.document_chunks` with 384-dimensional cosine HNSW index `ix_rag_chunks_embedding_hnsw` (`USING hnsw (embedding vector_cosine_ops)`), plus btree composite indexes on `(category, verification_status)`, `(document_id, page_number)`, and `(category, is_active)`.
- **Connection pooling & transactions:**
  - **Main Backend:** SQLAlchemy `create_engine` with `pool_pre_ping=True`, `pool_size=10`, `max_overflow=10`, `autoflush=False`, `autocommit=False`, `expire_on_commit=False`. Per-request `Session` yielded and closed in `finally`.
  - **RAG Service:** SQLAlchemy `create_engine` with `pool_pre_ping=True` (SQLAlchemy defaults: `pool_size=5`, `max_overflow=10`), context-managed `get_db_session()` that commits on success and rolls back on exception.
  - **Agents Service:** No connection pool — per-context `sqlite3.connect(..., timeout=30.0, check_same_thread=False)` with `PRAGMA journal_mode = WAL`, `PRAGMA foreign_keys = ON`, commit on success, rollback on exception, close on exit.
- **Hardcoded data / `localStorage` audit:** Active frontend modules use **zero** `localStorage` and **zero** mock databases (`VITE_USE_DEMO_MODE=false`, `USE_MOCK_SERVICES=false`). `apiClient.js` uses `sessionStorage` strictly for the signed JWT session. Legacy files `src/services/storageService.js` and `src/pages/ForecastPage.jsx` still exist on disk but are **not imported anywhere** in the active app.

### 3.2 PostgreSQL Schemas, Tables, PKs, FKs & Actual Row Counts (28 Tables)

| Schema.Table | Row Count | Primary Key | Foreign Keys |
|--------------|-----------|-------------|--------------|
| `core.substations` | **4** | `substation_id` | — |
| `core.feeders` | **12** | `feeder_id` | `substation_id → core.substations` |
| `core.transformers` | **16** | `transformer_id` | `primary_feeder_id → core.feeders`, `substation_id → core.substations` |
| `core.feeder_transformer_links` | **48** | `id` | `feeder_id → core.feeders`, `transformer_id → core.transformers` |
| `core.consumers` | **400** | `service_number` | `baseline_feeder_id → core.feeders`, `substation_id → core.substations`, `transformer_id → core.transformers` |
| `core.employees` | **32** | `employee_id` | `substation_id → core.substations` |
| `core.administrators` | **1** | `admin_id` | — |
| `core.weather_calendar` | **1,460** | `id` | `substation_id → core.substations` |
| `core.feeder_hourly_readings` | **105,120** | `id` | `feeder_id → core.feeders` |
| `core.transformer_daily_readings` | **5,840** | `id` | `transformer_id → core.transformers` |
| `core.ml_predictions` | **28** | `id` | — |
| `core.outages` | **82** | `event_id` | — |
| `core.complaints` | **100** *(97 SYNTHETIC, 2 demo alert, 1 LIVE_APP)* | `complaint_id` | Soft link (no hard FK, preserves `SYN-SERVI-*` placeholders) |
| `core.evidence` | **178** | `evidence_id` | — |
| `core.load_alerts` | **354** | `alert_id` | — |
| `core.maintenance_operations` | **26** | `source_record_id` | — |
| `core.network_connections` | **32** | `id` | — |
| `core.contingency_assessments` | **32** | `id` | — |
| `core.tasks` | **0** *(live operational table ready)* | `task_id` | — |
| `core.inspections` | **0** | `inspection_id` | — |
| `core.approvals` | **1** | `approval_id` | — |
| `core.audit_logs` | **57** | `id` | — |
| `core.agent_run_logs` | **0** | `run_id` | — |
| `demo.scenarios_rules_tests` | **94** | `id` | — (isolated F-12 + 25 eval cases) |
| `rag.documents` | **10** *(8 active, 2 inactive)* | `document_id` | — |
| `rag.document_chunks` | **161** *(70 active, 91 inactive)* | `chunk_id` | `document_id → rag.documents` |
| `raw.import_batches` | **1** | `batch_id` | — |
| `raw.source_catalog` | **290** | `id` | — |

### 3.3 Agents SQLite Database (`electricity_agents.db` — 31 Tables)
Seeded from legacy `data/kurnool/` (8 feeders, 24 transformers, 183-day horizon) plus fixtures: `assets` (12), `substations` (4), `feeders` (8), `transformers` (24), `consumers` (400), `consumer_daily_usage` (73,200), `feeder_load_hourly` (35,136), `dt_telemetry_daily` (4,392), `weather_daily` (3,294), `kurnool_complaints` (532), `complaints` (8), `outage_events` (88), `outages` (3), `load_alerts` (88), `maintenance_records` (68), `field_inspections` (16), `evidence_records` (20), `policy_rules` (18), `staff_members` (16), `crews` (6), `telemetry_readings` (2,880), `scenario_f12_assets` (4), `scenario_f12_complaints` (26), `scenario_f12_evidence` (4), `scenario_f12_meta` (1), `schema_migrations` (2), `agent_runs`/`approval_requests`/`audit_logs`/`forecast_history`/`work_orders` (0).

---

## 4. API Endpoints & Service Integration

### Main Backend Gateway (`:8000`)
- **Health:** `GET /health`
- **Auth (`/api/v1/auth`):** `POST /consumer/login`, `POST /employee/login`, `POST /admin/login`
- **Dashboard & Assets:** `GET /api/v1/dashboard`, `GET /api/v1/consumers` (Admin/Staff), `GET /api/v1/consumers/me` (Consumer), `GET /api/v1/map/network` (role-scoped GIS), assets & outages endpoints
- **Complaints (`/api/v1/complaints`):** `GET /mine` (Consumer), `GET ""` (Admin all / Staff own), `POST ""` (DB → RAG `/retrieve` → Agents coordinate → DB update), `GET /{complaint_id}` (auth + ownership check), `PATCH /{complaint_id}/status` (Admin any / Staff own), `POST /cluster`
- **Tasks (`/api/v1/tasks`):** `GET /mine` (Staff own / Admin all), `PATCH /{task_id}/status` (Staff own / Admin any)
- **Forecasting (`/api/v1/forecasts`):** `POST /feeder`, `POST /transformer`, `POST /overload-mitigation`, `POST /what-if`
- **Assistant & Agents (`/api/v1/assistant`):** `GET /status`, `POST /ask-knowledge` (sanitized RAG Q&A), `POST /coordinate` (`auto_dispatch=true` blocked HTTP 400), `POST /meter-health`, `POST /f12`, `GET /evaluations`, `GET /models`, `GET /runs`, `GET /approvals/pending`, `POST /runs/{run_id}/approvals/{approval_id}`, `POST /approvals`
- **Admin (`/api/v1/admin`):** `GET /employees` (Admin only, live workload stats), `GET /tasks` (Admin only), `POST /tasks` (Admin only), `GET /rag/categories`, `GET /rag/documents` (Admin only, excludes internal docs), `POST /rag/documents/upload`, `DELETE /rag/documents/{document_id}`, `POST /rag/ask`, `POST /rag/retrieve`, `GET /alerts`, `GET /maintenance`, `GET /audit-logs`, `GET /demo-scenarios`
- **Outbound Agent Compat (`/api/*`):** `GET /api/assets`, `GET /api/assets/{asset_id}`, `GET /api/assets/{asset_id}/telemetry`, `POST /api/complaints/{complaint_id}/status`, `POST /api/webhooks/agent-runs`, `GET /api/internal/meters/telemetry` (returns HTTP 404 intentionally to trigger fixture fallback), `GET /api/internal/assets/{asset_id}/mitigation-context`
- **Internal Read-Only (`/internal/v1/*`):** assets, telemetry, complaints, outages, staff, evidence

### Multi-Agent & ML Service (`:8001`)
- `GET /health`
- `POST /api/v1/correct/{forecast/feeder, forecast/transformer, overload-mitigation, complaints/cluster, scenarios/f12, meter-health}`, `GET /api/v1/correct/{summary, models, consumers/search, employees}`
- `POST /api/v1/ps03/coordinate`, `POST /api/v1/what-if`, `GET /api/v1/evaluations/run`
- `GET /api/v1/ml/{feeder-forecast, transformer-forecast, overload-alerts, anomalies, outage-risks, evidence/{id}, model-performance}`
- `POST /api/v1/v6/{forecast/feeder, forecast/transformer, overload-mitigation, meter-health/demo-eval}`, `GET /api/v1/v6/models`
- `POST /api/v1/runs`, `GET /api/v1/runs`, `GET /api/v1/runs/approvals/pending`, `POST /api/v1/runs/{run_id}/approvals/{approval_id}`

### Centralized RAG Service (`:8002`)
- `GET /api/rag/health`, `GET /api/rag/documents`, `POST /api/rag/documents/upload`, `DELETE /api/rag/documents/{document_id}`, `POST /api/rag/retrieve` (retrieval-only, no LLM), `POST /api/rag/query` (grounded synthesis)

---

## 5. AI Agents & Responsibilities

| Agent | File | Purpose & Integration Status |
|-------|------|------------------------------|
| **Complaint Agent** | `app/agents/complaint_agent.py` | Categorizes complaints & prioritizes urgency for human review (Implemented, Tested) |
| **Outage Agent** | `app/agents/outage_agent.py` | Analyzes outage events & affected assets; blocks unverified restoration (Implemented, Tested) |
| **Forecasting Agent** | `app/agents/forecasting_agent.py` | Requests ML feeder/transformer predictions (Implemented, Tested) |
| **Asset Health Agent** | `app/agents/asset_health_agent.py` | Evaluates DT/feeder overload, oil temp, voltage & anomalies (Implemented, Tested) |
| **Field Coordination Agent** | `app/agents/field_coordination_agent.py` | Matches inspections with staff qualifications & area assignments; never auto-dispatches (Implemented, Tested) |
| **Meter Health Agent** | `app/agents/meter_health_agent.py` | Smart-meter fault vs network outage classification using GBR + IsolationForest + consistency checks (Implemented, Tested on 14-meter fixture) |
| **Overload Mitigation Advisor** | `app/agents/overload_mitigation_advisor.py` | Cause analysis & kVA load-reduction/redistribution ranking; blocks switching (`POL07`) (Implemented, Tested) |
| **PS03 Coordinator / Risk & Field Agents** | `app/agents/ps03_agents.py` | Combines `electricity_ml`, external RAG citations, F-12 isolation & staff matching (Implemented, Tested) |
| **Grid Orchestrator** | `app/agents/orchestrator.py` | Supervisor routing workflows with Validation/Conflict/Approval guards (Implemented, Tested) |

*Note:* `LLM_PROVIDER=none` in `electricity-agents/.env`, so agents run deterministic/rule-based coordination with zero external LLM calls.

---

## 6. ML Models & Algorithms

### 6.1 Active via Main Gateway (`models/correct/` — Trained on `correct datasets/` 12 Feeders / 16 DTs, 365 days)
| Model | Algorithm | Split (Train / Val / Test) | Verified Test Metrics | Genuine? |
|-------|-----------|----------------------------|-----------------------|----------|
| `correct_feeder_demand` | `HistGradientBoostingRegressor` (mean + P10/P90 quantiles) | 71,136 / 15,552 / 16,416 | MAE **0.4289 kVA**, RMSE **0.6473 kVA**, R² **0.9946**, MAPE 4.42% (beats 7d baseline by 37.2% MAE); P10–P90 cov 76.18% | **Yes (trained on synthetic data)** |
| `correct_transformer_demand` | Residual `HistGradientBoostingRegressor` + `GradientBoostingClassifier` (HIGH ≥90%) | 3,952 / 864 / 912 | MAE **0.65 kVA**, RMSE **0.8106 kVA**, R² **0.7902**; Classifier ROC-AUC **0.9926**, F1 **0.8197** | **Yes (trained on synthetic data)** |
| `correct_asset_anomaly` | `StandardScaler` + `IsolationForest` | 4,064 / — / 912 | Flagged rate 0.44%; high-util mean score 0.564 vs normal 0.1617 | **Yes (statistical outliers only)** |

### 6.2 Active for PS03 Evaluations (`electricity_ml/` — Trained on legacy `data/kurnool/` 8 Feeders / 24 DTs, 183 days)
| Model | Algorithm | Verified Holdout Metrics (28d) | Status |
|-------|-----------|--------------------------------|--------|
| Model 1: `FeederDemandRandomForest` v1.0.0 | `RandomForestRegressor` | MAE **15.50 kVA**, RMSE **23.50 kVA**, R² **0.9656** (−52.7% RMSE vs `lag_24h`) | Loaded & Active |
| Model 2: `TransformerDemandResidualRandomForest` v1.1.0 | Residual `RandomForestRegressor` | MAE **20.73 kVA**, RMSE **26.28 kVA**, R² **0.7705** | Loaded & Active |
| Model 3: `OverloadIntelligenceEngine` v1.0.0 | Rule-based POL01 (`<70 / 70–<90 / ≥90%`) + evidence join | 24 DTs assessed | Loaded & Active |
| Model 4: `IsolationForest` v1.1.0 | Seasonal-relative `IsolationForest` (`contamination=0.02`) | 3.14% feeders / 3.15% DTs flagged | Loaded & Active |
| Model 5: `EvidenceBasedOutageRiskEngine` v1.0.0 | Qualitative evidence-based risk (no fabricated probabilities) | 1,150 indexed evidence rows | Loaded & Active |

### 6.3 Online / Auxiliary Models
- **Meter Health Agent (online fit at runtime):** `GradientBoostingRegressor` expected interval consumption + `IsolationForest` (`n_estimators=150`, `contamination=0.04`) + physics consistency checks. Executed on `fixtures/Smart_Meter_Telemetry.csv` (14 meters, 834 rows) because Main returns `404` on `/api/internal/meters/telemetry`.
- **Legacy `models/v6/` artifacts:** 4 trained `.joblib` files on disk (including `v6_consumer_consumption.joblib`), **partially blocked** because `data/kurnool_v6/customers.csv` is missing from disk (caught by `test_v6.py`).
- **Multilingual complaint clustering:** Deterministic transformer/feeder/landmark/rule-based grouping with `POL02` false-merge prevention (`192` complaints → `12` candidate groups; distinct `market` locations kept separate; mapping conflicts retained for human review).

---

## 7. RAG Architecture & LLM Configuration Status

- **Pipeline:** PyMuPDF / python-docx / Markdown loader → section-aware chunker (`chunk_size=800`, `overlap=120`, `max_tokens=450`, `[R]`/`[P]` rule tagging) → `intfloat/multilingual-e5-small` (384-dim embeddings with `query:` / `passage:` prefixes) → PostgreSQL `pgvector` HNSW cosine search (`RAG_SIMILARITY_THRESHOLD=0.78`, `top_k=5`) → internal-doc filter + lexical/category/asset reranker + zero-overlap off-topic guard + Romanised Telugu expansion → delimiter-isolated context assembly → **synthesis** → Main backend `rag_presenter.py` sanitizer → React `KnowledgeAnswerCard.jsx` (`react-markdown` + `remark-gfm`, collapsed **View Sources**).
- **Corpus in PostgreSQL (`rag.documents`):**
  - **8 active documents (70 chunks):** `PS03-DOC-01`..`07` (all `synthetic_demo`, `draft`) + `transformer_feeder_operating_limits_demo.md` (`synthetic_demo`, v2.0).
  - **2 inactive excluded documents (91 chunks):** `electricity-agents-integration-guide.pdf` (89 chunks, `is_active=f` + backend filter) and `legacy_operating_limits_v0_demo.md` (2 chunks, `is_active=f`, `outdated`).
- **LLM Status (CRITICAL HONEST DISCLOSURE):**
  - **`OPENAI_API_KEY` is NOT set** in `RAG NEW/electricity-rag/.env` (`openai_configured: false`).
  - **`LLM_PROVIDER=none`** and `LLM_API_KEY` is blank in `electricity-agents/.env`.
  - **Ollama is not installed/active.**
  - Therefore, RAG Q&A is currently running in **`grounded_summary` fallback mode** — deterministic, citation-backed Markdown extraction strictly from retrieved passages, **NOT live generative LLM output**. Supplying a valid `OPENAI_API_KEY` automatically switches `answer_mode` to `"llm"` (`gpt-4o-mini`).
- **Safety & hygiene verified:** No raw `status`, `evidence_found`, `retrieved_chunks`, `similarity_score`, `chunk_id`, raw filenames, secrets, prompts, or stack traces leak to the UI. Draft/demo warnings remain visible in plain English. Off-topic recipe query cleanly returns `insufficient_evidence` (`evidence_available=false`, `sources=[]`).

---

## 8. Frontend Modules for All Three Roles

- **Top Navigation & Theme:** Sticky blue–green gradient header (`Topbar.jsx` + `App.jsx`) with horizontal hoverable tabs, icons, active bottom indicator, responsive horizontal scrolling, and restrained teal/emerald/blue palette preserving semantic status badges (Green/Amber/Red/Blue). Old `.demo-banner` removed.
- **Consumer (`CustomerDashboard.jsx`):**
  - Tabs: **My Complaints**, **AI Assistant**.
  - Map removed completely; Voice Bot & mic controls removed completely (zero code references remaining).
  - Full-width complaint submission + live Active/Resolved tables (auto-refresh 15s) + preserved text-based AI Service Assistant (`KnowledgeAnswerCard`).
- **Staff (`EmployeeDashboard.jsx`):**
  - Tabs: **My Assignments**, **My Tasks**, **Outage Verification**.
  - Staff Roster completely removed (zero code references to `listEmployees` or roster).
  - Displays only own assigned complaints, own task queue (`/tasks/mine`), scoped Leaflet field GIS map, and restoration verification gate (`POL03`/`TEST-22`).
- **Administrator (`AdminDashboard.jsx`):**
  - Tabs: **Demand Forecasting**, **Live Grid Map**, **Staff Roster**, **Knowledge & Docs**, **Complaints**, **AI Agents & Evals**, **Assets & Audit**.
  - Full **Staff Roster** with live KPIs, human-approved **Assign Field Task** form, substation/availability filters, live complaint/task/workload counts, and all-tasks table.
  - Full **Live Grid GIS Map** (`GridMap.jsx`): 4 SS, 12 FD, 16 DT, 400 clustered masked consumer meters (`leaflet.markercluster`), 58 active outages, simulated SS→DT link disclaimer, cascade filters, and native/CSS Fullscreen presentation mode.
- **Automated Visual QA Limitation:** Chrome DevTools remote debugging is disabled on this machine (`DevToolsActivePort` ENOENT), so automated browser screenshots could **not** be captured. All frontend verification reflects production build (`vite build`), source-code checks, and live API/HMR logs. Also note: no new reference screenshot was attached to the prior redesign request (only the earlier RAG bug screenshot existed in context).

---

## 9. Authentication & Authorization Implementation

- **Password hashing:** Salted `scrypt` (`n=16384, r=8, p=1`, 16-byte random salt, constant-time `hmac.compare_digest`).
- **Tokens:** HS256 JWT (`exp=86400s`) with `sub` and `role` claims; validated via `get_current_user` and `require_roles(...)`.
- **RBAC Enforcement (all verified HTTP `401`/`403` live):**
  - Unauthenticated requests blocked (`401`) on protected endpoints.
  - Consumer blocked (`403`) from `/admin/employees`, `/admin/tasks`, `/admin/rag/documents`, `/tasks/mine`, `/consumers`, `/complaints`, and reading another user's `/complaints/{id}`.
  - Staff blocked (`403`) from `/admin/employees`, `/admin/tasks`, `/admin/rag/documents`, reading/mutating another employee's complaint, and viewing/mutating another employee's task.
  - Admin has full operational visibility and exclusive task-assignment / document-ingestion privileges.
- **PII Protection:** Consumer names and mobile numbers are masked in shared/map views (`mask_name`, `mask_phone`). `password_hash` is never returned in API responses.
- **Dev-only note:** `ENFORCE_INTERNAL_AUTH=false` (empty service tokens) for local single-host dev; enable scoped Bearer tokens before production/cloud deployment.

---

## 10. Dataset Verification (Expected vs Actual)

| Expected Item | PostgreSQL (`correct datasets/`, `:5436`) | Agents SQLite (`data/kurnool/`) | Status / Discrepancy |
|---------------|------------------------------------------|----------------------------------|----------------------|
| **400 consumers** | **400** (`core.consumers`) | 400 (`consumers`) | **MATCH** |
| **4 substations** | **4** (`core.substations`) | 4 (`substations`) | **MATCH** |
| **12 feeders** | **12** (`core.feeders`) | 8 (`feeders`) | **MATCH in PG**; legacy 8 in SQLite |
| **16 transformers** | **16** (`core.transformers`) | 24 (`transformers`) | **MATCH in PG**; legacy 24 in SQLite |
| **32 employees** | **32** (`core.employees`) | 16 (`staff_members`) + 6 `crews` | **MATCH in PG**; legacy 16 in SQLite |
| **1 administrator** | **1** (`core.administrators`) | 0 | **MATCH in PG** |
| **12 months consumer usage** | **0 rows** *(PG has 12 mo of **feeder hourly** [105,120] & **DT daily** [5,840], 2025-12-01..2026-11-30 — NO per-consumer monthly usage table)* | `Monthly_Usage.csv` (1,200) + `Monthly_Usage_Current.csv` (2,800) + `consumer_daily_usage` (73,200 = 90 days) | **DISCREPANCY** — `correct datasets/` lacks per-consumer usage CSV; `data/kurnool_v6/customers.csv` is missing |
| **96 smart meter demo readings** | **0 rows** *(Main returns 404 on `/api/internal/meters/telemetry`)* | `fixtures/Smart_Meter_Telemetry.csv` (**834 rows**, 14 meters) | **DISCREPANCY** — 96-row `customer_meter_interval_demo` lived in missing `data/kurnool_v6/customers.csv` |

*No datasets were modified during this audit.*

---

## 11. Test Results Summary

| Suite / Check | Result | Notes |
|---------------|--------|-------|
| `verify_3role_rbac.py` (Live 3-role E2E & RBAC) | **39 / 39 PASSED** | Verified immediately prior with zero code changes since; covers auth, Admin roster/task/lifecycle, Staff/Consumer `403` isolation, GIS map counts, RAG safety & off-topic guard, forecasting, agents, and 25/25 evaluations. |
| `audit_scenarios.py` (Non-destructive AI/ML/RAG audit) | **24 / 25 script** (**25/25 verified**) | All scenarios passed (`KUR-F01`, `KUR-F12`, `KUR-DT-01`, meter health, overload mitigation `blocked=True`, what-if, clustering, `auto_dispatch` `400`, orchestration, F-12, Romanised Telugu, safety rule, 5× `401` unauth). The 1 script fail was a key-path mismatch (`ev["summary"]["passed"]` vs top-level `ev["passed"]=25, failed=0` — verified manually). |
| `electricity-agents` `pytest` | **40 passed, 1 failed** | 1 failure: `tests/test_v6.py::test_v6_forecasts_and_api_routes` (`FileNotFoundError: data/kurnool_v6/customers.csv`). |
| `electricity-rag` `pytest` | **35 passed, 2 failed** | (1) `test_grounded_answer_and_missing_api_key_handling` expects old `RuntimeError` replaced by safe `grounded_summary` fallback; (2) `test_tokenizer_counts_multilingual_text_and_respects_custom_tokenizer` (`12 > 15` assertion). |
| `electricity-main/backend` `pytest` | **4 passed, 9 failed** | All 9 failures are **stale pre-integration scaffold tests** expecting old mock mode (`use_mock_services=True`), superseded routes (`/api/v1/assistant/ask`, `/api/v1/forecasts`), and old ORM field names. |
| Frontend `npm run build` | **PASSED** (`exit 0`) | 305 modules, `dist/assets/index-6kVPST7T.js` 649.82 kB (non-fatal chunk-size warning), `dist/assets/index-CCauPHdV.css` 53.17 kB. |
| Automated Browser Screenshots | **BLOCKED** | Chrome remote debugging disabled (`DevToolsActivePort` ENOENT). |

---

## 12. Known Bugs & Limitations

1. **No external LLM key configured:** `OPENAI_API_KEY` is blank in RAG `.env` and `LLM_PROVIDER=none` in Agents `.env`, so natural-language Q&A runs in `grounded_summary` mode (honest deterministic extraction).
2. **Dual dataset split (PG vs Agents SQLite):** PostgreSQL holds `correct datasets/` (12 feeders / 16 DTs); Agents SQLite holds legacy `data/kurnool/` (8 feeders / 24 DTs) for `electricity_ml` and `PS03` evaluations. Forecasting via Main Gateway uses `models/correct/` so all 12 feeders & 16 DTs work cleanly.
3. **Missing `data/kurnool_v6/customers.csv`:** Blocks `test_v6.py` and accounts for the missing 12-month consumer usage & 96-row smart-meter demo readings.
4. **Stale unit tests in `electricity-main/backend/tests/`** (9 pre-integration failures) and 1 outdated RAG missing-key test.
5. **Duplicate PDF on disk:** `electricity-agents-integration-guide.pdf` exists in two `documents/demo/` folders (deactivated in DB and blocked at backend, harmless during demos).
6. **Unused legacy frontend files on disk:** `ComplaintBot.jsx`, `ComplaintMap.jsx`, `storageService.js`, `ForecastPage.jsx` remain unimported.
7. **Automated visual screenshots blocked:** Enable `chrome://inspect/#remote-debugging` if automated browser screenshots are needed.
8. **Simulated topology & internal auth:** Map line connections represent database relationships (labeled simulated); `ENFORCE_INTERNAL_AUTH=false` for local dev.

---

## 13. Exact Project Startup Instructions

Open 4 PowerShell terminals (Docker Desktop must be running with `vidyutpravah-postgres` healthy on port `5436`):

```powershell
# Terminal 0 (only if container is stopped)
docker start vidyutpravah-postgres

# Terminal 1 — Centralized RAG API (:8002)
Set-Location "D:\VidyutPravah\RAG NEW\electricity-rag"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8002

# Terminal 2 — Multi-Agent & ML API (:8001)
Set-Location "D:\VidyutPravah\electricity-agents-share(main-1)\electricity-agents"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8001

# Terminal 3 — Main Backend Gateway (:8000)
Set-Location "D:\VidyutPravah\electricity-main\backend"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# Terminal 4 — React Frontend (:5173)
Set-Location "D:\VidyutPravah\electricity-main\frontend"
npm run dev
```

Demo URL: `http://localhost:5173/`  
Demo Accounts (configured in `.env`, scrypt-hashed in PostgreSQL):
- **Consumer:** `KUR-MTR-000001` (or `KUR-MTR-000001`..`000400`) — password from `.env` (`DEFAULT_CONSUMER_PASSWORD`)
- **Staff:** `EMP-001` (or `EMP-001`..`032`) — password from `.env` (`DEFAULT_EMPLOYEE_PASSWORD`)
- **Administrator:** `ADM-001` — password from `.env` (`DEFAULT_ADMIN_PASSWORD`)

---

## 14. Hackathon Demonstration Workflow

1. **Consumer Portal:** Log in as `KUR-MTR-000001` → verify clean blue–green UI with **no map and no voice bot** → submit a multilingual complaint → switch to **AI Assistant** → ask `"What safety precautions apply during low voltage?"` and `"takkuva voltage vaste current poindi ani cheppavacha"` → expand **View Sources** (no raw debug fields) → try an off-topic recipe question to demonstrate safe abstention.
2. **Administrator Portal:** Log in as `ADM-001` → **Demand Forecasting** (`KUR-F01` 24h curve + `KUR-DT-01` 7d + Overload Mitigation showing `physical_actions_blocked=true`) → **Live Grid Map** (4 SS / 12 FD / 16 DT / 400 clustered masked meters, toggle substation filter, simulated link disclaimer, **Fullscreen**) → **Staff Roster** (32 staff, live workload, assign a field task to `EMP-001`) → **Knowledge & Docs** (8 active clean docs, upload category buttons) → **AI Agents & Evals** (run Coordinate, Meter Health, **25/25** safety evaluations).
3. **Staff Portal:** Log in as `EMP-001` → verify **no Staff Roster tab** → **My Assignments** (only `EMP-001`'s 29 assigned complaints) → **My Tasks** (update newly assigned task `OPEN → IN_PROGRESS → COMPLETED`) → **Outage Verification** (demonstrate restoration gate refusing unverified closure).
4. **Consumer Verification:** Refresh Consumer portal to show live synchronized status update.

---

## 15. Final Presentation-Readiness Verdict

**Verdict: CONDITIONALLY READY — Approved for Live Hackathon Demo (with Transparent Disclaimers)**

### Status Breakdown
- **Implemented & Live-Tested:** 4-service integration, shared PostgreSQL + `pgvector` HNSW, strict 3-role RBAC (`401`/`403`), Consumer map/voice-bot removal, Admin Staff Roster relocation + task workflow, blue–green theme & horizontal top nav, Leaflet GIS map with clustering/fullscreen/PII masking, RAG backend sanitization + off-topic guard + Romanised Telugu expansion, `models/correct/` + `electricity_ml` Models 1–5 + safety guardrails (`25/25` evals passed, switching & auto-dispatch blocked).
- **Simulated / Demonstration-Only:** Kurnool datasets (`synthetic`), `PS03-DOC-01..07` (`synthetic_demo`, `draft`), map SS→DT line links (`is_simulated=true`), smart-meter fixture (`Smart_Meter_Telemetry.csv`, 14 meters).
- **Pending / Optional Before Production:** Add `OPENAI_API_KEY` (and/or enable `LLM_PROVIDER`) to upgrade RAG from `grounded_summary` fallback to live LLM generation; restore `data/kurnool_v6/customers.csv` if 12-month consumer usage & 96-row demo are required; refresh 9 stale scaffold tests in `electricity-main/backend/tests/`; enable `ENFORCE_INTERNAL_AUTH=true` + HTTPS for production deployment; perform manual visual walkthrough at `http://localhost:5173/` (or enable Chrome remote debugging for automated screenshots).
