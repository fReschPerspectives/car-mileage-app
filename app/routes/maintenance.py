"""Maintenance log CRUD and CSV export endpoints."""
from __future__ import annotations

import sqlite3
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Response, status

from app.calculations import convert_maintenance_record, to_canonical_distance
from app.config import ALLOWED_MAINTENANCE_CATEGORY_SET, UnitSystem
from app.csv_utils import build_csv, safe_filename_slug
from app.db import (
    get_conn,
    get_primary_vehicle,
    get_unit_system,
    get_vehicle_or_none,
    transaction,
    utc_now_iso,
)
from app.schemas import MaintenancePayload

router = APIRouter(prefix="/api", tags=["maintenance"])


def _resolve_vehicle_and_units(
    conn: sqlite3.Connection,
    vehicle_id: int | None,
    units: UnitSystem | None,
) -> tuple[sqlite3.Row, UnitSystem]:
    if vehicle_id is None:
        vehicle = get_primary_vehicle(conn)
    else:
        vehicle = get_vehicle_or_none(conn, vehicle_id)
    if vehicle is None:
        raise HTTPException(status_code=404, detail="Vehicle not found.")
    eff_units: UnitSystem = units if units is not None else get_unit_system(conn)  # type: ignore[assignment]
    return vehicle, eff_units


def _fetch_maintenance(conn: sqlite3.Connection, vehicle_id: int) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT
            id, vehicle_id, service_date, location, summary, odometer_mi,
            cost, category, created_at, updated_at
        FROM maintenance_logs
        WHERE vehicle_id = ?
        ORDER BY service_date DESC, id DESC;
        """,
        (vehicle_id,),
    ).fetchall()
    return [dict(r) for r in rows]


@router.get("/maintenance")
def list_maintenance(
    vehicle_id: int | None = Query(default=None, gt=0),
    units: UnitSystem | None = Query(default=None),
    category: str | None = Query(default=None, max_length=40),
    q: str | None = Query(default=None, max_length=100),
) -> dict[str, Any]:
    if category and category not in ALLOWED_MAINTENANCE_CATEGORY_SET:
        raise HTTPException(status_code=400, detail="Invalid maintenance category.")
    with get_conn() as conn:
        vehicle, eff_units = _resolve_vehicle_and_units(conn, vehicle_id, units)
        rows = _fetch_maintenance(conn, int(vehicle["id"]))

    if category:
        rows = [r for r in rows if r["category"] == category]
    if q and q.strip():
        needle = q.strip().lower()
        rows = [
            r
            for r in rows
            if needle in (r["location"] or "").lower()
            or needle in (r["summary"] or "").lower()
            or needle in (r["category"] or "").lower()
            or needle in r["service_date"].lower()
        ]

    return {
        "vehicle_id": int(vehicle["id"]),
        "unit_system": eff_units,
        "items": [convert_maintenance_record(r, unit_system=eff_units) for r in rows],
    }


@router.post("/maintenance", status_code=status.HTTP_201_CREATED)
def create_maintenance(payload: MaintenancePayload) -> dict[str, Any]:
    now = utc_now_iso()
    with get_conn() as conn:
        if get_vehicle_or_none(conn, payload.vehicle_id) is None:
            raise HTTPException(status_code=404, detail="Vehicle not found.")
        input_units: UnitSystem = (
            payload.unit_system if payload.unit_system is not None else get_unit_system(conn)  # type: ignore[assignment]
        )
        display_units: UnitSystem = get_unit_system(conn)  # type: ignore[assignment]
        odometer_mi = to_canonical_distance(payload.odometer, input_units)

        with transaction(conn):
            cursor = conn.execute(
                """
                INSERT INTO maintenance_logs (
                    vehicle_id, service_date, location, summary, odometer_mi,
                    cost, category, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    payload.vehicle_id,
                    payload.service_date.isoformat(),
                    payload.location,
                    payload.summary,
                    odometer_mi,
                    payload.cost,
                    payload.category,
                    now,
                    now,
                ),
            )
            new_id = int(cursor.lastrowid)
        row = conn.execute(
            """
            SELECT
                id, vehicle_id, service_date, location, summary, odometer_mi,
                cost, category, created_at, updated_at
            FROM maintenance_logs WHERE id = ?;
            """,
            (new_id,),
        ).fetchone()
    assert row is not None
    return convert_maintenance_record(dict(row), unit_system=display_units)


@router.put("/maintenance/{log_id}")
def update_maintenance(log_id: int, payload: MaintenancePayload) -> dict[str, Any]:
    now = utc_now_iso()
    with get_conn() as conn:
        existing = conn.execute(
            "SELECT id FROM maintenance_logs WHERE id = ?;", (log_id,)
        ).fetchone()
        if existing is None:
            raise HTTPException(status_code=404, detail="Maintenance entry not found.")
        if get_vehicle_or_none(conn, payload.vehicle_id) is None:
            raise HTTPException(status_code=404, detail="Vehicle not found.")

        input_units: UnitSystem = (
            payload.unit_system if payload.unit_system is not None else get_unit_system(conn)  # type: ignore[assignment]
        )
        display_units: UnitSystem = get_unit_system(conn)  # type: ignore[assignment]
        odometer_mi = to_canonical_distance(payload.odometer, input_units)

        with transaction(conn):
            conn.execute(
                """
                UPDATE maintenance_logs
                SET
                    vehicle_id = ?, service_date = ?, location = ?, summary = ?,
                    odometer_mi = ?, cost = ?, category = ?, updated_at = ?
                WHERE id = ?;
                """,
                (
                    payload.vehicle_id,
                    payload.service_date.isoformat(),
                    payload.location,
                    payload.summary,
                    odometer_mi,
                    payload.cost,
                    payload.category,
                    now,
                    log_id,
                ),
            )
        row = conn.execute(
            """
            SELECT
                id, vehicle_id, service_date, location, summary, odometer_mi,
                cost, category, created_at, updated_at
            FROM maintenance_logs WHERE id = ?;
            """,
            (log_id,),
        ).fetchone()
    assert row is not None
    return convert_maintenance_record(dict(row), unit_system=display_units)


@router.delete("/maintenance/{log_id}")
def delete_maintenance(log_id: int) -> dict[str, int]:
    with get_conn() as conn:
        with transaction(conn):
            cursor = conn.execute("DELETE FROM maintenance_logs WHERE id = ?;", (log_id,))
            if cursor.rowcount == 0:
                raise HTTPException(status_code=404, detail="Maintenance entry not found.")
    return {"deleted_id": log_id}


@router.get("/export/maintenance.csv")
def export_maintenance_csv(
    vehicle_id: int | None = Query(default=None, gt=0),
    units: UnitSystem | None = Query(default=None),
) -> Response:
    with get_conn() as conn:
        vehicle, eff_units = _resolve_vehicle_and_units(conn, vehicle_id, units)
        rows = _fetch_maintenance(conn, int(vehicle["id"]))

    dist_label = "km" if eff_units == "metric" else "mi"
    headers = ["Date", "Location / Shop", "Category", f"Odometer ({dist_label})", "Cost", "Summary"]
    converted = [convert_maintenance_record(r, unit_system=eff_units) for r in rows]
    csv_rows = [
        [r["service_date"], r["location"], r["category"], r["odometer"], r["cost"], r["summary"]]
        for r in converted
    ]
    slug = safe_filename_slug(str(vehicle["name"]))
    return Response(
        content=build_csv(headers, csv_rows),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{slug}-maintenance-{eff_units}.csv"'
        },
    )
