# VidyutPravah — RAG Response Interface & GIS Map QA Audit Report

**Date:** 2026-12-23  
**Scope:** End-to-end audit and remediation of (1) RAG Response Interface and (2) Electricity Distribution GIS Map across `electricity-main`, `electricity-rag`, `electricity-agents`, and PostgreSQL (`pgvector:pg16` on port `5436`).

---

## 1. Root Causes Identified

### Issue 1 — RAG Response Interface
1. **Retrieval-only endpoint called by UI:** `AdminDashboard.jsx` called `POST /api/v1/admin/rag/retrieve` (returning `answer: null`), directly rendering raw retrieval JSON fields.
2. **External LLM not configured:** `OPENAI_API_KEY` was unset in `electricity-rag/.env` and Ollama is not installed on the host, so `response_mode="answer"` raised a `RuntimeError` instead of producing a grounded answer.
3. **Internal developer PDF leaked into RAG corpus:** `electricity-agents-integration-guide.pdf` (89 chunks containing internal references such as `guards.py` and `POL06`/`POL07`) was active in `rag.documents` under `operating_limits` and out-ranked real operational documents. Six legitimate PS-03 PDFs were missing from `rag.documents` after earlier testing.
4. **Raw debug metadata exposed by backend and frontend:** `Status: success`, `Evidence Found: true`, `Passages: 5`, similarity scores (`score 0.861`), raw filenames (`transformer_feeder_operating_limits_demo.md`), version/debug tokens (`v1.0 · unspecified · synthetic_demo`), and raw `[P]`/`[R]` warnings were displayed directly in the UI.
5. **Unformatted Markdown:** Chunk text containing `> **NOTICE:**`, headings, and bold markers was rendered as plain text.
6. **Anisotropic E5 threshold too loose:** `RAG_SIMILARITY_THRESHOLD=0.72` allowed clearly off-topic queries (e.g., `"chicken biryani cooking recipe..."`, cosine ~`0.78`) to pass as matching evidence.

### Issue 2 — Electricity Distribution Map
1. **Consumer meters missing from GIS view:** Although PostgreSQL data integrity was 100% clean (**400/400** consumers valid, `0` feeder–DT mismatches, valid Kurnool `[lat, lng]`), the map did not render the 400 consumer meters or cluster them.
2. **Missing hierarchy filters:** No cascade **Substation → Feeder → Transformer** filter controls or automatic bounds refitting existed.
3. **Missing active outage pins & overload ring:** Unrestored outages (**58** events) were not shown as distinct warning markers on the map.
4. **Missing simulated-topology disclaimer:** Visualized SS→DT polylines lacked an explicit notice clarifying they are simulated database relationships, not verified physical electrical line routes.
5. **No Fullscreen / Presentation mode:** No fullscreen toggle existed for live hackathon presentation.
6. **RBAC gap on consumer/complaint list endpoints:** `GET /api/v1/consumers`, `GET /api/v1/consumers/{service_number}`, and `GET /api/v1/complaints` lacked `require_roles` enforcement.

---

## 2. Files Modified / Added

### RAG Service (`D:\VidyutPravah\RAG NEW\electricity-rag\`)
- `app/retrieval/retriever.py` — Added backend internal-document filter (`is_internal_only_result`), filtered chunks before reranking, and added anisotropic zero-lexical-overlap guard for off-topic queries.
- `app/retrieval/generator.py` — Added grounded deterministic Markdown synthesis (`synthesize_grounded_markdown`) used when no external LLM key is configured (cleaning raw Markdown noise, unbalanced `**` bold markers, and internal code references); preserved OpenAI `LLMService` when `OPENAI_API_KEY` is supplied.
- `app/service.py` — Passed `chunk_payloads` to `llm_service.generate(...)` and tagged `ANSWER_MODE=llm` / `ANSWER_MODE=grounded_summary` internally for backend presenter consumption.
- `.env` — Tuned `RAG_SIMILARITY_THRESHOLD` from `0.72` → `0.78` for `intfloat/multilingual-e5-small`.
- PostgreSQL `rag.documents` — Deactivated `electricity-agents-integration-guide.pdf` (`is_active = false`) and re-ingested all 7 legitimate PS-03 PDFs + `transformer_feeder_operating_limits_demo.md` (**8 active docs, 70 chunks**).

