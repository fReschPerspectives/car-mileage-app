"""Unit conversions, dynamic MPG / L/100km computation, and summary analytics."""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from typing import Any

from app.config import (
    KM_PER_L_PER_MPG,
    KM_PER_MILE,
    L_PER_100KM_MPG_FACTOR,
    LITERS_PER_GALLON,
    RangeKey,
    UnitSystem,
)


def to_canonical_distance(value: float | None, unit_system: UnitSystem) -> float | None:
    if value is None:
        return None
    if unit_system == "metric":
        return value / KM_PER_MILE
    return value


def from_canonical_distance(value_mi: float | None, unit_system: UnitSystem) -> float | None:
    if value_mi is None:
        return None
    if unit_system == "metric":
        return value_mi * KM_PER_MILE
    return value_mi


def to_canonical_volume(value: float, unit_system: UnitSystem) -> float:
    if unit_system == "metric":
        return value / LITERS_PER_GALLON
    return value


def from_canonical_volume(value_gal: float, unit_system: UnitSystem) -> float:
    if unit_system == "metric":
        return value_gal * LITERS_PER_GALLON
    return value_gal


def mpg_to_l_per_100km(mpg: float | None) -> float | None:
    if mpg is None or mpg <= 0:
        return None
    return L_PER_100KM_MPG_FACTOR / mpg


def mpg_to_km_per_l(mpg: float | None) -> float | None:
    if mpg is None or mpg <= 0:
        return None
    return mpg * KM_PER_L_PER_MPG


def _r(value: float | None, digits: int = 2) -> float | None:
    if value is None:
        return None
    return round(value, digits)


def range_cutoff_iso(range_key: RangeKey | str, today: date | None = None) -> str | None:
    ref = today or date.today()
    if range_key == "30d":
        return (ref - timedelta(days=30)).isoformat()
    if range_key == "90d":
        return (ref - timedelta(days=90)).isoformat()
    if range_key == "ytd":
        return date(ref.year, 1, 1).isoformat()
    if range_key == "1y":
        return (ref - timedelta(days=365)).isoformat()
    return None


