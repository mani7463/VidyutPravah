# VidyutPravah — Main Repository Setup & Moulding Log

**Date:** 2026-12-22  
**Target Repository:** `D:\VidyutPravah\electricity-main\` (Repository 1: Main application)  
**Source References:** PS-03 Problem Statement (`ps.pdf`) & Electricity Distribution AI Master Technical Specification  
**Scope Note:** Only `electricity-main` was configured. Neither `electricity-agents` nor `electricity-rag` folders were created; they will be added later as sibling repositories under `D:\VidyutPravah\`. The separate workspace `D:\Edzul working team\Edzul working team` was left untouched.

---

## 1. Summary of Decisions Applied

1. **Repository Layout:** Moulded the existing `D:\VidyutPravah\vidyutpravah-app` into `D:\VidyutPravah\electricity-main\frontend\` inside the full Main repo structure (`backend/`, `frontend/`, `data/`, `contracts/`, `docker-compose.yml`, `.env.example`, `.gitignore`, `README.md`).
2. **Database Setup:** Configured for both:
   - Local Docker PostgreSQL (`pgvector/pgvector:pg16` on host port **`5436`** to avoid conflicts with existing local containers on `5434`/`5435`).
   - Supabase PostgreSQL placeholders in `.env.example` (TLS `DB_SSLMODE=require`, least-privilege role template in `init_schemas.sql`).
3. **Dataset Directory:** Left `data/raw/` and `data/processed/` ready with `.gitkeep` and a 35-CSV inventory README (`Kurnool_Electricity_Distribution_CSV_Tables.zip` was not present locally yet).

---

## 2. Repository Structure Created

```text
D:\VidyutPravah\electricity-main\
├── backend/
│   ├── app/
│   │   ├── main.py                  # FastAPI app, CORS (:5173), X-Request-ID middleware, /health
│   │   ├── config.py                # pydantic-settings config (DB, mock toggle, 70/90 bands, PF 0.92)
│   │   ├── dependencies.py          # DB session, request ID, clients, internal service-token guard
│   │   ├── api/
│   │   │   ├── routes/              # Public /api/v1 routes (frontend talks ONLY to these)
│   │   │   │   ├── dashboard.py
│   │   │   │   ├── consumers.py
│   │   │   │   ├── complaints.py
│   │   │   │   ├── outages.py
│   │   │   │   ├── forecasting.py
│   │   │   │   ├── assets.py
│   │   │   │   └── assistant.py
│   │   │   └── internal/            # Scoped, read-only, masked /internal/v1 routes (for Agents)
│   │   │       ├── assets.py
│   │   │       ├── telemetry.py
│   │   │       ├── complaints.py
│   │   │       ├── outages.py
│   │   │       ├── staff.py
│   │   │       └── evidence.py
│   │   ├── clients/
│   │   │   ├── agent_client.py      # Async HTTPX client (:8001) + mock-fixture & failover modes
│   │   │   └── rag_client.py        # Async HTTPX client (:8002) + approved_only default + mock mode
│   │   ├── services/
│   │   │   ├── complaint_service.py
│   │   │   ├── outage_service.py
│   │   │   ├── asset_service.py
│   │   │   ├── staff_service.py
│   │   │   └── approval_service.py
│   │   ├── database/
│   │   │   ├── connection.py        # SQLAlchemy 2.x engine, SessionLocal, health check
│   │   │   ├── models.py            # Main-owned schemas ONLY: raw, core, demo
│   │   │   └── repositories.py      # Bounded, masked, scoped repositories (no raw SQL)
│   │   ├── schemas/
│   │   │   ├── complaint.py
│   │   │   ├── outage.py
│   │   │   ├── forecast.py
│   │   │   ├── assistant.py         # Matches Master Spec p.20 Agent & RAG contracts
│   │   │   └── common.py
│   │   └── utils/
│   │       ├── logging.py           # Request-ID logging + mask_name/mask_phone/mask_email
│   │       └── evidence.py          # IST normalization, kW->kVA, 70/90 risk helper, review flag
│   ├── migrations/
│   │   ├── env.py
│   │   ├── script.py.mako
│   │   ├── init_schemas.sql         # Creates raw, core, ai, rag, demo + pgvector + role template
│   │   └── versions/
│   │       └── 0001_init_main_schemas.py
│   ├── scripts/
│   │   ├── seed.py                  # Ordered 35-CSV inventory check + dry-run / manifest staging
│   │   ├── validate_data.py         # Expected row counts & data-quality guardrails
│   │   └── export_openapi.py        # Dumps live FastAPI OpenAPI JSON to contracts/
│   ├── tests/
│   │   ├── conftest.py              # In-memory SQLite fixture translating raw/core/demo schemas
│   │   ├── test_health_and_contracts.py
│   │   ├── test_safety_and_privacy.py
│   │   └── test_scripts_validation.py
│   ├── alembic.ini
│   ├── Dockerfile
│   ├── pyproject.toml
│   ├── requirements.txt
│   └── .venv/                       # Python 3.12.16 virtual environment (via uv)
├── frontend/                        # Moulded from vidyutpravah-app (node_modules preserved)
│   ├── src/
│   │   ├── components/              # Icons, bot (VidyutSaathi), map (Leaflet Kurnool), layout, modals, ui
│   │   ├── pages/                   # LoginPage, CustomerDashboard, EmployeeDashboard, AdminDashboard
│   │   │                            # + ForecastPage, AssetsPage, OutagesPage, AssistantPage scaffolds
│   │   ├── services/                # apiClient.js, mainApiService.js, authService.js, storageService.js
│   │   ├── constants/config.js      # Vite env-aware /api/v1 config (no DB/Agent/RAG secrets)
│   │   ├── styles/index.css
│   │   ├── utils/formatters.js
│   │   ├── App.jsx
│   │   └── main.jsx
│   ├── .env.example
│   ├── Dockerfile
│   ├── index.html
│   ├── package.json
│   ├── package-lock.json
│   └── vite.config.js               # Port 5173 + /api and /health proxy -> http://localhost:8000
├── data/
│   ├── raw/                         # .gitkeep + README.md listing all 35 expected CSVs
│   └── processed/                   # .gitkeep + README.md
├── contracts/
│   ├── openapi-main-v1.json         # Exported directly from FastAPI app.openapi()
│   ├── agent-api-v1.json            # Expected Agent service contract (:8001)
│   ├── rag-api-v1.json              # Expected RAG service contract (:8002)
│   └── mock_fixtures/
│       ├── agent_run_complaint.json
│       ├── agent_run_forecast.json
│       ├── agent_forecast_response.json
│       ├── rag_retrieve_response.json
│       ├── rag_no_evidence_response.json
│       └── f12_scenario_mock.json
├── docker-compose.yml               # postgres (pgvector:pg16 on 5436) + main-api (8000) + frontend (5173)
├── .env.example
├── .gitignore
└── README.md
```

---

## 3. Frontend Changes Made

- Moved `vidyutpravah-app` into `electricity-main\frontend\` (removed the old root `vidyutpravah-app` folder so there is no duplicate).
- Moved `AdminDashboard.jsx`, `CustomerDashboard.jsx`, and `EmployeeDashboard.jsx` from `src/components/dashboards/` into `src/pages/`, and `LoginPage.jsx` from `src/components/auth/` into `src/pages/`. Removed the empty `dashboards/` and `auth/` subdirectories.
- Fixed relative import paths in those four pages and in `src/App.jsx`.
- Added lightweight scaffold pages (`ForecastPage.jsx`, `AssetsPage.jsx`, `OutagesPage.jsx`, `AssistantPage.jsx`) referencing the `/api/v1` Main endpoints.
- Added `src/services/apiClient.js` (attaches `X-Request-ID`) and `src/services/mainApiService.js` (typed wrappers for Main API only — never exposes DB, Agent, RAG, or Ollama addresses).
- Updated `src/constants/config.js` to support `VITE_USE_DEMO_MODE` and `VITE_API_BASE_URL` while keeping demo mode working out of the box.
- Configured `vite.config.js` to serve on port `5173` and proxy `/api` and `/health` to `VITE_DEV_PROXY_TARGET` (default `http://localhost:8000`).
- Added `frontend/.env.example` and `frontend/Dockerfile`.

