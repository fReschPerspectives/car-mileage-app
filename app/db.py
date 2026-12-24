"""SQLite persistence helpers and idempotent schema initialization."""
from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from app.config import get_db_path

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS vehicles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL CHECK (length(trim(name)) > 0 AND length(name) <= 80),
    year INTEGER CHECK (year IS NULL OR (year >= 1886 AND year <= 2100)),
    make TEXT CHECK (make IS NULL OR length(make) <= 60),
    model TEXT CHECK (model IS NULL OR length(model) <= 60),
    notes TEXT CHECK (notes IS NULL OR length(notes) <= 500),
    is_primary INTEGER NOT NULL DEFAULT 0 CHECK (is_primary IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_vehicles_single_primary
    ON vehicles(is_primary)
    WHERE is_primary = 1;

CREATE TABLE IF NOT EXISTS fill_ups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    vehicle_id INTEGER NOT NULL,
    fill_date TEXT NOT NULL CHECK (length(fill_date) = 10),
    odometer_mi REAL CHECK (odometer_mi IS NULL OR (odometer_mi >= 0 AND odometer_mi <= 5000000)),
    trip_mi REAL CHECK (trip_mi IS NULL OR (trip_mi > 0 AND trip_mi <= 50000)),
    gallons REAL NOT NULL CHECK (gallons > 0 AND gallons <= 1000),
    total_cost REAL NOT NULL CHECK (total_cost >= 0 AND total_cost <= 50000),
    is_full_tank INTEGER NOT NULL DEFAULT 1 CHECK (is_full_tank IN (0, 1)),
    station TEXT CHECK (station IS NULL OR length(station) <= 100),
    notes TEXT CHECK (notes IS NULL OR length(notes) <= 500),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (vehicle_id) REFERENCES vehicles(id) ON DELETE CASCADE,
    CHECK (odometer_mi IS NOT NULL OR trip_mi IS NOT NULL)
);

CREATE INDEX IF NOT EXISTS idx_fill_ups_vehicle_date
    ON fill_ups(vehicle_id, fill_date, odometer_mi, id);

CREATE TABLE IF NOT EXISTS maintenance_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    vehicle_id INTEGER NOT NULL,
    service_date TEXT NOT NULL CHECK (length(service_date) = 10),
    location TEXT NOT NULL CHECK (length(trim(location)) > 0 AND length(location) <= 120),
    summary TEXT NOT NULL CHECK (length(trim(summary)) > 0 AND length(summary) <= 2000),
    odometer_mi REAL CHECK (odometer_mi IS NULL OR (odometer_mi >= 0 AND odometer_mi <= 5000000)),
    cost REAL CHECK (cost IS NULL OR (cost >= 0 AND cost <= 100000)),
    category TEXT CHECK (category IS NULL OR length(category) <= 40),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (vehicle_id) REFERENCES vehicles(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_maintenance_vehicle_date
    ON maintenance_logs(vehicle_id, service_date DESC, id DESC);
"""


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=5.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    return conn


def init_db(db_path: Path | None = None) -> None:
    target = db_path or get_db_path()
    conn = _connect(target)
    try:
        conn.executescript(SCHEMA_SQL)
        now = utc_now_iso()
        conn.execute("BEGIN IMMEDIATE;")
        try:
            conn.execute(
                "INSERT OR IGNORE INTO settings (key, value, updated_at) VALUES (?, ?, ?);",
                ("unit_system", "imperial", now),
            )
            vehicle_count = conn.execute("SELECT COUNT(*) FROM vehicles;").fetchone()[0]
            if vehicle_count == 0:
                conn.execute(
                    """
                    INSERT INTO vehicles (name, year, make, model, notes, is_primary, created_at, updated_at)
                    VALUES (?, NULL, NULL, NULL, NULL, 1, ?, ?);
                    """,
                    ("Primary Vehicle", now, now),
                )
            else:
                primary_count = conn.execute(
                    "SELECT COUNT(*) FROM vehicles WHERE is_primary = 1;"
                ).fetchone()[0]
                if primary_count == 0:
                    first_id = conn.execute(
                        "SELECT id FROM vehicles ORDER BY id ASC LIMIT 1;"
                    ).fetchone()[0]
                    conn.execute(
                        "UPDATE vehicles SET is_primary = 1, updated_at = ? WHERE id = ?;",
                        (now, first_id),
                    )
            conn.execute("COMMIT;")
        except Exception:
            conn.execute("ROLLBACK;")
            raise
    finally:
        conn.close()


@contextmanager
def get_conn(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    conn = _connect(db_path or get_db_path())
    try:
        yield conn
    finally:
        conn.close()


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    conn.execute("BEGIN IMMEDIATE;")
    try:
        yield conn
        conn.execute("COMMIT;")
    except Exception:
        conn.execute("ROLLBACK;")
        raise


def get_unit_system(conn: sqlite3.Connection) -> str:
    row = conn.execute(
        "SELECT value FROM settings WHERE key = 'unit_system';"
    ).fetchone()
    if row and row["value"] in {"imperial", "metric"}:
        return str(row["value"])
    return "imperial"


def get_vehicle_or_none(conn: sqlite3.Connection, vehicle_id: int) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT id, name, year, make, model, notes, is_primary, created_at, updated_at "
        "FROM vehicles WHERE id = ?;",
        (vehicle_id,),
    ).fetchone()


def get_primary_vehicle(conn: sqlite3.Connection) -> sqlite3.Row | None:
    row = conn.execute(
        "SELECT id, name, year, make, model, notes, is_primary, created_at, updated_at "
        "FROM vehicles ORDER BY is_primary DESC, id ASC LIMIT 1;"
    ).fetchone()
    return row