def compute_fillup_records(
    rows: list[dict[str, Any]],
    unit_system: UnitSystem = "imperial",
) -> list[dict[str, Any]]:
    """Compute deltas, MPG/L/100km, costs, and warnings over chronological history.

    Input `rows` must belong to a single vehicle. They are sorted chronologically
    inside this function before processing so out-of-order edits always stay accurate.
    """
    ordered = sorted(
        rows,
        key=lambda r: (
            r["fill_date"],
            1 if r["odometer_mi"] is None else 0,
            r["odometer_mi"] if r["odometer_mi"] is not None else 0.0,
            r["id"],
        ),
    )

    last_any_odometer_mi: float | None = None
    last_full_odometer_mi: float | None = None
    pending_gallons: float = 0.0
    pending_cost: float = 0.0
    pending_trip_mi: float = 0.0
    pending_all_have_trip: bool = True
    pending_count: int = 0

    results: list[dict[str, Any]] = []

    for row in ordered:
        odometer_mi: float | None = row["odometer_mi"]
        trip_mi_input: float | None = row["trip_mi"]
        gallons: float = float(row["gallons"])
        total_cost: float = float(row["total_cost"])
        is_full_tank: bool = bool(row["is_full_tank"])

        price_per_gallon = total_cost / gallons
        warnings: list[str] = []

        delta_odometer_mi: float | None = None
        if odometer_mi is not None and last_any_odometer_mi is not None:
            raw_delta = odometer_mi - last_any_odometer_mi
            if raw_delta < 0:
                warnings.append("odometer_decreased")
            else:
                delta_odometer_mi = raw_delta

        if trip_mi_input is not None and delta_odometer_mi is not None:
            tolerance = max(5.0, 0.05 * delta_odometer_mi)
            if abs(trip_mi_input - delta_odometer_mi) > tolerance:
                warnings.append("trip_mismatch")

        display_trip_mi: float | None = (
            trip_mi_input if trip_mi_input is not None else delta_odometer_mi
        )

        # Efficiency & cycle tracking for full vs partial fill-ups
        mpg: float | None = None
        cycle_trip_mi: float | None = None
        cycle_gallons: float | None = None
        cycle_cost: float | None = None
        cost_per_mile: float | None = None
        partial_pending = False
        includes_partial = False

        if not is_full_tank:
            partial_pending = True
            pending_gallons += gallons
            pending_cost += total_cost
            pending_count += 1
            if trip_mi_input is not None:
                pending_trip_mi += trip_mi_input
            else:
                pending_all_have_trip = False
        else:
            if pending_count > 0:
                includes_partial = True
                total_cycle_gal = pending_gallons + gallons
                total_cycle_cost = pending_cost + total_cost
                resolved_cycle_mi: float | None = None

                if (
                    odometer_mi is not None
                    and last_full_odometer_mi is not None
                    and odometer_mi > last_full_odometer_mi
                ):
                    resolved_cycle_mi = odometer_mi - last_full_odometer_mi
                elif pending_all_have_trip and trip_mi_input is not None:
                    resolved_cycle_mi = pending_trip_mi + trip_mi_input

                if resolved_cycle_mi is not None and resolved_cycle_mi > 0:
                    cycle_trip_mi = resolved_cycle_mi
                    cycle_gallons = total_cycle_gal
                    cycle_cost = total_cycle_cost
                    mpg = cycle_trip_mi / cycle_gallons
                    cost_per_mile = cycle_cost / cycle_trip_mi

                pending_gallons = 0.0
                pending_cost = 0.0
                pending_trip_mi = 0.0
                pending_all_have_trip = True
                pending_count = 0
            else:
                if display_trip_mi is not None and display_trip_mi > 0:
                    cycle_trip_mi = display_trip_mi
                    cycle_gallons = gallons
                    cycle_cost = total_cost
                    mpg = cycle_trip_mi / cycle_gallons
                    cost_per_mile = total_cost / cycle_trip_mi

            if odometer_mi is not None:
                last_full_odometer_mi = odometer_mi

        if mpg is not None and (mpg < 5.0 or mpg > 150.0):
            warnings.append("unusual_efficiency")

        if odometer_mi is not None:
            last_any_odometer_mi = odometer_mi

        l_per_100km = mpg_to_l_per_100km(mpg)
        km_per_l = mpg_to_km_per_l(mpg)
        price_per_liter = price_per_gallon / LITERS_PER_GALLON
        cost_per_km = (cost_per_mile / KM_PER_MILE) if cost_per_mile is not None else None

        if unit_system == "metric":
            efficiency = _r(l_per_100km, 2)
            efficiency_alt = _r(km_per_l, 2)
            price_per_unit = _r(price_per_liter, 3)
            cost_per_distance = _r(cost_per_km, 3)
        else:
            efficiency = _r(mpg, 2)
            efficiency_alt = _r(l_per_100km, 2)
            price_per_unit = _r(price_per_gallon, 3)
            cost_per_distance = _r(cost_per_mile, 3)

        results.append(
            {
                "id": int(row["id"]),
                "vehicle_id": int(row["vehicle_id"]),
                "fill_date": row["fill_date"],
                "odometer_mi": _r(odometer_mi, 2),
                "trip_mi": _r(trip_mi_input, 2),
                "resolved_trip_mi": _r(display_trip_mi, 2),
                "delta_odometer_mi": _r(delta_odometer_mi, 2),
                "gallons": _r(gallons, 3),
                "total_cost": _r(total_cost, 2),
                "is_full_tank": is_full_tank,
                "partial_pending": partial_pending,
                "includes_partial": includes_partial,
                "station": row["station"],
                "notes": row["notes"],
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
                # Canonical derived metrics
                "mpg": _r(mpg, 2),
                "l_per_100km": _r(l_per_100km, 2),
                "km_per_l": _r(km_per_l, 2),
                "price_per_gallon": _r(price_per_gallon, 3),
                "price_per_liter": _r(price_per_liter, 3),
                "cost_per_mile": _r(cost_per_mile, 3),
                "cost_per_km": _r(cost_per_km, 3),
                # Internal full-precision fields for accurate weighted rollups
                "_cycle_trip_mi": cycle_trip_mi,
                "_cycle_gallons": cycle_gallons,
                "_cycle_cost": cycle_cost,
                "_display_trip_mi": display_trip_mi,
                "_raw_odometer_mi": odometer_mi,
                "_raw_gallons": gallons,
                "_raw_total_cost": total_cost,
                # Active unit-system display fields
                "unit_system": unit_system,
                "odometer": _r(from_canonical_distance(odometer_mi, unit_system), 1),
                "trip_distance_input": _r(
                    from_canonical_distance(trip_mi_input, unit_system), 1
                ),
                "trip_distance": _r(
                    from_canonical_distance(display_trip_mi, unit_system), 1
                ),
                "fuel_amount": _r(from_canonical_volume(gallons, unit_system), 2),
                "efficiency": efficiency,
                "efficiency_alt": efficiency_alt,
                "price_per_unit": price_per_unit,
                "cost_per_distance": cost_per_distance,
                "warnings": warnings,
            }
        )

    return results


def strip_internal_fields(record: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in record.items() if not k.startswith("_")}


