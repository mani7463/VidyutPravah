# VidyutPravah — AI Agents Architecture, Tool Calls & Workflows

**Date:** 2026-12-23 (IST)  
**Service:** Multi-Agent & ML Service (`electricity-agents-share(main-1)/electricity-agents/`, port `:8001`)  
**Integration Gateway:** Main Backend (`electricity-main/backend/`, port `:8000`)  
**Knowledge Retrieval:** Centralized RAG (`RAG NEW/electricity-rag/`, port `:8002`)

---

## 1. Exact Count of Implemented Agents

VidyutPravah contains **11 concrete agent / orchestrator classes** (plus the `BaseAgent` abstract base class, **7 tool modules**, **4 guardrail modules**, and **3 external HTTP clients**):

| Category | Count | Classes |
|----------|------:|---------|
| **Supervisors / Coordinators** | **2** | `GridOrchestrator`, `PS03Coordinator` |
| **Core Pipeline Agents** *(inherit `BaseAgent`, run via `GridOrchestrator`)* | **5** | `ComplaintAgent`, `ForecastingAgent`, `AssetHealthAgent`, `OutageAgent`, `FieldCoordinationAgent` |
| **Specialized Async Module Agents** *(callable directly or via `GridOrchestrator`)* | **2** | `MeterHealthAgent`, `OverloadMitigationAdvisor` |
| **PS-03 Least-Privilege Scoped Agents** *(run via `PS03Coordinator`)* | **2** | `DemandNetworkRiskAgent`, `ComplaintFieldCoordinationAgent` |
| **Total Concrete Operational Agents / Coordinators** | **11** | *(All deterministic/ML-backed; `LLM_PROVIDER=none` by default)* |

> **Supporting Modules:**
> - **Helper workflows** in `ps03_agents.py` / `ps03_evaluations.py`: `run_what_if_analysis()`, `analyze_scenario_f12()`, `run_all_25_evaluations()`
> - **Base class:** `BaseAgent` (`app/agents/base.py`) providing `run_with_trace()` execution timing & trace envelopes
> - **Note on LLM Narration:** `LLMClient` supports `ollama`, `openai`, `gemini`, and `anthropic`, but `LLM_PROVIDER=none` in `.env`, so all 11 agents currently produce deterministic, evidence-backed outputs with zero external LLM calls.

---

## 2. High-Level Multi-Agent System Architecture

```mermaid
flowchart LR
  UI["React Frontend (:5173)"] --> Main["Main Backend API (:8000)"]
  Main --> PG["PostgreSQL + pgvector (:5436)"]
  Main -->|"POST /api/rag/query or /retrieve"| RAG["Centralized RAG (:8002)"]
  RAG --> PG

  Main -->|"POST /api/v1/ps03/coordinate, /correct/*, /runs"| Agents["Multi-Agent & ML Service (:8001)"]
  Agents --> SQLite["Local SQLite (electricity_agents.db)"]
  Agents --> ML["ML Suites (models/correct + electricity_ml)"]
  Agents -->|"REST /api/assets, /api/internal/*"| Main
  Agents -->|"POST /api/rag/retrieve (fallback: local mock rules)"| RAG

  subgraph Orchestrators["Coordination Layer (:8001)"]
    GO["GridOrchestrator"]
    PC["PS03Coordinator"]
  end

  Agents --> GO
  Agents --> PC
```

---

## 3. Detailed Breakdown of All 11 Agents

### 3.1 Supervisors / Coordinators (2)