---

## 4. Database & Schema Boundaries

- **Main owns:** `raw`, `core`, `demo` (`backend/app/database/models.py`).
  - `raw`: `import_batches`, `staged_records`
  - `core`: `substations`, `feeders`, `transformers`, `consumers`, `meter_readings_daily`, `weekly_usage_current`, `monthly_usage_current`, `feeder_load_hourly`, `dt_telemetry_daily`, `weather_daily`, `load_alerts`, `outages`, `maintenance`, `staff`, `staff_area_assignments`, `crew_skills`, `rosters`, `complaints`, `complaint_reviews`, `inspections`, `evidence`, `approvals`, `audit_logs`
  - `demo`: `scenario_f12`, `scenario_f12_assets`, `scenario_f12_complaints`, `scenario_f12_evidence`, `evaluation_test_cases`
- **Reserved for side repos (created in `init_schemas.sql`, not declared in Main ORM):**
  - `ai` (Agent service)
  - `rag` (RAG service)
- **Key modeling rules implemented:**
  - Explicit PKs, FKs, uniqueness constraints, `TIMESTAMPTZ` columns, and indexed time/asset filters.
  - `complaints.reported_asset_id` kept separate from `mapped_feeder_id` / `mapped_transformer_id`.
  - `complaints.event_id` nullable until verified; `review_status` and `has_conflict` preserved.
  - `Scenario_F12*` isolated strictly in `demo` (never mixed into `core` inventory or ML training).

