"""Ephemeral local Supabase Auth + JWKS mock server strictly for Playwright E2E tests.

Uses real RSA keys and FastAPI's HTTP JWKS verifier plus PostgreSQL RBAC/PostGIS
without introducing any authentication bypass into application source code.
"""

import json
import signal
import sys
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from sqlalchemy import delete, or_, select

# Allow importing GramLens backend models/session
BACKEND_DIR = Path(__file__).resolve().parents[2] / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from app.db.session import get_session_factory  # noqa: E402
from app.models.accessibility import AccessibilityAnalysisRun, RoadNetworkDataset  # noqa: E402
from app.models.gaps import GapAnalysisRun  # noqa: E402
from app.models.recommendations import (  # noqa: E402
    DevelopmentBudgetPlan,
    ImpactSimulationScenario,
    RecommendationRun,
)
from app.models.assessment import (  # noqa: E402
    AssessmentMetricCalculation,
    AssessmentRun,
    FacilityAssessment,
    PopulationObservation,
    RegionalProfileSnapshot,
    VillageProfileSnapshot,
)
from app.models.auth import AuditLog, Organization, Role, User, UserRole  # noqa: E402
from app.models.geo import (  # noqa: E402
    GeographicEntity,
    GeoIngestionBatch,
    GeoIngestionRejection,
)
from app.models.infrastructure import (  # noqa: E402
    Facility,
    FacilityCapacityMetric,
    FacilityHistory,
    FacilityProvenanceRecord,
    FacilityServiceCoverage,
    InfraIngestionBatch,
    InfraIngestionRejection,
)

ISSUER = "http://127.0.0.1:5179/auth/v1"
PRIVATE_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PUBLIC_JWK = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(PRIVATE_KEY.public_key()))
PUBLIC_JWK["kid"] = "e2e-rsa-key"
PUBLIC_JWK["use"] = "sig"
PUBLIC_JWK["alg"] = "RS256"

VIEWER_SUB = f"e2e-viewer-{uuid.uuid4()}"
VIEWER_EMAIL = "viewer@e2e.gramlens.test"
PLANNER_SUB = f"e2e-planner-{uuid.uuid4()}"
PLANNER_EMAIL = "planner@e2e.gramlens.test"
CHECKER_SUB = f"e2e-checker-{uuid.uuid4()}"
CHECKER_EMAIL = "checker@e2e.gramlens.test"
DEMO_SUB = f"e2e-demo-{uuid.uuid4()}"
DEMO_EMAIL = "demo@e2e.gramlens.test"
OWNER_SUB = f"e2e-owner-{uuid.uuid4()}"
OWNER_EMAIL = "owner@e2e.gramlens.test"
E2E_ORG_SLUG = f"e2e-geo-{uuid.uuid4().hex[:8]}"