| # | Agent Class | File | Entry Method | Working Summary |
|---|-------------|------|--------------|-----------------|
| 1 | **`GridOrchestrator`** | `app/agents/orchestrator.py` | `run()`, `resolve_workflow()`, `process_approval_decision()` | Supervisor routing requests across 8 workflow modes (`FULL_GRID_CYCLE`, `COMPLAINT_TRIAGE`, `OUTAGE_RESPONSE`, `ASSET_HEALTH_CHECK`, `OVERLOAD_MITIGATION`, `METER_HEALTH_ANALYSIS`, `FORECAST_ONLY`, `FIELD_DISPATCH`, plus `AUTO` keyword routing). Enforces `ValidationGuard` → sequential agents → optional async module (`MeterHealthAgent` / `OverloadMitigationAdvisor`) → `ConflictGuard` → `ApprovalGuard`. Persists runs & pending approvals in SQLite. |
| 2 | **`PS03Coordinator`** | `app/agents/ps03_agents.py` | `run()` | Combines both least-privilege PS-03 agents (`DemandNetworkRiskAgent` + `ComplaintFieldCoordinationAgent`), attaches external RAG citations passed by Main Backend, aggregates conflicts/uncertainties, keeps `staff_approval_required=True` and `auto_actions_taken=0`, and enforces `POL01`–`POL07` & `G01`–`G11`. |

### 3.2 Core Pipeline Agents (5 — inherit `BaseAgent`)

| # | Agent Class | File | Entry Method | Purpose & Working |
|---|-------------|------|--------------|-------------------|
| 3 | **`ComplaintAgent`** | `app/agents/complaint_agent.py` | `execute()` | Fetches active complaints, classifies category/urgency, detects complaint clusters, flags safety keywords (spark/fire/shock), and emits proposed triage/escalation actions (never auto-closes). |
| 4 | **`ForecastingAgent`** | `app/agents/forecasting_agent.py` | `execute()` | Requests next-hour feeder and next-day transformer demand predictions from `electricity_ml` Models 1–2 via `ForecastTools`, classifies `POL01` risk (`<70% / 70–<90% / ≥90%`), and passes horizon peaks into shared context. |
| 5 | **`AssetHealthAgent`** | `app/agents/asset_health_agent.py` | `execute()` | Inspects asset metadata, recent telemetry, oil temp/voltage, `electricity_ml` Model 3 overload alerts & Model 4 IsolationForest anomalies (statistical outliers only — never proof of failure or theft). |
| 6 | **`OutageAgent`** | `app/agents/outage_agent.py` | `execute()` | Lists/correlates active outages, traces upstream feeder/substation causes, estimates restoration windows, and blocks unverified restoration claims (`POL03`). |
| 7 | **`FieldCoordinationAgent`** | `app/agents/field_coordination_agent.py` | `execute()` | Ranks available crews by distance (`haversine_km`), certification level, and area assignment; proposes inspection/dispatch work orders gated for supervisor approval (never auto-dispatches). |

### 3.3 Specialized Async Module Agents (2)

| # | Agent Class | File | Entry Method | Purpose & Working |
|---|-------------|------|--------------|-------------------|
| 8 | **`MeterHealthAgent`** | `app/agents/meter_health_agent.py` | `analyze()` | Diagnoses suspected household smart-meter faults vs neighbourhood outages: loads telemetry (`request.readings` → Main API `/api/internal/meters/telemetry` → local `fixtures/Smart_Meter_Telemetry.csv`, 14 meters / 834 rows), fits online `GradientBoostingRegressor` + `IsolationForest`, runs physics consistency checks & neighbourhood outage clustering, queries RAG, and blocks theft accusations (`POL06`). |
| 9 | **`OverloadMitigationAdvisor`** | `app/agents/overload_mitigation_advisor.py` | `advise()` | Fetches asset mitigation context from Main API, pulls forecast/alerts/capacity conflicts, runs cause analysis & consistent kVA what-if simulation, ranks load-reduction/redistribution options, retrieves RAG guidelines, checks `_UNSAFE_ACTION_TERMS`, and enforces `physical_actions_blocked=True` (`POL07`). |

### 3.4 PS-03 Least-Privilege Scoped Agents (2)

