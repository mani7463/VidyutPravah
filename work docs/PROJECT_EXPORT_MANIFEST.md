# VidyutPravah — Sanitized Review Export Manifest

- **Exported At:** 2026-12-22 22:13:22 UTC
- **Archive File:** `VidyutPravah_Final_Review.zip`
- **Original Source Root:** `D:\VidyutPravah\` (unmodified)
- **Total Included Files:** 325 (including this manifest)
- **Archive Size (bytes):** 932067
- **SHA-256:** `7db24642bbc1ae6f180f267ad0be64b70cc06bb0f162280f34339807d0b8555f`

## Folder Overview
```text
VidyutPravah_Final_Review/
├── FINAL_PROJECT_AUDIT.md
├── audit_scripts/  (2 files)
├── electricity-agents/  (133 files)
├── electricity-main/  (115 files)
├── electricity-rag/  (52 files)
├── seed_datasets_sanitized/  (15 files)
├── work_docs/  (6 files)
```

## Excluded Directories & Files (Security & Hygiene)
- All real `.env`, `.env.local`, `.env.development`, `.env.production` files (only sanitized `.env.example` included)
- `node_modules/`, `.venv/`, `venv/`, `__pycache__/`, `.pytest_cache/`, `.git/`, `dist/`, `build/`
- Binary/cache files: `*.db` (`electricity_agents.db`), `*.sqlite*`, `*.joblib`, `*.pyc`, `*.log`, `*.zip`
- Internal/problem PDFs excluded: `ps.pdf`, `electricity-agents-integration-guide.pdf` (and `.meta.json`)
- `package-lock.json` (reproducible from `package.json`), duplicate `electricity_ml/datasets/`, `electricity_ml/outputs/graphs/`, legacy CSV copies (`data/kurnool/`, `data/kurnool_v6/`), and 42.8 MB raw `telemetry.csv` (replaced with 50-row `telemetry_sample_50rows.csv`)

## Sanitization & Credential Scan Summary
- Sanitized `administrators.csv`: redacted `password`, masked phone/mobile (`XXXXXX####`), anonymized consumer names in exported copy.
- Sanitized `consumers.csv`: redacted `password`, masked phone/mobile (`XXXXXX####`), anonymized consumer names in exported copy.
- Sanitized `employees.csv`: redacted `password`, masked phone/mobile (`XXXXXX####`), anonymized consumer names in exported copy.
- Replaced 42.8 MB `telemetry.csv` with 50-row schema sample `telemetry_sample_50rows.csv`.
- Replaced literal demo password "admin123" with env lookup in `audit_scripts/audit_scenarios.py`.
- Replaced literal demo password "employee123" with env lookup in `audit_scripts/audit_scenarios.py`.
- Replaced literal demo password "consumer123" with env lookup in `audit_scripts/audit_scenarios.py`.
- Replaced literal demo password "admin123" with env lookup in `audit_scripts/verify_3role_rbac.py`.
- Replaced literal demo password "employee123" with env lookup in `audit_scripts/verify_3role_rbac.py`.
- Replaced literal demo password "consumer123" with env lookup in `audit_scripts/verify_3role_rbac.py`.
- **Automated credential scan hits scrubbed (5):**
  - `electricity-agents/.env.example: env secret value redacted (LLM_API_KEY=)`
  - `electricity-main/.env.example: postgres URI password redacted`
  - `electricity-main/.env.example: env secret value redacted (INTERNAL_SERVICE_TOKEN=)`
  - `electricity-main/.env.example: env secret value redacted (RAG_SERVICE_TOKEN=)`
  - `electricity-rag/.env.example: env secret value redacted (OPENAI_API_KEY=)`

