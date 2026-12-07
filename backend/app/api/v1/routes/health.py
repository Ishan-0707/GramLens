"""Health, database, system status, and version metadata endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.session import get_db_session
from app.schemas.common import VersionMetaResponse
from app.schemas.health import DatabaseHealthResponse, HealthResponse, SystemStatusResponse
from app.services.health_service import (
    build_database_health_response,
    build_health_response,
    build_system_status_response,
    build_version_meta_response,
)

router = APIRouter(tags=["Foundation & Health"])

SettingsDep = Annotated[Settings, Depends(get_settings)]
DbSessionDep = Annotated[Session, Depends(get_db_session)]


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Application liveness check",
)
def get_health(settings: SettingsDep) -> HealthResponse:
    """Return lightweight application liveness status."""
    return build_health_response(settings)


@router.get(
    "/health/database",
    response_model=DatabaseHealthResponse,
    summary="PostgreSQL and PostGIS connectivity check",
)
def get_database_health(
    response: Response,
    session: DbSessionDep,
) -> DatabaseHealthResponse:
    """Verify PostgreSQL connectivity, PostGIS extension, and migration readiness."""
    result = build_database_health_response(session)
    if result.status == "unavailable":
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return result


@router.get(
    "/health/system",
    response_model=SystemStatusResponse,
    summary="Aggregated system, database, auth-boundary, and module status",
)
def get_system_status(
    settings: SettingsDep,
    session: DbSessionDep,
) -> SystemStatusResponse:
    """Return aggregated platform foundation status for the dashboard."""
    return build_system_status_response(settings, session)


@router.get(
    "/meta/version",
    response_model=VersionMetaResponse,
    summary="Application version and pilot scope metadata",
)
def get_version_meta(settings: SettingsDep) -> VersionMetaResponse:
    """Return non-sensitive build version and pilot strategy metadata."""
    return build_version_meta_response(settings)