| # | Agent Class | File | Entry Method | Scope & Working |
|---|-------------|------|--------------|-----------------|
| 10 | **`DemandNetworkRiskAgent`** | `app/agents/ps03_agents.py` | `run()` | **NO consumer PII access (`pii_accessible=False`).** Uses `NetworkRiskRepository` + `electricity_ml` Models 1–5 + `evidence_registry.json` (1,150 indexed records) + weather/maintenance/alerts + `POL01` checks. Sets `remote_switching_blocked=True`. |
| 11 | **`ComplaintFieldCoordinationAgent`** | `app/agents/ps03_agents.py` | `run()` | **Masked PII only (`pii_masked=True`), `can_switch_equipment=False`, `auto_dispatch_blocked=True`.** Clusters multilingual complaints (`POL02` prevents false merges across distinct villages/DTs), checks Model 5 qualitative outage risks, runs `verify_restoration_claim()`, matches eligible staff (`select_eligible_staff()`), and drafts bilingual English/Telugu consumer messages (DRAFT ONLY, never auto-sent). |

---

## 4. Complete Tool Calls & Client Matrix

### 4.1 Internal Tool Modules (`app/tools/`)

| Tool Module | Functions / Methods | Called By |
|-------------|---------------------|-----------|
| **`asset_tools.py` (`AssetTools`)** | `get_asset`, `list_assets`, `get_upstream_chain`, `get_child_assets`, `get_recent_telemetry`, `summarize_telemetry_baseline` | `AssetHealthAgent`, `OutageAgent`, `FieldCoordinationAgent`, `ForecastingAgent` |
| **`complaint_tools.py` (`ComplaintTools`)** | `get_complaints`, `update_status`, `classify_complaint`, `detect_clusters` | `ComplaintAgent` |
| **`forecast_tools.py` (`ForecastTools`)** | `get_feeder_forecast`, `get_transformer_forecast`, `get_overload_alerts`, `get_anomalies`, `get_outage_risks`, `get_evidence`, `get_models_status`, `get_model_performance`, `get_feeder_horizon`, `get_transformer_view` | `ForecastingAgent`, `AssetHealthAgent`, `DemandNetworkRiskAgent` |
| **`meter_tools.py`** | `generate_smart_meter_fixture`, `load_smart_meter_telemetry`, `compute_neighbourhood_outage_clusters` | `MeterHealthAgent` |
| **`multilingual.py`** | `detect_script`, `extract_concepts`, `semantic_similarity`, `cluster_complaints_with_evidence`, `generate_bilingual_consumer_draft` | `ComplaintFieldCoordinationAgent`, `/api/v1/correct/complaints/cluster` |
| **`outage_tools.py` (`OutageTools`)** | `list_outages`, `get_outage`, `create_outage_record`, `estimate_restoration_hours`, `correlate_upstream_root_cause` | `OutageAgent`, `GridOrchestrator` |
| **`staff_tools.py` (`StaffTools`)** | `haversine_km`, `list_crews`, `list_work_orders`, `rank_crews_for_asset`, `create_dispatch_work_order` | `FieldCoordinationAgent`, `GridOrchestrator` |

### 4.2 Direct ML Tool Calls (`electricity_ml/agent_tools.py`)
- `get_feeder_forecast`, `get_transformer_forecast`, `get_overload_alerts`, `get_anomalies`, `get_outage_risks`, `get_evidence`, `get_model_performance`
- Plus `app/ml/correct_provider.py` (`models/correct/` — 12 feeders / 16 DTs trained `HistGBR` + quantiles, Residual `HistGBR` + `GBC`, `IsolationForest`) used by Main Gateway forecasting routes.

### 4.3 External REST Clients (`app/clients/`)

| Client | Target | Key Tool Methods | Failover Behavior |
|--------|--------|------------------|-------------------|
| **`MainBackendClient`** | `http://localhost:8000` | `fetch_assets`, `fetch_asset`, `fetch_telemetry`, `fetch_complaints`, `fetch_outages`, `fetch_crews`, `update_complaint`, `push_agent_run`, `fetch_smart_meter_telemetry`, `fetch_asset_mitigation_context` | Falls back to local SQLite / `fixtures/Smart_Meter_Telemetry.csv` when Main returns `404` or is unreachable |
| **`RagApiClient`** | `http://localhost:8002` | `retrieve_guidelines()` → `POST /api/rag/retrieve` (retrieval-only, no LLM) | Falls back cleanly to local `policy_rules` mock table labeled `MOCK NOT OFFICIAL` |
| **`LLMClient`** | Configurable (`none`) | `summarize_run`, `_call_ollama`, `_call_openai`, `_call_gemini`, `_call_anthropic` | Disabled when `LLM_PROVIDER=none`; agents emit deterministic summaries |

