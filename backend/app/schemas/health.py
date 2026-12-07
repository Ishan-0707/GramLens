"""Health and system status Pydantic schemas."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    service: str
    version: str
    environment: str
    timestamp: datetime


class DatabaseHealthResponse(BaseModel):
    status: Literal["healthy", "degraded", "unavailable"]
    database_connected: bool
    postgis_enabled: bool
    postgis_version: str | None = None
    foundation_schema_ready: bool
    message: str
    timestamp: datetime


class ModuleStatusItem(BaseModel):
    key: str
    name: str
    intelligence_level: Literal["village", "regional", "investment", "foundation"]
    target_phase: int
    status: Literal["active", "partially_complete", "planned"]


class AuthBoundaryResponse(BaseModel):
    provider: str
    phase_status: str
    auth_enabled: bool
    enforcement_layer: str


class SystemStatusResponse(BaseModel):
    status: Literal["ok", "degraded"]
    service: str
    version: str
    phase: str
    pilot_district_status: str
    database: DatabaseHealthResponse
    auth_boundary: AuthBoundaryResponse
    modules: list[ModuleStatusItem]
    timestamp: datetime
