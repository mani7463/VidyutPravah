KURNOOL ELECTRICITY DISTRIBUTION — CONSOLIDATED SYNTHETIC DATASET
Version: 2026-12-22 | IST | 9 CSV data files + this README

PURPOSE
This package consolidates the 22 CSV tables in the uploaded archive into nine
domain-oriented files. Related source tables are retained using `record_type`,
`source_table`, `source_file`, and `source_record_id` columns. This is a
consolidation, not a claim that the original data is real or independently verified.

FILES
1. customers.csv
   customer_master, customer_daily_usage, customer_meter_interval_demo
2. staff.csv
   staff_member
3. administrators.csv
   administrator
4. network_assets.csv
   substation, feeder, transformer, feeder_transformer_link
5. telemetry.csv
   feeder_hourly_reading, transformer_daily_reading, weather_calendar_record
6. incidents_complaints_evidence.csv
   outage_fault_event, consumer_complaint, evidence_reference
7. maintenance_operations.csv
   maintenance_record; the original tasks table is an empty 0-row template
8. scenarios_rules_tests.csv
   held_out_problem_scenario, held_out_scenario_complaint, evaluation_test_case,
   structural_validation_check
9. source_catalog.csv
   public_reference, source_table_inventory, dataset_note, empty_table_schema

RECORD RETENTION AND PROVENANCE
Every source-derived row has a `record_type`, `source_file`, `source_table`,
and `source_record_id`. For source tables without a single primary key,
source_record_id is a stable composite key based on the natural key columns.
The `source_catalog.csv` contains all 14 research-source references, the source
table inventory and dataset notes. The source workbook exports are not repeated
because they overlap the CSV data.

EVIDENCE CAUTION
Rows of type `evidence_reference` are pointers to existing synthetic event,
complaint or maintenance records. They are NOT newly created evidence and do
NOT upgrade verification status. Complaint links are candidates only.
Events are synthetic: 48 UNVERIFIED, 24 MOCK_AUTHORIZED_MATCH and 8
MOCK_CONFIRM_OUTAGE_ONLY. No event is real-world independently verified.
The source dataset has no independent evidence attachment/report table.
Do not call model output, a complaint, a mock confirmation or a source pointer
"verified evidence".

SYNTHETIC / NOT OFFICIAL MEASUREMENTS
All IDs, customer/staff identities, contact placeholders, coordinates, network
ratings/topology, telemetry, weather, event labels and operating statuses are
synthetic or simulated. Public references in source_catalog.csv informed schema
or modelling context only; raw source observations were not downloaded or merged.
This is not an official Kurnool utility dataset or a verified distribution map.

ML GUIDANCE
- Feeder forecasting: use feeder_hourly_reading with chronological splits.
- Transformer forecasting: use transformer_daily_reading with chronological splits.
- Overload: compare predicted apparent load (kVA) with rated capacity (kVA);
  do not compare kW directly to kVA without power-factor conversion.
- Outage classification: do not train a real-world supervised outage model
  from mock/synthetic event labels as if they were verified ground truth.
  First obtain real verified outage outcomes and inspection/repair evidence.
- meter_30min_demo records are held-out demonstration/test data; do not train
  using expected_fault_label as a feature.
- Keep the PS-F12 scenario fixtures separate from routine KUR network training.
- Alternative feeder links are hypothetical; never use for real switching.
- Password columns were intentionally omitted because the source cells were
  blank and credentials must not be stored in this dataset.

SOURCE ARCHIVE AUDIT
The uploaded ZIP contained 31 files: 22 CSV files, seven Excel workbooks,
README.txt and manifest.json. The Excel workbooks overlap the CSV exports.
This package consolidates all 22 CSV tables from this uploaded archive.
It does not contain the older 36-CSV archive mentioned in earlier discussion.

UPDATE 2026-12-22 (quality pass; file count unchanged at 9 CSV + README)
- Integer-like fields now stored as integers; added columns is_synthetic, split and blank_reason.
- source_catalog.csv now also holds a change log (CHG-*) and a data dictionary (DICT:*) as dataset_note rows.
- Chronological split: train <= 2026-08-11, val 2026-08-12..2026-10-04, test 2026-10-05..2026-11-30.
- Limitation: complaint texts have only 9 distinct values; CRITICAL risk band is unused.

v3 update: network_assets.csv and incidents_complaints_evidence.csv now have no blank cells. Network rows inherit parent/child asset values (area, coordinates, capacity, voltage, counts, link type). Event, complaint and evidence rows share linked event, complaint and evidence fields. Event fields that were blank (service_number, duration_minutes, verified_by_employee_id, last_verified_at_ist, affected_consumer_count) are synthetic estimates, listed in blank_reason as FILLED_DERIVED_ESTIMATE:<fields>. verification_state is unchanged, so filled verifier fields on UNVERIFIED events mean assigned, not verified.


v4: denormalised customer attributes onto usage/interval rows, imputed 4 blank meter intervals (blank_reason=IMPUTED_ESTIMATE), filled maintenance links, source IDs, scenario/test fields, weather and substation context on telemetry. Remaining blanks are only columns that do not apply to a record_type. 9 CSV files unchanged in count.


V5 BACKEND READINESS EXPANSION (2026-12-22)
The nine CSV filenames are unchanged. Existing rows were retained; new record_type
rows and columns were appended for backend-support concepts:
- customers.csv: meter_master; meter_id deterministically derived from service_number.
- staff.csv: staff_area_assignment and staff_asset_coverage proposals.
- network_assets.csv: network_connection candidate rows and contingency_assessment placeholders.
- telemetry.csv: baseline rolling-mean ML prediction demonstration rows.
- incidents_complaints_evidence.csv: non-operational demo alert rows.
- maintenance_operations.csv: draft preventive inspection task templates.
- administrators.csv: user_account placeholder without credentials.
- source_catalog.csv: V5 change log and interpretation notes.
No synthetic additions are represented as real, verified or operational. The new
network assignments, capacity-transfer checks and contingency rows require
authorised engineering review. Baseline predictions are not trained-model outputs.
No user credentials, passwords or password hashes were fabricated.
