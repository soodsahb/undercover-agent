"""Shared test setup for the backend. The `database` fixture gives every test its own
fresh, seeded database in a temporary folder, so tests never touch undercover.db
and never affect each other. The `client` fixture is a fake web browser that
calls the backend directly without starting a server.
"""

import pytest
from fastapi.testclient import TestClient

from backend.database import seed
from backend.main import app


@pytest.fixture(autouse=True)
def database(tmp_path, monkeypatch):
    """Give every test its own freshly seeded database."""
    path = tmp_path / "undercover.db"
    monkeypatch.setenv("UNDERCOVER_DB", str(path))
    seed(path)
    return path


@pytest.fixture
def client():
    return TestClient(app)
