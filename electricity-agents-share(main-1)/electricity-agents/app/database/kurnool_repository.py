"""PS03-compliant scoped repositories enforcing least-privilege agent data access (POL06).

- NetworkRiskRepository: ONLY telemetry, feeders, transformers, weather, alerts,
  maintenance, and operating limits. CANNOT access consumer PII or complaints!
- ComplaintFieldRepository: masked consumer lookup, complaints, outage events,
  evidence, inspections, staff roster/skills/guidance. CANNOT alter capacity or switch!
"""

from __future__ import annotations

from typing import Any

from app.database.connection import get_db


def mask_name(name: str) -> str:
    """Mask consumer name for shared views (e.g. 'Sample Customer 0001' -> 'S***** C******* 0001')."""
    parts = (name or "").split()
    masked = []
    for p in parts:
        if p.isdigit() or len(p) <= 1:
            masked.append(p)
        else:
            masked.append(p[0] + "*" * (len(p) - 1))
    return " ".join(masked)


def mask_phone(phone: str) -> str:
    """Mask phone/contact value so raw contacts are never exposed in shared views."""
    s = str(phone or "").strip()
    if len(s) <= 2:
        return "****"
    return "*" * max(4, len(s) - 2) + s[-2:]


def mask_consumer_row(row: dict[str, Any]) -> dict[str, Any]:
    """Return a privacy-safe consumer dict with masked name and phone."""
    return {
        "customer_id": row["customer_id"],
        "masked_name": mask_name(row.get("customer_name", "")),
        "meter_no": row["meter_no"],
        "masked_phone": mask_phone(row.get("phone_number", "")),
        "area": row["area"],
        "substation_no": row["substation_no"],
        "transformer_no": row["transformer_no"],
        "feeder_no": row["feeder_no"],
        "consumer_category": row["consumer_category"],
        "tariff_category": row["tariff_category"],
        "connection_phase": row["connection_phase"],
        "sanctioned_load_kw": row["sanctioned_load_kw"],
        "privacy_status": "MASKED",
    }


def mask_staff_row(row: dict[str, Any]) -> dict[str, Any]:
    """Return a staff dict with masked phone contact."""
    data = dict(row)
    data["masked_phone"] = mask_phone(str(data.pop("phone_number", "")))
    return data


