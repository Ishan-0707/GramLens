import hashlib
import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import Settings
from app.core.rate_limit import FixedWindowRateLimiter, PostgresFixedWindowRateLimiter
from app.db.session import get_engine
from app.main import create_app
from tests.database_url import get_test_database_url


def test_fixed_window_limiter_blocks_excess_and_recovers_after_window() -> None:
    limiter = FixedWindowRateLimiter(requests_per_window=2, window_seconds=60)

    assert limiter.consume("client-a", now=10).allowed
    assert limiter.consume("client-a", now=11).allowed
    blocked = limiter.consume("client-a", now=12)
    assert not blocked.allowed
    assert blocked.remaining == 0
    assert blocked.retry_after_seconds == 48
    assert limiter.consume("client-a", now=60).allowed


def test_api_rate_limit_returns_429_and_does_not_limit_other_paths(monkeypatch) -> None:
    monkeypatch.setattr("app.main.get_engine", lambda: SimpleNamespace(dispose=lambda: None))
    settings = Settings(
        app_env="test",
        database_url="postgresql+psycopg://localhost/gramlens_validation_rate_limit",
        api_rate_limit_requests=1,
        api_rate_limit_window_seconds=60,
    )
    app = create_app(settings_override=settings)
    app.state.api_rate_limiter = FixedWindowRateLimiter(
        settings.api_rate_limit_requests,
        settings.api_rate_limit_window_seconds,
    )

    with TestClient(app) as client:
        first = client.get("/api/v1/meta/version", headers={"Origin": "http://localhost:5173"})
        blocked = client.get("/api/v1/meta/version", headers={"Origin": "http://localhost:5173"})
        health = client.get("/api/v1/health")
        outside_api = client.get("/not-an-api-route")

    assert first.status_code == 200
    assert first.headers["x-ratelimit-remaining"] == "0"
    assert blocked.status_code == 429
    assert blocked.headers["retry-after"]
    assert blocked.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert health.status_code == 200
    assert "x-ratelimit-limit" not in health.headers
    assert outside_api.status_code == 404


def test_api_rate_limit_fails_closed_when_shared_store_is_unavailable(monkeypatch) -> None:
    monkeypatch.setattr("app.main.get_engine", lambda: SimpleNamespace(dispose=lambda: None))
    settings = Settings(
        app_env="test",
        database_url="postgresql+psycopg://localhost/gramlens_validation_rate_limit",
    )
    app = create_app(settings_override=settings)

    class UnavailableLimiter:
        def consume(self, client_key: str):
            _ = client_key
            raise SQLAlchemyError("database unavailable")

    app.state.api_rate_limiter = UnavailableLimiter()

    with TestClient(app) as client:
        response = client.get("/api/v1/meta/version")

    assert response.status_code == 503
    assert response.headers["retry-after"] == "1"
    assert response.json() == {"detail": "Request protection is temporarily unavailable."}


@pytest.mark.skipif(
    os.getenv("RUN_DB_INTEGRATION", "1") != "1",
    reason="Database integration tests disabled",
)
def test_postgres_rate_limit_is_shared_and_resets_expired_window() -> None:
    get_test_database_url()
    engine = get_engine()
    client_key = f"rate-limit-test-{uuid.uuid4()}"
    client_key_hash = hashlib.sha256(client_key.encode("utf-8")).hexdigest()
    limiters = [PostgresFixedWindowRateLimiter(engine, 2, 60) for _ in range(4)]

    with engine.begin() as connection:
        connection.execute(
            text(
                "DELETE FROM api_rate_limit_windows "
                "WHERE client_key_hash = :client_key_hash"
            ),
            {"client_key_hash": client_key_hash},
        )

    try:
        with ThreadPoolExecutor(max_workers=8) as executor:
            decisions = list(
                executor.map(
                    lambda index: limiters[index % len(limiters)].consume(client_key),
                    range(80),
                )
            )

        assert sum(decision.allowed for decision in decisions) == 2
        blocked = next(decision for decision in decisions if not decision.allowed)
        assert blocked.remaining == 0
        assert 1 <= blocked.retry_after_seconds <= 60

        with engine.begin() as connection:
            connection.execute(
                text(
                    """
                    UPDATE api_rate_limit_windows
                    SET window_number = window_number - 1
                    WHERE client_key_hash = :client_key_hash
                    """
                ),
                {"client_key_hash": client_key_hash},
            )

        assert limiters[0].consume(client_key).allowed
        with engine.connect() as connection:
            stored_client_key = connection.execute(
                text(
                    """
                    SELECT client_key_hash
                    FROM api_rate_limit_windows
                    WHERE client_key_hash = :client_key_hash
                    """
                ),
                {"client_key_hash": client_key_hash},
            ).scalar_one()
            raw_client_key = connection.execute(
                text(
                    """
                    SELECT client_key_hash
                    FROM api_rate_limit_windows
                    WHERE client_key_hash = :client_key
                    """
                ),
                {"client_key": client_key},
            ).scalar_one_or_none()
        assert stored_client_key == client_key_hash
        assert raw_client_key is None
    finally:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "DELETE FROM api_rate_limit_windows "
                    "WHERE client_key_hash = :client_key_hash"
                ),
                {"client_key_hash": client_key_hash},
            )


@pytest.mark.skipif(
    os.getenv("RUN_DB_INTEGRATION", "1") != "1",
    reason="Database integration tests disabled",
)
def test_postgres_rate_limit_prunes_inactive_client_rows() -> None:
    get_test_database_url()
    engine = get_engine()
    stale_hash = hashlib.sha256(f"rate-limit-stale-{uuid.uuid4()}".encode()).hexdigest()
    active_key = f"rate-limit-cleanup-{uuid.uuid4()}"
    active_hash = hashlib.sha256(active_key.encode("utf-8")).hexdigest()
    limiter = PostgresFixedWindowRateLimiter(
        engine,
        10,
        60,
        cleanup_interval_seconds=0,
        retention_seconds=60,
    )

    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    """
                    INSERT INTO api_rate_limit_windows (
                        client_key_hash, window_number, request_count, updated_at
                    )
                    VALUES (
                        :client_key_hash,
                        FLOOR(EXTRACT(EPOCH FROM clock_timestamp()) / 60)::BIGINT,
                        1,
                        clock_timestamp() - INTERVAL '2 minutes'
                    )
                    """
                ),
                {"client_key_hash": stale_hash},
            )

        assert limiter.consume(active_key).allowed
        with engine.connect() as connection:
            stale_rows = connection.execute(
                text(
                    "SELECT count(*) FROM api_rate_limit_windows "
                    "WHERE client_key_hash = :client_key_hash"
                ),
                {"client_key_hash": stale_hash},
            ).scalar_one()
            active_rows = connection.execute(
                text(
                    "SELECT count(*) FROM api_rate_limit_windows "
                    "WHERE client_key_hash = :client_key_hash"
                ),
                {"client_key_hash": active_hash},
            ).scalar_one()
        assert stale_rows == 0
        assert active_rows == 1
    finally:
        with engine.begin() as connection:
            connection.execute(
                text(
                    "DELETE FROM api_rate_limit_windows "
                    "WHERE client_key_hash IN (:stale_hash, :active_hash)"
                ),
                {"stale_hash": stale_hash, "active_hash": active_hash},
            )
