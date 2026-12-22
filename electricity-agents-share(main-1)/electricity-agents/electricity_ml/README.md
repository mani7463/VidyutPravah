# Kurnool Electricity Distribution Intelligence System — ML Suite

> **SIMULATED DEMONSTRATION DISCLAIMER:** All datasets inside `datasets/original_csv_files/` (`Kurnool_Electricity_Distribution_CSV_Tables.zip`, cutoff **2026-12-22 IST**) are **synthetic prototype records** for decision-support demonstration. Results are **NOT** verified real electricity-department measurements, live SCADA readings, or operational switching instructions.

## Project Structure

```text
electricity_ml/
├── datasets/
│   └── original_csv_files/               # All 36 CSV/text files extracted from uploaded ZIP
├── models/
│   ├── feeder_demand_model.joblib        # Model 1 Random Forest pipeline
│   ├── transformer_demand_model.joblib   # Model 2 Residual Random Forest pipeline
│   ├── feeder_anomaly_model.joblib       # Model 4A Feeder Isolation Forest + scaler
│   ├── transformer_anomaly_model.joblib  # Model 4B Transformer Isolation Forest + scaler
│   └── model_metadata.json               # Consolidated metrics, splits, versions, paths
├── notebooks/
│   ├── 01_feeder_forecasting.ipynb
│   ├── 02_transformer_forecasting.ipynb
│   ├── 03_overload_intelligence.ipynb
│   ├── 04_anomaly_detection.ipynb
│   └── 05_outage_intelligence.ipynb
├── src/
│   ├── __init__.py
│   ├── data_preprocessing.py             # Validation, parsing, dedup, unit guards, splitting
│   ├── feeder_forecasting.py             # Model 1: Next-hour feeder demand (kVA)
│   ├── transformer_forecasting.py        # Model 2: Next-day transformer peak demand (kVA)
│   ├── overload_intelligence.py          # Model 3: POL01 overload assessment + evidence
│   ├── anomaly_detection.py              # Model 4: Seasonal-relative Isolation Forests
│   ├── outage_intelligence.py            # Model 5: Audit + qualitative outage risk
│   ├── evidence_engine.py                # Traceable evidence registry (1,150 indexed rows)
│   └── evaluation.py                     # MAE, RMSE, R², classification metrics, charts
├── outputs/
│   ├── predictions/                      # Test predictions & next-step forecasts (CSV/JSON)
│   ├── alerts/                           # Traceable overload, anomaly, outage-risk JSON/CSV
│   ├── evidence_reports/                 # evidence_registry.json, outage_data_audit.json, asset-day CSV
│   └── graphs/                           # Actual vs predicted, importance, overload, anomalies, outage
├── api/
│   └── app.py                            # Read-only FastAPI backend for future dashboard
├── tests/
│   ├── test_preprocessing.py
│   ├── test_forecasting.py
│   └── test_evidence.py
├── run_all.py                            # End-to-end training & inference orchestrator
├── requirements.txt
└── README.md
```

## Verified Data Safeguards

- `Feeder_Load_Hourly.csv` (35,136 rows: 8 feeders × 183 days × 24 hours) and `DT_Telemetry_Daily.csv` (4,392 rows: 24 transformers × 183 days) are strictly separated.
- Legacy `Transformer_Load_Daily.csv` (consumer-sample aggregation with non-coincident peaks) is **never** conflated with `DT_Telemetry_Daily.csv`.
- Independent `Scenario_F12_*` demo fixtures are excluded from all baseline model training and totals.
- Apparent power (`kVA`) is strictly compared against rated capacity (`kVA`) using `Utilisation (%) = (Load kVA / Rated Capacity kVA) × 100`.
- Consumer PII fields (name, meter number, phone) are omitted from evidence payloads (`POL06`).
- `MOCK VERIFIED` dataset rows are mapped to `SIMULATED`, never escalated to real `VERIFIED` status.

## Actual Chronological Holdout Test Results (Final 28 Days)

### Model 1 — Feeder Demand Forecasting (`Feeder_Load_Hourly.csv`, `RandomForestRegressor` v1.0.0)
- **Split:** 28,416 train rows | 5,376 test rows (final 28 days)
- **Random Forest:** MAE = **15.50 kVA**, RMSE = **23.50 kVA**, R² = **0.9656**
- **Baseline (Previous-day same-hour `lag_24h`):** MAE = 39.14 kVA, RMSE = 49.69 kVA, R² = 0.8461
- **Improvement:** **−52.72% RMSE** (−26.20 kVA), **−60.40% MAE**, **+0.1195 R²**

