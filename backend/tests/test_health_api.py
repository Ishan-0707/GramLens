"""Unit tests for health endpoints, error envelopes, and CORS headers."""

from datetime import datetime
from unittest.mock import MagicMock

from fastapi import status
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.exceptions import AppError
from app.db.health import DatabaseCheckResult
from app.db.session import get_db_session
from app.main import create_app
from app.services.health_service import PLATFORM_MODULES


def test_liveness_health_returns_ok(client: TestClient) -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == status.HTTP_200_OK
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["service"] == "GramLens API"
    assert "timestamp" in payload
    assert "X-Request-ID" in response.headers


def test_budget_optimization_module_reports_active() -> None:
    optimization = next(module for module in PLATFORM_MODULES if module.key == "optimization")

    assert optimization.status == "active"


def test_version_meta_returns_pilot_strategy(client: TestClient) -> None:
    response = client.get("/api/v1/meta/version")
    assert response.status_code == status.HTTP_200_OK
    payload = response.json()
    assert payload["phase"] == "Phase 10"
    assert payload["pilot_scope"]["strategy"] == "one_district_pilot"
    assert payload["pilot_scope"]["district"] == "Khordha"
    assert payload["pilot_scope"]["state"] == "Odisha"
    assert payload["pilot_scope"]["multi_district_ready"] is True


def test_database_health_handles_unreachable_db(monkeypatch, test_settings: Settings) -> None:
    app = create_app(settings_override=test_settings)
    app.dependency_overrides[get_db_session] = lambda: MagicMock()
    monkeypatch.setattr(
        "app.services.health_service.verify_database_and_postgis",
        lambda _session: DatabaseCheckResult(
            connected=False,
            postgis_available=False,
            postgis_version=None,
            migration_table_present=False,
            error_code="DATABASE_UNREACHABLE",
        ),
    )

    with TestClient(app) as tc:
        response = tc.get("/api/v1/health/database")

    assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
    payload = response.json()
    assert payload["status"] == "unavailable"
    assert payload["database_connected"] is False
    assert payload["postgis_enabled"] is False


def test_system_status_reports_degraded_when_db_down(monkeypatch, test_settings: Settings) -> None:
    app = create_app(settings_override=test_settings)
    app.dependency_overrides[get_db_session] = lambda: MagicMock()
    monkeypatch.setattr(
        "app.services.health_service.verify_database_and_postgis",
        lambda _session: DatabaseCheckResult(
            connected=False,
            postgis_available=False,
            postgis_version=None,
            migration_table_present=False,
            error_code="DATABASE_UNREACHABLE",
        ),
    )

    with TestClient(app) as tc:
        response = tc.get("/api/v1/health/system")

    assert response.status_code == status.HTTP_200_OK
    payload = response.json()
    assert payload["status"] == "degraded"
    assert payload["auth_boundary"]["provider"] == "supabase_auth"
    assert payload["auth_boundary"]["auth_enabled"] is True
    assert len(payload["modules"]) == 10
    phase_nine = next(module for module in payload["modules"] if module["key"] == "optimization")
    assert phase_nine["status"] == "active"
    datetime.fromisoformat(payload["timestamp"].replace("Z", "+00:00"))


def test_cors_allows_configured_frontend_origin(client: TestClient) -> None:
    response = client.options(
        "/api/v1/health",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert response.status_code == status.HTTP_200_OK
    assert response.headers.get("access-control-allow-origin") == "http://localhost:5173"


def test_app_error_and_404_use_standard_error_envelope(test_settings: Settings) -> None:
    app = create_app(settings_override=test_settings)

    @app.get("/api/v1/test-error")
    def trigger_error() -> None:
        raise AppError(code="SAMPLE_ERROR", message="Simulated failure", status_code=400)

    with TestClient(app) as tc:
        err_resp = tc.get("/api/v1/test-error")
        not_found = tc.get("/api/v1/nonexistent-route")

    assert err_resp.status_code == 400
    assert err_resp.json()["error"]["code"] == "SAMPLE_ERROR"
    assert not_found.status_code == 404
    assert not_found.json()["error"]["code"] == "HTTP_404"
