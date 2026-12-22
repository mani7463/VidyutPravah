# VidyutPravah — End-to-End Integration & Live Stack Log

**Date:** 2026-12-23  
**Architecture:** 3 independent FastAPI services + React/Vite frontend + single shared PostgreSQL (`pgvector/pgvector:pg16`)

---

## 1. Live Service Topology

| Service | Directory | Port | Role |
| --- | --- | --- | --- |
| **React Frontend** | `D:\VidyutPravah\electricity-main\frontend` | `5173` | Talks ONLY to Main API (`/api/v1` via Vite proxy) |
| **Main API Gateway** | `D:\VidyutPravah\electricity-main\backend` | `8000` | JWT auth, PostgreSQL `raw`/`core`/`demo`, consumer/employee/admin APIs, proxies RAG & Agents, Agent compatibility routes |
| **Multi-Agent & ML Service** | `D:\VidyutPravah\electricity-agents-share(main-1)\electricity-agents` | `8001` | 11 specialized agents, 12 ML models (`electricity_ml` 1–5 + `models/v6/` + `models/correct/`), `LLM_PROVIDER=none` (deterministic synthesis) |
| **Centralized RAG Service** | `D:\VidyutPravah\RAG NEW\electricity-rag` | `8002` | **Retrieval-only** (`POST /api/rag/retrieve`, NO LLM generation in RAG), `pgvector` schema `rag`, `intfloat/multilingual-e5-small` (384d) |
| **Shared PostgreSQL + pgvector** | Docker `vidyutpravah-postgres` | `5436` | Isolated schemas: `raw`, `core`, `ai`, `rag`, `demo` (`vector` v1.0.0) |

---

## 2. Database Loaded from `D:\VidyutPravah\correct datasets\`

Seeded via `backend/scripts/seed_correct_datasets.py`:

- `core.substations`: **4** (`KUR-SS-01`..`04`)
- `core.feeders`: **12** (`KUR-F01`..`KUR-F12`)
- `core.transformers`: **16** (`KUR-DT-01`..`KUR-DT-16`)
- `core.feeder_transformer_links`: **48**
- `core.network_connections`: **32** | `core.contingency_assessments`: **32**
- `core.administrators`: **1** (`ADM-001`, password scrypt-hashed)
- `core.employees`: **32** (`EMP-001`..`032`, shared demo password scrypt-hashed)
- `core.consumers`: **400** (`KUR-MTR-000001`..`000400`, shared demo password scrypt-hashed, `masked_name` stored)
- `core.weather_calendar`: **1,460**
- `core.feeder_hourly_readings`: **105,120** | `core.transformer_daily_readings`: **5,840** | `core.ml_predictions`: **28**
- `core.outages`: **82** unique events | `core.complaints`: **99** unique complaint IDs (from 354 joined rows in `incidents_complaints_evidence.csv`, including English/Telugu/Romanized Telugu) | `core.evidence`: **178** | `core.load_alerts`: **354**
- `core.maintenance_operations`: **26** | `core.tasks`: **0** (schema ready)
- `raw.source_catalog`: **290**
- `demo.scenarios_rules_tests`: **94** (isolated F-12 scenario & 25 evaluation tests)
- `rag.documents`: **9** | `rag.document_chunks`: **72** (`vector(384)` HNSW cosine index, `intfloat/multilingual-e5-small`)

---

## 3. Demo Login Credentials (Hashed with scrypt in PostgreSQL)

| Role | Identifier | Password |
| --- | --- | --- |
| **Consumer** | `KUR-MTR-000001` (or any `KUR-MTR-000001`..`000400`) | `consumer123` |
| **Employee** | `EMP-001` (or any `EMP-001`..`EMP-032`) | `employee123` |
| **Administrator** | `ADM-001` (or `admin@vidyutpravah.in`) | `admin123` |

*(Configured via `electricity-main/.env`; raw CSV password columns are never stored.)*

---

## 4. Key Wiring & Fixes Completed

