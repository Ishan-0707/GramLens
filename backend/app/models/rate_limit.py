"""Shared API rate-limit counter model."""

from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, Index, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ApiRateLimitWindow(Base):
    """One current fixed-window counter per hashed client identifier."""

    __tablename__ = "api_rate_limit_windows"
    __table_args__ = (
        CheckConstraint("window_number >= 0", name="ck_api_rate_limit_windows_window_nonnegative"),
        CheckConstraint("request_count >= 1", name="ck_api_rate_limit_windows_count_positive"),
        Index("ix_api_rate_limit_windows_updated_at", "updated_at"),
    )

    client_key_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    window_number: Mapped[int] = mapped_column(BigInteger, nullable=False)
    request_count: Mapped[int] = mapped_column(Integer, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
