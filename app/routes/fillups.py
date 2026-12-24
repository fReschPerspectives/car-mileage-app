"""Fill-up CRUD and CSV export endpoints."""
from __future__ import annotations

import sqlite3
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Response, status

from app.calculations import (
    compute_fillup_records,
    strip_internal_fields,
    to_canonical_distance,
    to_canonical_volume,
)
from app.config import UnitSystem
from app.csv_utils import build_csv, safe_filename_slug
from app.db import (
    get_conn,
    get_primary_vehicle,
    get_unit_system,
    get_vehicle_or_none,
    transaction,
    utc_now_iso,
)
from app.schemas import FillUpPayload

router = APIRouter(prefix="/api", tags=["fillups"])

_SORT_KEYS = frozenset(
    {"date_desc", "date_asc", "efficiency_desc", "efficiency_asc", "cost_desc"}
)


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
    effective_units: UnitSystem = units if units is not None else get_unit_system(conn)  # type: ignore[assignment]
    return vehicle, effective_units


def _fetch_vehicle_fillups(conn: sqlite3.Connection, vehicle_id: int) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT
            id, vehicle_id, fill_date, odometer_mi, trip_mi, gallons,
            total_cost, is_full_tank, station, notes, created_at, updated_at
        FROM fill_ups
        WHERE vehicle_id = ?
        ORDER BY fill_date ASC, (odometer_mi IS NULL) ASC, odometer_mi ASC, id ASC;
        """,
        (vehicle_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def _sort_records(records: list[dict[str, Any]], sort: str) -> list[dict[str, Any]]:
    if sort == "date_asc":
        return records
    if sort == "efficiency_desc":
        return sorted(
            records,
            key=lambda r: (
                r["efficiency"] is None,
                -(r["efficiency"] or 0.0)
                if r["unit_system"] == "imperial"
                else (r["efficiency"] or 0.0),
            ),
        )
    if sort == "efficiency_asc":
        return sorted(
            records,
            key=lambda r: (
                r["efficiency"] is None,
                (r["efficiency"] or 0.0)
                if r["unit_system"] == "imperial"
                else -(r["efficiency"] or 0.0),
            ),
        )
    if sort == "cost_desc":
        return sorted(records, key=lambda r: -float(r["total_cost"]))
    return list(reversed(records))


@router.get("/fillups")
def list_fillups(
    vehicle_id: int | None = Query(default=None, gt=0),
    units: UnitSystem | None = Query(default=None),
    sort: str = Query(default="date_desc"),
    q: str | None = Query(default=None, max_length=100),
) -> dict[str, Any]:
    if sort not in _SORT_KEYS:
        raise HTTPException(status_code=400, detail="Invalid sort option.")
    with get_conn() as conn:
        vehicle, eff_units = _resolve_vehicle_and_units(conn, vehicle_id, units)
        raw_rows = _fetch_vehicle_fillups(conn, int(vehicle["id"]))
    computed = compute_fillup_records(raw_rows, unit_system=eff_units)

    if q and q.strip():
        needle = q.strip().lower()
        computed = [
            r
            for r in computed
            if needle in (r["station"] or "").lower()
            or needle in (r["notes"] or "").lower()
            or needle in r["fill_date"].lower()
        ]

    ordered = _sort_records(computed, sort)
    return {
        "vehicle_id": int(vehicle["id"]),
        "unit_system": eff_units,
        "items": [strip_internal_fields(r) for r in ordered],
    }


@router.post("/fillups", status_code=status.HTTP_201_CREATED)
def create_fillup(payload: FillUpPayload) -> dict[str, Any]:
    now = utc_now_iso()
    with get_conn() as conn:
        vehicle = get_vehicle_or_none(conn, payload.vehicle_id)
        if vehicle is None:
            raise HTTPException(status_code=404, detail="Vehicle not found.")
        input_units: UnitSystem = (
            payload.unit_system if payload.unit_system is not None else get_unit_system(conn)  # type: ignore[assignment]
        )
        display_units: UnitSystem = get_unit_system(conn)  # type: ignore[assignment]

        odometer_mi = to_canonical_distance(payload.odometer, input_units)
        trip_mi = to_canonical_distance(payload.trip_distance, input_units)
        gallons = to_canonical_volume(payload.fuel_amount, input_units)

        with transaction(conn):
            cursor = conn.execute(
                """
                INSERT INTO fill_ups (
                    vehicle_id, fill_date, odometer_mi, trip_mi, gallons,
                    total_cost, is_full_tank, station, notes, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    payload.vehicle_id,
                    payload.fill_date.isoformat(),
                    odometer_mi,
                    trip_mi,
                    gallons,
                    payload.total_cost,
                    1 if payload.is_full_tank else 0,
                    payload.station,
                    payload.notes,
                    now,
                    now,
                ),
            )
            new_id = int(cursor.lastrowid)

        raw_rows = _fetch_vehicle_fillups(conn, payload.vehicle_id)
    computed = compute_fillup_records(raw_rows, unit_system=display_units)
    for rec in computed:
        if rec["id"] == new_id:
            return strip_internal_fields(rec)
    raise HTTPException(status_code=500, detail="Created fill-up could not be loaded.")


