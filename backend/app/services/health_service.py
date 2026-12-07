"""Application health and system readiness service layer."""

from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.security import get_auth_boundary_status
from app.db.health import verify_database_and_postgis
from app.schemas.common import VersionMetaResponse
from app.schemas.health import (
    AuthBoundaryResponse,
    DatabaseHealthResponse,
    HealthResponse,
    ModuleStatusItem,
    SystemStatusResponse,
)

PLATFORM_MODULES: list[ModuleStatusItem] = [
    ModuleStatusItem(
        key="foundation",
        name="Application Foundation & System Status",
        intelligence_level="foundation",
        target_phase=1,
        status="active",
    ),
    ModuleStatusItem(
        key="auth",
        name="Authentication & Workspaces",
        intelligence_level="foundation",
        target_phase=2,
        status="active",
    ),
    ModuleStatusItem(
        key="geo",
        name="Geographic Intelligence & Mapping",
        intelligence_level="regional",
        target_phase=3,
        status="active",
    ),
    ModuleStatusItem(
        key="infrastructure",
        name="Infrastructure Inventory & Ingestion",
        intelligence_level="village",
        target_phase=4,
        status="active",
    ),
    ModuleStatusItem(
        key="assessment",
        name="Village Profiles & Assessments",
        intelligence_level="village",
        target_phase=5,
        status="active",
    ),
    ModuleStatusItem(
        key="accessibility",
        name="GIS Accessibility & Connectivity",
        intelligence_level="regional",
        target_phase=6,
        status="active",
    ),
    ModuleStatusItem(
        key="gaps",
        name="Infrastructure Gap Detection",
        intelligence_level="regional",
        target_phase=7,
        status="active",
    ),
    ModuleStatusItem(
        key="recommendations",
        name="Recommendations & Impact Simulation",
        intelligence_level="investment",
        target_phase=8,
        status="active",
    ),
    ModuleStatusItem(
        key="optimization",
        name="Budget Optimization & Roadmap",
        intelligence_level="investment",
        target_phase=9,
        status="active",
    ),
    ModuleStatusItem(
        key="monitoring",
        name="Progress Monitoring & Reports",
        intelligence_level="investment",
        target_phase=10,
        status="active",
    ),
]


def build_health_response(settings: Settings) -> HealthResponse:
    """Return application liveness summary."""
    return HealthResponse(
        status="ok",
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
        timestamp=datetime.now(UTC),
    )


def build_database_health_response(session: Session) -> DatabaseHealthResponse:
    """Verify PostgreSQL + PostGIS connectivity without leaking sensitive details."""
    check = verify_database_and_postgis(session)
    if not check.connected:
        return DatabaseHealthResponse(
            status="unavailable",
            database_connected=False,
            postgis_enabled=False,
            postgis_version=None,
            foundation_schema_ready=False,
            message="PostgreSQL database connection failed.",
            timestamp=datetime.now(UTC),
        )
    if not check.postgis_available:
        return DatabaseHealthResponse(
            status="degraded",
            database_connected=True,
            postgis_enabled=False,
            postgis_version=None,
            foundation_schema_ready=check.migration_table_present,
            message="PostgreSQL is connected, but PostGIS extension is not enabled.",
            timestamp=datetime.now(UTC),
        )
    if not check.migration_table_present:
        return DatabaseHealthResponse(
            status="degraded",
            database_connected=True,
            postgis_enabled=True,
            postgis_version=check.postgis_version,
            foundation_schema_ready=False,
            message=(
                "PostgreSQL and PostGIS are active; run Alembic migrations to initialize schema."
            ),
            timestamp=datetime.now(UTC),
        )
    return DatabaseHealthResponse(
        status="healthy",
        database_connected=True,
        postgis_enabled=True,
        postgis_version=check.postgis_version,
        foundation_schema_ready=True,
        message="PostgreSQL and PostGIS foundation are healthy.",
        timestamp=datetime.now(UTC),
    )


def build_system_status_response(settings: Settings, session: Session) -> SystemStatusResponse:
    """Aggregate application, DB, auth boundary, and module phase status."""
    db_health = build_database_health_response(session)
    auth_status = get_auth_boundary_status(settings)
    overall = "ok" if db_health.status == "healthy" else "degraded"
    return SystemStatusResponse(
        status=overall,
        service=settings.app_name,
        version=settings.app_version,
        phase="Phase 10 — Public Demo, Monitoring & Reporting",
        pilot_district_status="One-district pilot: Khordha, Odisha (Onboarding Pending)",
        database=db_health,
        auth_boundary=AuthBoundaryResponse(
            provider=auth_status.provider,
            phase_status=auth_status.phase_status,
            auth_enabled=auth_status.auth_enabled,
            enforcement_layer=auth_status.enforcement_layer,
        ),
        modules=PLATFORM_MODULES,
        timestamp=datetime.now(UTC),
    )


def build_version_meta_response(settings: Settings) -> VersionMetaResponse:
    """Return safe application build and scope metadata."""
    return VersionMetaResponse(
        name=settings.app_name,
        version=settings.app_version,
        phase="Phase 10",
        environment=settings.app_env,
        api_prefix=settings.api_v1_prefix,
        pilot_scope={
            "strategy": "one_district_pilot",
            "district": "Khordha",
            "state": "Odisha",
            "onboarding_status": "pending_data",
            "multi_district_ready": True,
        },
    )
