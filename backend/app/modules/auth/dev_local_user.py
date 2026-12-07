"""Operator CLI to provision or reset persistent local-dev accounts without exposing secrets.

Usage:
  # 1. Provision an unprivileged local user, then promote Platform Owner via bootstrap CLI:
  .venv/Scripts/python.exe -m app.modules.auth.dev_local_user provision \
      --email owner@gramlens.local --full-name "GramLens Platform Owner" --no-org --role viewer
  .venv/Scripts/python.exe -m app.modules.auth.bootstrap --email owner@gramlens.local

  # 2. Provision dedicated Khordha pilot read-only demo account:
  .venv/Scripts/python.exe -m app.modules.auth.dev_local_user provision \
      --email demo@gramlens.local --full-name "GramLens Public Demo" \
      --org-slug khordha-development-pilot-org --org-name "Khordha Development Pilot Org" \
      --role public_demo
"""

import argparse
import getpass
import secrets
import sys
import uuid
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_session_factory
from app.models.accessibility import DevLocalIdentity
from app.models.auth import Organization, Role, User, UserRole
from app.modules.auth.dev_local_oidc import hash_password_scrypt
from app.modules.auth.provision_public_demo import provision_public_demo
from app.modules.auth.service import record_audit_log

BACKEND_DIR = Path(__file__).resolve().parents[3]
LOCAL_OWNER_CRED_FILE = BACKEND_DIR / ".dev_owner_credentials.local.txt"
LOCAL_DEMO_CRED_FILE = BACKEND_DIR / ".dev_demo_credentials.local.txt"


def _credential_file_for_role(role_name: str) -> Path:
    if role_name == "public_demo":
        return LOCAL_DEMO_CRED_FILE
    return LOCAL_OWNER_CRED_FILE


def _read_prompted_password() -> str:
    pw1 = getpass.getpass("Enter password (min 12 chars): ")
    pw2 = getpass.getpass("Confirm password: ")
    if pw1 != pw2:
        raise RuntimeError("Passwords do not match.")
    if len(pw1) < 12:
        raise RuntimeError("Password must be at least 12 characters.")
    return pw1


def provision_dev_account(
    session: Session,
    *,
    email: str,
    full_name: str,
    org_slug: str | None,
    org_name: str,
    role_name: str,
    password: str | None = None,
) -> tuple[str, Path]:
    """Create or update a persistent dev org, local OIDC credential, and RBAC user."""
    settings = get_settings()
    if settings.app_env != "development":
        raise RuntimeError("dev_local_user CLI may only execute when APP_ENV=development.")
    if role_name == "super_admin":
        raise RuntimeError(
            "Direct super_admin assignment is disallowed here. Provision as '--role viewer' "
            "and promote exclusively via `python -m app.modules.auth.bootstrap --email <email>`."
        )

    normalized_email = email.strip().lower()
    raw_password = password if password is not None else secrets.token_urlsafe(18)
    salt, pwd_hash = hash_password_scrypt(raw_password)

    identity = session.scalar(
        select(DevLocalIdentity).where(func.lower(DevLocalIdentity.email) == normalized_email)
    )
    if identity is None:
        identity = DevLocalIdentity(
            email=normalized_email,
            full_name=full_name.strip(),
            supabase_sub=str(uuid.uuid4()),
            password_salt=salt,
            password_hash=pwd_hash,
            is_active=True,
        )
        session.add(identity)
    else:
        identity.full_name = full_name.strip()
        identity.password_salt = salt
        identity.password_hash = pwd_hash
        identity.is_active = True
    session.flush()

    org = None
    if org_slug:
        org = session.scalar(select(Organization).where(Organization.slug == org_slug))
        if org is None:
            org = Organization(
                name=org_name,
                slug=org_slug,
                org_type="district_office",
                region_code="386",
                is_active=True,
            )
            session.add(org)
            session.flush()

    role = session.scalar(select(Role).where(Role.name == role_name))
    if role is None:
        raise RuntimeError(f"Role '{role_name}' not found. Run Alembic migrations first.")

    user = session.scalar(select(User).where(User.supabase_user_id == identity.supabase_sub))
    if user is None:
        user = session.scalar(select(User).where(func.lower(User.email) == normalized_email))
    if user is None:
        user = User(
            supabase_user_id=identity.supabase_sub,
            organization_id=org.id if org else None,
            email=normalized_email,
            full_name=full_name.strip(),
            designation=(
                "Public Pilot Demo (Read-Only)"
                if role_name == "public_demo"
                else "Local Dev Account"
            ),
            account_status="active",
        )
        session.add(user)
        session.flush()
    else:
        user.supabase_user_id = identity.supabase_sub
        user.organization_id = org.id if org else None
        user.full_name = full_name.strip()
        user.account_status = "active"

    if role_name == "public_demo":
        session.commit()
        user = provision_public_demo(session, email=normalized_email)
    else:
        existing_ur = session.scalar(
            select(UserRole).where(UserRole.user_id == user.id, UserRole.role_id == role.id)
        )
        if existing_ur is None:
            session.add(UserRole(user_id=user.id, role_id=role.id, assigned_by=None))

    record_audit_log(
        session,
        actor_user_id=user.id,
        action="system.dev_account_provisioned",
        resource_type="user",
        resource_id=str(user.id),
        details={
            "email": normalized_email,
            "organization_slug": org.slug if org else None,
            "role": role.name,
        },
    )
    session.commit()

    cred_path = _credential_file_for_role(role_name)
    cred_path.write_text(
        (
            "# GramLens Local Development Credentials (gitignored — do not commit)\n"
            f"LOGIN_URL=http://127.0.0.1:5173/login\n"
            f"EMAIL={normalized_email}\n"
            f"PASSWORD={raw_password}\n"
            f"ORGANIZATION={(f'{org.name} ({org.slug})') if org else 'None (Platform Scope)'}\n"
            f"ROLE={role.name}\n"
        ),
        encoding="utf-8",
    )
    return normalized_email, cred_path


