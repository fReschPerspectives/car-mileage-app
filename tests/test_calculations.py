"""Unit tests for mileage, partial-tank rollup, unit conversion, and summary math."""
from __future__ import annotations

from datetime import date

import pytest

from app.calculations import (
    compute_fillup_records,
    compute_summary,
    from_canonical_distance,
    from_canonical_volume,
    mpg_to_km_per_l,
    mpg_to_l_per_100km,
    to_canonical_distance,
    to_canonical_volume,
)


def _row(
    idx: int,
    fill_date: str,
    *,
    odometer_mi: float | None = None,
    trip_mi: float | None = None,
    gallons: float = 10.0,
    total_cost: float = 35.0,
    is_full_tank: int = 1,
    station: str | None = None,
) -> dict:
    return {
        "id": idx,
        "vehicle_id": 1,
        "fill_date": fill_date,
        "odometer_mi": odometer_mi,
        "trip_mi": trip_mi,
        "gallons": gallons,
        "total_cost": total_cost,
        "is_full_tank": is_full_tank,
        "station": station,
        "notes": None,
        "created_at": "2026-01-01T00:00:00+00:00",
        "updated_at": "2026-01-01T00:00:00+00:00",
    }


def test_unit_conversions_round_trip() -> None:
    assert to_canonical_distance(from_canonical_distance(312.5, "metric"), "metric") == pytest.approx(312.5)
    assert to_canonical_volume(from_canonical_volume(12.34, "metric"), "metric") == pytest.approx(12.34)
    assert mpg_to_l_per_100km(30.0) == pytest.approx(7.8405, rel=1e-3)
    assert mpg_to_km_per_l(30.0) == pytest.approx(12.7543, rel=1e-3)


def test_odometer_only_baseline_and_delta() -> None:
    rows = [
        _row(1, "2026-01-01", odometer_mi=10000, gallons=10, total_cost=30),
        _row(2, "2026-01-10", odometer_mi=10300, gallons=10, total_cost=35),
    ]
    computed = compute_fillup_records(rows, unit_system="imperial")
    assert computed[0]["mpg"] is None
    assert computed[0]["trip_distance"] is None
    assert computed[0]["price_per_unit"] == 3.0
    assert computed[1]["trip_distance"] == 300.0
    assert computed[1]["mpg"] == 30.0
    assert computed[1]["price_per_unit"] == 3.5
    assert computed[1]["cost_per_distance"] == pytest.approx(0.117, abs=0.001)


def test_trip_only_and_out_of_order_sorting() -> None:
    rows = [
        _row(2, "2026-02-01", trip_mi=280, gallons=10, total_cost=40),
        _row(1, "2026-01-15", trip_mi=320, gallons=10, total_cost=32),
    ]
    computed = compute_fillup_records(rows, unit_system="imperial")
    assert [r["id"] for r in computed] == [1, 2]
    assert computed[0]["mpg"] == 32.0
    assert computed[1]["mpg"] == 28.0


def test_partial_tank_rolls_into_next_full_tank() -> None:
    rows = [
        _row(1, "2026-01-01", odometer_mi=10000, gallons=12, total_cost=36, is_full_tank=1),
        _row(2, "2026-01-05", odometer_mi=10150, gallons=5, total_cost=15, is_full_tank=0),
        _row(3, "2026-01-12", odometer_mi=10360, gallons=7, total_cost=21, is_full_tank=1),
    ]
    computed = compute_fillup_records(rows, unit_system="imperial")
    assert computed[1]["partial_pending"] is True
    assert computed[1]["mpg"] is None
    assert computed[2]["includes_partial"] is True
    # 360 miles / (5 + 7 gallons) = 30.0 MPG
    assert computed[2]["mpg"] == 30.0
    # (15 + 21) / 360 = $0.10/mi
    assert computed[2]["cost_per_distance"] == 0.1


def test_warnings_for_mismatch_and_odometer_drop() -> None:
    rows = [
        _row(1, "2026-01-01", odometer_mi=10000, gallons=10, total_cost=30),
        _row(2, "2026-01-10", odometer_mi=10500, trip_mi=250, gallons=10, total_cost=30),
        _row(3, "2026-01-15", odometer_mi=10400, trip_mi=100, gallons=5, total_cost=15),
    ]
    computed = compute_fillup_records(rows, unit_system="imperial")
    assert "trip_mismatch" in computed[1]["warnings"]
    assert "odometer_decreased" in computed[2]["warnings"]


def test_summary_uses_weighted_efficiency_and_history_for_range_cutoff() -> None:
    rows = [
        _row(1, "2025-12-20", odometer_mi=10000, gallons=10, total_cost=30),
        _row(2, "2026-01-05", odometer_mi=10200, gallons=10, total_cost=35),  # 20 MPG
        _row(3, "2026-01-20", odometer_mi=10600, gallons=10, total_cost=40),  # 40 MPG
    ]
    maint = [
        {
            "id": 1,
            "vehicle_id": 1,
            "service_date": "2026-01-10",
            "location": "Main St Auto",
            "summary": "Oil change",
            "odometer_mi": 10300,
            "cost": 75.0,
            "category": "Oil Change",
        }
    ]
    summary = compute_summary(
        rows,
        maint,
        unit_system="imperial",
        range_key="ytd",
        today=date(2026, 2, 1),
    )
    assert summary["counts"]["fillups"] == 2
    assert summary["counts"]["total_fillups"] == 3
    # Weighted MPG: (200 + 400) / (10 + 10) = 30.0 MPG
    assert summary["kpis"]["avg_efficiency"] == 30.0
    assert summary["kpis"]["latest_efficiency"] == 40.0
    assert summary["kpis"]["efficiency_delta"] == 20.0
    assert summary["kpis"]["total_fuel_spend"] == 75.0
    assert summary["kpis"]["total_maintenance_spend"] == 75.0
    assert summary["kpis"]["last_odometer"] == 10600.0

    # Same data in metric units
    summary_m = compute_summary(
        rows,
        maint,
        unit_system="metric",
        range_key="ytd",
        today=date(2026, 2, 1),
    )
    assert summary_m["kpis"]["avg_efficiency"] == pytest.approx(7.84, abs=0.01)
    assert summary_m["kpis"]["avg_efficiency_alt"] == pytest.approx(12.75, abs=0.01)
