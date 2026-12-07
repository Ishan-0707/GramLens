"""Business logic for user provisioning, profile management, RBAC, and audit logging."""

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import status
from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, selectinload

from app.core.exceptions import AppError
from app.models.auth import (
    AuditLog,
    Organization,
    Role,
    RolePermission,
    User,
    UserRole,
)
from app.modules.auth.jwt_verifier import VerifiedTokenClaims
from app.modules.auth.schemas import (
    AdminUserListItem,
    AdminUserUpdateRequest,
    AuditLogItem,
    AuthenticatedUserResponse,
    OrganizationCreateRequest,
    OrganizationSummary,
    OrganizationUpdateRequest,
    PaginatedAuditLogsResponse,
    PaginatedOrganizationsResponse,
    PaginatedUsersResponse,
    ProfileUpdateRequest,
    RoleSummary,
    UserRoleAssignmentRequest,
    UserStatusUpdateRequest,
)


def _user_query_options():
    return (
        selectinload(User.organization),
        selectinload(User.user_roles)
        .selectinload(UserRole.role)
        .selectinload(Role.role_permissions)
        .selectinload(RolePermission.permission),
    )


def get_user_with_rbac(session: Session, user_id: uuid.UUID) -> User | None:
    stmt = select(User).options(*_user_query_options()).where(User.id == user_id)
    return session.scalar(stmt)


def get_user_by_supabase_id(session: Session, supabase_user_id: str) -> User | None:
    stmt = (
        select(User)
        .options(*_user_query_options())
        .where(User.supabase_user_id == supabase_user_id)
    )
    return session.scalar(stmt)


def extract_user_roles_and_permissions(user: User) -> tuple[list[RoleSummary], list[str], int]:
    """Derive sorted role summaries, distinct permission codes, and max hierarchy level."""
    roles: list[RoleSummary] = []
    permissions: set[str] = set()
    max_level = 0

    for ur in user.user_roles:
        role = ur.role
        roles.append(
            RoleSummary(
                id=role.id,
                name=role.name,
                display_name=role.display_name,
                description=role.description,
                hierarchy_level=role.hierarchy_level,
            )
        )
        max_level = max(max_level, role.hierarchy_level)
        for rp in role.role_permissions:
            permissions.add(rp.permission.code)

    roles.sort(key=lambda r: r.hierarchy_level, reverse=True)
    return roles, sorted(permissions), max_level


def to_authenticated_user_response(user: User) -> AuthenticatedUserResponse:
    roles, permissions, _ = extract_user_roles_and_permissions(user)
    org_summary = (
        OrganizationSummary(
            id=user.organization.id,
            name=user.organization.name,
            slug=user.organization.slug,
            org_type=user.organization.org_type,
            region_code=user.organization.region_code,
            is_active=user.organization.is_active,
        )
        if user.organization
        else None
    )
    return AuthenticatedUserResponse(
        id=user.id,
        supabase_user_id=user.supabase_user_id,
        email=user.email,
        full_name=user.full_name,
        phone=user.phone,
        designation=user.designation,
        account_status=user.account_status,  # type: ignore[arg-type]
        assigned_region_code=user.assigned_region_code,
        organization=org_summary,
        roles=roles,
        permissions=permissions,
        last_login_at=user.last_login_at,
        created_at=user.created_at,
        updated_at=user.updated_at,
    )


def to_admin_user_item(user: User) -> AdminUserListItem:
    roles, _, _ = extract_user_roles_and_permissions(user)
    org_summary = (
        OrganizationSummary(
            id=user.organization.id,
            name=user.organization.name,
            slug=user.organization.slug,
            org_type=user.organization.org_type,
            region_code=user.organization.region_code,
            is_active=user.organization.is_active,
        )
        if user.organization
        else None
    )
    return AdminUserListItem(
        id=user.id,
        supabase_user_id=user.supabase_user_id,
        email=user.email,
        full_name=user.full_name,
        phone=user.phone,
        designation=user.designation,
        account_status=user.account_status,  # type: ignore[arg-type]
        assigned_region_code=user.assigned_region_code,
        organization=org_summary,
        roles=roles,
        last_login_at=user.last_login_at,
        created_at=user.created_at,
        updated_at=user.updated_at,
    )


