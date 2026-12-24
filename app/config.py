"""Application configuration and unit conversion constants."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"
DEFAULT_DATA_DIR = BASE_DIR / "data"
DEFAULT_DB_PATH = DEFAULT_DATA_DIR / "mileage.db"

# Exact SI conversion factors
KM_PER_MILE: float = 1.609344
LITERS_PER_GALLON: float = 3.785411784
L_PER_100KM_MPG_FACTOR: float = 100.0 * LITERS_PER_GALLON / KM_PER_MILE  # 235.214583...
KM_PER_L_PER_MPG: float = KM_PER_MILE / LITERS_PER_GALLON  # 0.4251437...

UnitSystem = Literal["imperial", "metric"]
RangeKey = Literal["30d", "90d", "ytd", "1y", "all"]

ALLOWED_UNIT_SYSTEMS: frozenset[str] = frozenset({"imperial", "metric"})
ALLOWED_RANGES: frozenset[str] = frozenset({"30d", "90d", "ytd", "1y", "all"})
ALLOWED_MAINTENANCE_CATEGORIES: tuple[str, ...] = (
    "Oil Change",
    "Tires",
    "Brakes",
    "Battery",
    "Filters",
    "Fluids",
    "Inspection",
    "Repair",
    "Other",
)
ALLOWED_MAINTENANCE_CATEGORY_SET: frozenset[str] = frozenset(ALLOWED_MAINTENANCE_CATEGORIES)

CSP_HEADER = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self'; "
    "img-src 'self' data:; "
    "font-src 'self'; "
    "connect-src 'self'; "
    "object-src 'none'; "
    "base-uri 'none'; "
    "frame-ancestors 'none'; "
    "form-action 'self'"
)


def get_db_path() -> Path:
    override = os.environ.get("MILEAGE_DB_PATH")
    if override:
        return Path(override)
    return DEFAULT_DB_PATH


def get_allowed_hosts() -> list[str]:
    raw = os.environ.get("MILEAGE_ALLOWED_HOSTS", "")
    if raw.strip():
        return [h.strip() for h in raw.split(",") if h.strip()]
    return ["127.0.0.1", "localhost", "[::1]", "testserver"]


def is_docs_enabled() -> bool:
    return os.environ.get("MILEAGE_ENABLE_DOCS", "").lower() in {"1", "true", "yes"}
