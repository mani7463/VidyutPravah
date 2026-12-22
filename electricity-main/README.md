# VidyutPravah — Main Application (`electricity-main`)

Smart Electricity Distribution, Demand Forecasting and Consumer Service Assistant (**PS-03**).

This repository implements **Repository 1 (`electricity-main`)** from the Master Technical Specification:
operational data ownership (`raw`, `core`, `demo` schemas), the React frontend (`:5173`),
the FastAPI gateway (`:8000`), human-in-the-loop approval workflows, audit logging, and versioned
API contracts/mock fixtures so `electricity-agents` (`:8001`) and `electricity-rag` (`:8002`) can be
developed independently and connected later over REST.

> **Important:** Do **not** create `electricity-agents` or `electricity-rag` inside this repository.
> They sit as sibling repositories under `D:\VidyutPravah\` once ready.

---

## Architecture Boundaries

```text
React Frontend (:5173)
  └── talks ONLY to Main API (/api/v1 on :8000)

Main API (FastAPI :8000)
  ├── Public routes:   /api/v1/{dashboard, consumers, complaints, outages, forecasts, assets, assistant}
  ├── Internal routes: /internal/v1/{assets, telemetry, complaints, outages, staff, evidence}  (read-only, masked, bounded; NEVER calls Agents)
  ├── Owns DB schemas: raw, core, demo
  └── Calls via HTTPX: electricity-agents (:8001) & electricity-rag (:8002) — mock fixtures enabled by default
```

## Directory Structure

```text
electricity-main/
  backend/
    app/
      main.py, config.py, dependencies.py
      api/routes/       dashboard, consumers, complaints, outages, forecasting, assets, assistant
      api/internal/     telemetry, complaints, assets, outages, staff, evidence
      clients/          agent_client.py, rag_client.py
      services/         complaint_service, outage_service, asset_service, staff_service, approval_service
      database/         connection.py, models.py, repositories.py
      schemas/          complaint.py, outage.py, forecast.py, assistant.py, common.py
      utils/            logging.py, evidence.py
    migrations/         env.py, init_schemas.sql, versions/0001_init_main_schemas.py
    scripts/            seed.py, validate_data.py, export_openapi.py
    tests/              health/contract, safety/privacy, seed/validate tests
    Dockerfile, requirements.txt, alembic.ini, pyproject.toml
  frontend/
    src/
      components/       Icons, bot (VidyutSaathi), map (Leaflet Kurnool), layout, modals, ui
      pages/            LoginPage, CustomerDashboard, EmployeeDashboard, AdminDashboard + Forecast/Assets/Outages/Assistant scaffolds
      services/         apiClient.js, mainApiService.js, authService.js, storageService.js
      constants/        config.js
      styles/           index.css
      utils/            formatters.js
      App.jsx, main.jsx
    vite.config.js, package.json, Dockerfile, .env.example
  data/
    raw/                place extracted 35 Kurnool synthetic CSVs here
    processed/
  contracts/
    openapi-main-v1.json
    agent-api-v1.json
    rag-api-v1.json
    mock_fixtures/
  docker-compose.yml
  .env.example, .gitignore, README.md
```

---

## Local Setup (Windows PowerShell)

### 1. Configure environment

```powershell
Copy-Item .env.example .env
```

Adjust `DATABASE_URL` for either:
- **Local Docker PostgreSQL (`pgvector:pg16` on port `5436`)** — default in `.env.example`
- **Supabase PostgreSQL** — set `DATABASE_URL` to your least-privilege `main` role and `DB_SSLMODE=require`

### 2. Start Local Database (optional while running in mock/SQLite test mode)

```powershell
docker compose up -d postgres
```

> `backend/migrations/init_schemas.sql` automatically creates `raw`, `core`, `ai`, `rag`, `demo` schemas and enables `vector` (`pgvector`) on first boot. Port `5436` is used by default to avoid conflicts with other local Postgres instances.

### 3. Run Backend (FastAPI `:8000`)

```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

Swagger UI: `http://localhost:8000/docs`

Run migrations when PostgreSQL is up:

```powershell
.\.venv\Scripts\alembic.exe upgrade head
```

Run tests:

```powershell
.\.venv\Scripts\pytest.exe
```

### 4. Validate & Stage Dataset

Extract `Kurnool_Electricity_Distribution_CSV_Tables.zip` into `data/raw/`, then:

```powershell
cd backend
.\.venv\Scripts\python.exe scripts/validate_data.py
.\.venv\Scripts\python.exe scripts/seed.py --dry-run
```

### 5. Run Frontend (React + Vite `:5173`)

```powershell
cd frontend
npm run dev
```

UI runs at `http://localhost:5173` and proxies `/api` and `/health` to `http://localhost:8000`.

---

## First Handoff Checklist for Agent & RAG Teammates

- `contracts/openapi-main-v1.json` — Main API OpenAPI contract (includes `/internal/v1/*` read tools)
- `contracts/agent-api-v1.json` & `contracts/mock_fixtures/agent_*.json` — expected Agent service contract
- `contracts/rag-api-v1.json` & `contracts/mock_fixtures/rag_*.json` — expected RAG service contract
- `backend/migrations/init_schemas.sql` — isolated schemas (`raw`/`core`/`demo` for Main, `ai` for Agent, `rag` for RAG)
- `USE_MOCK_SERVICES=true` by default; flip to `false` and set `AGENT_API_URL`, `RAG_API_URL`, and service tokens when connecting live services.

## Non-Negotiable Safety & Privacy Rules

- No live grid connection, remote switching, auto-dispatch, automatic public messages, or consumer account changes.
- Consumer names and contact placeholders are masked in shared/internal API views (`TEST-23`).
- Restoration confirmation is blocked without matching authorized field confirmation (`TEST-22`).
- Automatic crew dispatch requests are blocked by policy (`TEST-21`).
- Synthetic seed risk bands are `LOW < 70%`, `MEDIUM 70%–<90%`, `HIGH >= 90%` (assumed PF `0.92`) — clearly labeled as mock configuration, not official utility limits.
- `Scenario_F12*` remains isolated in schema `demo` and never enters `core` inventory or ML training.