## Dependencies Required to Reconstruct Project
- **Infrastructure:** Docker Desktop (`pgvector/pgvector:pg16` on port `5436`), Node.js 20+, Python 3.12 (`uv` recommended)
- **Frontend (`electricity-main/frontend/package.json`):** `react ^19.0.0`, `react-dom ^19.0.0`, `leaflet ^1.9.4`, `leaflet.markercluster ^2.0.0`, `react-markdown ^10.1.0`, `remark-gfm ^4.0.1`, `@vitejs/plugin-react ^4.3.4`, `vite ^6.0.0`
- **Main Backend (`electricity-main/backend/requirements.txt`):** `fastapi`, `uvicorn[standard]`, `pydantic`, `pydantic-settings`, `httpx`, `sqlalchemy`, `psycopg[binary]`, `alembic`, `python-dotenv`, `python-multipart`, `tzdata`, `pytest`, `pytest-asyncio`
- **Agents & ML (`electricity-agents/requirements.txt`):** `fastapi`, `uvicorn[standard]`, `pydantic`, `pydantic-settings`, `httpx`, `numpy`, `pandas`, `scikit-learn`, `joblib`, `matplotlib`, `seaborn`, `pytest`
- **RAG Service (`electricity-rag/requirements.txt`):** `fastapi`, `uvicorn`, `pydantic`, `pydantic-settings`, `python-dotenv`, `python-multipart`, `SQLAlchemy`, `psycopg[binary]`, `pgvector`, `PyMuPDF`, `python-docx`, `sentence-transformers`, `numpy`, `openai`, `pytest`, `httpx`, `reportlab`
- **Note on Visual QA Screenshots:** Automated screenshots were blocked (Chrome DevTools remote debugging disabled), so no browser screenshots are included.

