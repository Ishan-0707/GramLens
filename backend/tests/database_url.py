"""Fail-closed URL selection for database integration tests."""

import os

from sqlalchemy.engine import make_url

from app.core.config import get_settings
from app.db.session import get_engine, get_session_factory


def get_test_database_url() -> str:
    """Require a local, explicitly named disposable validation database."""
    database_url = os.getenv("GRAMLENS_TEST_DATABASE_URL")
    if not database_url:
        raise RuntimeError(
            "Set GRAMLENS_TEST_DATABASE_URL to a local gramlens_validation_* database "
            "before running database integration tests."
        )

    parsed = make_url(database_url)
    if (
        parsed.drivername != "postgresql+psycopg"
        or parsed.host not in {"localhost", "127.0.0.1", "::1"}
        or not parsed.database
        or not parsed.database.casefold().startswith("gramlens_validation_")
    ):
        raise RuntimeError(
            "Database integration tests require a local PostgreSQL database named "
            "gramlens_validation_*; refusing any other target."
        )

    os.environ["DATABASE_URL"] = database_url
    get_settings.cache_clear()
    get_session_factory.cache_clear()
    get_engine.cache_clear()
    return database_url
