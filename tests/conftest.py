"""Shared pytest fixtures using an isolated temporary SQLite database."""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app

CSRF_HEADERS = {"X-Requested-With": "mileage-app"}


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    db_file = tmp_path / "test_mileage.db"
    monkeypatch.setenv("MILEAGE_DB_PATH", str(db_file))
    application = create_app()
    with TestClient(application) as test_client:
        yield test_client
