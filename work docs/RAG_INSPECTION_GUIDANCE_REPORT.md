# VidyutPravah — RAG-Assisted Field Inspection Guidance Report

**Date:** 2026-12-23 (IST)  
**Feature:** RAG-Assisted Field Inspection Guidance (Consumer → RAG → PostgreSQL → Admin → Assigned Staff)

---

## 1. Modified & Newly Created Files

### Backend (`D:\VidyutPravah\electricity-main\backend\app\`)
- **Created** `utils/inspection_guidance.py` — Complaint-specific PII-free RAG query builder, structured guidance extractor (`inspection_priorities`, `possible_causes` labeled *Unverified — Field Inspection Required*, `safety_precautions`, `required_verification`, `escalation_guidance`), internal/outdated/unverified document filter, unsafe switching phrase filter, and non-duplicative per-card routing reusing `rag_presenter.py` helpers.
- **Modified** `api/routes/complaints.py`:
  - `POST /api/v1/complaints` now builds a complaint-specific query using description, category, language, feeder, transformer, substation, area, landmark, and latest DT utilisation snapshot (excluding consumer PII), calls Centralized RAG once (`query_answer`), forwards passages to Multi-Agent Coordinator, and stores structured `inspection_guidance` in `core.complaints.rag_context_json` (never blocks complaint save if RAG fails/times out).
  - **Added** `GET /api/v1/complaints/{complaint_id}/guidelines` (Admin or assigned Staff only; `403` for other Staff/Consumers; auto-generates & persists on first open for older complaints).
  - **Added** `POST /api/v1/complaints/{complaint_id}/guidelines/refresh` (Admin or assigned Staff only; re-queries RAG and persists updated guidance + audit log).
  - **Added** `POST /api/v1/complaints/{complaint_id}/observations` (Admin or assigned Staff only; stores timestamped, unverified field observations in `agent_analysis_json["field_observations"]` with `restoration_confirmed: false`).
  - `PATCH /api/v1/complaints/{complaint_id}/status` now also records optional `note` inside `agent_analysis_json["field_observations"]` without automatically confirming supply restoration.

### Frontend (`D:\VidyutPravah\electricity-main\frontend\src\`)
- **Modified** `services/mainApiService.js` — Added `getComplaintGuidelines()`, `refreshComplaintGuidelines()`, `addComplaintObservation()`.
- **Created** `components/rag/ComplaintGuidelinesPanel.jsx` — Collapsible **RAG Recommended Guidelines** panel with loading, insufficient-evidence, and service-unavailable states, honest mode & verification badges, safety disclaimer banner, 5 structured cards, inner expandable **Reference Citations**, **Refresh Guidelines** button, and **Field Observations** log form.
- **Modified** `pages/EmployeeDashboard.jsx` — Added expandable **RAG Recommended Guidelines** accordion button & full-width row beneath each assigned complaint in **My Assignments** (no dropdown selector for guidelines).
- **Modified** `pages/AdminDashboard.jsx` — Added inline **Assign Staff** dropdown (`PATCH /api/v1/complaints/{id}/status`) and expandable **RAG Recommended Guidelines** accordion in the **Complaints** tab.
- **Modified** `styles/index.css` — Added `.vp-guide-*` blue–green theme styles matching `KnowledgeAnswerCard`.

---

## 2. Database Schema Changes

**None required.** Reused existing PostgreSQL JSON columns in `core.complaints`:
- `core.complaints.rag_context_json["inspection_guidance"]` — stores the structured, presentation-safe guidance payload & citations.
- `core.complaints.agent_analysis_json["field_observations"]` — stores timestamped, author-attributed unverified observations (`unverified_observation: true`, `restoration_confirmed: false`).

No migrations or dataset modifications were performed.

---

## 3. API Endpoints & Request/Response Examples

| Method | Endpoint | Auth / RBAC | Purpose |
|--------|----------|-------------|---------|
| `POST` | `/api/v1/complaints` | Consumer / Auth | Saves complaint, auto-queries RAG, persists `inspection_guidance` |
| `GET` | `/api/v1/complaints/{id}/guidelines` | Admin or assigned Staff (`403` others, `401` unauth) | Returns structured guidance, citations & observations |
| `POST` | `/api/v1/complaints/{id}/guidelines/refresh` | Admin or assigned Staff | Re-queries RAG, updates stored guidance, logs audit entry |
| `POST` | `/api/v1/complaints/{id}/observations` | Admin or assigned Staff | Appends unverified field observation (`restoration_confirmed: false`) |
| `PATCH` | `/api/v1/complaints/{id}/status` | Admin (any + reassign) or assigned Staff | Updates complaint status & optionally appends observation note |

