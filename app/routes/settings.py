"""Application settings endpoints."""
from __future__ import annotations

from fastapi import APIRouter

from app.config import ALLOWED_MAINTENANCE_CATEGORIES
from app.db import get_conn, get_unit_system, transaction, utc_now_iso
from app.schemas import SettingsUpdate

router = APIRouter(prefix="/api/settings", tags=["settings"])


@router.get("")
def read_settings() -> dict[str, object]:
    with get_conn() as conn:
        unit_system = get_unit_system(conn)
    return {
        "unit_system": unit_system,
        "maintenance_categories": list(ALLOWED_MAINTENANCE_CATEGORIES),
    }


@router.put("")
def update_settings(payload: SettingsUpdate) -> dict[str, object]:
    now = utc_now_iso()
    with get_conn() as conn:
        with transaction(conn):
            conn.execute(
                """
                INSERT INTO settings (key, value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value = excluded.value,
                    updated_at = excluded.updated_at;
                """,
                ("unit_system", payload.unit_system, now),
            )
    return {
        "unit_system": payload.unit_system,
        "maintenance_categories": list(ALLOWED_MAINTENANCE_CATEGORIES),
    }