def cleanup_e2e_data(org_ids: list[uuid.UUID] | uuid.UUID, user_ids: list[uuid.UUID]) -> None:
    """Idempotently remove ONLY confirmed E2E test org/user records in FK dependency order."""
    target_orgs = [org_ids] if isinstance(org_ids, uuid.UUID) else list(org_ids)
    session = get_session_factory()()
    try:
        # Remove Phase 9, Phase 8, Phase 7 & Phase 6 runs & road datasets scoped strictly to E2E test orgs
        if target_orgs:
            session.execute(
                delete(DevelopmentBudgetPlan).where(
                    DevelopmentBudgetPlan.organization_id.in_(target_orgs)
                )
            )
            session.execute(
                delete(ImpactSimulationScenario).where(
                    ImpactSimulationScenario.organization_id.in_(target_orgs)
                )
            )
            session.execute(
                delete(RecommendationRun).where(
                    RecommendationRun.organization_id.in_(target_orgs)
                )
            )
            session.execute(
                delete(GapAnalysisRun).where(GapAnalysisRun.organization_id.in_(target_orgs))
            )
            session.execute(
                delete(AccessibilityAnalysisRun).where(
                    AccessibilityAnalysisRun.organization_id.in_(target_orgs)
                )
            )
            session.execute(
                delete(RoadNetworkDataset).where(
                    RoadNetworkDataset.organization_id.in_(target_orgs)
                )
            )
        # Remove Phase 5 assessment, population & snapshot rows before Facility / GeographicEntity
        geo_ids = (
            list(
                session.scalars(
                    select(GeographicEntity.id).where(
                        GeographicEntity.organization_id.in_(target_orgs)
                    )
                ).all()
            )
            if target_orgs
            else []
        )
        if geo_ids:
            session.execute(
                delete(RegionalProfileSnapshot).where(
                    RegionalProfileSnapshot.geographic_entity_id.in_(geo_ids)
                )
            )
            session.execute(
                delete(VillageProfileSnapshot).where(
                    VillageProfileSnapshot.geographic_entity_id.in_(geo_ids)
                )
            )
            session.execute(
                delete(AssessmentMetricCalculation).where(
                    AssessmentMetricCalculation.geographic_entity_id.in_(geo_ids)
                )
            )
            session.execute(
                delete(FacilityAssessment).where(
                    FacilityAssessment.geographic_entity_id.in_(geo_ids)
                )
            )
            session.execute(
                delete(PopulationObservation).where(
                    PopulationObservation.geographic_entity_id.in_(geo_ids)
                )
            )
        if target_orgs or user_ids:
            run_conds = []
            if target_orgs:
                run_conds.append(AssessmentRun.organization_id.in_(target_orgs))
            if user_ids:
                run_conds.append(AssessmentRun.triggered_by.in_(user_ids))
            session.execute(delete(AssessmentRun).where(or_(*run_conds)))

        fac_conds = []
        if target_orgs:
            fac_conds.append(Facility.organization_id.in_(target_orgs))
        if user_ids:
            fac_conds.append(Facility.created_by.in_(user_ids))
        fac_ids = (
            list(session.scalars(select(Facility.id).where(or_(*fac_conds))).all())
            if fac_conds
            else []
        )
        if fac_ids:
            session.execute(
                delete(FacilityHistory).where(FacilityHistory.facility_id.in_(fac_ids))
            )
            session.execute(
                delete(FacilityProvenanceRecord).where(
                    FacilityProvenanceRecord.facility_id.in_(fac_ids)
                )
            )
            session.execute(
                delete(FacilityCapacityMetric).where(
                    FacilityCapacityMetric.facility_id.in_(fac_ids)
                )
            )
            session.execute(
                delete(FacilityServiceCoverage).where(
                    FacilityServiceCoverage.facility_id.in_(fac_ids)
                )
            )
            session.execute(delete(Facility).where(Facility.id.in_(fac_ids)))

        infra_batch_conds = []
        if target_orgs:
            infra_batch_conds.append(InfraIngestionBatch.organization_id.in_(target_orgs))
        if user_ids:
            infra_batch_conds.append(InfraIngestionBatch.uploaded_by_user_id.in_(user_ids))
        infra_batch_ids = (
            list(
                session.scalars(
                    select(InfraIngestionBatch.id).where(or_(*infra_batch_conds))
                ).all()
            )
            if infra_batch_conds
            else []
        )
        if infra_batch_ids:
            session.execute(
                delete(InfraIngestionRejection).where(
                    InfraIngestionRejection.batch_id.in_(infra_batch_ids)
                )
            )
            session.execute(
                delete(InfraIngestionBatch).where(InfraIngestionBatch.id.in_(infra_batch_ids))
            )

        if target_orgs:
            entities = session.scalars(
                select(GeographicEntity)
                .where(GeographicEntity.organization_id.in_(target_orgs))
                .order_by(GeographicEntity.hierarchy_depth.desc())
            ).all()
            for ent in entities:
                session.delete(ent)
            session.flush()

        geo_batch_conds = []
        if target_orgs:
            geo_batch_conds.append(GeoIngestionBatch.organization_id.in_(target_orgs))
        if user_ids:
            geo_batch_conds.append(GeoIngestionBatch.uploaded_by_user_id.in_(user_ids))
        geo_batch_ids = (
            list(
                session.scalars(select(GeoIngestionBatch.id).where(or_(*geo_batch_conds))).all()
            )
            if geo_batch_conds
            else []
        )
        if geo_batch_ids:
            session.execute(
                delete(GeoIngestionRejection).where(
                    GeoIngestionRejection.batch_id.in_(geo_batch_ids)
                )
            )
            session.execute(
                delete(GeoIngestionBatch).where(GeoIngestionBatch.id.in_(geo_batch_ids))
            )

        if user_ids:
            session.execute(delete(AuditLog).where(AuditLog.actor_user_id.in_(user_ids)))
            session.execute(
                delete(UserRole).where(
                    or_(UserRole.user_id.in_(user_ids), UserRole.assigned_by.in_(user_ids))
                )
            )
            session.execute(delete(User).where(User.id.in_(user_ids)))

        if target_orgs:
            session.execute(delete(Organization).where(Organization.id.in_(target_orgs)))

        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def _cleanup_stale_e2e_records() -> None:
    """Clean any orphaned E2E test records left by interrupted runs before seeding."""
    session = get_session_factory()()
    try:
        stale_users = list(
            session.scalars(
                select(User).where(
                    User.email.in_(
                        [VIEWER_EMAIL, PLANNER_EMAIL, CHECKER_EMAIL, DEMO_EMAIL, OWNER_EMAIL]
                    )
                )
            ).all()
        )
        stale_orgs = list(
            session.scalars(
                select(Organization).where(Organization.slug.like("e2e-geo-%"))
            ).all()
        )
        org_ids = {o.id for o in stale_orgs}
        for u in stale_users:
            if u.organization_id is not None:
                org_ids.add(u.organization_id)
        user_ids = [u.id for u in stale_users]
    finally:
        session.close()

    if org_ids or user_ids:
        cleanup_e2e_data(list(org_ids), user_ids)