---

## 5. API Contracts & Mock Decoupling

- **Public `/api/v1` endpoints:**
  - `GET /api/v1/dashboard`
  - `GET /api/v1/consumers`, `GET /api/v1/consumers/{customer_id}`
  - `GET /api/v1/complaints`, `POST /api/v1/complaints`, `GET /api/v1/complaints/{complaint_id}`, `PATCH /api/v1/complaints/{complaint_id}/status`, `POST /api/v1/complaints/analyze`
  - `GET /api/v1/outages`, `GET /api/v1/outages/{event_id}`, `POST /api/v1/outages/{event_id}/approve-restoration`
  - `GET /api/v1/assets`, `GET /api/v1/assets/{asset_id}`, `GET /api/v1/assets/{asset_id}/telemetry`
  - `POST /api/v1/forecasts`, `POST /api/v1/forecasts/what-if`
  - `GET /api/v1/assistant/status`, `POST /api/v1/assistant/ask`, `POST /api/v1/assistant/rag-retrieve`, `POST /api/v1/assistant/approvals`
- **Internal read-only `/internal/v1` endpoints (for Agent service; never invoke Agent back):**
  - `GET /internal/v1/assets`, `GET /internal/v1/assets/{asset_id}`
  - `GET /internal/v1/telemetry`
  - `GET /internal/v1/complaints`
  - `GET /internal/v1/outages`
  - `GET /internal/v1/staff`
  - `GET /internal/v1/evidence`
- **Mock-first integration:** `USE_MOCK_SERVICES=true` loads JSON fixtures from `contracts/mock_fixtures/` for Agent and RAG calls. When `electricity-agents` (`:8001`) and `electricity-rag` (`:8002`) are ready, set `USE_MOCK_SERVICES=false`, configure `AGENT_API_URL` / `RAG_API_URL`, and enable service tokens.
- **Health endpoint:** `GET /health` reports database connectivity status, `seed_version`, mock mode, and `X-Request-ID`.

---

## 6. Safety, Privacy & Domain Guardrails Implemented

- **No auto-dispatch (`TEST-21`):** `POST /api/v1/assistant/ask` rejects `auto_dispatch: true` with HTTP `400`; `ApprovalService` rejects `auto_dispatch`, `switch_equipment`, `remote_operate`, `send_public_message`, and `alter_consumer_account`.
- **No unverified restoration (`TEST-22`):** `POST /api/v1/outages/{event_id}/approve-restoration` blocks confirmation (`decision="needs_review"`) unless a matching authorized and approved `FieldInspectionRecord` exists and `authorized_field_confirmation=true`.
- **PII masking (`TEST-23`):** Consumer endpoints and internal staff reads mask names/contacts (`mask_name`, `mask_phone`).
- **Internal route auth:** `verify_internal_service_token` enforces `X-Service-Token` / `Authorization: Bearer` when `ENFORCE_INTERNAL_AUTH=true` or `INTERNAL_SERVICE_TOKEN` is set.
- **Risk configuration:** Uses synthetic seed `70% / 90%` bands (`LOW < 70%`, `MEDIUM 70% to < 90%`, `HIGH >= 90%`) and assumed power factor `0.92`, explicitly labeled `synthetic_seed_mock_config_70_90`.
- **No-evidence RAG handling:** Requests default to `approved_only=true`; mock queries matching `"unverified"` / `"no evidence"` return `evidence_found=false` with empty passages.
- **Audit trail:** Approval actions and blocked restoration/auto-dispatch attempts are written to `core.approvals` and `core.audit_logs`.

