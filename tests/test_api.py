"""End-to-end API tests including security headers, CSRF, vehicles, units, and CSV."""
from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import CSRF_HEADERS


def test_security_headers_and_health(client: TestClient) -> None:
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}
    assert "default-src 'self'" in res.headers["content-security-policy"]
    assert res.headers["x-content-type-options"] == "nosniff"
    assert res.headers["x-frame-options"] == "DENY"
    assert res.headers["referrer-policy"] == "no-referrer"
    assert res.headers["cache-control"] == "no-store"

    # Mutating without X-Requested-With header is rejected
    blocked = client.post("/api/vehicles", json={"name": "Rogue Car"})
    assert blocked.status_code == 403

    # Cross-origin Origin header is rejected
    cross = client.post(
        "/api/vehicles",
        json={"name": "Rogue Car"},
        headers={**CSRF_HEADERS, "Origin": "https://evil.example"},
    )
    assert cross.status_code == 403


def test_vehicle_lifecycle_and_single_primary_invariant(client: TestClient) -> None:
    initial = client.get("/api/vehicles").json()["items"]
    assert len(initial) == 1
    assert initial[0]["is_primary"] is True
    first_id = initial[0]["id"]

    # Cannot delete the only vehicle
    deny = client.delete(f"/api/vehicles/{first_id}", headers=CSRF_HEADERS)
    assert deny.status_code == 409

    # Create second vehicle and promote as primary
    second = client.post(
        "/api/vehicles",
        json={
            "name": "Weekend Truck",
            "year": 2021,
            "make": "Toyota",
            "model": "Tacoma",
            "is_primary": True,
        },
        headers=CSRF_HEADERS,
    )
    assert second.status_code == 201
    second_id = second.json()["id"]

    items = client.get("/api/vehicles").json()["items"]
    primaries = [v for v in items if v["is_primary"]]
    assert len(primaries) == 1
    assert primaries[0]["id"] == second_id

    # Delete primary -> promotes remaining vehicle automatically
    deleted = client.delete(f"/api/vehicles/{second_id}", headers=CSRF_HEADERS)
    assert deleted.status_code == 200
    assert deleted.json()["new_primary_id"] == first_id


def test_fillup_maintenance_metric_toggle_and_csv_sanitization(client: TestClient) -> None:
    vid = client.get("/api/vehicles").json()["items"][0]["id"]

    # Reject fill-up missing both odometer and trip_distance
    bad = client.post(
        "/api/fillups",
        json={
            "vehicle_id": vid,
            "fill_date": "2026-01-01",
            "fuel_amount": 10,
            "total_cost": 35,
        },
        headers=CSRF_HEADERS,
    )
    assert bad.status_code == 422

    # Insert baseline + second fill-up
    f1 = client.post(
        "/api/fillups",
        json={
            "vehicle_id": vid,
            "fill_date": "2026-01-01",
            "odometer": 50000,
            "fuel_amount": 12.0,
            "total_cost": 42.0,
            "station": "=HYPERLINK(\"http://bad.example\")",
        },
        headers=CSRF_HEADERS,
    )
    assert f1.status_code == 201

    f2 = client.post(
        "/api/fillups",
        json={
            "vehicle_id": vid,
            "fill_date": "2026-01-12",
            "odometer": 50360,
            "fuel_amount": 12.0,
            "total_cost": 44.40,
            "station": "Costco",
        },
        headers=CSRF_HEADERS,
    )
    assert f2.status_code == 201
    assert f2.json()["efficiency"] == 30.0
    assert f2.json()["trip_distance"] == 360.0

    # Add maintenance log
    m1 = client.post(
        "/api/maintenance",
        json={
            "vehicle_id": vid,
            "service_date": "2026-01-15",
            "location": "+Neighborhood Garage",
            "summary": "Synthetic oil change and tire rotation",
            "odometer": 50400,
            "cost": 89.50,
            "category": "Oil Change",
        },
        headers=CSRF_HEADERS,
    )
    assert m1.status_code == 201

    # Switch globally to metric and verify conversion & metric input
    sw = client.put(
        "/api/settings",
        json={"unit_system": "metric"},
        headers=CSRF_HEADERS,
    )
    assert sw.status_code == 200
    assert sw.json()["unit_system"] == "metric"

    summary = client.get(f"/api/summary?vehicle_id={vid}&range=all").json()
    assert summary["unit_system"] == "metric"
    assert summary["kpis"]["avg_efficiency"] == 7.84
    assert summary["kpis"]["total_maintenance_spend"] == 89.5

    # Log a fill-up directly in metric
    f3 = client.post(
        "/api/fillups",
        json={
            "vehicle_id": vid,
            "fill_date": "2026-01-25",
            "trip_distance": 500.0,
            "fuel_amount": 40.0,
            "total_cost": 60.0,
            "unit_system": "metric",
        },
        headers=CSRF_HEADERS,
    )
    assert f3.status_code == 201
    assert f3.json()["efficiency"] == 8.0  # 40L / 500km * 100 = 8.0 L/100km

    # CSV exports neutralize formula prefixes
    fill_csv = client.get(f"/api/export/fillups.csv?vehicle_id={vid}")
    assert fill_csv.status_code == 200
    assert "'=HYPERLINK" in fill_csv.text

    maint_csv = client.get(f"/api/export/maintenance.csv?vehicle_id={vid}")
    assert maint_csv.status_code == 200
    assert "'+Neighborhood Garage" in maint_csv.text

    # Reject unknown extra JSON fields
    extra = client.post(
        "/api/maintenance",
        json={
            "vehicle_id": vid,
            "service_date": "2026-01-20",
            "location": "Shop",
            "summary": "Check",
            "unexpected": "nope",
        },
        headers=CSRF_HEADERS,
    )
    assert extra.status_code == 422


def test_serves_static_index_with_strict_csp(client: TestClient) -> None:
    res = client.get("/")
    assert res.status_code == 200
    assert "text/html" in res.headers["content-type"]
    assert "default-src 'self'" in res.headers["content-security-policy"]