## Complete Included File List
| Path | Bytes | Note |
|------|------:|------|
| `FINAL_PROJECT_AUDIT.md` | 32117 | audit report |
| `audit_scripts/audit_scenarios.py` | 9394 | verification script |
| `audit_scripts/verify_3role_rbac.py` | 17862 | verification script |
| `electricity-agents/.env.example` | 1518 | copied |
| `electricity-agents/Dockerfile` | 669 | copied |
| `electricity-agents/README.md` | 10778 | copied |
| `electricity-agents/app/__init__.py` | 75 | copied |
| `electricity-agents/app/agents/__init__.py` | 70 | copied |
| `electricity-agents/app/agents/asset_health_agent.py` | 4248 | copied |
| `electricity-agents/app/agents/base.py` | 2557 | copied |
| `electricity-agents/app/agents/complaint_agent.py` | 7283 | copied |
| `electricity-agents/app/agents/field_coordination_agent.py` | 6971 | copied |
| `electricity-agents/app/agents/forecasting_agent.py` | 4228 | copied |
| `electricity-agents/app/agents/meter_health_agent.py` | 8695 | copied |
| `electricity-agents/app/agents/orchestrator.py` | 25590 | copied |
| `electricity-agents/app/agents/outage_agent.py` | 7616 | copied |
| `electricity-agents/app/agents/overload_mitigation_advisor.py` | 15669 | copied |
| `electricity-agents/app/agents/ps03_agents.py` | 27162 | copied |
| `electricity-agents/app/agents/ps03_evaluations.py` | 17814 | copied |
| `electricity-agents/app/clients/__init__.py` | 84 | copied |
| `electricity-agents/app/clients/llm_client.py` | 5773 | copied |
| `electricity-agents/app/clients/main_client.py` | 6780 | copied |
| `electricity-agents/app/clients/rag_client.py` | 6845 | copied |
| `electricity-agents/app/config.py` | 3861 | copied |
| `electricity-agents/app/database/__init__.py` | 64 | copied |
| `electricity-agents/app/database/connection.py` | 2152 | copied |
| `electricity-agents/app/database/kurnool_loader.py` | 18592 | copied |
| `electricity-agents/app/database/kurnool_repository.py` | 17664 | copied |
| `electricity-agents/app/database/repository.py` | 34865 | copied |
| `electricity-agents/app/database/seed.py` | 6589 | copied |
| `electricity-agents/app/guards/__init__.py` | 93 | copied |
| `electricity-agents/app/guards/approval.py` | 5946 | copied |
| `electricity-agents/app/guards/conflicts.py` | 7946 | copied |
| `electricity-agents/app/guards/ps03_guards.py` | 11726 | copied |
| `electricity-agents/app/guards/validation.py` | 6086 | copied |
| `electricity-agents/app/main.py` | 3800 | copied |
| `electricity-agents/app/ml/__init__.py` | 74 | copied |
| `electricity-agents/app/ml/correct_provider.py` | 16547 | copied |
| `electricity-agents/app/ml/meter_health/__init__.py` | 81 | copied |
| `electricity-agents/app/ml/meter_health/anomaly_detector.py` | 2533 | copied |
| `electricity-agents/app/ml/meter_health/consistency_checker.py` | 9749 | copied |
| `electricity-agents/app/ml/meter_health/consumption_forecast.py` | 5589 | copied |
| `electricity-agents/app/ml/meter_health/fault_classifier.py` | 5092 | copied |
| `electricity-agents/app/ml/overload_mitigation/__init__.py` | 73 | copied |
| `electricity-agents/app/ml/overload_mitigation/cause_analyzer.py` | 6384 | copied |
| `electricity-agents/app/ml/overload_mitigation/recommendation_ranker.py` | 1970 | copied |
| `electricity-agents/app/ml/overload_mitigation/scenario_simulator.py` | 9804 | copied |
| `electricity-agents/app/ml/provider.py` | 17026 | copied |
| `electricity-agents/app/ml/train_correct.py` | 17709 | copied |
| `electricity-agents/app/ml/train_v6.py` | 22788 | copied |
| `electricity-agents/app/ml/v6_provider.py` | 11868 | copied |
| `electricity-agents/app/routes/__init__.py` | 83 | copied |
| `electricity-agents/app/routes/correct_routes.py` | 4002 | copied |
| `electricity-agents/app/routes/forecast_routes.py` | 4154 | copied |
| `electricity-agents/app/routes/health.py` | 2529 | copied |
| `electricity-agents/app/routes/ps03_routes.py` | 11461 | copied |
| `electricity-agents/app/routes/run_routes.py` | 9152 | copied |
| `electricity-agents/app/routes/v6_routes.py` | 2977 | copied |
| `electricity-agents/app/schemas/__init__.py` | 81 | copied |
| `electricity-agents/app/schemas/agent_schemas.py` | 4062 | copied |
| `electricity-agents/app/schemas/common.py` | 3594 | copied |
| `electricity-agents/app/schemas/domain_schemas.py` | 4659 | copied |
| `electricity-agents/app/schemas/forecast_schemas.py` | 4710 | copied |
| `electricity-agents/app/schemas/guard_schemas.py` | 2074 | copied |
| `electricity-agents/app/schemas/meter_health.py` | 3701 | copied |
| `electricity-agents/app/schemas/overload_mitigation.py` | 4917 | copied |
| `electricity-agents/app/tools/__init__.py` | 172 | copied |
| `electricity-agents/app/tools/asset_tools.py` | 3306 | copied |
| `electricity-agents/app/tools/complaint_tools.py` | 5776 | copied |
| `electricity-agents/app/tools/forecast_tools.py` | 3001 | copied |
| `electricity-agents/app/tools/meter_tools.py` | 9545 | copied |
| `electricity-agents/app/tools/multilingual.py` | 12398 | copied |
| `electricity-agents/app/tools/outage_tools.py` | 3562 | copied |
| `electricity-agents/app/tools/staff_tools.py` | 5235 | copied |
| `electricity-agents/data/kurnool/README.txt` | 1103 | copied |
| `electricity-agents/data/kurnool_eval_results.csv` | 4354 | copied |
| `electricity-agents/data/kurnool_v6/QA_REPORT.txt` | 2943 | copied |
| `electricity-agents/data/kurnool_v6/README.txt` | 6481 | copied |
| `electricity-agents/data/kurnool_v6/V6_COMPLETION_NOTES.txt` | 1783 | copied |
| `electricity-agents/electricity_ml/AGENT_INTEGRATION_GUIDE.md` | 3832 | copied |
| `electricity-agents/electricity_ml/README.md` | 8861 | copied |
| `electricity-agents/electricity_ml/agent_tools.py` | 7246 | copied |
| `electricity-agents/electricity_ml/api/__init__.py` | 88 | copied |
| `electricity-agents/electricity_ml/api/app.py` | 9101 | copied |
| `electricity-agents/electricity_ml/models/model_metadata.json` | 16628 | copied |
| `electricity-agents/electricity_ml/outputs/alerts/anomalies_feeders.json` | 269075 | copied |
| `electricity-agents/electricity_ml/outputs/alerts/anomalies_summary.json` | 3358 | copied |
| `electricity-agents/electricity_ml/outputs/alerts/anomalies_transformers.json` | 259544 | copied |
| `electricity-agents/electricity_ml/outputs/alerts/outage_risks.json` | 62250 | copied |
| `electricity-agents/electricity_ml/outputs/alerts/overload_alerts.csv` | 5538 | copied |
| `electricity-agents/electricity_ml/outputs/alerts/overload_alerts.json` | 99981 | copied |
| `electricity-agents/electricity_ml/outputs/evidence_reports/evidence_registry.json` | 1032637 | copied |
| `electricity-agents/electricity_ml/outputs/evidence_reports/outage_data_audit.json` | 3899 | copied |
| `electricity-agents/electricity_ml/outputs/predictions/feeder_next_hour_forecast.json` | 6623 | copied |
| `electricity-agents/electricity_ml/outputs/predictions/transformer_next_day_forecast.json` | 22090 | copied |
| `electricity-agents/electricity_ml/pytest.ini` | 42 | copied |
| `electricity-agents/electricity_ml/requirements.txt` | 438 | copied |
| `electricity-agents/electricity_ml/run_all.py` | 4145 | copied |
| `electricity-agents/electricity_ml/src/__init__.py` | 495 | copied |
| `electricity-agents/electricity_ml/src/anomaly_detection.py` | 26374 | copied |
| `electricity-agents/electricity_ml/src/data_preprocessing.py` | 17816 | copied |
| `electricity-agents/electricity_ml/src/evaluation.py` | 7408 | copied |
| `electricity-agents/electricity_ml/src/evidence_engine.py` | 20693 | copied |
| `electricity-agents/electricity_ml/src/feeder_forecasting.py` | 15368 | copied |
| `electricity-agents/electricity_ml/src/outage_intelligence.py` | 28800 | copied |
| `electricity-agents/electricity_ml/src/overload_intelligence.py` | 15756 | copied |
| `electricity-agents/electricity_ml/src/transformer_forecasting.py` | 16510 | copied |
| `electricity-agents/electricity_ml/tests/test_evidence.py` | 3458 | copied |
| `electricity-agents/electricity_ml/tests/test_forecasting.py` | 3287 | copied |
| `electricity-agents/electricity_ml/tests/test_preprocessing.py` | 2591 | copied |
| `electricity-agents/fixtures/Smart_Meter_Telemetry.csv` | 133184 | copied |
| `electricity-agents/fixtures/assets.json` | 5333 | copied |
| `electricity-agents/fixtures/complaints.json` | 3538 | copied |
| `electricity-agents/fixtures/outages.json` | 1399 | copied |
| `electricity-agents/fixtures/sample_requests.json` | 1422 | copied |
| `electricity-agents/fixtures/staff.json` | 2160 | copied |
| `electricity-agents/fixtures/telemetry_history.json` | 820087 | copied |
| `electricity-agents/migrations/001_initial_schema.sql` | 7558 | copied |
| `electricity-agents/migrations/002_kurnool_ps03_schema.sql` | 11260 | copied |
| `electricity-agents/migrations/__init__.py` | 42 | copied |
| `electricity-agents/migrations/migrate.py` | 1862 | copied |
| `electricity-agents/models/README.md` | 653 | copied |
| `electricity-agents/models/correct/metadata.json` | 3304 | copied |
| `electricity-agents/models/v6/metadata.json` | 5559 | copied |
| `electricity-agents/requirements.txt` | 208 | copied |
| `electricity-agents/tests/__init__.py` | 41 | copied |
| `electricity-agents/tests/conftest.py` | 1342 | copied |
| `electricity-agents/tests/test_agents.py` | 3293 | copied |
| `electricity-agents/tests/test_api.py` | 2718 | copied |
| `electricity-agents/tests/test_correct_datasets.py` | 3510 | copied |
| `electricity-agents/tests/test_guards.py` | 4164 | copied |
| `electricity-agents/tests/test_meter_health.py` | 3680 | copied |
| `electricity-agents/tests/test_ml.py` | 3410 | copied |
| `electricity-agents/tests/test_overload_mitigation.py` | 6592 | copied |
| `electricity-agents/tests/test_ps03.py` | 4332 | copied |
| `electricity-agents/tests/test_v6.py` | 2622 | copied |
| `electricity-main/.env.example` | 1887 | copied |
| `electricity-main/.gitignore` | 443 | copied |
| `electricity-main/README.md` | 5922 | copied |
| `electricity-main/backend/Dockerfile` | 396 | copied |
| `electricity-main/backend/alembic.ini` | 653 | copied |
| `electricity-main/backend/app/__init__.py` | 37 | copied |
| `electricity-main/backend/app/api/__init__.py` | 27 | copied |
| `electricity-main/backend/app/api/internal/__init__.py` | 79 | copied |
| `electricity-main/backend/app/api/internal/agent_compat.py` | 4162 | copied |
| `electricity-main/backend/app/api/internal/assets.py` | 1181 | copied |
| `electricity-main/backend/app/api/internal/complaints.py` | 912 | copied |
| `electricity-main/backend/app/api/internal/evidence.py` | 771 | copied |
| `electricity-main/backend/app/api/internal/outages.py` | 802 | copied |
| `electricity-main/backend/app/api/internal/staff.py` | 815 | copied |
| `electricity-main/backend/app/api/internal/telemetry.py` | 977 | copied |
| `electricity-main/backend/app/api/routes/__init__.py` | 44 | copied |
| `electricity-main/backend/app/api/routes/admin.py` | 11180 | copied |
| `electricity-main/backend/app/api/routes/assets.py` | 2510 | copied |
| `electricity-main/backend/app/api/routes/assistant.py` | 8855 | copied |
| `electricity-main/backend/app/api/routes/auth.py` | 5209 | copied |
| `electricity-main/backend/app/api/routes/complaints.py` | 13695 | copied |
| `electricity-main/backend/app/api/routes/consumers.py` | 3009 | copied |
| `electricity-main/backend/app/api/routes/dashboard.py` | 2147 | copied |
| `electricity-main/backend/app/api/routes/forecasting.py` | 3734 | copied |
| `electricity-main/backend/app/api/routes/map.py` | 13302 | copied |
| `electricity-main/backend/app/api/routes/outages.py` | 6239 | copied |
| `electricity-main/backend/app/api/routes/tasks.py` | 2367 | copied |
| `electricity-main/backend/app/clients/__init__.py` | 75 | copied |
| `electricity-main/backend/app/clients/agent_client.py` | 7308 | copied |
| `electricity-main/backend/app/clients/rag_client.py` | 10176 | copied |
| `electricity-main/backend/app/config.py` | 3461 | copied |
| `electricity-main/backend/app/database/__init__.py` | 72 | copied |
| `electricity-main/backend/app/database/connection.py` | 1858 | copied |
| `electricity-main/backend/app/database/models.py` | 28033 | copied |
| `electricity-main/backend/app/database/repositories.py` | 37100 | copied |
| `electricity-main/backend/app/dependencies.py` | 2862 | copied |
| `electricity-main/backend/app/main.py` | 3510 | copied |
| `electricity-main/backend/app/schemas/__init__.py` | 52 | copied |
| `electricity-main/backend/app/schemas/assistant.py` | 3672 | copied |
| `electricity-main/backend/app/schemas/common.py` | 1866 | copied |
| `electricity-main/backend/app/schemas/complaint.py` | 2560 | copied |
| `electricity-main/backend/app/schemas/forecast.py` | 2069 | copied |
| `electricity-main/backend/app/schemas/outage.py` | 1564 | copied |
| `electricity-main/backend/app/services/__init__.py` | 41 | copied |
| `electricity-main/backend/app/services/approval_service.py` | 2862 | copied |
| `electricity-main/backend/app/services/asset_service.py` | 3096 | copied |
| `electricity-main/backend/app/services/complaint_service.py` | 3602 | copied |
| `electricity-main/backend/app/services/outage_service.py` | 5536 | copied |
| `electricity-main/backend/app/services/staff_service.py` | 479 | copied |
| `electricity-main/backend/app/utils/__init__.py` | 83 | copied |
| `electricity-main/backend/app/utils/auth.py` | 2851 | copied |
| `electricity-main/backend/app/utils/evidence.py` | 2562 | copied |
| `electricity-main/backend/app/utils/logging.py` | 1894 | copied |
| `electricity-main/backend/app/utils/rag_presenter.py` | 11571 | copied |
| `electricity-main/backend/migrations/env.py` | 1748 | copied |
| `electricity-main/backend/migrations/init_schemas.sql` | 1646 | copied |
| `electricity-main/backend/migrations/script.py.mako` | 468 | copied |
| `electricity-main/backend/migrations/versions/0001_init_main_schemas.py` | 679 | copied |
| `electricity-main/backend/pyproject.toml` | 294 | copied |
| `electricity-main/backend/requirements.txt` | 487 | copied |
| `electricity-main/backend/scripts/export_openapi.py` | 686 | copied |
| `electricity-main/backend/scripts/seed.py` | 7198 | copied |
| `electricity-main/backend/scripts/seed_correct_datasets.py` | 32329 | copied |
| `electricity-main/backend/scripts/validate_data.py` | 3382 | copied |
| `electricity-main/backend/tests/conftest.py` | 1909 | copied |
| `electricity-main/backend/tests/test_health_and_contracts.py` | 3290 | copied |
| `electricity-main/backend/tests/test_safety_and_privacy.py` | 3497 | copied |
| `electricity-main/backend/tests/test_scripts_validation.py` | 776 | copied |
| `electricity-main/contracts/agent-api-v1.json` | 1068 | copied |
| `electricity-main/contracts/mock_fixtures/agent_forecast_response.json` | 1644 | copied |
| `electricity-main/contracts/mock_fixtures/agent_run_complaint.json` | 1048 | copied |
| `electricity-main/contracts/mock_fixtures/agent_run_forecast.json` | 1338 | copied |
| `electricity-main/contracts/mock_fixtures/f12_scenario_mock.json` | 778 | copied |
| `electricity-main/contracts/mock_fixtures/rag_no_evidence_response.json` | 141 | copied |
| `electricity-main/contracts/mock_fixtures/rag_retrieve_response.json` | 651 | copied |
| `electricity-main/contracts/openapi-main-v1.json` | 121007 | copied |
| `electricity-main/contracts/rag-api-v1.json` | 1066 | copied |
| `electricity-main/data/raw/.gitkeep` | 2 | copied |
| `electricity-main/data/raw/README.md` | 2320 | copied |
| `electricity-main/docker-compose.yml` | 2572 | copied |
| `electricity-main/frontend/.env.example` | 197 | copied |
| `electricity-main/frontend/Dockerfile` | 196 | copied |
| `electricity-main/frontend/index.html` | 346 | copied |
| `electricity-main/frontend/package.json` | 478 | copied |
| `electricity-main/frontend/src/App.jsx` | 4323 | copied |
| `electricity-main/frontend/src/components/Icons.jsx` | 10411 | copied |
| `electricity-main/frontend/src/components/bot/ComplaintBot.jsx` | 6963 | copied |
| `electricity-main/frontend/src/components/charts/ForecastChart.jsx` | 9780 | copied |
| `electricity-main/frontend/src/components/layout/Topbar.jsx` | 2314 | copied |
| `electricity-main/frontend/src/components/map/ComplaintMap.jsx` | 726 | copied |
| `electricity-main/frontend/src/components/map/GridMap.jsx` | 29123 | copied |
| `electricity-main/frontend/src/components/modals/AddCustomerModal.jsx` | 4725 | copied |
| `electricity-main/frontend/src/components/modals/AddEmployeeModal.jsx` | 3850 | copied |
| `electricity-main/frontend/src/components/modals/ComplaintDetailsModal.jsx` | 5120 | copied |
| `electricity-main/frontend/src/components/rag/KnowledgeAnswerCard.jsx` | 4100 | copied |
| `electricity-main/frontend/src/components/ui/Badges.jsx` | 423 | copied |
| `electricity-main/frontend/src/components/ui/Modal.jsx` | 1312 | copied |
| `electricity-main/frontend/src/components/ui/ToastContainer.jsx` | 330 | copied |
| `electricity-main/frontend/src/constants/config.js` | 3239 | copied |
| `electricity-main/frontend/src/main.jsx` | 242 | copied |
| `electricity-main/frontend/src/pages/AdminDashboard.jsx` | 43325 | copied |
| `electricity-main/frontend/src/pages/AssetsPage.jsx` | 985 | copied |
| `electricity-main/frontend/src/pages/AssistantPage.jsx` | 1023 | copied |
| `electricity-main/frontend/src/pages/CustomerDashboard.jsx` | 18876 | copied |
| `electricity-main/frontend/src/pages/EmployeeDashboard.jsx` | 15837 | copied |
| `electricity-main/frontend/src/pages/ForecastPage.jsx` | 979 | copied |
| `electricity-main/frontend/src/pages/LoginPage.jsx` | 8357 | copied |
| `electricity-main/frontend/src/pages/OutagesPage.jsx` | 993 | copied |
| `electricity-main/frontend/src/services/apiClient.js` | 1788 | copied |
| `electricity-main/frontend/src/services/authService.js` | 564 | copied |
| `electricity-main/frontend/src/services/mainApiService.js` | 5080 | copied |
| `electricity-main/frontend/src/services/storageService.js` | 6568 | copied |
| `electricity-main/frontend/src/styles/index.css` | 52339 | copied |
| `electricity-main/frontend/src/utils/formatters.js` | 2913 | copied |
| `electricity-main/frontend/vite.config.js` | 460 | copied |
| `electricity-rag/.env.example` | 1296 | copied |
| `electricity-rag/.gitignore` | 116 | copied |
| `electricity-rag/Dockerfile` | 331 | copied |
| `electricity-rag/RAG_Architecture_and_Workflow.pdf` | 26777 | copied |
| `electricity-rag/README.md` | 3764 | copied |
| `electricity-rag/app/__init__.py` | 52 | copied |
| `electricity-rag/app/config.py` | 5624 | copied |
| `electricity-rag/app/database/__init__.py` | 68 | copied |
| `electricity-rag/app/database/connection.py` | 3689 | copied |
| `electricity-rag/app/database/models.py` | 4837 | copied |
| `electricity-rag/app/guards/__init__.py` | 78 | copied |
| `electricity-rag/app/guards/document_approval.py` | 9570 | copied |
| `electricity-rag/app/ingestion/__init__.py` | 73 | copied |
| `electricity-rag/app/ingestion/chunker.py` | 12413 | copied |
| `electricity-rag/app/ingestion/document_loader.py` | 29113 | copied |
| `electricity-rag/app/ingestion/embedding_service.py` | 10961 | copied |
| `electricity-rag/app/ingestion/text_cleaner.py` | 2447 | copied |
| `electricity-rag/app/main.py` | 974 | copied |
| `electricity-rag/app/retrieval/__init__.py` | 86 | copied |
| `electricity-rag/app/retrieval/generator.py` | 16045 | copied |
| `electricity-rag/app/retrieval/retriever.py` | 10408 | copied |
| `electricity-rag/app/retrieval/romanised_telugu.py` | 16855 | copied |
| `electricity-rag/app/retrieval/vector_search.py` | 16774 | copied |
| `electricity-rag/app/routes/__init__.py` | 29 | copied |
| `electricity-rag/app/routes/health.py` | 503 | copied |
| `electricity-rag/app/routes/ingest_routes.py` | 4448 | copied |
| `electricity-rag/app/routes/query_routes.py` | 1920 | copied |
| `electricity-rag/app/schemas/__init__.py` | 951 | copied |
| `electricity-rag/app/schemas/citation.py` | 1779 | copied |
| `electricity-rag/app/schemas/query.py` | 9548 | copied |
| `electricity-rag/app/service.py` | 17124 | copied |
| `electricity-rag/docker-compose.yml` | 604 | copied |
| `electricity-rag/documents/approved/README.md` | 152 | copied |
| `electricity-rag/documents/demo/communication/PS03-DOC-06_Consumer_Communication.pdf` | 4459 | copied |
| `electricity-rag/documents/demo/escalation/PS03-DOC-05_Escalation_Prioritisation.pdf` | 4332 | copied |
| `electricity-rag/documents/demo/fault_outage/PS03-DOC-04_Fault_Outage_Management.pdf` | 4516 | copied |
| `electricity-rag/documents/demo/field_verification/PS03-DOC-07_Field_Reporting_Verification.pdf` | 4130 | copied |
| `electricity-rag/documents/demo/maintenance/PS03-DOC-03_Maintenance_Inspection.pdf` | 4479 | copied |
| `electricity-rag/documents/demo/network_mapping/PS03-DOC-01_Feeder_Transformer_Mapping.pdf` | 4614 | copied |
| `electricity-rag/documents/demo/operating_limits/PS03-DOC-02_Operating_Limits_Safety.pdf` | 4736 | copied |
| `electricity-rag/documents/demo/operating_limits/legacy_operating_limits_v0_demo.md` | 608 | copied |
| `electricity-rag/documents/demo/operating_limits/transformer_feeder_operating_limits_demo.md` | 2004 | copied |
| `electricity-rag/migrations/001_init_pgvector.sql` | 3141 | copied |
| `electricity-rag/migrations/002_add_rule_type_and_draft_status.sql` | 693 | copied |
| `electricity-rag/requirements.txt` | 480 | copied |
| `electricity-rag/tests/__init__.py` | 38 | copied |
| `electricity-rag/tests/test_api_endpoint.py` | 4557 | copied |
| `electricity-rag/tests/test_ingestion_pipeline.py` | 6866 | copied |
| `electricity-rag/tests/test_multilingual_retrieval.py` | 2619 | copied |
| `electricity-rag/tests/test_quality_improvements.py` | 8471 | copied |
| `electricity-rag/tests/test_retrieval_and_generation.py` | 8130 | copied |
| `electricity-rag/tests/test_romanised_telugu.py` | 4957 | copied |
| `seed_datasets_sanitized/administrators.csv` | 144 | sanitized CSV |
| `seed_datasets_sanitized/consumers.csv` | 64512 | sanitized CSV |
| `seed_datasets_sanitized/employees.csv` | 3318 | sanitized CSV |
| `seed_datasets_sanitized/feeder_transformer_links.csv` | 3519 | synthetic CSV |
| `seed_datasets_sanitized/feeders.csv` | 1045 | synthetic CSV |
| `seed_datasets_sanitized/incidents_complaints_evidence.csv` | 255857 | synthetic CSV |
| `seed_datasets_sanitized/maintenance_operations.csv` | 7199 | synthetic CSV |
| `seed_datasets_sanitized/network_assets.csv` | 70704 | synthetic CSV |
| `seed_datasets_sanitized/scenarios_rules_tests.csv` | 46805 | synthetic CSV |
| `seed_datasets_sanitized/source_catalog.csv` | 56313 | synthetic CSV |
| `seed_datasets_sanitized/substations.csv` | 473 | synthetic CSV |
| `seed_datasets_sanitized/tasks.csv` | 155 | synthetic CSV |
| `seed_datasets_sanitized/telemetry_sample_50rows.csv` | 19630 | 50-row sample of 112,448-row telemetry.csv |
| `seed_datasets_sanitized/transformers.csv` | 1466 | synthetic CSV |
| `seed_datasets_sanitized/weather_calendar.csv` | 74621 | synthetic CSV |
| `work_docs/END_TO_END_INTEGRATION_LOG.md` | 7169 | project log |
| `work_docs/FINAL_PROJECT_AUDIT.md` | 32117 | project log |
| `work_docs/MAIN_REPO_SETUP_LOG.md` | 15841 | project log |
| `work_docs/PROJECT_EXPORT_MANIFEST.md` | 38184 | project log |
| `work_docs/RAG_AND_MAP_QA_REPORT.md` | 11644 | project log |
| `work_docs/UI_REDESIGN_AND_RBAC_REPORT.md` | 10840 | project log |