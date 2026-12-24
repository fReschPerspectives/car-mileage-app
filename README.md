# Odometer — Mileage & Maintenance Tracker

A lightweight, minimal-attack-surface local web app for tracking gas fill-ups, fuel efficiency over time, and vehicle maintenance logs.

## Highlights

- **Minimal attack surface**: Zero Node.js tooling, zero CDN calls, zero external JS libraries, strict `Content-Security-Policy` (no `'unsafe-inline'`), zero `innerHTML`, parameterized SQLite queries, CSRF header + same-origin checks, `TrustedHostMiddleware`, and spreadsheet formula-injection neutralization on CSV exports.
- **Fuel logging (primary)**: Date, overall odometer and/or trip distance, fill amount, total tank price, optional full/partial tank flag (partial tanks roll into the next full tank accurately), station, and notes. Includes live calculation preview as you type.
- **Maintenance logging (secondary)**: Date, location/repair shop, summary of work performed, plus optional category, odometer, and cost.
- **Multiple vehicles**: Track as many vehicles as you want and designate one as **Primary** (loaded by default).
- **Imperial & Metric toggle**: Switch cleanly between `mi · gal · MPG` and `km · L · L/100km` (with `km/L` in tooltips). Values are converted with exact SI factors and stored canonically so editing/backdating stays accurate.
- **Interactive SVG charts**: Efficiency over time (with average reference line), fuel price trend, and monthly fuel vs. maintenance spend bar chart — all rendered locally with crisp hover and keyboard tooltips.
- **Light & dark mode** + **CSV exports** + **responsive mobile cards**.

## Stack

- **Backend**: Python 3.12+ (managed by `uv`), `fastapi`, `uvicorn`, `pydantic`, stdlib `sqlite3` (WAL mode, foreign keys on)
- **Frontend**: Plain HTML, CSS, ES modules, and custom SVG charts served straight from FastAPI
- **Database**: Single local SQLite file at `data/mileage.db` (override via `MILEAGE_DB_PATH`)

## Quick Start

```powershell
# 1. Install Python runtime (if needed) and dependencies
uv sync

# 2. Run the app (binds to loopback 127.0.0.1:8000 only)
.\scripts\run.ps1
```

Or run directly:

```powershell
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Then open `http://127.0.0.1:8000` in your browser.

## Running Tests

```powershell
uv run pytest
```

## Optional Environment Variables

| Variable | Default | Purpose |
| :--- | :--- | :--- |
| `MILEAGE_DB_PATH` | `data/mileage.db` | Custom SQLite database file path |
| `MILEAGE_ALLOWED_HOSTS` | `127.0.0.1,localhost,[::1],testserver` | Comma-separated host allow-list |
| `MILEAGE_ENABLE_DOCS` | unset (disabled) | Set to `1` to enable OpenAPI/Swagger endpoints |