### Example `GET /api/v1/complaints/{complaint_id}/guidelines` Response
```json
{
  "complaint_id": "CMP-20261223-C1B38D",
  "answer_mode": "grounded_summary",
  "evidence_available": true,
  "verification_summary": "Draft — Pending Engineer Approval",
  "possible_causes_label": "Unverified — Field Inspection Required",
  "safety_disclaimer": "AI-assisted recommendations support inspection preparation only. They do NOT authorize electrical switching, physical load transfers, disconnection, or supply restoration without authorized field verification and approval.",
  "inspection_priorities": [
    "Review the duration and recurrence count of the alerts alongside ambient summer evening temperature conditions. [4]",
    "Check downstream phase balance, voltage complaint clusters, and feeder-level forecast load. [4]"
  ],
  "possible_causes": [
    "fault; several DTRs on one feeder suggests an 11 kV fault. [6]"
  ],
  "safety_precautions": [
    "Only authorised, qualified field personnel wearing approved protective equipment may perform live substation, feeder, or transformer inspections and switching actions. [3]",
    "Never instruct untrained staff or consumers to open transformer enclosures or operate utility equipment. [3]"
  ],
  "required_verification": [
    "Assign crew after human confirmation. [6]",
    "Isolate, repair and restore. [6]",
    "Verify with consumers and close. [6]"
  ],
  "escalation_guidance": [
    "High-Load Alert Band: Forecast load between 95% and 100% of demo nominal rating — notify network planning/risk review. [1]"
  ],
  "sources": [
    {
      "ref": 1,
      "title": "Transformer & Feeder Operating Limits",
      "category_label": "Operating Limits & Safety",
      "page": 1,
      "section": "1. Illustrative Feeder Load Alert Bands",
      "status_label": "Demonstration Document",
      "rule_badge": "",
      "excerpt": "In this synthetic demo workflow: - Normal Demo Band..."
    }
  ],
  "notices": [
    "Some referenced guidance is in draft status and awaits formal engineer approval before operational use."
  ]
}
```
*(Zero `chunk_id`, `embedding`, `similarity_score`, `relevance_score`, raw filenames, API keys, or stack traces returned.)*

---

## 4. End-to-End Workflow

1. **Consumer** registers a complaint (`POST /api/v1/complaints`).
2. **Main Backend** persists the complaint in PostgreSQL immediately (`core.complaints`).
3. **RAG Retrieval** constructs a PII-free query from description, category, language, feeder, DT, substation, location & DT utilisation snapshot, queries Centralized RAG (`:8002/api/rag/query`), and builds sanitized structured recommendations using OpenAI LLM if configured or honest `grounded_summary` fallback otherwise. *(Failures/timeouts degrade gracefully to `unavailable` without blocking complaint creation.)*
4. **Persistence** stores `inspection_guidance` in `rag_context_json` and forwards retrieved citations to the Multi-Agent Coordinator (`:8001`).
5. **Administrator** reviews the complaint in **Complaints**, assigns an eligible staff member via the inline dropdown (`PATCH /api/v1/complaints/{id}/status`), and can also inspect/refresh guidelines.
6. **Assigned Staff** opens **My Assignments**, clicks **RAG Recommended Guidelines** to expand the accordion, inspects structured guidance + **Reference Citations**, optionally clicks **Refresh Guidelines**, and records **Field Observations** (tagged *Unverified Observation*, `restoration_confirmed: false`).
7. **Status Update & Safety Gate:** Updating status or completing a task never automatically confirms supply restoration (`POL03`/`TEST-22` outage verification gate remains separate).

---

## 5. Screenshots Note

Automated visual screenshots of the staff dashboard could **not** be captured because Chrome DevTools remote debugging is disabled on this machine (`C:\Users\soman\AppData\Local\Google\Chrome\User Data\DevToolsActivePort` missing). You can visually inspect the live expandable **RAG Recommended Guidelines** panel at `http://localhost:5173/` (`EMP-001` / `employee123` → **My Assignments** → **RAG Recommended Guidelines**).

---

## 6. Test Execution Report (15 / 15 PASSED)