def record_audit_log(
    session: Session,
    *,
    actor_user_id: uuid.UUID | None,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    details: dict[str, Any] | None = None,
    ip_address: str | None = None,
) -> None:
    """Append an immutable audit log record."""
    entry = AuditLog(
        actor_user_id=actor_user_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        details=details or {},
        ip_address=ip_address,
    )
    session.add(entry)


def provision_or_get_user(
    session: Session,
    claims: VerifiedTokenClaims,
    ip_address: str | None = None,
) -> User:
    """Idempotently provision or resolve an application user from verified Supabase claims.

    Default role on initial creation is strictly `viewer` (lowest privilege).
    """
    existing = get_user_by_supabase_id(session, claims.sub)
    now = datetime.now(UTC)
    if existing is not None:
        changed = False
        if claims.email and existing.email != claims.email:
            existing.email = claims.email
            changed = True
        if existing.last_login_at is None or (now - existing.last_login_at).total_seconds() > 60:
            existing.last_login_at = now
            changed = True
        if changed:
            session.commit()
            existing = get_user_by_supabase_id(session, claims.sub) or existing
        return existing

    # Safe idempotent insert on unique supabase_user_id to guard concurrent first logins
    new_id = uuid.uuid4()
    insert_stmt = (
        pg_insert(User)
        .values(
            id=new_id,
            supabase_user_id=claims.sub,
            email=claims.email,
            full_name=claims.full_name or claims.email.split("@")[0],
            account_status="active",
            last_login_at=now,
        )
        .on_conflict_do_nothing(index_elements=["supabase_user_id"])
        .returning(User.id)
    )
    inserted_id = session.scalar(insert_stmt)

    if inserted_id is not None:
        viewer_role = session.scalar(select(Role).where(Role.name == "viewer"))
        if viewer_role is None:
            raise AppError(
                code="RBAC_NOT_INITIALIZED",
                message="Default 'viewer' role is missing. Run Phase 2 migrations.",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        session.add(UserRole(user_id=inserted_id, role_id=viewer_role.id, assigned_by=None))
        record_audit_log(
            session,
            actor_user_id=inserted_id,
            action="user.provisioned",
            resource_type="user",
            resource_id=str(inserted_id),
            details={"default_role": "viewer"},
            ip_address=ip_address,
        )

    session.commit()
    session.expire_all()
    provisioned = get_user_by_supabase_id(session, claims.sub)
    if provisioned is None:
        raise AppError(
            code="USER_PROVISIONING_FAILED",
            message="Failed to resolve provisioned user profile.",
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )
    return provisioned


def update_own_profile(
    session: Session,
    current_user: User,
    payload: ProfileUpdateRequest,
    ip_address: str | None = None,
) -> User:
    """Update only non-privileged self profile fields."""
    updated_fields: dict[str, Any] = {}
    if payload.full_name is not None:
        current_user.full_name = payload.full_name.strip()
        updated_fields["full_name"] = current_user.full_name
    if payload.phone is not None:
        current_user.phone = payload.phone.strip() or None
        updated_fields["phone"] = current_user.phone
    if payload.designation is not None:
        current_user.designation = payload.designation.strip() or None
        updated_fields["designation"] = current_user.designation

    if updated_fields:
        record_audit_log(
            session,
            actor_user_id=current_user.id,
            action="user.profile_updated",
            resource_type="user",
            resource_id=str(current_user.id),
            details={"fields": sorted(updated_fields.keys())},
            ip_address=ip_address,
        )
        session.commit()

    return get_user_with_rbac(session, current_user.id) or current_user


def is_global_admin_actor(actor: User) -> bool:
    """Return True only for the Platform Owner role."""
    roles, _, _ = extract_user_roles_and_permissions(actor)
    return any(role.name == "super_admin" for role in roles)


def has_role(user: User, role_name: str) -> bool:
    """Check an explicitly named role without relying on hierarchy levels."""
    return any(user_role.role.name == role_name for user_role in user.user_roles)


def _ensure_org_admin_scope(actor: User, target: User) -> None:
    """Enforce tenant isolation for non-global organization administrators."""
    if is_global_admin_actor(actor):
        return
    if actor.assigned_region_code and target.assigned_region_code == actor.assigned_region_code:
        return
    if actor.organization_id is None:
        if (
            target.id == actor.id
            and target.organization_id is None
            and actor.assigned_region_code is None
        ):
            return
        raise AppError(
            code="ORGANIZATION_SCOPE_DENIED",
            message=(
                "Administrators cannot access users outside their assigned organization or region."
            ),
            status_code=status.HTTP_403_FORBIDDEN,
        )
    if target.organization_id != actor.organization_id:
        raise AppError(
            code="ORGANIZATION_SCOPE_DENIED",
            message="Administrators can only view or manage users within their own organization.",
            status_code=status.HTTP_403_FORBIDDEN,
        )


def list_users(
    session: Session,
    *,
    actor: User | None = None,
    page: int,
    page_size: int,
    search: str | None = None,
    account_status: str | None = None,
    role_name: str | None = None,
) -> PaginatedUsersResponse:
    """Paginated administrative user directory listing."""
    base_stmt = select(User)
    if actor is not None and not is_global_admin_actor(actor):
        scope_conditions = []
        if actor.organization_id is not None:
            scope_conditions.append(User.organization_id == actor.organization_id)
        if actor.assigned_region_code:
            scope_conditions.append(User.assigned_region_code == actor.assigned_region_code)
        if not scope_conditions:
            scope_conditions.append(User.id == actor.id)
        base_stmt = base_stmt.where(or_(*scope_conditions))
    if search and search.strip():
        term = f"%{search.strip()}%"
        base_stmt = base_stmt.where(or_(User.email.ilike(term), User.full_name.ilike(term)))
    if account_status and account_status.strip():
        base_stmt = base_stmt.where(User.account_status == account_status.strip())
    if role_name and role_name.strip():
        base_stmt = (
            base_stmt.join(User.user_roles)
            .join(UserRole.role)
            .where(Role.name == role_name.strip())
        )

    total = session.scalar(select(func.count()).select_from(base_stmt.subquery())) or 0
    offset = (page - 1) * page_size
    rows = session.scalars(
        base_stmt.options(*_user_query_options())
        .order_by(User.created_at.desc())
        .offset(offset)
        .limit(page_size)
    ).all()

    return PaginatedUsersResponse(
        items=[to_admin_user_item(user) for user in rows],
        total=total,
        page=page,
        page_size=page_size,
        has_next=(offset + len(rows)) < total,
    )


def update_user_admin(
    session: Session,
    *,
    actor: User,
    target_user_id: uuid.UUID,
    payload: AdminUserUpdateRequest,
    ip_address: str | None = None,
) -> User:
    """Update permitted administrative metadata for a user."""
    target = get_user_with_rbac(session, target_user_id)
    if target is None:
        raise AppError(
            code="USER_NOT_FOUND",
            message="Target user was not found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    can_assign_unscoped_user_to_own_region = (
        actor.assigned_region_code is not None
        and target.organization_id is None
        and target.assigned_region_code is None
        and payload.organization_id is not None
        and payload.assigned_region_code == actor.assigned_region_code
    )
    if not can_assign_unscoped_user_to_own_region:
        _ensure_org_admin_scope(actor, target)

    _, _, actor_level = extract_user_roles_and_permissions(actor)
    _, _, target_level = extract_user_roles_and_permissions(target)
    if target.id != actor.id and target_level > actor_level:
        raise AppError(
            code="INSUFFICIENT_PRIVILEGE",
            message="Cannot modify a user with higher administrative rank.",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    changes: dict[str, Any] = {}
    if payload.full_name is not None:
        target.full_name = payload.full_name.strip()
        changes["full_name"] = target.full_name
    if payload.phone is not None:
        target.phone = payload.phone.strip() or None
        changes["phone"] = target.phone
    if payload.designation is not None:
        target.designation = payload.designation.strip() or None
        changes["designation"] = target.designation
    if "organization_id" in payload.model_fields_set:
        if payload.organization_id is not None:
            org = session.get(Organization, payload.organization_id)
            if org is None:
                raise AppError(
                    code="ORGANIZATION_NOT_FOUND",
                    message="Referenced organization does not exist.",
                    status_code=status.HTTP_404_NOT_FOUND,
                )
            if not is_global_admin_actor(actor) and (
                actor.assigned_region_code is None or org.region_code != actor.assigned_region_code
            ):
                raise AppError(
                    code="ORGANIZATION_SCOPE_DENIED",
                    message=(
                        "Users may only be assigned to organizations in the administrator's region."
                    ),
                    status_code=status.HTTP_403_FORBIDDEN,
                )
        elif not is_global_admin_actor(actor) and payload.organization_id != actor.organization_id:
            raise AppError(
                code="ORGANIZATION_SCOPE_DENIED",
                message="Government administrators cannot remove users from their organization.",
                status_code=status.HTTP_403_FORBIDDEN,
            )
        target.organization_id = payload.organization_id
        changes["organization_id"] = (
            str(payload.organization_id) if payload.organization_id else None
        )
    if "assigned_region_code" in payload.model_fields_set:
        if (
            not is_global_admin_actor(actor)
            and payload.assigned_region_code != actor.assigned_region_code
        ):
            raise AppError(
                code="ORGANIZATION_SCOPE_DENIED",
                message="Government administrators cannot assign users outside their own region.",
                status_code=status.HTTP_403_FORBIDDEN,
            )
        target.assigned_region_code = (
            payload.assigned_region_code.strip() if payload.assigned_region_code else None
        )
        changes["assigned_region_code"] = target.assigned_region_code

    if changes:
        record_audit_log(
            session,
            actor_user_id=actor.id,
            action="user.admin_updated",
            resource_type="user",
            resource_id=str(target.id),
            details={"changes": changes},
            ip_address=ip_address,
        )
        session.commit()

    return get_user_with_rbac(session, target.id) or target


def assign_user_roles(
    session: Session,
    *,
    actor: User,
    target_user_id: uuid.UUID,
    payload: UserRoleAssignmentRequest,
    ip_address: str | None = None,
) -> User:
    """Assign RBAC roles to another user with strict self-escalation protection."""
    if actor.id == target_user_id:
        raise AppError(
            code="SELF_PRIVILEGE_MODIFICATION_DENIED",
            message="Users cannot modify their own authorization roles.",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    target = get_user_with_rbac(session, target_user_id)
    if target is None:
        raise AppError(
            code="USER_NOT_FOUND",
            message="Target user was not found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    _ensure_org_admin_scope(actor, target)

    requested_names = sorted(set(payload.role_names))
    target_has_demo_role = has_role(target, "public_demo")
    if "public_demo" in requested_names and requested_names != ["public_demo"]:
        raise AppError(
            code="DEMO_ROLE_MUST_BE_EXCLUSIVE",
            message="Public Demo must be the user's only assigned role.",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    if (target_has_demo_role or "public_demo" in requested_names) and not is_global_admin_actor(
        actor
    ):
        raise AppError(
            code="DEMO_ROLE_OWNER_ONLY",
            message="Only the Platform Owner may provision or reassign a public demo identity.",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    roles = session.scalars(select(Role).where(Role.name.in_(requested_names))).all()
    found_names = {r.name for r in roles}
    missing = [name for name in requested_names if name not in found_names]
    if missing:
        raise AppError(
            code="INVALID_ROLE",
            message=f"Unknown role(s): {', '.join(missing)}",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )

    _, _, actor_level = extract_user_roles_and_permissions(actor)
    _, _, target_current_level = extract_user_roles_and_permissions(target)
    max_requested_level = max(r.hierarchy_level for r in roles)

    if target_current_level > actor_level:
        raise AppError(
            code="INSUFFICIENT_PRIVILEGE",
            message="Cannot alter roles for a user with higher administrative rank.",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    if max_requested_level > actor_level:
        raise AppError(
            code="ROLE_ESCALATION_DENIED",
            message="Cannot assign a role exceeding your own administrative rank.",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    previous_roles = sorted(ur.role.name for ur in target.user_roles)
    target.user_roles.clear()
    session.flush()
    for role in roles:
        target.user_roles.append(UserRole(user_id=target.id, role_id=role.id, assigned_by=actor.id))

    record_audit_log(
        session,
        actor_user_id=actor.id,
        action="user.roles_assigned",
        resource_type="user",
        resource_id=str(target.id),
        details={"previous_roles": previous_roles, "new_roles": requested_names},
        ip_address=ip_address,
    )
    session.commit()
    return get_user_with_rbac(session, target.id) or target


def update_user_status(
    session: Session,
    *,
    actor: User,
    target_user_id: uuid.UUID,
    payload: UserStatusUpdateRequest,
    ip_address: str | None = None,
) -> User:
    """Activate, suspend, or disable another user account."""
    if actor.id == target_user_id:
        raise AppError(
            code="SELF_STATUS_MODIFICATION_DENIED",
            message="Administrators cannot suspend or disable their own account.",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    target = get_user_with_rbac(session, target_user_id)
    if target is None:
        raise AppError(
            code="USER_NOT_FOUND",
            message="Target user was not found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    _ensure_org_admin_scope(actor, target)

    _, _, actor_level = extract_user_roles_and_permissions(actor)
    _, _, target_level = extract_user_roles_and_permissions(target)
    if target_level > actor_level:
        raise AppError(
            code="INSUFFICIENT_PRIVILEGE",
            message="Cannot change account status for a higher-ranked administrator.",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    previous_status = target.account_status
    target.account_status = payload.account_status
    record_audit_log(
        session,
        actor_user_id=actor.id,
        action="user.status_changed",
        resource_type="user",
        resource_id=str(target.id),
        details={
            "previous_status": previous_status,
            "new_status": payload.account_status,
            "reason": payload.reason,
        },
        ip_address=ip_address,
    )
    session.commit()
    return get_user_with_rbac(session, target.id) or target


def list_roles(session: Session) -> list[RoleSummary]:
    roles = session.scalars(select(Role).order_by(Role.hierarchy_level.asc())).all()
    return [
        RoleSummary(
            id=r.id,
            name=r.name,
            display_name=r.display_name,
            description=r.description,
            hierarchy_level=r.hierarchy_level,
        )
        for r in roles
    ]


def list_organizations(
    session: Session, *, actor: User | None = None, page: int, page_size: int
) -> PaginatedOrganizationsResponse:
    base_stmt = select(Organization)
    if actor is not None and not is_global_admin_actor(actor):
        scope_conditions = []
        if actor.organization_id is not None:
            scope_conditions.append(Organization.id == actor.organization_id)
        else:
            scope_conditions.append(Organization.id.is_(None))
        if actor.assigned_region_code:
            scope_conditions.append(Organization.region_code == actor.assigned_region_code)
        base_stmt = base_stmt.where(or_(*scope_conditions))
    total = session.scalar(select(func.count()).select_from(base_stmt.subquery())) or 0
    offset = (page - 1) * page_size
    rows = session.scalars(
        base_stmt.order_by(Organization.name.asc()).offset(offset).limit(page_size)
    ).all()
    return PaginatedOrganizationsResponse(
        items=[
            OrganizationSummary(
                id=o.id,
                name=o.name,
                slug=o.slug,
                org_type=o.org_type,
                region_code=o.region_code,
                is_active=o.is_active,
            )
            for o in rows
        ],
        total=total,
        page=page,
        page_size=page_size,
        has_next=(offset + len(rows)) < total,
    )


def create_organization(
    session: Session,
    *,
    actor: User,
    payload: OrganizationCreateRequest,
    ip_address: str | None = None,
) -> OrganizationSummary:
    if not is_global_admin_actor(actor):
        if (
            actor.assigned_region_code is None
            or payload.region_code is None
            or payload.region_code.strip() != actor.assigned_region_code.strip()
        ):
            raise AppError(
                code="ORGANIZATION_SCOPE_DENIED",
                message=(
                    "Government administrators may create organizations only in "
                    "their assigned region."
                ),
                status_code=status.HTTP_403_FORBIDDEN,
            )
    existing = session.scalar(select(Organization).where(Organization.slug == payload.slug))
    if existing is not None:
        raise AppError(
            code="ORGANIZATION_EXISTS",
            message=f"Organization with slug '{payload.slug}' already exists.",
            status_code=status.HTTP_409_CONFLICT,
        )
    org = Organization(
        name=payload.name.strip(),
        slug=payload.slug.strip(),
        org_type=payload.org_type,
        region_code=payload.region_code.strip() if payload.region_code else None,
        is_active=True,
    )
    session.add(org)
    session.flush()
    record_audit_log(
        session,
        actor_user_id=actor.id,
        action="organization.created",
        resource_type="organization",
        resource_id=str(org.id),
        details={"slug": org.slug, "org_type": org.org_type},
        ip_address=ip_address,
    )
    session.commit()
    session.refresh(org)
    return OrganizationSummary(
        id=org.id,
        name=org.name,
        slug=org.slug,
        org_type=org.org_type,
        region_code=org.region_code,
        is_active=org.is_active,
    )


def update_organization(
    session: Session,
    *,
    actor: User,
    org_id: uuid.UUID,
    payload: OrganizationUpdateRequest,
    ip_address: str | None = None,
) -> OrganizationSummary:
    org = session.get(Organization, org_id)
    if org is None:
        raise AppError(
            code="ORGANIZATION_NOT_FOUND",
            message="Organization was not found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    if not is_global_admin_actor(actor) and not (
        org.id == actor.organization_id
        or (
            actor.assigned_region_code is not None and org.region_code == actor.assigned_region_code
        )
    ):
        raise AppError(
            code="ORGANIZATION_SCOPE_DENIED",
            message=(
                "Government administrators may manage only organizations within "
                "their assigned scope."
            ),
            status_code=status.HTTP_403_FORBIDDEN,
        )
    if (
        "region_code" in payload.model_fields_set
        and not is_global_admin_actor(actor)
        and payload.region_code != actor.assigned_region_code
    ):
        raise AppError(
            code="ORGANIZATION_SCOPE_DENIED",
            message=(
                "Government administrators cannot move an organization outside "
                "their assigned region."
            ),
            status_code=status.HTTP_403_FORBIDDEN,
        )
    changes: dict[str, Any] = {}
    if payload.name is not None:
        org.name = payload.name.strip()
        changes["name"] = org.name
    if payload.org_type is not None:
        org.org_type = payload.org_type
        changes["org_type"] = org.org_type
    if "region_code" in payload.model_fields_set:
        org.region_code = payload.region_code.strip() if payload.region_code else None
        changes["region_code"] = org.region_code
    if payload.is_active is not None:
        org.is_active = payload.is_active
        changes["is_active"] = org.is_active

    if changes:
        record_audit_log(
            session,
            actor_user_id=actor.id,
            action="organization.updated",
            resource_type="organization",
            resource_id=str(org.id),
            details=changes,
            ip_address=ip_address,
        )
        session.commit()
        session.refresh(org)

    return OrganizationSummary(
        id=org.id,
        name=org.name,
        slug=org.slug,
        org_type=org.org_type,
        region_code=org.region_code,
        is_active=org.is_active,
    )


def list_audit_logs(
    session: Session,
    *,
    actor: User,
    page: int,
    page_size: int,
) -> PaginatedAuditLogsResponse:
    total_stmt = select(func.count()).select_from(AuditLog)
    if not is_global_admin_actor(actor):
        total_stmt = total_stmt.join(User, AuditLog.actor_user_id == User.id)
        if actor.organization_id is not None:
            total_stmt = total_stmt.where(User.organization_id == actor.organization_id)
        elif actor.assigned_region_code:
            total_stmt = total_stmt.where(User.assigned_region_code == actor.assigned_region_code)
        else:
            total_stmt = total_stmt.where(User.id == actor.id)
    total = session.scalar(total_stmt) or 0
    offset = (page - 1) * page_size
    stmt = (
        select(AuditLog, User.email)
        .outerjoin(User, AuditLog.actor_user_id == User.id)
        .order_by(AuditLog.created_at.desc())
    )
    if not is_global_admin_actor(actor):
        if actor.organization_id is not None:
            stmt = stmt.where(User.organization_id == actor.organization_id)
        elif actor.assigned_region_code:
            stmt = stmt.where(User.assigned_region_code == actor.assigned_region_code)
        else:
            stmt = stmt.where(User.id == actor.id)
    rows = session.execute(stmt.offset(offset).limit(page_size)).all()
    items = [
        AuditLogItem(
            id=log.id,
            actor_user_id=log.actor_user_id,
            actor_email=actor_email,
            action=log.action,
            resource_type=log.resource_type,
            resource_id=log.resource_id,
            details=log.details,
            ip_address=log.ip_address,
            created_at=log.created_at,
        )
        for log, actor_email in rows
    ]
    return PaginatedAuditLogsResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        has_next=(offset + len(items)) < total,
    )
