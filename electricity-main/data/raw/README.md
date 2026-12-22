# Raw Dataset Directory (`data/raw/`)

Place the extracted CSV files from `Kurnool_Electricity_Distribution_CSV_Tables.zip` here (35 CSV tables total). Raw CSV files are git-ignored by default.

After extracting, run from `backend/`:

```powershell
python scripts/validate_data.py
python scripts/seed.py --dry-run
```

## Expected 35 CSV tables (Master Technical Specification pp.8–9)

1. `Substations.csv` (4 rows)
2. `Feeders.csv` (8 rows)
3. `Transformers.csv` (24 rows)
4. `Consumers_400.csv` (400 rows)
5. `Daily_Usage_90D.csv` (73,200 rows — 183 days despite legacy filename)
6. `Weekly_Usage.csv` (5,200 rows — legacy provenance)
7. `Monthly_Usage.csv` (1,200 rows — legacy provenance)
8. `Weekly_Usage_Current.csv` (10,800 rows)
9. `Monthly_Usage_Current.csv` (2,800 rows)
10. `Transformer_Load_Daily.csv` (4,392 rows — legacy sample-dependent; do NOT use as actual DT load)
11. `DT_Telemetry_Daily.csv` (4,392 rows — PF 0.92 full-asset simulation)
12. `Feeder_Load_Hourly.csv` (35,136 rows — PF 0.92 full-asset simulation)
13. `Weather_Daily.csv` (3,294 rows)
14. `Outages_Faults.csv` (88 rows)
15. `Load_Alerts.csv` (88 rows)
16. `Complaints_500.csv` (532 rows — EN, Telugu, Romanized Telugu)
17. `Complaint_Review.csv` (532 rows — preserve all 81 REVIEW conflicts)
18. `Maintenance.csv` (68 rows)
19. `Staff.csv` (16 rows)
20. `Staff_Area_Assignments.csv` (16 rows)
21. `Staff_Shift_Roster.csv` (16 rows — legacy provenance)
22. `Crew_Skills.csv` (16 rows)
23. `Roster_Current.csv` (16 rows)
24. `Staff_Inspection_Guidance.csv` (11 rows — mock/demo only)
25. `Field_Inspection_Records.csv` (16 rows)
26. `Evidence.csv` (20 rows)
27. `Data_Provenance.csv` (8 rows)
28. `Data_Quality.csv` (13 rows)
29. `README_Data_Dict.csv` (32 rows)
30. `Mock_RAG_Rules.csv` (7 rows — demo only, NOT official policy)
31. `Scenario_F12.csv` (1 row — isolated `demo` schema)
32. `Scenario_F12_Assets.csv` (4 rows — isolated `demo` schema)
33. `Scenario_F12_Complaints.csv` (26 rows — isolated `demo` schema)
34. `Scenario_F12_Evidence.csv` (4 rows — isolated `demo` schema)
35. `Evaluation_Test_Cases.csv` (25 rows — isolated `demo` schema, initially NOT RUN)

> **Isolation rule:** `Scenario_F12*` is a held-out judge challenge fixture — never load it into `core` inventory or ML training.
