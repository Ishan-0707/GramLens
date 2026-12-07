"""CLI-only single-use super-admin bootstrap utility.

Never exposed as an HTTP route. Run only by an operator with direct server/DB access:
    .venv/Scripts/python.exe -m app.modules.auth.bootstrap --email admin@example.org
"""

import argparse
import sys

from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from app.db.session import get_session_factory
from app.models.auth import Role, User, UserRole
from app.modules.auth.service import has_role, record_audit_log


def bootstrap_super_admin(
    session: Session,
    *,
    email: str,
    allow_additional: bool = False,
) -> User:
    """Promote an existing Supabase-authenticated user to super_admin safely.

    Blocks repeated bootstrap execution once a super_admin already exists unless
    explicitly overridden via CLI flag by the infrastructure operator.
    """
    super_role = session.scalar(select(Role).where(Role.name == "super_admin"))
    if super_role is None:
        raise RuntimeError("RBAC role 'super_admin' is not seeded. Run Alembic migrations first.")

    normalized_email = email.strip().lower()
    user = session.scalar(select(User).where(func.lower(User.email) == normalized_email))
    if user is None:
        raise RuntimeError(
            "No application user found for the requested email. "
            "The owner must first authenticate through Supabase Auth."
        )
    if user.account_status != "active":
        raise RuntimeError("Cannot bootstrap a suspended or disabled user as Platform Owner.")
    if has_role(user, "public_demo"):
        raise RuntimeError("The public demo identity cannot be promoted to Platform Owner.")
    if has_role(user, "super_admin"):
        return user

    # Serialize first-owner creation so concurrent operator runs cannot both pass the count.
    session.execute(text("SELECT pg_advisory_xact_lock(7410912, 10)"))
    existing_super_count = int(
        session.scalar(
            select(func.count()).select_from(UserRole).where(UserRole.role_id == super_role.id)
        )
        or 0
    )
    if existing_super_count > 0 and not allow_additional:
        raise RuntimeError(
            "A super_admin already exists; bootstrap refused to prevent privilege escalation. "
            "Use the authenticated admin workspace or pass --allow-additional from operator CLI."
        )

    session.execute(delete(UserRole).where(UserRole.user_id == user.id))
    session.add(UserRole(user_id=user.id, role_id=super_role.id, assigned_by=None))
    record_audit_log(
        session,
        actor_user_id=None,
        action="system.super_admin_bootstrapped",
        resource_type="user",
        resource_id=str(user.id),
        details={
            "target_email": user.email,
            "target_user_id": str(user.id),
            "allow_additional": allow_additional,
            "provisioning_method": "operator_cli",
        },
    )
    session.commit()
    return user


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Bootstrap first GramLens super_admin user.")
    parser.add_argument("--email", required=True, help="Verified Supabase Auth user email")
    parser.add_argument(
        "--allow-additional",
        action="store_true",
        help="Explicitly allow promoting an additional super_admin via CLI",
    )
    args = parser.parse_args(argv)

    session = get_session_factory()()
    try:
        user = bootstrap_super_admin(
            session,
            email=args.email,
            allow_additional=args.allow_additional,
        )
        print(f"Bootstrapped super_admin for {user.email} (id={user.id})")
        return 0
    except RuntimeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    finally:
        session.close()


if __name__ == "__main__":
    raise SystemExit(main())
