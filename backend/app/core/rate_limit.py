"""Fixed-window rate limiting backed by either memory or PostgreSQL."""

from __future__ import annotations

import hashlib
import math
import time
from dataclasses import dataclass
from threading import Lock

from sqlalchemy import text
from sqlalchemy.engine import Engine

_UPSERT_RATE_LIMIT_WINDOW = text(
    """
    WITH current_bucket AS (
        SELECT FLOOR(
            EXTRACT(EPOCH FROM clock_timestamp()) / :window_seconds
        )::BIGINT AS window_number
    )
    INSERT INTO api_rate_limit_windows (
        client_key_hash,
        window_number,
        request_count,
        updated_at
    )
    SELECT :client_key_hash, current_bucket.window_number, 1, clock_timestamp()
    FROM current_bucket
    ON CONFLICT (client_key_hash) DO UPDATE
    SET
        window_number = CASE
            WHEN api_rate_limit_windows.window_number < EXCLUDED.window_number
            THEN EXCLUDED.window_number
            ELSE api_rate_limit_windows.window_number
        END,
        request_count = CASE
            WHEN api_rate_limit_windows.window_number < EXCLUDED.window_number THEN 1
            WHEN api_rate_limit_windows.window_number = EXCLUDED.window_number
            THEN api_rate_limit_windows.request_count + 1
            ELSE api_rate_limit_windows.request_count
        END,
        updated_at = clock_timestamp()
    RETURNING
        window_number,
        request_count,
        FLOOR(EXTRACT(EPOCH FROM clock_timestamp()))::BIGINT AS current_epoch
    """
)
_DELETE_EXPIRED_RATE_LIMIT_WINDOWS = text(
    """
    DELETE FROM api_rate_limit_windows
    WHERE updated_at < clock_timestamp() - make_interval(
        secs => CAST(:retention_seconds AS DOUBLE PRECISION)
    )
    """
)

@dataclass(frozen=True)
class RateLimitDecision:
    allowed: bool
    remaining: int
    retry_after_seconds: int


class FixedWindowRateLimiter:
    def __init__(
        self,
        requests_per_window: int,
        window_seconds: int,
        *,
        max_clients: int = 10_000,
    ) -> None:
        self.requests_per_window = requests_per_window
        self.window_seconds = window_seconds
        self.max_clients = max_clients
        self._windows: dict[str, tuple[int, int]] = {}
        self._lock = Lock()

    def consume(self, client_key: str, *, now: float | None = None) -> RateLimitDecision:
        current_time = time.monotonic() if now is None else now
        current_window = int(current_time // self.window_seconds)
        retry_after = max(
            1,
            math.ceil((current_window + 1) * self.window_seconds - current_time),
        )

        with self._lock:
            window = self._windows.get(client_key)
            if window is not None and window[0] == current_window:
                if window[1] >= self.requests_per_window:
                    return RateLimitDecision(False, 0, retry_after)
                count = window[1] + 1
            else:
                if len(self._windows) >= self.max_clients:
                    expired = [
                        key
                        for key, (window_number, _) in self._windows.items()
                        if window_number != current_window
                    ]
                    for key in expired:
                        del self._windows[key]
                    if len(self._windows) >= self.max_clients:
                        return RateLimitDecision(False, 0, retry_after)
                count = 1

            self._windows[client_key] = (current_window, count)
            return RateLimitDecision(True, self.requests_per_window - count, 0)


class PostgresFixedWindowRateLimiter:
    """Share atomic fixed-window counters across API workers and replicas."""

    def __init__(
        self,
        engine: Engine,
        requests_per_window: int,
        window_seconds: int,
        *,
        cleanup_interval_seconds: int = 60,
        retention_seconds: int = 86_400,
    ) -> None:
        self.engine = engine
        self.requests_per_window = requests_per_window
        self.window_seconds = window_seconds
        self.cleanup_interval_seconds = cleanup_interval_seconds
        self.retention_seconds = retention_seconds
        self._last_cleanup = 0.0
        self._cleanup_lock = Lock()

    def consume(self, client_key: str) -> RateLimitDecision:
        client_key_hash = hashlib.sha256(client_key.encode("utf-8")).hexdigest()
        with self.engine.begin() as connection:
            row = (
                connection.execute(
                    _UPSERT_RATE_LIMIT_WINDOW,
                    {
                        "client_key_hash": client_key_hash,
                        "window_seconds": self.window_seconds,
                    },
                )
                .mappings()
                .one()
            )

        self._cleanup_expired_windows()

        request_count = int(row["request_count"])
        if request_count <= self.requests_per_window:
            return RateLimitDecision(
                True,
                self.requests_per_window - request_count,
                0,
            )

        window_number = int(row["window_number"])
        current_epoch = int(row["current_epoch"])
        retry_after = max(
            1,
            (window_number + 1) * self.window_seconds - current_epoch,
        )
        return RateLimitDecision(False, 0, retry_after)

    def _cleanup_expired_windows(self) -> None:
        now = time.monotonic()
        if now - self._last_cleanup < self.cleanup_interval_seconds:
            return

        with self._cleanup_lock:
            now = time.monotonic()
            if now - self._last_cleanup < self.cleanup_interval_seconds:
                return

            with self.engine.begin() as connection:
                connection.execute(
                    _DELETE_EXPIRED_RATE_LIMIT_WINDOWS,
                    {"retention_seconds": self.retention_seconds},
                )
            self._last_cleanup = now
