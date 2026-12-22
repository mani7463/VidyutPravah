# VidyutPravah — Smart Electricity Distribution, Demand Forecasting & Consumer Service Assistant

> **Prototype Disclaimer (PS-03 / Kurnool Dataset):** Datasets, RAG demonstration documents (`PS03-DOC-01..07`), and simulated feeder/transformer topology lines are **synthetic prototype artifacts** for decision-support demonstration. Predictions are model inferences — **not** verified utility measurements or automated switching instructions.

---

## Architecture Overview

VidyutPravah consists of **four decoupled services** communicating over REST:

```text
React 19 + Vite Frontend (:5173)
        │  (/api/v1/* via Vite dev proxy)
        ▼
Main Backend Gateway — FastAPI (:8000)   [electricity-main/backend]
  ├── PostgreSQL 16 + pgvector (:5436) — schemas: raw, core, demo
  ├── REST ──► Multi-Agent & ML Service (:8001)  [electricity-agents-share(main-1)/electricity-agents]
  │               ├── Local SQLite DB (electricity_agents.db, WAL mode, auto-seeded)
  │               ├── ML Suites: models/correct/, electricity_ml/ (Models 1–5), models/v6/
  │               └── Calls Main (:8000) & RAG (:8002/api/rag/retrieve)
  └── REST ──► Centralized RAG Service (:8002)   [RAG NEW/electricity-rag]
                  ├── Shared PostgreSQL (:5436) — schema: rag (384d HNSW cosine index)
                  └── Embeddings: intfloat/multilingual-e5-small
```

### Repository Layout
```text
VidyutPravah/
├── electricity-main/                              # Main FastAPI gateway (:8000) + React/Vite frontend (:5173)
│   ├── backend/                                   # Auth (scrypt + HS256 JWT), RBAC, GIS map API, RAG presenter, migrations
│   ├── frontend/                                  # Consumer, Staff & Admin dashboards (blue-green theme, Leaflet GIS)
│   ├── contracts/                                 # OpenAPI & mock contracts
│   └── docker-compose.yml                         # Docker PostgreSQL + pgvector container (port 5436)
├── electricity-agents-share(main-1)/electricity-agents/  # Multi-Agent orchestrator & ML service (:8001)
│   ├── app/                                       # Agents, safety guards, ML providers, FastAPI routes
│   ├── electricity_ml/                            # Provided Models 1–5 package (run_all.py regenerates .joblib)
│   ├── fixtures/                                  # Smart_Meter_Telemetry.csv & demo fixtures
│   ├── migrations/                                # SQLite schema migrations
│   └── tests/                                     # Agent, guard, ML & API pytest suite
├── RAG NEW/electricity-rag/                       # Centralized RAG service (:8002)
│   ├── app/                                       # Ingestion, chunking, E5 embeddings, pgvector retrieval, synthesis
│   ├── documents/demo/                            # Approved/demo operational guidance documents (PS03-DOC-01..07)
│   ├── migrations/                                # pgvector SQL migrations
│   └── tests/                                     # Retrieval, multilingual & API pytest suite
├── correct datasets/                              # Canonical synthetic Kurnool seed CSVs (4 SS, 12 FD, 16 DT, 400 meters)
├── work docs/                                     # Setup, integration, QA & audit logs
├── FINAL_PROJECT_AUDIT.md                         # Full 7-phase pre-hackathon technical audit
├── .env.example                                   # Sanitized root env reference
└── .gitignore                                     # Excludes .env, secrets, DB binaries, .joblib, caches & logs
```

---

## Prerequisites
- **Docker Desktop** (for PostgreSQL 16 + `pgvector` on port `5436`)
- **Python 3.12+** (`uv` recommended for fast virtualenvs)
- **Node.js 20+** and `npm`

---

## Quick Start (Local Development)

### 1. Configure Environment Files
Copy each `.env.example` to `.env` inside its respective directory and replace placeholder values (never commit `.env` files):

```powershell
Copy-Item "electricity-main\.env.example" "electricity-main\.env"
Copy-Item "electricity-main\frontend\.env.example" "electricity-main\frontend\.env"
Copy-Item "electricity-agents-share(main-1)\electricity-agents\.env.example" "electricity-agents-share(main-1)\electricity-agents\.env"
Copy-Item "RAG NEW\electricity-rag\.env.example" "RAG NEW\electricity-rag\.env"
```