---

## 5. Safety & Governance Guards (`app/guards/`)

| Guard Module | Enforced Rules |
|--------------|----------------|
| **`ValidationGuard`** (`validation.py`) | `sanitize_text()`, `validate_run_request()`, `validate_actions()` — blocks malformed inputs, invalid telemetry bounds, and prompt-injection artifacts before execution |
| **`ConflictGuard`** (`conflicts.py`) | `check_conflicts()` — flags contradictory actions across agents within the same run or against live grid state |
| **`ApprovalGuard`** (`approval.py`) | `evaluate_action()`, `create_approval_records()` — holds high-risk actions (dispatch, load transfer, de-energization, isolation, load shed) in pending human approval queue |
| **`ps03_guards.py`** | `verify_restoration_claim()` (`POL03`), `check_stale_or_mismatched_field_note()`, `check_maintenance_coverage()` (`POL05`), `check_conflicting_capacity_records()` (`POL04`), `select_eligible_staff()`, `sanitize_no_theft_allegation()` (`POL06`), `evaluate_policy_rule_status()` (`POL01`/`POL07`) |

---

## 6. Agent Workflows & Flowcharts

### 6.1 `GridOrchestrator` Pipeline Modes

```mermaid
flowchart TD
  Req["AgentRunRequest"] --> Val["ValidationGuard (validate_run_request)"]
  Val -->|"Invalid"| Blocked["RunStatus.BLOCKED"]
  Val -->|"Valid"| Resolve["resolve_workflow (AUTO or explicit mode)"]

  Resolve --> M1["FULL_GRID_CYCLE: Complaint -> Forecasting -> AssetHealth -> Outage -> FieldCoord"]
  Resolve --> M2["COMPLAINT_TRIAGE: Complaint -> Outage -> FieldCoord"]
  Resolve --> M3["OUTAGE_RESPONSE: Outage -> AssetHealth -> FieldCoord"]
  Resolve --> M4["ASSET_HEALTH_CHECK: Forecasting -> AssetHealth -> FieldCoord"]
  Resolve --> M5["OVERLOAD_MITIGATION: Forecasting -> AssetHealth -> FieldCoord -> OverloadMitigationAdvisor"]
  Resolve --> M6["METER_HEALTH_ANALYSIS: Complaint -> Outage -> MeterHealthAgent"]
  Resolve --> M7["FORECAST_ONLY: Forecasting"]
  Resolve --> M8["FIELD_DISPATCH: FieldCoord"]

  M1 --> Guards["ConflictGuard + ApprovalGuard"]
  M2 --> Guards
  M3 --> Guards
  M4 --> Guards
  M5 --> Guards
  M6 --> Guards
  M7 --> Guards
  M8 --> Guards

  Guards --> Decision{"Risk or Action Type High?"}
  Decision -->|"Yes"| Pending["Hold in approval_requests (Human Review Required)"]
  Decision -->|"No (safe read/triage)"| Log["Save agent_runs & Audit Log"]
  Pending --> Log
```

### 6.2 `PS03Coordinator` Flow (`POST /api/v1/assistant/coordinate`)

```mermaid
sequenceDiagram
  participant Admin as Admin / Main API (:8000)
  participant Guard as Policy Gate (POL07)
  participant RAG as RAG Service (:8002)
  participant Coord as PS03Coordinator (:8001)
  participant Net as DemandNetworkRiskAgent
  participant Cmp as ComplaintFieldCoordAgent
  participant ML as electricity_ml (Models 1-5)

  Admin->>Guard: POST /api/v1/assistant/coordinate
  alt auto_dispatch == true
    Guard-->>Admin: HTTP 400 Blocked (TEST-21 / POL07)
  else auto_dispatch == false
    Guard->>RAG: POST /api/rag/retrieve (retrieval-only)
    RAG-->>Guard: Passages + Citations
    Guard->>Coord: ps03_coordinate(feeder_id, external_rag_citations)
    Coord->>Net: run() (NO consumer PII)
    Net->>ML: Models 1-5 + evidence_registry.json
    ML-->>Net: Forecasts, overload alerts, anomalies, outage risks
    Net-->>Coord: Verified facts + suggestions
    Coord->>Cmp: run() (masked PII, NO switching)
    Cmp->>Cmp: cluster_complaints_with_evidence + verify_restoration_claim + select_eligible_staff
    Cmp-->>Coord: Candidate groups, staff match, bilingual DRAFT
    Coord-->>Admin: Combined report (auto_actions_taken=0, staff_approval_required=true)
  end
```

