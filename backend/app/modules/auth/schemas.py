"""Pydantic schemas for authentication, user profiles, roles, organizations, and audit logs."""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

AccountStatus = Literal["active", "suspended", "disabled"]


class RoleSummary(BaseModel):
    id: uuid.UUID
    name: str
    display_name: str
    description: str
    hierarchy_level: int


class OrganizationSummary(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    org_type: str
    region_code: str | None = None
    is_active: bool


class AuthenticatedUserResponse(BaseModel):
    id: uuid.UUID
    supabase_user_id: str
    email: str
    full_name: str
    phone: str | None = None
    designation: str | None = None
    account_status: AccountStatus
    assigned_region_code: str | None = None
    organization: OrganizationSummary | None = None
    roles: list[RoleSummary]
    permissions: list[str]
    last_login_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class ProfileUpdateRequest(BaseModel):
    """Strict self-profile schema preventing privileged field mass-assignment."""

    model_config = ConfigDict(extra="forbid")

    full_name: str | None = Field(default=None, min_length=1, max_length=160)
    phone: str | None = Field(default=None, max_length=32)
    designation: str | None = Field(default=None, max_length=120)


class AuthStatusResponse(BaseModel):
    provider: str
    auth_enabled: bool
    jwks_configured: bool
    allowed_algorithms: list[str]
    enforcement_layer: str
    message: str


class AdminUserListItem(BaseModel):
    id: uuid.UUID
    supabase_user_id: str
    email: str
    full_name: str
    phone: str | None = None
    designation: str | None = None
    account_status: AccountStatus
    assigned_region_code: str | None = None
    organization: OrganizationSummary | None = None
    roles: list[RoleSummary]
    last_login_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class PaginatedUsersResponse(BaseModel):
    items: list[AdminUserListItem]
    total: int
    page: int
    page_size: int
    has_next: bool


class AdminUserUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str | None = Field(default=None, min_length=1, max_length=160)
    phone: str | None = Field(default=None, max_length=32)
    designation: str | None = Field(default=None, max_length=120)
    organization_id: uuid.UUID | None = None
    assigned_region_code: str | None = Field(default=None, max_length=64)


class UserRoleAssignmentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role_names: list[str] = Field(..., min_length=1, max_length=5)


class UserStatusUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    account_status: AccountStatus
    reason: str | None = Field(default=None, max_length=255)


class OrganizationCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=2, max_length=160)
    slug: str = Field(..., min_length=2, max_length=80, pattern=r"^[a-z0-9-]+$")
    org_type: Literal["state_dept", "district_office", "block_office", "partner"] = (
        "district_office"
    )
    region_code: str | None = Field(default=None, max_length=64)


class OrganizationUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=2, max_length=160)
    org_type: Literal["state_dept", "district_office", "block_office", "partner"] | None = None
    region_code: str | None = Field(default=None, max_length=64)
    is_active: bool | None = None


class PaginatedOrganizationsResponse(BaseModel):
    items: list[OrganizationSummary]
    total: int
    page: int
    page_size: int
    has_next: bool


class AuditLogItem(BaseModel):
    id: uuid.UUID
    actor_user_id: uuid.UUID | None = None
    actor_email: str | None = None
    action: str
    resource_type: str
    resource_id: str | None = None
    details: dict[str, Any]
    ip_address: str | None = None
    created_at: datetime


class PaginatedAuditLogsResponse(BaseModel):
    items: list[AuditLogItem]
    total: int
    page: int
    page_size: int
    has_next: bool