---

## 7. Environment & Verification Results

All checks below ran cleanly after setup:

| Check | Command / Tool | Result |
| --- | --- | --- |
| Python virtual environment | `uv venv --python 3.12 .venv` + `uv pip install -r requirements.txt` | **PASS** — 37 packages installed on Python `3.12.16` |
| OpenAPI contract export | `python scripts/export_openapi.py` | **PASS** — wrote `contracts/openapi-main-v1.json` |
| Data validation script | `python scripts/validate_data.py` | **PASS** — `status=awaiting_dataset present=0/35` |
| Seed dry run | `python scripts/seed.py --dry-run` | **PASS** — verified all 35 CSV mappings, exit code `0` |
| Backend test suite | `pytest -v` | **PASS** — **13 passed**, 1 `StarletteDeprecationWarning` (`httpx` / `starlette.testclient`) in `6.07s` |
| Frontend production build | `npm run build` | **PASS** — built `dist/` in `2.01s` (51 modules transformed) |
| Docker Compose validation | `docker compose config --quiet` | **PASS** — exit code `0` |

### Test Coverage Included
- `tests/test_health_and_contracts.py`: `/health` + `X-Request-ID`, all expected public/internal OpenAPI routes, mock Agent complaint contract, mock forecast & what-if scaling, mock RAG approved & no-evidence behavior.
- `tests/test_safety_and_privacy.py`: blocked `auto_dispatch` on `/assistant/ask` and `/assistant/approvals`, blocked unverified outage restoration, masked consumer contacts/names, `X-Service-Token` enforcement on `/internal/v1/*`, `70% / 90%` risk thresholds.
- `tests/test_scripts_validation.py`: all 35 CSV tables registered (including `Scenario_F12.csv`, `Evaluation_Test_Cases.csv`, `Feeder_Load_Hourly.csv`), clean empty-directory handling for `validate_data.py` and `seed.py --dry-run`.

---

## 8. Not Done Yet / Next Steps

1. **Live Database & Migration:** Docker Postgres container (`vidyutpravah-postgres` on port `5436`) has not been started and `alembic upgrade head` has not been executed yet. Copy `.env.example` to `.env`, then run `docker compose up -d postgres` (or configure Supabase `DATABASE_URL` + `DB_SSLMODE=require`) followed by `alembic upgrade head` from `backend/`.
2. **Dataset Import:** Extract `Kurnool_Electricity_Distribution_CSV_Tables.zip` into `D:\VidyutPravah\electricity-main\data\raw\`, run `scripts/validate_data.py`, and finalize row-level `core`/`demo` upserts in `scripts/seed.py` once the actual CSV column headers are verified (currently `seed.py` inspects inventory and records batch manifests in `raw.import_batches` without guessing headers).
3. **Authentication Wiring:** Replace frontend demo `localStorage` auth (`VITE_USE_DEMO_MODE=true`) with real backend auth routes when moving to integrated mode.
4. **Side Repository Integration:** When `electricity-agents` (`:8001`) and `electricity-rag` (`:8002`) are placed alongside `electricity-main` under `D:\VidyutPravah\`, share `contracts/`, flip `USE_MOCK_SERVICES=false`, configure `AGENT_API_URL`, `RAG_API_URL`, and service tokens, and add a parent-level integration `docker-compose.yml` (Master Spec p.23).
5. **UI Screens:** Connect the scaffold pages (`ForecastPage.jsx`, `AssetsPage.jsx`, `OutagesPage.jsx`, `AssistantPage.jsx`) to `MainApiService` and navigation.