def convert_maintenance_record(
    row: dict[str, Any],
    unit_system: UnitSystem = "imperial",
) -> dict[str, Any]:
    odometer_mi: float | None = row["odometer_mi"]
    return {
        "id": int(row["id"]),
        "vehicle_id": int(row["vehicle_id"]),
        "service_date": row["service_date"],
        "location": row["location"],
        "summary": row["summary"],
        "odometer_mi": _r(odometer_mi, 2),
        "odometer": _r(from_canonical_distance(odometer_mi, unit_system), 1),
        "cost": _r(row["cost"], 2),
        "category": row["category"],
        "unit_system": unit_system,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def compute_summary(
    fillup_rows: list[dict[str, Any]],
    maintenance_rows: list[dict[str, Any]],
    unit_system: UnitSystem = "imperial",
    range_key: RangeKey = "all",
    today: date | None = None,
) -> dict[str, Any]:
    """Compute KPI rollups and chart time-series over the chosen range."""
    all_computed = compute_fillup_records(fillup_rows, unit_system=unit_system)
    cutoff = range_cutoff_iso(range_key, today=today)

    # Full-history anchors for quick-entry form hints
    last_odometer_mi: float | None = None
    last_fill_date: str | None = None
    for rec in all_computed:
        last_fill_date = rec["fill_date"]
        if rec["_raw_odometer_mi"] is not None:
            last_odometer_mi = rec["_raw_odometer_mi"]

    if cutoff is not None:
        in_range = [r for r in all_computed if r["fill_date"] >= cutoff]
        maint_in_range = [m for m in maintenance_rows if m["service_date"] >= cutoff]
    else:
        in_range = all_computed
        maint_in_range = maintenance_rows

    total_fuel_spend = sum(r["_raw_total_cost"] for r in in_range)
    total_gallons = sum(r["_raw_gallons"] for r in in_range)
    total_maintenance_spend = sum(
        float(m["cost"]) for m in maint_in_range if m["cost"] is not None
    )

    eff_records = [r for r in in_range if r["_cycle_trip_mi"] is not None and r["_cycle_gallons"]]
    eff_miles = sum(float(r["_cycle_trip_mi"]) for r in eff_records)
    eff_gallons = sum(float(r["_cycle_gallons"]) for r in eff_records)
    eff_cost = sum(float(r["_cycle_cost"]) for r in eff_records if r["_cycle_cost"] is not None)

    total_distance_mi = sum(
        float(r["_display_trip_mi"])
        for r in in_range
        if r["_display_trip_mi"] is not None and r["_display_trip_mi"] > 0
    )

    avg_mpg = (eff_miles / eff_gallons) if eff_miles > 0 and eff_gallons > 0 else None
    avg_price_per_gal = (total_fuel_spend / total_gallons) if total_gallons > 0 else None
    avg_cost_per_mi = (eff_cost / eff_miles) if eff_miles > 0 else None

    latest_eff_rec = eff_records[-1] if eff_records else None
    prev_eff_rec = eff_records[-2] if len(eff_records) >= 2 else None

    latest_mpg = latest_eff_rec["mpg"] if latest_eff_rec else None
    prev_mpg = prev_eff_rec["mpg"] if prev_eff_rec else None

    mpg_list = [r["mpg"] for r in eff_records if r["mpg"] is not None]
    best_mpg = max(mpg_list) if mpg_list else None
    worst_mpg = min(mpg_list) if mpg_list else None

    if unit_system == "metric":
        avg_efficiency = _r(mpg_to_l_per_100km(avg_mpg), 2)
        avg_efficiency_alt = _r(mpg_to_km_per_l(avg_mpg), 2)
        latest_efficiency = _r(latest_eff_rec["l_per_100km"], 2) if latest_eff_rec else None
        prev_efficiency = _r(prev_eff_rec["l_per_100km"], 2) if prev_eff_rec else None
        best_efficiency = _r(mpg_to_l_per_100km(best_mpg), 2)
        worst_efficiency = _r(mpg_to_l_per_100km(worst_mpg), 2)
        avg_price_per_unit = _r(
            (avg_price_per_gal / LITERS_PER_GALLON) if avg_price_per_gal is not None else None,
            3,
        )
        avg_cost_per_distance = _r(
            (avg_cost_per_mi / KM_PER_MILE) if avg_cost_per_mi is not None else None,
            3,
        )
    else:
        avg_efficiency = _r(avg_mpg, 2)
        avg_efficiency_alt = _r(mpg_to_l_per_100km(avg_mpg), 2)
        latest_efficiency = _r(latest_mpg, 2)
        prev_efficiency = _r(prev_mpg, 2)
        best_efficiency = _r(best_mpg, 2)
        worst_efficiency = _r(worst_mpg, 2)
        avg_price_per_unit = _r(avg_price_per_gal, 3)
        avg_cost_per_distance = _r(avg_cost_per_mi, 3)

    efficiency_delta: float | None = None
    if latest_efficiency is not None and prev_efficiency is not None:
        efficiency_delta = _r(latest_efficiency - prev_efficiency, 2)

    efficiency_series = [
        {
            "id": r["id"],
            "date": r["fill_date"],
            "efficiency": r["efficiency"],
            "efficiency_alt": r["efficiency_alt"],
            "mpg": r["mpg"],
            "l_per_100km": r["l_per_100km"],
            "km_per_l": r["km_per_l"],
            "trip_distance": _r(from_canonical_distance(r["_cycle_trip_mi"], unit_system), 1),
            "fuel_amount": _r(from_canonical_volume(r["_cycle_gallons"], unit_system), 2),
            "total_cost": _r(r["_cycle_cost"], 2),
            "price_per_unit": r["price_per_unit"],
            "odometer": r["odometer"],
            "includes_partial": r["includes_partial"],
            "station": r["station"],
        }
        for r in eff_records
    ]

    price_series = [
        {
            "id": r["id"],
            "date": r["fill_date"],
            "price_per_unit": r["price_per_unit"],
            "price_per_gallon": r["price_per_gallon"],
            "price_per_liter": r["price_per_liter"],
            "fuel_amount": r["fuel_amount"],
            "total_cost": r["total_cost"],
            "station": r["station"],
        }
        for r in in_range
    ]

    monthly: dict[str, dict[str, Any]] = defaultdict(
        lambda: {
            "fuel_spend": 0.0,
            "maintenance_spend": 0.0,
            "distance_mi": 0.0,
            "gallons": 0.0,
            "fill_count": 0,
            "maintenance_count": 0,
        }
    )

    for r in in_range:
        ym = r["fill_date"][:7]
        bucket = monthly[ym]
        bucket["fuel_spend"] += r["_raw_total_cost"]
        bucket["gallons"] += r["_raw_gallons"]
        bucket["fill_count"] += 1
        if r["_display_trip_mi"] is not None and r["_display_trip_mi"] > 0:
            bucket["distance_mi"] += float(r["_display_trip_mi"])

    for m in maint_in_range:
        ym = m["service_date"][:7]
        bucket = monthly[ym]
        bucket["maintenance_count"] += 1
        if m["cost"] is not None:
            bucket["maintenance_spend"] += float(m["cost"])

    monthly_series = [
        {
            "month": ym,
            "fuel_spend": _r(data["fuel_spend"], 2),
            "maintenance_spend": _r(data["maintenance_spend"], 2),
            "total_spend": _r(data["fuel_spend"] + data["maintenance_spend"], 2),
            "distance": _r(from_canonical_distance(data["distance_mi"], unit_system), 1),
            "fuel_amount": _r(from_canonical_volume(data["gallons"], unit_system), 2),
            "fill_count": data["fill_count"],
            "maintenance_count": data["maintenance_count"],
        }
        for ym, data in sorted(monthly.items())
    ]

    return {
        "unit_system": unit_system,
        "range": range_key,
        "counts": {
            "fillups": len(in_range),
            "total_fillups": len(all_computed),
            "efficiency_samples": len(eff_records),
            "maintenance": len(maint_in_range),
            "total_maintenance": len(maintenance_rows),
        },
        "kpis": {
            "avg_efficiency": avg_efficiency,
            "avg_efficiency_alt": avg_efficiency_alt,
            "latest_efficiency": latest_efficiency,
            "prev_efficiency": prev_efficiency,
            "efficiency_delta": efficiency_delta,
            "best_efficiency": best_efficiency,
            "worst_efficiency": worst_efficiency,
            "avg_price_per_unit": avg_price_per_unit,
            "avg_cost_per_distance": avg_cost_per_distance,
            "total_fuel_spend": _r(total_fuel_spend, 2),
            "total_maintenance_spend": _r(total_maintenance_spend, 2),
            "total_spend": _r(total_fuel_spend + total_maintenance_spend, 2),
            "total_distance": _r(from_canonical_distance(total_distance_mi, unit_system), 1),
            "total_fuel_amount": _r(from_canonical_volume(total_gallons, unit_system), 2),
            "last_odometer": _r(from_canonical_distance(last_odometer_mi, unit_system), 1),
            "last_fill_date": last_fill_date,
        },
        "charts": {
            "efficiency": efficiency_series,
            "price": price_series,
            "monthly": monthly_series,
        },
    }