- **Retrieval-only RAG integration:** Adapted `electricity-agents/app/clients/rag_client.py` to call `POST http://localhost:8002/api/rag/retrieve` (instead of `/api/v1/retrieve`), returning ranked chunks + citations (`document_name`, `page_number`, `section`, `version`, `draft_status`, `rule_type`, `relevance_score`) with **no LLM call inside RAG**.
- **Consumer complaint pipeline:** `POST /api/v1/complaints` immediately saves the complaint to PostgreSQL (`core.complaints`), pulls the consumer's meter/feeder/transformer snapshot, queries Centralized RAG (`POST /api/rag/retrieve`) against admin-ingested documents, forwards retrieved citations to Multi-Agent Coordinator (`POST /api/v1/ps03/coordinate`), and persists `rag_context_json` and `agent_analysis_json` (`auto_actions_taken = 0`, `staff_approval_required = true`).
- **Admin RAG document ingestion:** `POST /api/v1/admin/rag/documents/upload`, `GET /api/v1/admin/rag/documents`, `DELETE /api/v1/admin/rag/documents/{id}`, and `POST /api/v1/admin/rag/retrieve` cover all requested categories: Guidelines, Predictive Measures, Procedures, Safety, Communication, Feeder Operations, Outage Measurements, and Escalation Rules.
- **Agents compatibility endpoints:** Added `backend/app/api/internal/agent_compat.py` (`/api/assets`, `/api/assets/{id}/telemetry`, `/api/complaints/{id}/status`, `/api/webhooks/agent-runs`, `/api/internal/assets/{id}/mitigation-context`, and `/api/internal/meters/telemetry` returning `404` so `MeterHealthAgent` falls back cleanly to its 14 bundled smart-meter fixtures).
- **Local ML rebuild:** Re-ran `electricity_ml/run_all.py` so Models 1, 2, and 4 load cleanly alongside Models 3, 5, `models/v6/`, and `models/correct/` under Python 3.12 / scikit-learn 1.10.0 (`1,150` indexed evidence records).
- **Frontend UI upgrade:** Live JWT login, Consumer complaint submission + auto-refreshing DB status + RAG citations, Employee Kurnool map + live status updates + Outage restoration gate, Admin command center with SVG Forecast/Telemetry charts (`hourly_points`/`daily_points` + P10–P90 bands + 70%/90% mock risk lines + heatwave slider), Overload Mitigation advisory, Meter Health, Multilingual Clustering, F-12 Scenario, 25 Evals, HITL Approvals, Audit Logs, and Admin RAG Document Upload UI.
- **Telemetry sync:** Copied `correct datasets\telemetry.csv` (42.8 MB) into `electricity-agents\data\correct_datasets\`.

---

## 5. Run Commands (Windows PowerShell)

```powershell
# 1. PostgreSQL (pgvector:pg16 on port 5436)
cd D:\VidyutPravah\electricity-main
docker compose up -d postgres

# 2. Centralized RAG (:8002)
cd "D:\VidyutPravah\RAG NEW\electricity-rag"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8002

# 3. Multi-Agent & ML (:8001)
cd "D:\VidyutPravah\electricity-agents-share(main-1)\electricity-agents"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8001

# 4. Main API Gateway (:8000)
cd D:\VidyutPravah\electricity-main\backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# 5. React Frontend (:5173)
cd D:\VidyutPravah\electricity-main\frontend
npm run dev
```

*(Open http://localhost:5173/ for the UI. Swagger docs: Main `:8000/docs`, Agents `:8001/docs`, RAG `:8002/docs`.)*

---

## 6. Known Limitations (Honest Notes)

- Risk bands (`LOW < 70%`, `MEDIUM 70%–<90%`, `HIGH ≥ 90%`) and assumed PF `0.92` are synthetic hackathon demo thresholds — NOT official utility limits.
- `correct datasets/` does not contain 30-min smart-meter interval rows; `MeterHealthAgent` falls back to its bundled 14-meter fixture (`fixtures/Smart_Meter_Telemetry.csv`, 834 rows).
- Existing `documents/demo/PS03-DOC-01..07` are draft synthetic documents; official utility-approved PDFs should be uploaded under tier `approved` for production use.
- `LLM_PROVIDER=none` is active in Agents for deterministic synthesis (swap to `ollama`, `openai`, `gemini`, or `anthropic` via `electricity-agents/.env` when ready).
