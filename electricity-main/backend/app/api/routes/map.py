"""Role-aware Electricity Distribution GIS Map API (`/api/v1/map/network`).

Enforces strict role-based data protection:
- Administrator / Employee:
    4 substations, 12 feeders, 16 transformers (with latest peak/util/risk/outage flag),
    400 consumer meters (masked name & masked contact only — ZERO raw PII or passwords),
    simulated topology connections (flagged `is_simulated=true`),
    active unrestored outages, and complaints — filterable by substation, feeder, or transformer.
- Consumer:
    ONLY their own meter, linked transformer, feeder, substation, and own complaints.
    Zero access to other consumers' meters or locations.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.models import (
    Complaint,
    Consumer,
    Feeder,
    OutageEvent,
    Substation,
    Transformer,
)
from app.database.repositories import AssetRepository, ComplaintRepository, ConsumerRepository
from app.dependencies import get_current_user, get_db
from app.utils.logging import mask_name, mask_phone

router = APIRouter(prefix="/map", tags=["GIS Map"])


@router.get("/network", response_model=Dict[str, Any])
def get_network_map(
    substation_id: Optional[str] = Query(default=None),
    feeder_id: Optional[str] = Query(default=None),
    transformer_id: Optional[str] = Query(default=None),
    user: Dict[str, Any] = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    role = str(user.get("role", "")).lower()
    asset_repo = AssetRepository(db)

    # Consumer view: strictly scoped to their own meter & parent hierarchy only
    if role == "customer":
        c = ConsumerRepository(db).get_by_service_number(user["sub"])
        if not c:
            return {
                "role_scope": "consumer_self",
                "substations": [],
                "feeders": [],
                "transformers": [],
                "consumers": [],
                "outages": [],
                "complaints": [],
                "topology_links": [],
                "topology_disclaimer": "Simulated database relationship — not a verified physical electrical line route.",
                "counts": {"substations": 0, "feeders": 0, "transformers": 0, "consumers": 0, "active_outages": 0, "complaints": 0},
            }

        ss_list = [s for s in asset_repo.list_substations() if s["asset_id"] == c.substation_id]
        fd_list = [f for f in asset_repo.list_feeders() if f["asset_id"] == c.baseline_feeder_id]
        tx_list = [t for t in asset_repo.list_transformers() if t["asset_id"] == c.transformer_id]
        my_complaints = ComplaintRepository(db).list_complaints(service_number=c.service_number, limit=100)

        links = []
        if ss_list and tx_list and ss_list[0].get("latitude") and tx_list[0].get("latitude"):
            links.append(
                {
                    "id": f"SIM-{ss_list[0]['asset_id']}-{tx_list[0]['asset_id']}",
                    "from_id": ss_list[0]["asset_id"],
                    "to_id": tx_list[0]["asset_id"],
                    "feeder_id": c.baseline_feeder_id,
                    "from_coords": [ss_list[0]["latitude"], ss_list[0]["longitude"]],
                    "to_coords": [tx_list[0]["latitude"], tx_list[0]["longitude"]],
                    "is_simulated": True,
                    "label": "Simulated DB link — not a verified line route",
                }
            )
        if tx_list and c.latitude is not None and c.longitude is not None:
            links.append(
                {
                    "id": f"SIM-{tx_list[0]['asset_id']}-{c.service_number}",
                    "from_id": tx_list[0]["asset_id"],
                    "to_id": c.service_number,
                    "feeder_id": c.baseline_feeder_id,
                    "from_coords": [tx_list[0]["latitude"], tx_list[0]["longitude"]],
                    "to_coords": [c.latitude, c.longitude],
                    "is_simulated": True,
                    "label": "Simulated meter link — not a verified service drop",
                }
            )

        self_meter = {
            "service_number": c.service_number,
            "masked_name": c.name,
            "masked_contact": mask_phone(c.mobile_number),
            "substation_id": c.substation_id,
            "feeder_id": c.baseline_feeder_id,
            "transformer_id": c.transformer_id,
            "area": c.area,
            "consumer_category": c.consumer_category,
            "sanctioned_load_kw": c.sanctioned_load_kw,
            "connection_status": c.connection_status,
            "latitude": c.latitude,
            "longitude": c.longitude,
        }
        return {
            "role_scope": "consumer_self",
            "substations": ss_list,
            "feeders": fd_list,
            "transformers": tx_list,
            "consumers": [self_meter],
            "outages": [],
            "complaints": my_complaints,
            "topology_links": links,
            "topology_disclaimer": "Visualized connections represent simulated database relationships, not verified physical electrical line routes.",
            "counts": {
                "substations": len(ss_list),
                "feeders": len(fd_list),
                "transformers": len(tx_list),
                "consumers": 1,
                "active_outages": 0,
                "complaints": len(my_complaints),
            },
        }

    # Admin / Employee view: full filtered network with masked consumer PII
    all_ss = asset_repo.list_substations()
    all_fd = asset_repo.list_feeders()
    all_tx = asset_repo.list_transformers()

    ss_by_id = {s["asset_id"]: s for s in all_ss}
    tx_by_id = {t["asset_id"]: t for t in all_tx}
    fd_by_id = {f["asset_id"]: f for f in all_fd}

    # Active unrestored outages mapped onto linked DT / SS coordinates
    outage_rows = db.scalars(
        select(OutageEvent).where(OutageEvent.restoration_status != "RESTORATION_CONFIRMED")
    ).all()
    active_outage_by_dt: Dict[str, int] = {}
    outages_out: List[Dict[str, Any]] = []
    for o in outage_rows:
        if substation_id and o.substation_id != substation_id:
            continue
        if feeder_id and o.feeder_id != feeder_id:
            continue
        if transformer_id and o.transformer_id != transformer_id:
            continue
        tx = tx_by_id.get(o.transformer_id or "")
        ss = ss_by_id.get(o.substation_id or "")
        lat = (tx or ss or {}).get("latitude")
        lng = (tx or ss or {}).get("longitude")
        if lat is None or lng is None:
            continue
        if o.transformer_id:
            active_outage_by_dt[o.transformer_id] = active_outage_by_dt.get(o.transformer_id, 0) + 1
        outages_out.append(
            {
                "event_id": o.event_id,
                "event_type": o.event_type,
                "substation_id": o.substation_id,
                "feeder_id": o.feeder_id,
                "transformer_id": o.transformer_id,
                "area": o.area,
                "affected_consumer_count": o.affected_consumer_count,
                "restoration_status": o.restoration_status,
                "verification_state": o.verification_state,
                "field_note": o.field_note,
                "latitude": lat,
                "longitude": lng,
            }
        )

    # Apply cascade filters to assets
    filtered_ss = [s for s in all_ss if (not substation_id or s["asset_id"] == substation_id)]
    filtered_fd = [
        f for f in all_fd
        if (not substation_id or f["parent_id"] == substation_id)
        and (not feeder_id or f["asset_id"] == feeder_id)
    ]
    allowed_fd_ids = {f["asset_id"] for f in filtered_fd}
    filtered_tx = []
    for t in all_tx:
        if substation_id and t.get("substation_id") != substation_id:
            continue
        if feeder_id and t.get("parent_id") != feeder_id:
            continue
        if transformer_id and t["asset_id"] != transformer_id:
            continue
        t_copy = dict(t)
        t_copy["active_outage_count"] = active_outage_by_dt.get(t["asset_id"], 0)
        filtered_tx.append(t_copy)

    # If a specific transformer is picked, ensure its parent feeder & substation stay visible for context
    if transformer_id and filtered_tx:
        parent_fd = filtered_tx[0].get("parent_id")
        parent_ss = filtered_tx[0].get("substation_id")
        filtered_fd = [f for f in all_fd if f["asset_id"] == parent_fd]
        filtered_ss = [s for s in all_ss if s["asset_id"] == parent_ss]

    # Consumers (always strictly masked in shared/map views!)
    c_stmt = select(Consumer)
    if substation_id:
        c_stmt = c_stmt.where(Consumer.substation_id == substation_id)
    if feeder_id:
        c_stmt = c_stmt.where(Consumer.baseline_feeder_id == feeder_id)
    if transformer_id:
        c_stmt = c_stmt.where(Consumer.transformer_id == transformer_id)
    consumer_rows = db.scalars(c_stmt.order_by(Consumer.service_number)).all()
    consumers_out = [
        {
            "service_number": r.service_number,
            "masked_name": r.masked_name or mask_name(r.name),
            "masked_contact": mask_phone(r.mobile_number),
            "substation_id": r.substation_id,
            "feeder_id": r.baseline_feeder_id,
            "transformer_id": r.transformer_id,
            "area": r.area,
            "consumer_category": r.consumer_category,
            "connection_phase": r.connection_phase,
            "sanctioned_load_kw": r.sanctioned_load_kw,
            "connection_status": r.connection_status,
            "latitude": r.latitude,
            "longitude": r.longitude,
        }
        for r in consumer_rows
        if r.latitude is not None and r.longitude is not None
    ]

    # Complaints filtered by hierarchy (Staff see strictly their own assigned complaints)
    cmp_stmt = select(Complaint)
    if role == "employee":
        cmp_stmt = cmp_stmt.where(Complaint.assigned_employee_id == user["sub"])
    if substation_id:
        cmp_stmt = cmp_stmt.where(Complaint.substation_id == substation_id)
    if feeder_id:
        cmp_stmt = cmp_stmt.where(Complaint.feeder_id == feeder_id)
    if transformer_id:
        cmp_stmt = cmp_stmt.where(Complaint.transformer_id == transformer_id)
    cmp_rows = db.scalars(cmp_stmt.order_by(Complaint.reported_at_ist.desc()).limit(250)).all()
    complaints_out = [ComplaintRepository.serialize(r) for r in cmp_rows if r.latitude is not None and r.longitude is not None]

    # Simulated SS -> DT topology links (explicitly marked simulated, NOT verified physical line routes)
    topology_links: List[Dict[str, Any]] = []
    for t in filtered_tx:
        ss = ss_by_id.get(t.get("substation_id") or "")
        fd = fd_by_id.get(t.get("parent_id") or "")
        if ss and typeof_coord(ss.get("latitude")) and typeof_coord(t.get("latitude")):
            topology_links.append(
                {
                    "id": f"SIM-{ss['asset_id']}-{t['asset_id']}",
                    "from_id": ss["asset_id"],
                    "to_id": t["asset_id"],
                    "feeder_id": t.get("parent_id"),
                    "feeder_name": fd["name"] if fd else t.get("parent_id"),
                    "risk_band": t.get("latest_risk_band") or "LOW",
                    "has_active_outage": t.get("active_outage_count", 0) > 0,
                    "from_coords": [ss["latitude"], ss["longitude"]],
                    "to_coords": [t["latitude"], t["longitude"]],
                    "is_simulated": True,
                    "label": "Simulated DB relationship — not a verified electrical line route",
                }
            )

    return {
        "role_scope": role,
        "filters": {
            "substation_id": substation_id,
            "feeder_id": feeder_id,
            "transformer_id": transformer_id,
        },
        "options": {
            "substations": [{"id": s["asset_id"], "name": s["name"]} for s in all_ss],
            "feeders": [{"id": f["asset_id"], "name": f["name"], "substation_id": f["parent_id"]} for f in all_fd],
            "transformers": [
                {"id": t["asset_id"], "feeder_id": t["parent_id"], "substation_id": t["substation_id"], "risk_band": t.get("latest_risk_band")}
                for t in all_tx
            ],
        },
        "substations": filtered_ss,
        "feeders": filtered_fd,
        "transformers": filtered_tx,
        "consumers": consumers_out,
        "outages": outages_out,
        "complaints": complaints_out,
        "topology_links": topology_links,
        "topology_disclaimer": "Visualized feeder/transformer links represent simulated database relationships, not verified physical electrical line routes.",
        "counts": {
            "substations": len(filtered_ss),
            "feeders": len(filtered_fd),
            "transformers": len(filtered_tx),
            "consumers": len(consumers_out),
            "active_outages": len(outages_out),
            "complaints": len(complaints_out),
        },
    }


def typeof_coord(val: Any) -> bool:
    return isinstance(val, (int, float))