### Main Backend (`D:\VidyutPravah\electricity-main\backend\`)
- `app/utils/rag_presenter.py` *(new)* — Backend presentation sanitizer stripping internal metadata, raw filenames, scores, secrets, and stack traces; filtering internal-only docs; translating technical warnings into plain-English notices; formatting clean Markdown answers + expandable `sources[]`.
- `app/clients/rag_client.py` — Added `query_answer()` targeting `POST /api/rag/query` (`response_mode="answer"`) with graceful timeout and failure handling.
- `app/api/routes/admin.py` — Added presentation-safe `POST /api/v1/admin/rag/ask` and filtered internal dev docs out of `GET /api/v1/admin/rag/documents` by default.
- `app/api/routes/assistant.py` — Added presentation-safe `POST /api/v1/assistant/ask-knowledge`.
- `app/api/routes/map.py` *(new)* — Role-aware `GET /api/v1/map/network` returning full filtered Kurnool hierarchy (4 SS, 12 feeders, 16 DTs with latest peak/risk/outage count, 400 masked consumer meters, 58 active outages, simulated topology links with disclaimer, complaints) for Admin/Employee, and self-scoped view only for Consumer.
- `app/api/routes/consumers.py` — Enforced RBAC (`require_roles("employee", "administrator")` on list; owner-only check for consumer on detail).
- `app/api/routes/complaints.py` — Enforced RBAC (`require_roles("employee", "administrator")` on `GET /api/v1/complaints`).
- `app/main.py` — Mounted `/api/v1/map`.

### Frontend (`D:\VidyutPravah\electricity-main\frontend\`)
- `package.json` — Installed `react-markdown`, `remark-gfm`, and `leaflet.markercluster` (0 vulnerabilities).
- `src/components/rag/KnowledgeAnswerCard.jsx` *(new)* — Renders formatted Markdown (headings, tables, lists, blockquotes), plain-English notice banner, honest answer-mode pill, and collapsed expandable **View Sources (N)** panel.
- `src/components/map/GridMap.jsx` — Added `leaflet.markercluster` clustering for 400 consumer meters, cascade **Substation → Feeder → Transformer** filter dropdowns, active outage markers + pulsing DT outage ring, explicit simulated-topology disclaimer, `[lat, lng]` validation, XSS-safe popups, and **Fullscreen / Presentation mode** (`requestFullscreen` + CSS overlay fallback + `invalidateSize()`).
- `src/services/mainApiService.js` — Added `askRagKnowledge()` and `getNetworkMap()`.
- `src/pages/AdminDashboard.jsx` — Replaced raw RAG dump with `KnowledgeAnswerCard` calling `/api/v1/admin/rag/ask`; connected Live Grid GIS Map tab to `/api/v1/map/network`.
- `src/pages/EmployeeDashboard.jsx` — Connected field GIS map to `/api/v1/map/network` with hierarchy filters, outages, and clustered meters.
- `src/pages/CustomerDashboard.jsx` — Cleaned consumer complaint citation display to collapsed human-readable `<details>` list.
- `src/styles/index.css` — Added styles for `KnowledgeAnswerCard`, marker clusters, outage pins, pulsing DT rings, filter bar, and fullscreen map overlay.

---

## 3. Issues Resolved

- **Clean RAG presentation:** No raw `Status`, `Evidence Found`, `Passages`, similarity scores, raw filenames, versions, code refs, or unformatted Markdown reach the browser. Citations live inside a collapsed **View Sources** drawer.
- **Internal doc isolation:** `electricity-agents-integration-guide.pdf` is deactivated in PostgreSQL AND blocked by backend filters in both `electricity-rag` and `electricity-main`.
- **Full Kurnool GIS topology:** Displays **4 substations**, **12 feeders**, **16 transformers**, **400 clustered consumer meters** (masked PII), **58 active outages**, and **100 complaints**, with `0` feeder–DT mismatches and verified `[lat, lng]` ordering.
- **Simulated-route transparency:** Every SS→DT polyline and footer notice explicitly marks connections as simulated DB relationships, not verified electrical line routes.
- **RBAC security:** Unauthorized consumer data access returns `401` (unauthenticated) / `403` (consumer accessing list or another account); consumer map returns only `1` meter (self).
- **Presentation readiness:** Fullscreen / Presentation mode button with automatic `invalidateSize()`.

