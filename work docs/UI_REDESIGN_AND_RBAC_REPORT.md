# VidyutPravah — UI Redesign, Role Cleanup & RBAC Report

Date: 2026-12-23  
Target repo: `D:\VidyutPravah\electricity-main\` (plus minor off-topic stopword fix in `D:\VidyutPravah\RAG NEW\electricity-rag\`)

---

## 1. Completed Changes

### 1.1 Consumer Map Removed
- Removed `GridMap`, coordinate picking state/fields, and all consumer-side map API calls from `frontend/src/pages/CustomerDashboard.jsx`.
- Reorganized layout into clean summary KPI cards, full-width complaint form, and Active/Resolved complaint tables with no empty gaps.
- Preserved `latitude` / `longitude` columns in PostgreSQL (`core.consumers`, `core.complaints`, etc.) intact for future use.

### 1.2 Voice Bot Removed (Text AI Assistant Preserved)
- Removed `ComplaintBot`, microphone buttons, voice controls, and the 2-column bot wrapper from `frontend/src/pages/CustomerDashboard.jsx`.
- Preserved the text-based **AI Service Assistant** in its own top-nav tab (`assistant`), backed by `POST /api/v1/assistant/ask-knowledge` and `KnowledgeAnswerCard` (clean Markdown + collapsed **View Sources** + safety notices).

### 1.3 Staff Roster Relocated to Administrator + Backend RBAC Enforced
- Removed the Staff Roster tab and `listEmployees()` call from `frontend/src/pages/EmployeeDashboard.jsx`.
- Added a full **Staff Roster** tab (`staff`) to `frontend/src/pages/AdminDashboard.jsx` showing:
  - KPIs: Total Staff, Available Now, Active Tasks, Completed Tasks.
  - Human-approved **Assign Field Task** form (`POST /api/v1/admin/tasks`).
  - Filters by substation and availability.
  - Per-employee availability, substation allocation, shift, assigned/active/resolved complaints, active/completed tasks, and workload level (`HIGH`/`MEDIUM`/`LOW`).
  - Table of all assigned field tasks across staff.
- Added **My Tasks** tab (`tasks`) to `frontend/src/pages/EmployeeDashboard.jsx` backed by `GET /api/v1/tasks/mine` and `PATCH /api/v1/tasks/{task_id}/status`.
- Enforced permissions strictly at the backend:
  - `GET /api/v1/admin/employees`, `GET /api/v1/admin/tasks`, `GET /api/v1/admin/rag/documents` require `administrator` (`403` for Staff & Consumer).
  - `GET /api/v1/tasks/mine` and `PATCH /api/v1/tasks/{task_id}/status` allow Staff to view/update **only** tasks assigned to themselves (`403` for Consumer or another employee's task).
  - `GET /api/v1/complaints` scopes Staff strictly to `assigned_employee_id == user["sub"]`.
  - `GET /api/v1/complaints/{complaint_id}` requires authentication and enforces ownership (`403` if Consumer requests another consumer's complaint or Staff requests a complaint not assigned to them).
  - `PATCH /api/v1/complaints/{complaint_id}/status` blocks Staff from modifying another employee's assigned complaint (`403`) and restricts reassignment to Administrators.
  - `GET /api/v1/map/network` scopes Employee map complaints strictly to `assigned_employee_id == user["sub"]`.

### 1.4 Horizontal Top Navigation
- Moved module navigation into the sticky header (`frontend/src/components/layout/Topbar.jsx` + `frontend/src/App.jsx`) with icons, active-tab bottom highlight, smooth hover transitions, and horizontal scroll responsiveness on narrow viewports.
- Removed the old `.demo-banner` and Admin inner tab bar.
- Preserved actual modules and live PostgreSQL data with no hardcoded stats, sample admin name, demo-mode banner, or `localStorage` state architecture.
  - **Administrator:** Demand Forecasting, Live Grid Map, Staff Roster, Knowledge & Docs, Complaints, AI Agents & Evals, Assets & Audit
  - **Staff:** My Assignments, My Tasks, Outage Verification
  - **Consumer:** My Complaints, AI Assistant

### 1.5 Blue–Green Colour Theme
- Updated `frontend/src/styles/index.css` and `frontend/src/components/charts/ForecastChart.jsx` to retain the blue identity while adding restrained emerald green, teal, and subtle blue-green gradients on clean light backgrounds (`#f3f9f8` / white panels, soft shadows).
- Preserved semantic status colours: Green (Normal/Resolved), Amber (Warning/Pending), Red (Critical/Overload), Blue (Information/In Progress).

