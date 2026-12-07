"""Database and PostGIS spatial extension health verification helpers."""

import logging
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class DatabaseCheckResult:
    """Structured outcome of PostgreSQL and PostGIS verification."""

    connected: bool
    postgis_available: bool
    postgis_version: str | None
    migration_table_present: bool
    error_code: str | None = None


def verify_database_and_postgis(session: Session) -> DatabaseCheckResult:
    """Check PostgreSQL connectivity, PostGIS availability, and foundation table."""
    try:
        session.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        logger.warning("Database connectivity check failed: %s", type(exc).__name__)
        return DatabaseCheckResult(
            connected=False,
            postgis_available=False,
            postgis_version=None,
            migration_table_present=False,
            error_code="DATABASE_UNREACHABLE",
        )

    postgis_available = False
    postgis_version: str | None = None
    try:
        version_row = session.execute(text("SELECT PostGIS_Lib_Version()")).scalar_one_or_none()
        if version_row:
            postgis_available = True
            postgis_version = str(version_row)
    except SQLAlchemyError:
        session.rollback()
        postgis_available = False

    migration_table_present = False
    try:
        table_exists = session.execute(
            text("SELECT to_regclass('public.system_metadata') IS NOT NULL")
        ).scalar_one()
        migration_table_present = bool(table_exists)
    except SQLAlchemyError:
        session.rollback()
        migration_table_present = False

    return DatabaseCheckResult(
        connected=True,
        postgis_available=postgis_available,
        postgis_version=postgis_version,
        migration_table_present=migration_table_present,
        error_code=None if postgis_available else "POSTGIS_NOT_ENABLED",
    )