class NetworkRiskRepository:
    """Least-privilege data scope for the Demand & Network Risk Agent (no consumer PII)."""

    ACCESS_SCOPE = "network_telemetry_and_assets_only"

    def __init__(self, db_path: str | None = None) -> None:
        self.db_path = db_path

    def get_substations(self) -> list[dict[str, Any]]:
        with get_db(self.db_path) as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM substations ORDER BY substation_id")]

    def get_feeders(self) -> list[dict[str, Any]]:
        with get_db(self.db_path) as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM feeders ORDER BY feeder_no")]

    def get_feeder(self, feeder_id: str) -> dict[str, Any] | None:
        with get_db(self.db_path) as conn:
            r = conn.execute("SELECT * FROM feeders WHERE feeder_no = ?", (feeder_id,)).fetchone()
            return dict(r) if r else None

    def get_transformers(self, feeder_id: str | None = None) -> list[dict[str, Any]]:
        with get_db(self.db_path) as conn:
            if feeder_id:
                rows = conn.execute(
                    "SELECT * FROM transformers WHERE feeder_id = ? ORDER BY transformer_id",
                    (feeder_id,),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM transformers ORDER BY transformer_id").fetchall()
            return [dict(r) for r in rows]

    def get_transformer(self, transformer_id: str) -> dict[str, Any] | None:
        with get_db(self.db_path) as conn:
            r = conn.execute(
                "SELECT * FROM transformers WHERE transformer_id = ?", (transformer_id,)
            ).fetchone()
            return dict(r) if r else None

    def get_feeder_hourly(self, feeder_id: str | None = None, limit: int | None = None) -> list[dict[str, Any]]:
        with get_db(self.db_path) as conn:
            if feeder_id and limit:
                rows = conn.execute(
                    """
                    SELECT * FROM (
                        SELECT * FROM feeder_load_hourly WHERE feeder_id = ?
                        ORDER BY timestamp_ist DESC LIMIT ?
                    ) ORDER BY timestamp_ist ASC
                    """,
                    (feeder_id, limit),
                ).fetchall()
            elif feeder_id:
                rows = conn.execute(
                    "SELECT * FROM feeder_load_hourly WHERE feeder_id = ? ORDER BY timestamp_ist ASC",
                    (feeder_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM feeder_load_hourly ORDER BY feeder_id, timestamp_ist ASC"
                ).fetchall()
            return [dict(r) for r in rows]

    def get_dt_daily(self, transformer_id: str | None = None, limit: int | None = None) -> list[dict[str, Any]]:
        with get_db(self.db_path) as conn:
            if transformer_id and limit:
                rows = conn.execute(
                    """
                    SELECT * FROM (
                        SELECT * FROM dt_telemetry_daily WHERE transformer_id = ?
                        ORDER BY date DESC LIMIT ?
                    ) ORDER BY date ASC
                    """,
                    (transformer_id, limit),
                ).fetchall()
            elif transformer_id:
                rows = conn.execute(
                    "SELECT * FROM dt_telemetry_daily WHERE transformer_id = ? ORDER BY date ASC",
                    (transformer_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM dt_telemetry_daily ORDER BY transformer_id, date ASC"
                ).fetchall()
            return [dict(r) for r in rows]

    def get_load_alerts(self, transformer_id: str | None = None, feeder_id: str | None = None) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if transformer_id:
            clauses.append("transformer_id = ?")
            params.append(transformer_id)
        if feeder_id:
            clauses.append("feeder_id = ?")
            params.append(feeder_id)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with get_db(self.db_path) as conn:
            rows = conn.execute(
                f"SELECT * FROM load_alerts {where} ORDER BY observed_at_ist DESC", params
            ).fetchall()
            return [dict(r) for r in rows]

    def get_maintenance(self, feeder_id: str | None = None, transformer_id: str | None = None) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if transformer_id:
            clauses.append("transformer_no = ?")
            params.append(transformer_id)
        if feeder_id:
            clauses.append("feeder_no = ?")
            params.append(feeder_id)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with get_db(self.db_path) as conn:
            rows = conn.execute(
                f"SELECT * FROM maintenance_records {where} ORDER BY scheduled_or_actual_date DESC",
                params,
            ).fetchall()
            return [dict(r) for r in rows]

    def get_weather_daily(self, area: str | None = None, limit: int = 30) -> list[dict[str, Any]]:
        with get_db(self.db_path) as conn:
            if area:
                rows = conn.execute(
                    "SELECT * FROM weather_daily WHERE area = ? ORDER BY date DESC LIMIT ?",
                    (area, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM weather_daily ORDER BY date DESC LIMIT ?", (limit,)
                ).fetchall()
            return [dict(r) for r in rows]

    def get_policy_rules(self, rule_ids: list[str] | None = None) -> list[dict[str, Any]]:
        with get_db(self.db_path) as conn:
            if rule_ids:
                ph = ",".join("?" for _ in rule_ids)
                rows = conn.execute(
                    f"SELECT * FROM policy_rules WHERE rule_id IN ({ph}) ORDER BY rule_id",
                    rule_ids,
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM policy_rules ORDER BY rule_id").fetchall()
            return [dict(r) for r in rows]

    def get_consumer_counts_by_asset(self) -> dict[str, dict[str, int]]:
        """Aggregate counts only — NO consumer names, phones, or service IDs exposed."""
        with get_db(self.db_path) as conn:
            by_feeder = {
                r["feeder_no"]: r["cnt"]
                for r in conn.execute(
                    "SELECT feeder_no, COUNT(*) AS cnt FROM consumers GROUP BY feeder_no"
                ).fetchall()
            }
            by_tx = {
                r["transformer_no"]: r["cnt"]
                for r in conn.execute(
                    "SELECT transformer_no, COUNT(*) AS cnt FROM consumers GROUP BY transformer_no"
                ).fetchall()
            }
        return {"by_feeder": by_feeder, "by_transformer": by_tx}

    def get_dataset_counts(self) -> dict[str, int]:
        tables = [
            "substations", "feeders", "transformers", "consumers",
            "feeder_load_hourly", "dt_telemetry_daily", "consumer_daily_usage",
            "weather_daily", "load_alerts", "kurnool_complaints", "outage_events",
            "maintenance_records", "staff_members", "field_inspections",
            "evidence_records", "policy_rules", "scenario_f12_complaints",
        ]
        with get_db(self.db_path) as conn:
            return {
                t: int(conn.execute(f"SELECT COUNT(*) AS cnt FROM {t}").fetchone()["cnt"])
                for t in tables
            }


class ComplaintFieldRepository:
    """Least-privilege data scope for Complaint & Field Coordination Agent (masked PII, read-only)."""

    ACCESS_SCOPE = "masked_complaints_outages_evidence_and_staff_only"

    def __init__(self, db_path: str | None = None) -> None:
        self.db_path = db_path

    def search_consumers_masked(self, query: str, limit: int = 50) -> list[dict[str, Any]]:
        """Search consumers by service ID, meter, area, feeder, or transformer — always masked."""
        like = f"%{query.strip()}%"
        with get_db(self.db_path) as conn:
            rows = conn.execute(
                """
                SELECT * FROM consumers
                WHERE customer_id LIKE ? OR meter_no LIKE ? OR area LIKE ?
                   OR feeder_no LIKE ? OR transformer_no LIKE ? OR customer_name LIKE ?
                ORDER BY customer_id LIMIT ?
                """,
                (like, like, like, like, like, like, limit),
            ).fetchall()
        return [mask_consumer_row(dict(r)) for r in rows]

    def get_complaints(
        self,
        feeder_id: str | None = None,
        transformer_id: str | None = None,
        area: str | None = None,
        complaint_ids: list[str] | None = None,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if complaint_ids:
            ph = ",".join("?" for _ in complaint_ids)
            clauses.append(f"complaint_id IN ({ph})")
            params.extend(complaint_ids)
        if feeder_id:
            clauses.append("feeder_no = ?")
            params.append(feeder_id)
        if transformer_id:
            clauses.append("transformer_no = ?")
            params.append(transformer_id)
        if area:
            clauses.append("area LIKE ?")
            params.append(f"%{area}%")
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(limit)
        with get_db(self.db_path) as conn:
            rows = conn.execute(
                f"SELECT * FROM kurnool_complaints {where} ORDER BY complaint_date DESC, complaint_id ASC LIMIT ?",
                params,
            ).fetchall()
        return [dict(r) for r in rows]

    def get_outage_events(
        self,
        feeder_id: str | None = None,
        transformer_id: str | None = None,
        event_id: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if event_id:
            clauses.append("event_id = ?")
            params.append(event_id)
        if feeder_id:
            clauses.append("feeder_no = ?")
            params.append(feeder_id)
        if transformer_id:
            clauses.append("transformer_no = ?")
            params.append(transformer_id)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with get_db(self.db_path) as conn:
            rows = conn.execute(
                f"SELECT * FROM outage_events {where} ORDER BY event_date DESC",
                params,
            ).fetchall()
        return [dict(r) for r in rows]

    def get_field_inspections(
        self,
        event_id: str | None = None,
        transformer_id: str | None = None,
        feeder_id: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if event_id:
            clauses.append("event_id = ?")
            params.append(event_id)
        if transformer_id:
            clauses.append("transformer_id = ?")
            params.append(transformer_id)
        if feeder_id:
            clauses.append("feeder_id = ?")
            params.append(feeder_id)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with get_db(self.db_path) as conn:
            rows = conn.execute(
                f"SELECT * FROM field_inspections {where} ORDER BY reported_at_ist DESC",
                params,
            ).fetchall()
        return [dict(r) for r in rows]

    def get_evidence(self, asset_id: str | None = None, event_id: str | None = None) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if asset_id:
            clauses.append("asset_id = ?")
            params.append(asset_id)
        if event_id:
            clauses.append("related_event_or_case = ?")
            params.append(event_id)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with get_db(self.db_path) as conn:
            rows = conn.execute(
                f"SELECT * FROM evidence_records {where} ORDER BY recorded_at_ist DESC",
                params,
            ).fetchall()
        return [dict(r) for r in rows]

    def get_staff(self, feeder_id: str | None = None, available_only: bool = False) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if feeder_id:
            clauses.append("primary_feeder_id = ?")
            params.append(feeder_id)
        if available_only:
            clauses.append("availability_status = 'Available'")
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with get_db(self.db_path) as conn:
            rows = conn.execute(
                f"SELECT * FROM staff_members {where} ORDER BY qualification_level DESC, staff_id",
                params,
            ).fetchall()
        return [mask_staff_row(dict(r)) for r in rows]

    def get_policy_rules(self, rule_ids: list[str] | None = None) -> list[dict[str, Any]]:
        return NetworkRiskRepository(self.db_path).get_policy_rules(rule_ids)

    def get_consumer_meter_usage(self, customer_id: str | None = None, limit: int = 183) -> list[dict[str, Any]]:
        """Numeric meter series only for anomaly investigation (POL06: never theft allegations)."""
        with get_db(self.db_path) as conn:
            if customer_id:
                rows = conn.execute(
                    """
                    SELECT reading_date, meter_no, customer_id, area, transformer_no, feeder_no,
                           daily_energy_kwh, estimated_peak_demand_kw
                    FROM consumer_daily_usage WHERE customer_id = ?
                    ORDER BY reading_date DESC LIMIT ?
                    """,
                    (customer_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT reading_date, meter_no, customer_id, area, transformer_no, feeder_no,
                           daily_energy_kwh, estimated_peak_demand_kw
                    FROM consumer_daily_usage
                    ORDER BY reading_date DESC LIMIT ?
                    """,
                    (limit,),
                ).fetchall()
        return [dict(r) for r in rows]

    def get_scenario_f12(self) -> dict[str, Any]:
        """Load the isolated Critical Thinking Twist F-12 / T-04 fixture."""
        with get_db(self.db_path) as conn:
            meta = conn.execute("SELECT * FROM scenario_f12_meta").fetchone()
            assets = [
                dict(r)
                for r in conn.execute("SELECT * FROM scenario_f12_assets ORDER BY transformer_id")
            ]
            complaints = [
                dict(r)
                for r in conn.execute("SELECT * FROM scenario_f12_complaints ORDER BY complaint_id")
            ]
            evidence = [
                dict(r)
                for r in conn.execute("SELECT * FROM scenario_f12_evidence ORDER BY evidence_id")
            ]
        return {
            "meta": dict(meta) if meta else {},
            "assets": assets,
            "complaints": complaints,
            "evidence": evidence,
        }