### 1.6 RAG Improvements Preserved + Off-Topic Stopword Fix
- Preserved clean Markdown rendering, zero leaked retrieval/debug fields (`retrieved_chunks`, `relevance_score`, `similarity_score`, `evidence_found`, `status`), collapsed **View Sources**, internal-document filtering (`electricity-agents-integration-guide.pdf` excluded), and safety/draft disclaimers.
- Fixed an off-topic false positive caught during QA where `"Give me a recipe for spicy chicken biryani with saffron rice"` matched `"Give ticket number..."` in `Consumer Communication Templates`: added common framing filler words (`give`, `me`, `tell`, `please`, `make`, `want`, `need`, `show`, `find`, `get`, `know`, `your`, `our`, `their`, `my`) to `_STOPWORDS` in `RAG NEW/electricity-rag/app/retrieval/retriever.py`.

---

## 2. Files Modified & Created

### Main Backend (`D:\VidyutPravah\electricity-main\backend\app\`)
- Modified `database/repositories.py` — live per-employee workload/complaint/task stats + `list_tasks(assigned_employee_id=...)`
- Modified `api/routes/admin.py` — `require_roles("administrator")` on `/employees`, `/tasks`, `/rag/documents`
- Created `api/routes/tasks.py` — scoped `GET /api/v1/tasks/mine` & `PATCH /api/v1/tasks/{task_id}/status`
- Modified `api/routes/complaints.py` — employee scoping on `GET /complaints`, ownership/role enforcement on `GET /complaints/{complaint_id}` and `PATCH /complaints/{complaint_id}/status`
- Modified `api/routes/map.py` — employee complaint scoping on `GET /api/v1/map/network`
- Modified `main.py` — mounted `task_routes.router` under `/api/v1`

### Main Frontend (`D:\VidyutPravah\electricity-main\frontend\src\`)
- Modified `services/mainApiService.js` — `askKnowledge()`, `listMyTasks()`, `updateTaskStatus()`
- Modified `styles/index.css` — blue–green theme palette, sticky header, responsive `.vp-topnav-*` navigation tabs
- Modified `components/layout/Topbar.jsx` — horizontal hoverable tabs with icons
- Modified `components/charts/ForecastChart.jsx` — blue-teal chart styling
- Modified `App.jsx` — lifted per-role `activeTab`, wired `navItems`, removed `.demo-banner`
- Modified `pages/CustomerDashboard.jsx` — removed map & voice bot, balanced layout, preserved text AI Assistant
- Modified `pages/EmployeeDashboard.jsx` — removed Staff Roster, added `tasks` tab, scoped to own assignments
- Modified `pages/AdminDashboard.jsx` — top-nav driven tabs + complete `staff` roster & task assignment view

### RAG Sub-Repo (`D:\VidyutPravah\RAG NEW\electricity-rag\`)
- Modified `app/retrieval/retriever.py` — expanded `_STOPWORDS` with conversational framing terms so off-topic queries reject cleanly

---

## 3. Verification Results

- **Production build:** `npm run build` passed cleanly (`vite build`, 305 modules, `dist/assets/index-CCauPHdV.css` 53.17 kB, `dist/assets/index-6kVPST7T.js` 649.82 kB, exit code `0`).
- **Source hygiene checks (`Select-String`):**
  - `CustomerDashboard.jsx`: 0 code references to `GridMap`, `ComplaintMap`, `ComplaintBot`, `SpeechRecognition`, `getNetworkMap`, `latitude`, `longitude`, `pickedCoords`, `Mic`, `microphone`, or `voice`.
  - `EmployeeDashboard.jsx`: 0 code references to `listEmployees`, `Staff Roster`, `listAllTasks`, `admin/tasks`, or `admin/employees`.
  - Entire `src/`: 0 imports of `ComplaintBot` or `ComplaintMap`.
