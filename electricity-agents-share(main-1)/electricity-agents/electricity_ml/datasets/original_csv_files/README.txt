KURNOOL ELECTRICITY DISTRIBUTION — MOCK DATASET
All network readings, consumer/staff identities and event records are synthetic; public source references are context only.
Cutoff 22 December 2026 IST; daily readings span 23 June to 22 December 2026 (183 days).
Use the *_Current summaries rather than the preserved original weekly/monthly summaries.
Use Feeder_Load_Hourly for time-series ML. DT_Telemetry_Daily is simulated full-asset telemetry; Transformer_Load_Daily is legacy consumer sample aggregation with noncoincident peaks. Do not conflate.
Scenario_F12_* tables are independent fixtures (exclude from baseline totals/training). Expected outcomes in Evaluation_Test_Cases are not actual test results.
Import CSV as UTF-8, first row field names, comma delimiter and empty strings as NULL where applicable. Preserve all identifiers and phone placeholders as text; parse ISO dates/timestamps in application code. Treat qualification levels as integers and percent values as percentage points (0-100+).
See README_Data_Dict.csv and Data_Provenance.csv for data sources, limits and import order.