- Set matching `POSTGRES_PASSWORD` / `DATABASE_URL` in `electricity-main\.env` and `RAG NEW\electricity-rag\.env`.
- Set a strong random `JWT_SECRET_KEY` and local demo login passwords (`DEFAULT_CONSUMER_PASSWORD`, `DEFAULT_EMPLOYEE_PASSWORD`, `DEFAULT_ADMIN_PASSWORD`) in `electricity-main\.env`.
- *(Optional)* Set `OPENAI_API_KEY` in `RAG NEW\electricity-rag\.env` to enable live OpenAI synthesis (`gpt-4o-mini`). When left blank, the RAG service runs in honest **`grounded_summary` fallback mode** strictly citing retrieved passages.

### 2. Start PostgreSQL + pgvector (Docker)
```powershell
Set-Location "electricity-main"
docker compose up -d postgres
```

### 3. Install Dependencies & Regenerate Excluded Artifacts
Large binary ML artifacts (`*.joblib`) and duplicate CSV folders are excluded from Git (GitHub enforces a 100 MB file limit). Regenerate them once after cloning:

```powershell
# Main Backend venv
Set-Location "electricity-main\backend"
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
# Seed PostgreSQL from /correct datasets/ (after creating tables/migrations)
.\.venv\Scripts\python.exe scripts\seed_correct_datasets.py

# Frontend deps
Set-Location "..\frontend"
npm install

# Agents & ML venv + regenerate models
Set-Location "..\..\electricity-agents-share(main-1)\electricity-agents"
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
# Copy canonical correct datasets if running train_correct.py locally:
Copy-Item -Recurse "..\..\correct datasets" ".\data\correct_datasets" -Force
.\.venv\Scripts\python.exe electricity_ml\run_all.py
.\.venv\Scripts\python.exe -m app.ml.train_correct

# RAG venv
Set-Location "..\..\RAG NEW\electricity-rag"
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
```

### 4. Run All 4 Services (4 PowerShell Terminals)

```powershell
# Terminal 1 — Centralized RAG API (:8002)
Set-Location "RAG NEW\electricity-rag"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8002

# Terminal 2 — Multi-Agent & ML API (:8001)
Set-Location "electricity-agents-share(main-1)\electricity-agents"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8001

# Terminal 3 — Main Backend Gateway (:8000)
Set-Location "electricity-main\backend"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# Terminal 4 — React Vite Frontend (:5173)
Set-Location "electricity-main\frontend"
npm run dev
```

Open **`http://localhost:5173/`**.

---

## Role-Based Dashboards & Safety Guardrails

| Role | Login Identifier Format | Modules & Permissions |
|------|-------------------------|------------------------|
| **Consumer** | `KUR-MTR-000001`..`000400` | **My Complaints**, **AI Assistant** (text-only RAG Q&A; no map, no voice bot). Scoped strictly to own meter & complaints (`403` on staff/admin routes). |
| **Staff** | `EMP-001`..`032` | **My Assignments** (own complaints + scoped GIS map), **My Tasks** (`/tasks/mine`), **Outage Verification** (restoration gate `POL03`/`TEST-22`). No Staff Roster access (`403`). |
| **Administrator** | `ADM-001` | **Demand Forecasting**, **Live Grid Map** (4 SS / 12 FD / 16 DT / 400 masked meters, clustering, fullscreen), **Staff Roster** (32 staff, workload & human-approved task assignment), **Knowledge & Docs** (document ingestion), **Complaints**, **AI Agents & Evals** (25/25 safety checks), **Assets & Audit**. |

**Non-negotiable Safety Guardrails:**
- Automatic crew dispatch blocked (`POST /api/v1/assistant/coordinate` rejects `auto_dispatch=true` with HTTP `400`).
- Physical electrical switching / load transfer blocked (`POL07`, `physical_actions_blocked=true`).
- Unverified power restoration blocked (`POL03` / `TEST-22`).
- Consumer PII masked in shared and map views (`POL06`).
- Internal developer docs excluded from RAG answers at the backend boundary.

---

## Verification Commands
```powershell
# Frontend production build
Set-Location "electricity-main\frontend"; npm run build

# Health endpoints
Invoke-RestMethod http://127.0.0.1:8000/health
Invoke-RestMethod http://127.0.0.1:8001/health
Invoke-RestMethod http://127.0.0.1:8002/api/rag/health

# Sub-repo test suites
Set-Location "electricity-agents-share(main-1)\electricity-agents"; .\.venv\Scripts\python.exe -m pytest -q
Set-Location "..\..\RAG NEW\electricity-rag"; .\.venv\Scripts\python.exe -m pytest -q
```

See [FINAL_PROJECT_AUDIT.md](FINAL_PROJECT_AUDIT.md) for full architecture tables, ML metrics, dataset audit, known limitations, and test results.