| # | Test Case | Expected Result | Actual Result | Status |
|---|-----------|-----------------|---------------|--------|
| 1 | Low-voltage complaint | Saved with HTTP 201 + `UNDER_REVIEW` | `HTTP 201`, `CMP-20261223-C1B38D`, `UNDER_REVIEW` | **PASS** |
| 2 | Meter-related complaint | Saved with HTTP 201 + `UNDER_REVIEW` | `HTTP 201`, `CMP-20261223-2014E6`, `UNDER_REVIEW` | **PASS** |
| 3 | Romanised Telugu complaint | Saved & retrieves multilingual guidance | `HTTP 201`, `evidence=True`, `6` sources, `grounded_summary` | **PASS** |
| 4 | Structured guidelines generated & stored | All 12 required fields, 0 debug/PII leaks | `missing=[]`, `leaks=[]`, `priorities=5 causes=2 safety=5 ver=3 esc=4 sources=6` | **PASS** |
| 5 | Persist across refresh/re-login | Same stored timestamp & payload | `same_timestamp=True` after fresh admin login | **PASS** |
| 6 | Admin assigns complaint to staff | Assignee set to `EMP-001`, HTTP 200 | `HTTP 200`, `assignee=EMP-001` | **PASS** |
| 7 | Assigned staff views, refreshes & logs obs | All 200; `restoration_confirmed=False` | `get=200`, `refresh=200`, `obs=200`, `restoration_confirmed=False` | **PASS** |
| 8 | Unauthorized access blocked | Non-assigned staff/consumer `403`, unauth `401` | `emp2_get=403`, `emp2_ref=403`, `emp2_obs=403`, `consumer=403`, `unauth=401` | **PASS** |
| 9 | Insufficient evidence abstains | `insufficient_evidence`, `ev=False`, no advice | `mode=insufficient_evidence`, `ev=False`, empty lists | **PASS** |
| 10 | RAG service failure failover | Honest `unavailable`, never blocks save | Unit failover `mode=unavailable`, `notices=1` (`RagClient` catches all errors/timeouts) | **PASS** |
| 11 | Missing LLM API key fallback | Honest `grounded_summary` mode | `answer_mode=grounded_summary` (never claims live LLM) | **PASS** |
| 12 | Outdated/unverified/internal docs excluded | Excluded from sources & recommendations | `filtered=3`, `sources=0` (`legacy_v0`, `unverified`, `integration-guide`) | **PASS** |
| 13 | Unsafe switching/auto-dispatch blocked | `auto_dispatch=true` `400`; switching phrases filtered | `auto_dispatch_http=400`, `unsafe_filtered_notice=True` | **PASS** |
| 14 | Existing task/outage/status workflows | All 200 & PII excluded from query | `tasks=200`, `outages=200`, `status=RESOLVED`, no `KUR-MTR` in query | **PASS** |
| 15 | Frontend production build | `vite build` exits 0 | `306` modules, `dist/assets/index-DMe-Gq54.js` `698.20 kB`, exit `0` | **PASS** |

*Test cleanup:* All 3 temporary test complaints and 8 associated audit logs were deleted (`core.complaints` back to `100` rows). Pre-existing record `CMP-20261222-9A5ECD` was untouched.

---

## 7. Remaining Limitations & Recommendations

1. **LLM key not configured:** `OPENAI_API_KEY` is blank in `electricity-rag/.env`, so recommendations currently run in honest `grounded_summary` mode rather than generative LLM synthesis. Adding a valid key upgrades prose cohesion automatically (and eliminates occasional sentence-fragment splits like `"Forecast Overload Alert (above 100%, e.g."` from raw PDF text).
2. **Demo/draft corpus:** Active RAG documents (`PS03-DOC-01..07` + `transformer_feeder_operating_limits_demo.md`) are `synthetic_demo` / `draft`; ingesting approved utility SOPs (especially dedicated meter-fault inspection manuals) will make meter-complaint guidelines even more specific.
3. **Failover test method:** TC-10 verified failover through `build_inspection_guidance` unit test and `RagClient` exception-handling inspection rather than stopping the live `:8002` RAG service during testing.
4. **Screenshots:** Enable `chrome://inspect/#remote-debugging` if you want automated visual screenshots captured.
5. **Unpushed local changes:** Both the earlier `MarkerClusterGroup` fix and this feature are live locally only — commit and push to `mani7463/VidyutPravah` (`main`) when ready.