### 6.3 End-to-End Consumer Complaint → RAG Guidance → Agent → Staff Flow

```mermaid
flowchart TD
  C["Consumer submits complaint (POST /api/v1/complaints)"] --> Save["Persist in PostgreSQL core.complaints (status=OPEN)"]
  Save --> Query["build_complaint_rag_query (PII-free: text, category, feeder, DT, area, DT util)"]
  Query --> Rag["RAG (:8002) POST /api/rag/query"]
  Rag -->|"Failover / Timeout"| Unavail["inspection_guidance (answer_mode=unavailable; complaint kept!)"]
  Rag -->|"Success / Insufficient"| Build["build_inspection_guidance (filter outdated/internal/unsafe)"]
  Build --> Coord["PS03Coordinator (:8001) with retrieved citations"]
  Unavail --> Persist["Store rag_context_json + agent_analysis_json in PostgreSQL"]
  Coord --> Persist
  Persist --> Status["Set status=UNDER_REVIEW (if evidence) or OPEN"]
  Status --> AdminAssign["Administrator assigns Staff (PATCH /api/v1/complaints/id/status)"]
  AdminAssign --> StaffView["Assigned Staff opens My Assignments -> RAG Recommended Guidelines"]
  StaffView --> Obs["Staff records Field Observation (restoration_confirmed=false)"]
  Obs --> Verify["Outage Restoration stays gated by OutageEvent verification (POL03)"]
```

### 6.4 `MeterHealthAgent` & `OverloadMitigationAdvisor` Workflows

```mermaid
flowchart LR
  subgraph Meter["MeterHealthAgent.analyze()"]
    MT1["Load Telemetry (Payload -> Main API 404 -> CSV Fixture)"] --> MT2["Online GradientBoostingRegressor (expected kWh)"]
    MT2 --> MT3["IsolationForest (n=150, contam=0.04)"]
    MT3 --> MT4["Consistency Checks + Neighbourhood Clustering"]
    MT4 --> MT5["classify_meter_health + RAG + POL06 (No theft claim)"]
  end

  subgraph Mitigation["OverloadMitigationAdvisor.advise()"]
    OM1["Fetch Main API mitigation-context"] --> OM2["Forecast + Cause Analysis + Capacity Conflict Check"]
    OM2 --> OM3["kVA What-If Scenario Simulator"]
    OM3 --> OM4["Recommendation Ranker + RAG Retrieve"]
    OM4 --> OM5["Block Switching (POL07, physical_actions_blocked=true)"]
  end
```

---

## 7. Current Runtime Notes & Verification Status

- **Live Safety Evaluations (`GET /api/v1/assistant/evaluations`):** **25 / 25 PASSED** (`ml_provider: electricity_ml (Models 1–5)`).
- **LLM Status:** `LLM_PROVIDER=none` in Agents `.env` and `OPENAI_API_KEY` blank in RAG `.env` (`grounded_summary` fallback active).
- **Database Split:** Main API & RAG share Docker PostgreSQL (`:5436`), while Agents use local SQLite (`electricity_agents.db`, 25.7 MB, WAL mode) seeded with legacy 8-feeder / 24-DT data plus `models/correct/` trained on the 12-feeder / 16-DT canonical dataset.
- **Zero Automatic Physical Actions:** `auto_dispatch`, electrical switching, load transfers, theft accusations, and unverified supply-restoration closures are strictly blocked in code and verified by automated tests.
