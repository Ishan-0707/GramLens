"""Protected administrative endpoints for users, roles, organizations, and audit logs."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.core.exceptions import AppError
from app.db.session import get_db_session
from app.models.auth import User
from app.modules.auth.dependencies import require_permissions
from app.modules.auth.schemas import (
    AdminUserListItem,
    AdminUserUpdateRequest,
    OrganizationCreateRequest,
    OrganizationSummary,
    OrganizationUpdateRequest,
    PaginatedAuditLogsResponse,
    PaginatedOrganizationsResponse,
    PaginatedUsersResponse,
    RoleSummary,
    UserRoleAssignmentRequest,
    UserStatusUpdateRequest,
)
from app.modules.auth.service import (
    _ensure_org_admin_scope,
    assign_user_roles,
    create_organization,
    get_user_with_rbac,
    list_audit_logs,
    list_organizations,
    list_roles,
    list_users,
    to_admin_user_item,
    update_organization,
    update_user_admin,
    update_user_status,
)

router = APIRouter(prefix="/admin", tags=["Administration & RBAC"])

DbSessionDep = Annotated[Session, Depends(get_db_session)]


@router.get(
    "/roles",
    response_model=list[RoleSummary],
    summary="List available RBAC roles",
)
def admin_list_roles(
    session: DbSessionDep,
    _actor: Annotated[User, Depends(require_permissions("users:read"))],
) -> list[RoleSummary]:
    return list_roles(session)


@router.get(
    "/users",
    response_model=PaginatedUsersResponse,
    summary="Paginated user directory listing",
)
def admin_list_users(
    session: DbSessionDep,
    actor: Annotated[User, Depends(require_permissions("users:read"))],
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    search: str | None = Query(default=None, max_length=120),
    account_status: str | None = Query(default=None, pattern="^(active|suspended|disabled)$"),
    role: str | None = Query(default=None, max_length=64),
) -> PaginatedUsersResponse:
    return list_users(
        session,
        actor=actor,
        page=page,
        page_size=page_size,
        search=search,
        account_status=account_status,
        role_name=role,
    )


@router.get(
    "/users/{user_id}",
    response_model=AdminUserListItem,
    summary="Retrieve single user profile for administration",
)
def admin_get_user(
    user_id: uuid.UUID,
    session: DbSessionDep,
    actor: Annotated[User, Depends(require_permissions("users:read"))],
) -> AdminUserListItem:
    user = get_user_with_rbac(session, user_id)
    if user is None:
        raise AppError(
            code="USER_NOT_FOUND",
            message="User was not found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    _ensure_org_admin_scope(actor, user)
    return to_admin_user_item(user)


@router.patch(
    "/users/{user_id}",
    response_model=AdminUserListItem,
    summary="Update permitted administrative user metadata",
)
def admin_update_user(
    user_id: uuid.UUID,
    request: Request,
    payload: AdminUserUpdateRequest,
    session: DbSessionDep,
    actor: Annotated[User, Depends(require_permissions("users:manage"))],
) -> AdminUserListItem:
    client_ip = request.client.host if request.client else None
    updated = update_user_admin(
        session,
        actor=actor,
        target_user_id=user_id,
        payload=payload,
        ip_address=client_ip,
    )
    return to_admin_user_item(updated)


@router.patch(
    "/users/{user_id}/roles",
    response_model=AdminUserListItem,
    summary="Assign RBAC roles to a user",
)
def admin_assign_user_roles(
    user_id: uuid.UUID,
    request: Request,
    payload: UserRoleAssignmentRequest,
    session: DbSessionDep,
    actor: Annotated[User, Depends(require_permissions("roles:assign"))],
) -> AdminUserListItem:
    client_ip = request.client.host if request.client else None
    updated = assign_user_roles(
        session,
        actor=actor,
        target_user_id=user_id,
        payload=payload,
        ip_address=client_ip,
    )
    return to_admin_user_item(updated)


@router.patch(
    "/users/{user_id}/status",
    response_model=AdminUserListItem,
    summary="Activate, suspend, or disable a user account",
)
def admin_update_user_status(
    user_id: uuid.UUID,
    request: Request,
    payload: UserStatusUpdateRequest,
    session: DbSessionDep,
    actor: Annotated[User, Depends(require_permissions("users:manage"))],
) -> AdminUserListItem:
    client_ip = request.client.host if request.client else None
    updated = update_user_status(
        session,
        actor=actor,
        target_user_id=user_id,
        payload=payload,
        ip_address=client_ip,
    )
    return to_admin_user_item(updated)


@router.get(
    "/organizations",
    response_model=PaginatedOrganizationsResponse,
    summary="List administrative organizations",
)
def admin_list_organizations(
    session: DbSessionDep,
    actor: Annotated[User, Depends(require_permissions("orgs:read"))],
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> PaginatedOrganizationsResponse:
    return list_organizations(session, actor=actor, page=page, page_size=page_size)


@router.post(
    "/organizations",
    response_model=OrganizationSummary,
    status_code=status.HTTP_201_CREATED,
    summary="Create an administrative organization",
)
def admin_create_organization(
    request: Request,
    payload: OrganizationCreateRequest,
    session: DbSessionDep,
    actor: Annotated[User, Depends(require_permissions("orgs:manage"))],
) -> OrganizationSummary:
    client_ip = request.client.host if request.client else None
    return create_organization(session, actor=actor, payload=payload, ip_address=client_ip)


@router.patch(
    "/organizations/{org_id}",
    response_model=OrganizationSummary,
    summary="Update an administrative organization",
)
def admin_update_organization(
    org_id: uuid.UUID,
    request: Request,
    payload: OrganizationUpdateRequest,
    session: DbSessionDep,
    actor: Annotated[User, Depends(require_permissions("orgs:manage"))],
) -> OrganizationSummary:
    client_ip = request.client.host if request.client else None
    return update_organization(
        session, actor=actor, org_id=org_id, payload=payload, ip_address=client_ip
    )


@router.get(
    "/audit-logs",
    response_model=PaginatedAuditLogsResponse,
    summary="List security and administrative audit logs",
)
def admin_list_audit_logs(
    session: DbSessionDep,
    actor: Annotated[User, Depends(require_permissions("audit:read"))],
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
) -> PaginatedAuditLogsResponse:
    return list_audit_logs(session, actor=actor, page=page, page_size=page_size)