### Model 2 — Transformer Peak Demand Forecasting (`DT_Telemetry_Daily.csv`, Residual `RandomForestRegressor` v1.1.0)
- **Seasonal shift finding:** Jun–Nov training mean temperature is ~31.7°C (mean peak ~251 kVA) vs December holdout ~25.9°C (~210 kVA). A raw tree model cannot extrapolate below the training domain (raw RF RMSE = 31.41 kVA). Predicting the **stationary residual** `peak_kva − rolling_mean_7d_kva` resolves tree extrapolation bias.
- **Split:** 3,552 train rows | 672 test rows (final 28 days)
- **Residual Random Forest:** MAE = **20.73 kVA**, RMSE = **26.28 kVA**, R² = **0.7705**
- **Baseline 1 (Previous day `lag_1d`):** MAE = 23.71 kVA, RMSE = 29.95 kVA, R² = 0.7019 (RF beats by **−12.26% RMSE**)
- **Baseline 2 (7-day rolling mean):** MAE = 20.45 kVA, RMSE = 26.00 kVA, R² = 0.7753 (essentially tied within 1.05% RMSE; December daily variance is largely noise around the seasonal shift)

### Model 3 — Overload Intelligence (`OverloadIntelligenceEngine` v1.0.0)
- Uses Model 2 forecasts + `Transformers.csv` ratings + POL01 thresholds (`LOW < 70%`, `MEDIUM 70–<90%`, `HIGH >= 90%`).
- Joins actual `Load_Alerts.csv` (note: historical alert table ends `2026-11-20`), `Maintenance.csv`, and `Field_Inspection_Records.csv` without inventing records.
- Forecast date `2026-12-23` (cooler winter baseline): **LOW = 24**, MEDIUM = 0, HIGH = 0 (highest forecast utilisation: `KUR-F05-T03` and `KUR-F02-T03` at **69.17%**, with 17 and 9 historical summer/autumn alerts transparently surfaced).

### Model 4 — Anomaly Detection (Seasonal-Relative `IsolationForest` v1.1.0, `contamination=0.02`)
- Uses strictly past-only 14-day local baselines so cooler December weather is not misclassified as an outage storm (before detrending, raw Isolation Forest flagged 37.44% of feeder and 31.70% of transformer December readings!).
- **Feeders (`Feeder_Load_Hourly.csv`):** 1,061 flagged (**3.14%** overall; 9.15% during December transition holdout).
- **Transformers (`DT_Telemetry_Daily.csv`):** 133 flagged (**3.15%** overall; 9.08% during December transition holdout).
- Per `POL06`, flagged readings are statistical outliers requiring human review, **not** proof of failure.

### Model 5 — Outage Risk Intelligence (`EvidenceBasedOutageRiskEngine` v1.0.0)
- **Pre-modelling audit (`Outages_Faults.csv`):** 88 total synthetic events (`2026-09-01` to `2026-12-22`):
  - `Confirmed`: 20 (**17 unplanned faults** + 3 planned maintenance)
  - `Suspected`: 31
  - `Under investigation`: 37
- **Exploratory chronological diagnostic (non-calibrated):** 1,872 train asset-days (88 positive) / 672 test asset-days (23 positive, 3.42% rate) → Accuracy = 0.7738, Precision = **0.0552**, Recall = 0.3478, F1 = **0.0952**, ROC-AUC = **0.5889**.
- **Decision:** Calibrated outage probabilities are **intentionally withheld**. Primary output is **Evidence-Based Qualitative Risk Assessment** keeping Confirmed, Suspected, and Under-Investigation events separate: **HIGH = 17, MEDIUM = 4, LOW = 3** transformers.

## How to Run (VS Code / Local)

```bash
cd electricity_ml
pip install -r requirements.txt

# 1. Run all 5 ML models & build evidence registry
python run_all.py

# 2. Run unit & integration tests
python -m pytest -v -c pytest.ini

# 3. Start read-only FastAPI backend
python -m uvicorn api.app:app --reload --port 8000
```

## How to Run (Google Colab)

1. Upload the `electricity_ml/` folder to Google Drive (e.g., `/content/drive/MyDrive/electricity_ml`) or directly into `/content/electricity_ml`.
2. Open any notebook in `notebooks/01_*.ipynb` through `05_*.ipynb`.
3. Run cells top-to-bottom (`%cd /content/electricity_ml` if needed).

## API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/api/health` | Service health & artifact readiness |
| `GET` | `/api/feeder-forecast` | Next-hour feeder demand forecasts (filter: `?feeder_id=`) |
| `GET` | `/api/transformer-forecast` | Next-day transformer forecasts (filters: `?transformer_id=`, `?feeder_id=`) |
| `GET` | `/api/overload-alerts` | Traceable overload assessments (filters: `?risk_level=`, `?transformer_id=`) |
| `GET` | `/api/anomalies` | Isolation Forest anomalies (filters: `?asset_type=`, `?asset_id=`, `?limit=`) |
| `GET` | `/api/outage-risks` | Qualitative outage risk assessments (filters: `?risk_level=`, `?transformer_id=`) |
| `GET` | `/api/evidence/{evidence_id}` | Retrieve original source record by evidence ID |
| `GET` | `/api/model-performance` | Consolidated metrics, versions, splits, and disclaimers |