def seed_e2e_users() -> tuple[uuid.UUID, list[uuid.UUID]]:
    _cleanup_stale_e2e_records()
    session = get_session_factory()()
    try:
        org = Organization(
            name="E2E Geo District Office",
            slug=E2E_ORG_SLUG,
            org_type="district_office",
        )
        session.add(org)
        session.flush()

        viewer_role = session.scalar(select(Role).where(Role.name == "viewer"))
        planner_role = session.scalar(select(Role).where(Role.name == "district_planner"))
        checker_role = session.scalar(select(Role).where(Role.name == "state_admin"))
        demo_role = session.scalar(select(Role).where(Role.name == "public_demo"))
        owner_role = session.scalar(select(Role).where(Role.name == "super_admin"))
        assert (
            viewer_role is not None
            and planner_role is not None
            and checker_role is not None
            and demo_role is not None
            and owner_role is not None
        )

        u_viewer = User(
            supabase_user_id=VIEWER_SUB,
            email=VIEWER_EMAIL,
            full_name="E2E Viewer",
            organization_id=org.id,
            account_status="active",
        )
        u_planner = User(
            supabase_user_id=PLANNER_SUB,
            email=PLANNER_EMAIL,
            full_name="E2E District Planner",
            organization_id=org.id,
            account_status="active",
        )
        u_checker = User(
            supabase_user_id=CHECKER_SUB,
            email=CHECKER_EMAIL,
            full_name="E2E State Checker",
            organization_id=org.id,
            account_status="active",
        )
        u_demo = User(
            supabase_user_id=DEMO_SUB,
            email=DEMO_EMAIL,
            full_name="E2E Public Demo",
            organization_id=org.id,
            account_status="active",
        )
        u_owner = User(
            supabase_user_id=OWNER_SUB,
            email=OWNER_EMAIL,
            full_name="E2E Platform Owner",
            organization_id=None,
            account_status="active",
        )
        session.add_all([u_viewer, u_planner, u_checker, u_demo, u_owner])
        session.flush()

        session.add_all(
            [
                UserRole(user_id=u_viewer.id, role_id=viewer_role.id),
                UserRole(user_id=u_planner.id, role_id=planner_role.id),
                UserRole(user_id=u_checker.id, role_id=checker_role.id),
                UserRole(user_id=u_demo.id, role_id=demo_role.id),
                UserRole(user_id=u_owner.id, role_id=owner_role.id),
            ]
        )
        session.commit()
        return org.id, [u_viewer.id, u_planner.id, u_checker.id, u_demo.id, u_owner.id]
    finally:
        session.close()


