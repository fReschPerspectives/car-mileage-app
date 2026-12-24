"""Strict Pydantic v2 request/response schemas."""
from __future__ import annotations

import math
from datetime import date
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.config import ALLOWED_MAINTENANCE_CATEGORY_SET, UnitSystem


def _clean_optional_str(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped if stripped else None


def _ensure_finite(value: float | None) -> float | None:
    if value is None:
        return None
    if not math.isfinite(value):
        raise ValueError("Value must be a finite number.")
    return float(value)


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class SettingsUpdate(StrictModel):
    unit_system: UnitSystem


class VehicleBase(StrictModel):
    name: Annotated[str, Field(min_length=1, max_length=80)]
    year: Annotated[int | None, Field(ge=1886, le=2100)] = None
    make: Annotated[str | None, Field(max_length=60)] = None
    model: Annotated[str | None, Field(max_length=60)] = None
    notes: Annotated[str | None, Field(max_length=500)] = None

    @field_validator("make", "model", "notes", mode="before")
    @classmethod
    def _empty_to_none(cls, v: str | None) -> str | None:
        return _clean_optional_str(v)


class VehicleCreate(VehicleBase):
    is_primary: bool = False


class VehicleUpdate(VehicleBase):
    is_primary: bool | None = None


class FillUpPayload(StrictModel):
    vehicle_id: Annotated[int, Field(gt=0)]
    fill_date: date
    odometer: Annotated[float | None, Field(ge=0, le=8_000_000)] = None
    trip_distance: Annotated[float | None, Field(gt=0, le=80_000)] = None
    fuel_amount: Annotated[float, Field(gt=0, le=4_000)]
    total_cost: Annotated[float, Field(ge=0, le=50_000)]
    is_full_tank: bool = True
    station: Annotated[str | None, Field(max_length=100)] = None
    notes: Annotated[str | None, Field(max_length=500)] = None
    unit_system: UnitSystem | None = None

    @field_validator("odometer", "trip_distance", "fuel_amount", "total_cost", mode="after")
    @classmethod
    def _finite_numbers(cls, v: float | None) -> float | None:
        return _ensure_finite(v)

    @field_validator("station", "notes", mode="before")
    @classmethod
    def _empty_to_none(cls, v: str | None) -> str | None:
        return _clean_optional_str(v)

    @model_validator(mode="after")
    def _require_mileage(self) -> FillUpPayload:
        if self.odometer is None and self.trip_distance is None:
            raise ValueError("Enter overall miles/km, trip distance, or both.")
        return self


class MaintenancePayload(StrictModel):
    vehicle_id: Annotated[int, Field(gt=0)]
    service_date: date
    location: Annotated[str, Field(min_length=1, max_length=120)]
    summary: Annotated[str, Field(min_length=1, max_length=2000)]
    odometer: Annotated[float | None, Field(ge=0, le=8_000_000)] = None
    cost: Annotated[float | None, Field(ge=0, le=100_000)] = None
    category: Annotated[str | None, Field(max_length=40)] = None
    unit_system: UnitSystem | None = None

    @field_validator("odometer", "cost", mode="after")
    @classmethod
    def _finite_numbers(cls, v: float | None) -> float | None:
        return _ensure_finite(v)

    @field_validator("category", mode="before")
    @classmethod
    def _clean_category(cls, v: str | None) -> str | None:
        cleaned = _clean_optional_str(v)
        if cleaned is None:
            return None
        if cleaned not in ALLOWED_MAINTENANCE_CATEGORY_SET:
            raise ValueError(f"Unsupported category: {cleaned}")
        return cleaned
