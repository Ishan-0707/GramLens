"""CLI provisioning for the restricted public demo identity.

This script assigns the public_demo role to an existing Supabase-authenticated
application user. It never creates credentials in Supabase or exposes passwords.
Run only by an operator with direct database access.
"""

import argparse
import sys

from sqlalchemy import delete, func, select

from app.db.session import get_session_factory
from app.models.auth import Role, User, UserRole
from app.modules.auth.service import has_role, record_audit_log


def provision_public_demo(session, *, email: str) -> User:
    normalized = email.strip().lower()
    user = session.scalar(select(User).where(func.lower(User.email) == normalized))
    if user is None:
        raise RuntimeError(
            "The demo identity must authenticate through Supabase at least once "
            "before this CLI assigns the public_demo role."
        )
    if user.account_status != "active":
        raise RuntimeError("Cannot provision an inactive account as the public demo identity.")
    if has_role(user, "super_admin"):
        raise RuntimeError("The Platform Owner identity cannot be used for the public demo.")
    role = session.scalar(select(Role).where(Role.name == "public_demo"))
    if role is None:
        raise RuntimeError("public_demo role is missing. Run Alembic migration 0009 first.")

    assigned_roles = [assignment.role.name for assignment in user.user_roles]
    if assigned_roles != ["public_demo"]:
        session.execute(delete(UserRole).where(UserRole.user_id == user.id))
        session.add(UserRole(user_id=user.id, role_id=role.id, assigned_by=None))
        record_audit_log(
            session,
            actor_user_id=None,
            action="system.public_demo_provisioned",
            resource_type="user",
            resource_id=str(user.id),
            details={
                "target_email": user.email,
                "target_user_id": str(user.id),
                "previous_roles": sorted(assigned_roles),
                "provisioning_method": "operator_cli",
            },
        )
        session.commit()
    return user


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Provision a read-only public demo identity.")
    parser.add_argument("--email", required=True, help="Verified Supabase demo account email")
    args = parser.parse_args(argv)

    session = get_session_factory()()
    try:
        user = provision_public_demo(session, email=args.email)
        print(f"Provisioned public_demo role for {user.email}")
        return 0
    except RuntimeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    finally:
        session.close()


if __name__ == "__main__":
    raise SystemExit(main())
