"""Dashboard summary KPI and chart series endpoint."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

from app.calculations import compute_summary
from app.config import ALLOWED_RANGES, RangeKey, UnitSystem
from app.db import get_conn, get_primary_vehicle, get_unit_system, get_vehicle_or_none

router = APIRouter(prefix="/api", tags=["summary"])


@router.get("/summary")
def read_summary(
    vehicle_id: int | None = Query(default=None, gt=0),
    range_key: str = Query(default="all", alias="range"),
    units: UnitSystem | None = Query(default=None),
) -> dict[str, Any]:
    if range_key not in ALLOWED_RANGES:
        raise HTTPException(status_code=400, detail="Invalid range filter.")
    with get_conn() as conn:
        vehicle = (
            get_primary_vehicle(conn)
            if vehicle_id is None
            else get_vehicle_or_none(conn, vehicle_id)
        )
        if vehicle is None:
            raise HTTPException(status_code=404, detail="Vehicle not found.")
        eff_units: UnitSystem = units if units is not None else get_unit_system(conn)  # type: ignore[assignment]
        vid = int(vehicle["id"])
        fillup_rows = [
            dict(r)
            for r in conn.execute(
                """
                SELECT
                    id, vehicle_id, fill_date, odometer_mi, trip_mi, gallons,
                    total_cost, is_full_tank, station, notes, created_at, updated_at
                FROM fill_ups
                WHERE vehicle_id = ?
                ORDER BY fill_date ASC, (odometer_mi IS NULL) ASC, odometer_mi ASC, id ASC;
                """,
                (vid,),
            ).fetchall()
        ]
        maintenance_rows = [
            dict(r)
            for r in conn.execute(
                """
                SELECT
                    id, vehicle_id, service_date, location, summary, odometer_mi,
                    cost, category, created_at, updated_at
                FROM maintenance_logs
                WHERE vehicle_id = ?
                ORDER BY service_date ASC, id ASC;
                """,
                (vid,),
            ).fetchall()
        ]

    summary = compute_summary(
        fillup_rows,
        maintenance_rows,
        unit_system=eff_units,
        range_key=range_key,  # type: ignore[arg-type]
    )
    summary["vehicle"] = {
        "id": int(vehicle["id"]),
        "name": vehicle["name"],
        "year": vehicle["year"],
        "make": vehicle["make"],
        "model": vehicle["model"],
        "is_primary": bool(vehicle["is_primary"]),
    }
    return summary