---

## 4. Test Results

### Automated End-to-End QA Suite (`qa_verify.py` + Vite proxy check) — **9 / 9 PASSED**
1. **Normal RAG query** (`"What maintenance guidance is available for transformers?"`) — **PASS** (`answer_mode=grounded_summary`, 5 clean sources, 0 forbidden debug tokens/filenames/scores).
2. **Overloaded feeder query** + live +4°C ML forecast (`KUR-F01`: `91.21% HIGH`) — **PASS**.
3. **Transformer health query** + 14-meter diagnostics — **PASS**.
4. **Insufficient evidence query** (`"chicken biryani cooking recipe..."`) — **PASS** (`answer_mode=insufficient_evidence`, `sources=[]`).
5. **RAG API failure** (unreachable port `19999`) — **PASS** (`answer_mode=unavailable`, friendly notice, zero stack traces/secrets).
6. **Backend filters internal integration guide** from document list — **PASS** (`active_docs=8`, guide absent).
7. **Map loading & marker accuracy** — **PASS** (`4` SS, `12` feeders, `16` DTs, `400` consumers, `58` active outages, `100` complaints, `lat_lng_order_ok=True`, `simulated_tagged=True`, `pii_masked=True`).
8. **Substation / Feeder / Transformer filtering** — **PASS** (`KUR-SS-01` → `100` meters, `KUR-F01` → `50` meters, `KUR-DT-01` → `25` meters).
9. **Unauthorized consumer data access & self-scoped consumer map** — **PASS** (`401` unauth list/map, `403` consumer list / other consumer / all complaints, consumer map `1` meter only).

Additional checks:
- **Romanised Telugu query** (`"takkuva voltage vaste power outage ani cheppavacha?"`) — **PASS** (`evidence_available=True`, 5 clean sources).
- **Frontend production build** (`npm run build`) — **PASS** (`4.55s`, 306 modules, 0 errors; Vite chunk-size warning only).
- **Live Vite proxy** (`http://127.0.0.1:5173/api/v1/admin/rag/ask` & `/api/v1/map/network`) — **PASS** (`200 OK`).

---

## 5. Remaining Limitations (Honest Notes)

1. **No external LLM key active yet:** Because `OPENAI_API_KEY` is blank and Ollama is not installed on this machine, RAG answers currently run in honest **Document-Grounded Summary** mode (`answer_mode="grounded_summary"`). Setting `OPENAI_API_KEY` in `electricity-rag/.env` automatically switches to full OpenAI LLM prose synthesis with zero code changes.
2. **Visual browser screenshot audit pending:** The `browser` subagent could not attach because Chrome remote debugging is not enabled on this machine (`DevToolsActivePort` missing). Enable it at `chrome://inspect/#remote-debugging` if you want automated screenshots, or inspect live directly at http://localhost:5173/.
3. **Ambiguous generic off-topic words with E5:** Without an external LLM reranker, an off-topic query sharing a generic verb with utility docs (e.g., `"How to fix a bicycle puncture tire?"` sharing `"fix"`) can still return document passages under `intfloat/multilingual-e5-small`. Clearly unrelated domain queries (`"chicken biryani..."`) are rejected cleanly.
4. **Demo/Draft corpus:** All 7 PS-03 PDFs and `transformer_feeder_operating_limits_demo.md` are marked `draft` / `synthetic_demo`; upload engineer-approved utility PDFs under tier `approved` before real-world use.
5. **External map tiles:** OpenStreetMap, CartoDB, and Esri Satellite tiles require active internet access in the presentation browser.
6. **Non-blocking first-query cold start:** The first RAG query after restarting `:8002` loads `intfloat/multilingual-e5-small` into CPU memory (~15–20s); subsequent queries respond quickly.