def issue_token(email: str, password: str = "") -> tuple[str, str, str]:
    normalized = email.strip().lower()
    mapping = {
        PLANNER_EMAIL: (PLANNER_SUB, PLANNER_EMAIL),
        CHECKER_EMAIL: (CHECKER_SUB, CHECKER_EMAIL),
        DEMO_EMAIL: (DEMO_SUB, DEMO_EMAIL),
        OWNER_EMAIL: (OWNER_SUB, OWNER_EMAIL),
        VIEWER_EMAIL: (VIEWER_SUB, VIEWER_EMAIL),
    }
    sub, used_email = mapping.get(normalized, (VIEWER_SUB, VIEWER_EMAIL))
    now = int(time.time())
    claims = {
        "sub": sub,
        "email": used_email,
        "iss": ISSUER,
        "aud": "authenticated",
        "iat": now - 5,
        "exp": now + 3600,
        "role": "authenticated",
        "user_metadata": {"full_name": "E2E User"},
    }
    if used_email == OWNER_EMAIL and password != "no-mfa":
        claims["aal"] = "aal2"
    token = jwt.encode(
        claims,
        PRIVATE_KEY,
        algorithm="RS256",
        headers={"kid": "e2e-rsa-key"},
    )
    return token, sub, used_email


class MockSupabaseHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:  # noqa: A002
        return

    def _send_cors(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, PATCH, DELETE, OPTIONS")

    def _send_json(self, code: int, payload: dict) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self._send_cors()
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self._send_cors()
        self.end_headers()

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/auth/v1/.well-known/jwks.json":
            self._send_json(200, {"keys": [PUBLIC_JWK]})
            return
        if path == "/auth/v1/user":
            auth_header = self.headers.get("Authorization", "")
            token = auth_header.replace("Bearer ", "").strip()
            try:
                decoded = jwt.decode(
                    token,
                    PRIVATE_KEY.public_key(),
                    algorithms=["RS256"],
                    audience="authenticated",
                    issuer=ISSUER,
                )
                self._send_json(
                    200,
                    {
                        "id": decoded["sub"],
                        "aud": "authenticated",
                        "role": "authenticated",
                        "email": decoded["email"],
                        "user_metadata": decoded.get("user_metadata", {}),
                    },
                )
            except Exception:
                self._send_json(401, {"error": "invalid_token"})
            return
        self._send_json(404, {"error": "not_found"})

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length) if length > 0 else b"{}"
        try:
            body = json.loads(raw.decode("utf-8"))
        except Exception:
            body = {}

        if path == "/auth/v1/token":
            email = str(body.get("email") or VIEWER_EMAIL)
            password = str(body.get("password") or "")
            token, sub, used_email = issue_token(email, password)
            self._send_json(
                200,
                {
                    "access_token": token,
                    "token_type": "bearer",
                    "expires_in": 3600,
                    "expires_at": int(time.time()) + 3600,
                    "refresh_token": f"refresh-{sub}",
                    "user": {
                        "id": sub,
                        "aud": "authenticated",
                        "role": "authenticated",
                        "email": used_email,
                        "user_metadata": {"full_name": "E2E User"},
                    },
                },
            )
            return
        if path == "/auth/v1/logout":
            self.send_response(204)
            self._send_cors()
            self.end_headers()
            return
        if path == "/e2e/cleanup":
            cleanup_e2e_data(STATE["org_id"], STATE["user_ids"])
            STATE["cleaned"] = True
            self._send_json(200, {"cleaned": True})
            return
        self._send_json(404, {"error": "not_found"})


STATE: dict = {"org_id": None, "user_ids": [], "cleaned": False}


def main() -> None:
    org_id, user_ids = seed_e2e_users()
    STATE["org_id"] = org_id
    STATE["user_ids"] = user_ids
    server = ThreadingHTTPServer(("127.0.0.1", 5179), MockSupabaseHandler)

    def _shutdown(*_args):
        server.shutdown()

    signal.signal(signal.SIGTERM, _shutdown)
    signal.signal(signal.SIGINT, _shutdown)
    print(f"E2E Mock Supabase + JWKS ready on {ISSUER}", flush=True)
    try:
        server.serve_forever()
    finally:
        if not STATE.get("cleaned"):
            cleanup_e2e_data(org_id, user_ids)


if __name__ == "__main__":
    main()