def reset_dev_password(
    session: Session, *, email: str, password: str | None = None
) -> tuple[str, Path]:
    """Rotate password for an existing local dev identity without changing roles."""
    settings = get_settings()
    if settings.app_env != "development":
        raise RuntimeError("dev_local_user CLI may only execute when APP_ENV=development.")

    normalized_email = email.strip().lower()
    identity = session.scalar(
        select(DevLocalIdentity).where(func.lower(DevLocalIdentity.email) == normalized_email)
    )
    if identity is None:
        raise RuntimeError(f"No dev local identity found for '{normalized_email}'.")

    raw_password = password if password is not None else secrets.token_urlsafe(18)
    salt, pwd_hash = hash_password_scrypt(raw_password)
    identity.password_salt = salt
    identity.password_hash = pwd_hash
    session.commit()

    user = session.scalar(select(User).where(func.lower(User.email) == normalized_email))
    role_names = [ur.role.name for ur in (user.user_roles if user else [])]
    cred_path = (
        LOCAL_DEMO_CRED_FILE if role_names == ["public_demo"] else LOCAL_OWNER_CRED_FILE
    )
    cred_path.write_text(
        (
            "# GramLens Local Development Credentials (gitignored — do not commit)\n"
            f"LOGIN_URL=http://127.0.0.1:5173/login\n"
            f"EMAIL={normalized_email}\n"
            f"PASSWORD={raw_password}\n"
            f"ROLE={','.join(role_names) if role_names else 'viewer'}\n"
        ),
        encoding="utf-8",
    )
    return normalized_email, cred_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Manage GramLens local development accounts.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_prov = sub.add_parser("provision", help="Create or update persistent dev user & org")
    p_prov.add_argument("--email", required=True)
    p_prov.add_argument("--full-name", default="GramLens Local User")
    p_prov.add_argument("--org-slug", default="khordha-development-pilot-org")
    p_prov.add_argument("--org-name", default="Khordha Development Pilot Org")
    p_prov.add_argument("--no-org", action="store_true", help="Do not bind user to an organization")
    p_prov.add_argument(
        "--role",
        default="viewer",
        choices=["viewer", "district_planner", "state_admin", "public_demo"],
    )
    p_prov.add_argument(
        "--prompt-password",
        action="store_true",
        help="Interactively set password instead of generating a random one",
    )

    p_rst = sub.add_parser("reset-password", help="Rotate password for existing dev user")
    p_rst.add_argument("--email", required=True)
    p_rst.add_argument(
        "--prompt-password",
        action="store_true",
        help="Interactively set password instead of generating a random one",
    )

    args = parser.parse_args(argv)
    session = get_session_factory()()
    try:
        chosen_pw = _read_prompted_password() if args.prompt_password else None
        if args.cmd == "provision":
            email_out, cred_path = provision_dev_account(
                session,
                email=args.email,
                full_name=args.full_name,
                org_slug=None if args.no_org else args.org_slug,
                org_name=args.org_name,
                role_name=args.role,
                password=chosen_pw,
            )
            print(
                f"Provisioned persistent dev account '{email_out}'. "
                f"Credentials written securely to {cred_path.name} (gitignored)."
            )
        else:
            email_out, cred_path = reset_dev_password(
                session, email=args.email, password=chosen_pw
            )
            print(
                f"Rotated password for '{email_out}'. "
                f"Updated {cred_path.name} (gitignored)."
            )
        return 0
    except RuntimeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    finally:
        session.close()


if __name__ == "__main__":
    raise SystemExit(main())