@router.put("/fillups/{fillup_id}")
def update_fillup(fillup_id: int, payload: FillUpPayload) -> dict[str, Any]:
    now = utc_now_iso()
    with get_conn() as conn:
        existing = conn.execute(
            "SELECT id, vehicle_id FROM fill_ups WHERE id = ?;", (fillup_id,)
        ).fetchone()
        if existing is None:
            raise HTTPException(status_code=404, detail="Fill-up not found.")
        if get_vehicle_or_none(conn, payload.vehicle_id) is None:
            raise HTTPException(status_code=404, detail="Vehicle not found.")

        input_units: UnitSystem = (
            payload.unit_system if payload.unit_system is not None else get_unit_system(conn)  # type: ignore[assignment]
        )
        display_units: UnitSystem = get_unit_system(conn)  # type: ignore[assignment]

        odometer_mi = to_canonical_distance(payload.odometer, input_units)
        trip_mi = to_canonical_distance(payload.trip_distance, input_units)
        gallons = to_canonical_volume(payload.fuel_amount, input_units)

        with transaction(conn):
            conn.execute(
                """
                UPDATE fill_ups
                SET
                    vehicle_id = ?, fill_date = ?, odometer_mi = ?, trip_mi = ?,
                    gallons = ?, total_cost = ?, is_full_tank = ?, station = ?,
                    notes = ?, updated_at = ?
                WHERE id = ?;
                """,
                (
                    payload.vehicle_id,
                    payload.fill_date.isoformat(),
                    odometer_mi,
                    trip_mi,
                    gallons,
                    payload.total_cost,
                    1 if payload.is_full_tank else 0,
                    payload.station,
                    payload.notes,
                    now,
                    fillup_id,
                ),
            )
        raw_rows = _fetch_vehicle_fillups(conn, payload.vehicle_id)
    computed = compute_fillup_records(raw_rows, unit_system=display_units)
    for rec in computed:
        if rec["id"] == fillup_id:
            return strip_internal_fields(rec)
    raise HTTPException(status_code=500, detail="Updated fill-up could not be loaded.")


@router.delete("/fillups/{fillup_id}")
def delete_fillup(fillup_id: int) -> dict[str, int]:
    with get_conn() as conn:
        with transaction(conn):
            cursor = conn.execute("DELETE FROM fill_ups WHERE id = ?;", (fillup_id,))
            if cursor.rowcount == 0:
                raise HTTPException(status_code=404, detail="Fill-up not found.")
    return {"deleted_id": fillup_id}


@router.get("/export/fillups.csv")
def export_fillups_csv(
    vehicle_id: int | None = Query(default=None, gt=0),
    units: UnitSystem | None = Query(default=None),
) -> Response:
    with get_conn() as conn:
        vehicle, eff_units = _resolve_vehicle_and_units(conn, vehicle_id, units)
        raw_rows = _fetch_vehicle_fillups(conn, int(vehicle["id"]))
    computed = compute_fillup_records(raw_rows, unit_system=eff_units)

    if eff_units == "metric":
        headers = [
            "Date",
            "Odometer (km)",
            "Trip Input (km)",
            "Resolved Trip (km)",
            "Fuel (L)",
            "Total Cost",
            "Price per L",
            "L/100km",
            "km/L",
            "Cost per km",
            "Full Tank",
            "Station",
            "Notes",
        ]
        rows = [
            [
                r["fill_date"],
                r["odometer"],
                r["trip_distance_input"],
                r["trip_distance"],
                r["fuel_amount"],
                r["total_cost"],
                r["price_per_unit"],
                r["efficiency"],
                r["efficiency_alt"],
                r["cost_per_distance"],
                "Yes" if r["is_full_tank"] else "No",
                r["station"],
                r["notes"],
            ]
            for r in computed
        ]
    else:
        headers = [
            "Date",
            "Odometer (mi)",
            "Trip Input (mi)",
            "Resolved Trip (mi)",
            "Fuel (gal)",
            "Total Cost",
            "Price per gal",
            "MPG",
            "Cost per mi",
            "Full Tank",
            "Station",
            "Notes",
        ]
        rows = [
            [
                r["fill_date"],
                r["odometer"],
                r["trip_distance_input"],
                r["trip_distance"],
                r["fuel_amount"],
                r["total_cost"],
                r["price_per_unit"],
                r["efficiency"],
                r["cost_per_distance"],
                "Yes" if r["is_full_tank"] else "No",
                r["station"],
                r["notes"],
            ]
            for r in computed
        ]

    slug = safe_filename_slug(str(vehicle["name"]))
    csv_body = build_csv(headers, rows)
    return Response(
        content=csv_body,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{slug}-fillups-{eff_units}.csv"'
        },
    )
