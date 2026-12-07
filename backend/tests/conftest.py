"""Shared pytest fixtures for GramLens Phase 1 backend tests."""

import os

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from tests.database_url import get_test_database_url

# Prevent developer-local backend/.env credentials (such as DEV_LOCAL_AUTH_ENABLED or
# SUPABASE_*) from leaking into deterministic unit/integration test expectations.
Settings.model_config["env_file"] = None
os.environ.setdefault(
    "DATABASE_URL",
    "postgresql+psycopg://gramlens_validation@localhost:5433/gramlens_validation_pytest_bootstrap",
)
get_settings.cache_clear()

from app.main import create_app  # noqa: E402


@pytest.fixture
def test_settings() -> Settings:
    """Provide isolated test settings."""
    return Settings(
        app_env="test",
        cors_origins="http://localhost:5173",
        database_url=get_test_database_url(),
    )


@pytest.fixture
def client(test_settings: Settings) -> TestClient:
    """FastAPI TestClient configured with test settings."""
    app = create_app(settings_override=test_settings)
    with TestClient(app) as test_client:
        yield test_client