- **Live 3-Role E2E Test Suite (`verify_3role_rbac.py`):** **39 / 39 PASSED**
  - Health: Main API (`:8000`), Agents API (`:8001`), RAG API (`:8002/api/rag/health`), Vite proxy (`:5173/health`) all HTTP `200`.
  - Auth: Admin (`ADM-001`), Staff (`EMP-001`, `EMP-002`), and Consumer (`KUR-MTR-000001`) tokens issued cleanly.
  - Admin: Dashboard counts, Staff Roster (32 staff + live workload fields), task creation & listing, `completed_tasks` increment reflection, GIS Map (`4 SS / 12 FD / 16 DT / 400 masked meters / 58 active outages / 100 complaints`), RAG docs (8 active, 70 chunks, integration guide excluded), RAG ask (clean Markdown, 0 leaked keys/text, 5 sources), Forecasting (`KUR-F01`, 24 points, peak 41.94 kVA), Multi-Agent Coordinate, Meter Health, Safety Evaluations (**25 / 25 passed**).
  - Staff RBAC: `403` on `/admin/employees`, `/admin/tasks`, `/admin/rag/documents`; `/complaints` scoped strictly to `EMP-001` (29 rows); `403` when `EMP-001` tries to read or mutate another staff member's complaint; GIS map scoped to 29 `EMP-001` complaints; `/tasks/mine` scoped; `EMP-002` excluded from & blocked (`403`) from mutating `EMP-001`'s task; `EMP-001` transitions task `OPEN → IN_PROGRESS → COMPLETED`.
  - Consumer RBAC: `403` on `/admin/employees`, `/admin/tasks`, `/tasks/mine`, `/consumers`, `/complaints`, `/admin/rag/documents`, and reading another user's complaint; `/consumers/me` and `/complaints/mine` scoped to self; text AI Knowledge Assistant returns clean Markdown with 0 leaked debug tokens and 5 sources; off-topic recipe query cleanly returns `insufficient_evidence` (`evidence=False`, `sources=0`).
- **Database cleanup:** Temporary QA tasks (`TASK-B400C118`, `TASK-F189C606`) and their audit logs deleted (`core.tasks` back to `0` rows).

---

## 4. Remaining Limitations & Notes

1. **No new reference screenshot attached on this request:** Only the earlier RAG bug screenshot (`media_1797974224539_04578ec6.png`) existed in context, so the horizontal top navigation bar follows your written requirements and preserves the existing VidyutPravah dark header brand style blended into the new blue–green theme.
2. **Automated browser visual inspection blocked:** Chrome remote debugging is disabled (`C:\Users\soman\AppData\Local\Google\Chrome\User Data\DevToolsActivePort` ENOENT), so visual screenshots could not be captured automatically. You can inspect live at `http://localhost:5173/` or enable `chrome://inspect/#remote-debugging` for automated visual QA.
3. **LLM provider not configured:** `OPENAI_API_KEY` is blank in `electricity-rag/.env` (and `ollama` is not installed), so RAG runs in honest `grounded_summary` mode rather than a hosted LLM. Setting `OPENAI_API_KEY` enables LLM-synthesized responses automatically.
4. **Unused legacy component files left on disk:** `frontend/src/components/bot/ComplaintBot.jsx` and `frontend/src/components/map/ComplaintMap.jsx` are no longer imported anywhere; they were left in place to avoid unrequested file deletion.
5. **Embedding-only off-topic edge case:** Without an LLM reranker, off-topic queries that happen to share generic action words (e.g., `"fix"`) with operational manuals can still pass the vector threshold + token-overlap guard.
6. **Hardcoded Vite chunk size warning:** `vite build` notes the main JS bundle is 649.82 kB (non-fatal warning; code-splitting can be added later if desired).
