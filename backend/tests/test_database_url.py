"""Tests for fail-closed database URL selection in integration tests."""

import pytest

from tests.database_url import get_test_database_url


def test_database_url_requires_explicit_target(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GRAMLENS_TEST_DATABASE_URL", raising=False)

    with pytest.raises(RuntimeError, match="Set GRAMLENS_TEST_DATABASE_URL"):
        get_test_database_url()


@pytest.mark.parametrize(
    "database_url",
    [
        "postgresql+psycopg://user:pass@remote.example/gramlens_validation_remote",
        "postgresql+psycopg://user:pass@localhost:5433/gramlens",
        "postgresql+psycopg://user:pass@localhost:5433/other_database",
    ],
)
def test_database_url_rejects_non_local_or_unapproved_target(
    monkeypatch: pytest.MonkeyPatch,
    database_url: str,
) -> None:
    monkeypatch.setenv("GRAMLENS_TEST_DATABASE_URL", database_url)

    with pytest.raises(RuntimeError, match="local PostgreSQL database"):
        get_test_database_url()


def test_database_url_accepts_local_validation_database(monkeypatch: pytest.MonkeyPatch) -> None:
    database_url = (
        "postgresql+psycopg://gramlens_validation:local-only@localhost:55432/"
        "gramlens_validation_tests"
    )
    monkeypatch.setenv("GRAMLENS_TEST_DATABASE_URL", database_url)

    assert get_test_database_url() == database_url
