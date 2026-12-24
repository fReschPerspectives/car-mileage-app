"""Vehicle CRUD and primary-vehicle selection endpoints."""
from __future__ import annotations

import sqlite3
from typing import Any

from fastapi import APIRouter, HTTPException, status

from app.db import get_conn, get_vehicle_or_none, transaction, utc_now_iso
from app.schemas import VehicleCreate, VehicleUpdate

router = APIRouter(prefix="/api/vehicles", tags=["vehicles"])


def _serialize_vehicle(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": int(row["id"]),
        "name": row["name"],
        "year": row["year"],
        "make": row["make"],
        "model": row["model"],
        "notes": row["notes"],
        "is_primary": bool(row["is_primary"]),
        "fillup_count": int(row["fillup_count"]) if "fillup_count" in row.keys() else 0,
        "maintenance_count": (
            int(row["maintenance_count"]) if "maintenance_count" in row.keys() else 0
        ),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _fetch_vehicle_with_counts(conn: sqlite3.Connection, vehicle_id: int) -> sqlite3.Row | None:
    return conn.execute(
        """
        SELECT
            v.id, v.name, v.year, v.make, v.model, v.notes, v.is_primary,
            v.created_at, v.updated_at,
            (SELECT COUNT(*) FROM fill_ups f WHERE f.vehicle_id = v.id) AS fillup_count,
            (SELECT COUNT(*) FROM maintenance_logs m WHERE m.vehicle_id = v.id) AS maintenance_count
        FROM vehicles v
        WHERE v.id = ?;
        """,
        (vehicle_id,),
    ).fetchone()


@router.get("")
def list_vehicles() -> dict[str, Any]:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT
                v.id, v.name, v.year, v.make, v.model, v.notes, v.is_primary,
                v.created_at, v.updated_at,
                (SELECT COUNT(*) FROM fill_ups f WHERE f.vehicle_id = v.id) AS fillup_count,
                (SELECT COUNT(*) FROM maintenance_logs m WHERE m.vehicle_id = v.id) AS maintenance_count
            FROM vehicles v
            ORDER BY v.is_primary DESC, v.name COLLATE NOCASE ASC, v.id ASC;
            """
        ).fetchall()
    return {"items": [_serialize_vehicle(r) for r in rows]}


@router.post("", status_code=status.HTTP_201_CREATED)
def create_vehicle(payload: VehicleCreate) -> dict[str, Any]:
    now = utc_now_iso()
    with get_conn() as conn:
        with transaction(conn):
            count = conn.execute("SELECT COUNT(*) FROM vehicles;").fetchone()[0]
            make_primary = 1 if (payload.is_primary or count == 0) else 0
            if make_primary == 1:
                conn.execute(
                    "UPDATE vehicles SET is_primary = 0, updated_at = ? WHERE is_primary = 1;",
                    (now,),
                )
            cursor = conn.execute(
                """
                INSERT INTO vehicles (name, year, make, model, notes, is_primary, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    payload.name,
                    payload.year,
                    payload.make,
                    payload.model,
                    payload.notes,
                    make_primary,
                    now,
                    now,
                ),
            )
            new_id = int(cursor.lastrowid)
        row = _fetch_vehicle_with_counts(conn, new_id)
    assert row is not None
    return _serialize_vehicle(row)


@router.put("/{vehicle_id}")
def update_vehicle(vehicle_id: int, payload: VehicleUpdate) -> dict[str, Any]:
    now = utc_now_iso()
    with get_conn() as conn:
        with transaction(conn):
            existing = get_vehicle_or_none(conn, vehicle_id)
            if existing is None:
                raise HTTPException(status_code=404, detail="Vehicle not found.")

            current_primary = int(existing["is_primary"])
            new_primary = current_primary
            if payload.is_primary is True and current_primary == 0:
                conn.execute(
                    "UPDATE vehicles SET is_primary = 0, updated_at = ? WHERE is_primary = 1;",
                    (now,),
                )
                new_primary = 1
            elif payload.is_primary is False and current_primary == 1:
                other = conn.execute(
                    "SELECT id FROM vehicles WHERE id != ? ORDER BY id ASC LIMIT 1;",
                    (vehicle_id,),
                ).fetchone()
                if other is None:
                    raise HTTPException(
                        status_code=409,
                        detail="At least one vehicle must remain primary.",
                    )
                new_primary = 0
                conn.execute(
                    "UPDATE vehicles SET is_primary = 1, updated_at = ? WHERE id = ?;",
                    (now, int(other["id"])),
                )

            conn.execute(
                """
                UPDATE vehicles
                SET name = ?, year = ?, make = ?, model = ?, notes = ?, is_primary = ?, updated_at = ?
                WHERE id = ?;
                """,
                (
                    payload.name,
                    payload.year,
                    payload.make,
                    payload.model,
                    payload.notes,
                    new_primary,
                    now,
                    vehicle_id,
                ),
            )
        row = _fetch_vehicle_with_counts(conn, vehicle_id)
    assert row is not None
    return _serialize_vehicle(row)


@router.post("/{vehicle_id}/primary")
def set_primary_vehicle(vehicle_id: int) -> dict[str, Any]:
    now = utc_now_iso()
    with get_conn() as conn:
        with transaction(conn):
            existing = get_vehicle_or_none(conn, vehicle_id)
            if existing is None:
                raise HTTPException(status_code=404, detail="Vehicle not found.")
            if int(existing["is_primary"]) == 0:
                conn.execute(
                    "UPDATE vehicles SET is_primary = 0, updated_at = ? WHERE is_primary = 1;",
                    (now,),
                )
                conn.execute(
                    "UPDATE vehicles SET is_primary = 1, updated_at = ? WHERE id = ?;",
                    (now, vehicle_id),
                )
        row = _fetch_vehicle_with_counts(conn, vehicle_id)
    assert row is not None
    return _serialize_vehicle(row)


@router.delete("/{vehicle_id}")
def delete_vehicle(vehicle_id: int) -> dict[str, Any]:
    now = utc_now_iso()
    with get_conn() as conn:
        with transaction(conn):
            existing = get_vehicle_or_none(conn, vehicle_id)
            if existing is None:
                raise HTTPException(status_code=404, detail="Vehicle not found.")
            total = conn.execute("SELECT COUNT(*) FROM vehicles;").fetchone()[0]
            if total <= 1:
                raise HTTPException(
                    status_code=409,
                    detail="Cannot delete the only vehicle. Rename it instead.",
                )
            was_primary = int(existing["is_primary"]) == 1
            conn.execute("DELETE FROM vehicles WHERE id = ?;", (vehicle_id,))
            promoted_id: int | None = None
            if was_primary:
                next_row = conn.execute(
                    "SELECT id FROM vehicles ORDER BY id ASC LIMIT 1;"
                ).fetchone()
                if next_row is not None:
                    promoted_id = int(next_row["id"])
                    conn.execute(
                        "UPDATE vehicles SET is_primary = 1, updated_at = ? WHERE id = ?;",
                        (now, promoted_id),
                    )
    return {"deleted_id": vehicle_id, "new_primary_id": promoted_id}
