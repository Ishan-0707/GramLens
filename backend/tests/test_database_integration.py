"""Integration tests verifying real PostgreSQL + PostGIS connectivity."""

import os

import pytest
from fastapi import status
from fastapi.testclient import TestClient


@pytest.mark.skipif(
    os.getenv("RUN_DB_INTEGRATION", "1") != "1",
    reason="Database integration tests disabled",
)
def test_real_postgis_database_health_endpoint(client: TestClient) -> None:
    """Verify FastAPI connects to local Docker PostgreSQL + PostGIS and reads migration table."""
    db_resp = client.get("/api/v1/health/database")
    assert db_resp.status_code == status.HTTP_200_OK
    db_payload = db_resp.json()
    assert db_payload["status"] == "healthy"
    assert db_payload["database_connected"] is True
    assert db_payload["postgis_enabled"] is True
    assert db_payload["postgis_version"] is not None
    assert db_payload["foundation_schema_ready"] is True

    sys_resp = client.get("/api/v1/health/system")
    assert sys_resp.status_code == status.HTTP_200_OK
    sys_payload = sys_resp.json()
    assert sys_payload["status"] == "ok"
    assert sys_payload["database"]["postgis_enabled"] is True
