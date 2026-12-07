"""Integration tests for Phase 4 taxonomy, facilities, provenance, ingestion & RBAC."""

import io
import json
import os
import time
import uuid
from pathlib import Path

import httpx
import jwt
import pytest
from fastapi import status
from fastapi.testclient import TestClient
from openpyxl import Workbook
from sqlalchemy import delete, select

from app.core.config import Settings
from app.db.session import get_session_factory
from app.main import create_app
from app.models.auth import AuditLog, Organization, Role, User, UserRole
from app.models.geo import GeographicEntity, GeoIngestionBatch
from app.models.infrastructure import (
    Facility,
    InfraIngestionBatch,
    InfrastructureCategory,
)
from app.modules.auth.dependencies import get_jwks_cache
from app.modules.auth.jwks import SupabaseJWKSCache
from tests.database_url import get_test_database_url
from tests.test_auth_and_admin_api import _build_test_jwks_pair

GEO_FIXTURE = Path(__file__).parent / "fixtures" / "synthetic_hierarchy.geojson"


@pytest.fixture
def phase4_env():
    if os.getenv("RUN_DB_INTEGRATION", "1") != "1":
        pytest.skip("DB integration disabled")

    private_key, public_jwk = _build_test_jwks_pair()
    cache = SupabaseJWKSCache(
        jwks_url="https://phase4-test.supabase.co/auth/v1/.well-known/jwks.json",
        http_client=httpx.Client(
            transport=httpx.MockTransport(
                lambda _: httpx.Response(200, json={"keys": [public_jwk]})
            )
        ),
    )
    settings = Settings(
        app_env="test",
        supabase_url="https://phase4-test.supabase.co",
        database_url=get_test_database_url(),
        auth_enabled=True,
    )
    app = create_app(settings_override=settings)
    app.dependency_overrides[get_jwks_cache] = lambda: cache

    created_subs: list[str] = []
    created_org_slugs: list[str] = []
    created_custom_cat_codes: list[str] = []

    def register_sub(prefix: str) -> str:
        sub = f"p4-sub-{prefix}-{uuid.uuid4()}"
        created_subs.append(sub)
        return sub

    def register_org_slug(prefix: str) -> str:
        slug = f"p4-{prefix}-{uuid.uuid4().hex[:8]}"
        created_org_slugs.append(slug)
        return slug

    with TestClient(app) as tc:
        yield tc, private_key, register_sub, register_org_slug, created_custom_cat_codes

    session = get_session_factory()()
    try:
        user_ids = session.scalars(
            select(User.id).where(User.supabase_user_id.in_(created_subs))
        ).all()
        org_ids = session.scalars(
            select(Organization.id).where(Organization.slug.in_(created_org_slugs))
        ).all()
        if org_ids:
            # Remove test facilities first before geographic_entities & organizations
            session.execute(delete(Facility).where(Facility.organization_id.in_(org_ids)))
            session.execute(
                delete(InfraIngestionBatch).where(InfraIngestionBatch.organization_id.in_(org_ids))
            )
            entities = session.scalars(
                select(GeographicEntity)
                .where(GeographicEntity.organization_id.in_(org_ids))
                .order_by(GeographicEntity.hierarchy_depth.desc())
            ).all()
            for ent in entities:
                session.delete(ent)
            session.flush()
            session.execute(
                delete(GeoIngestionBatch).where(GeoIngestionBatch.organization_id.in_(org_ids))
            )
        if created_custom_cat_codes:
            session.execute(
                delete(InfrastructureCategory).where(
                    InfrastructureCategory.code.in_(created_custom_cat_codes)
                )
            )
        if user_ids:
            session.execute(delete(AuditLog).where(AuditLog.actor_user_id.in_(user_ids)))
            session.execute(delete(User).where(User.id.in_(user_ids)))
        if org_ids:
            session.execute(delete(Organization).where(Organization.id.in_(org_ids)))
        session.commit()
    finally:
        session.close()


def _provision_role_user(
    client: TestClient,
    private_key,
    register_sub,
    prefix: str,
    role_name: str,
    org_id: uuid.UUID | None = None,
    assigned_region_code: str | None = None,
) -> tuple[str, uuid.UUID]:
    sub = register_sub(prefix)
    email = f"{prefix}-{uuid.uuid4().hex[:6]}@gramlens.test"
    now = int(time.time())
    token = jwt.encode(
        {
            "sub": sub,
            "email": email,
            "iss": "https://phase4-test.supabase.co/auth/v1",
            "aud": "authenticated",
            "iat": now - 10,
            "exp": now + 3600,
            "user_metadata": {"full_name": f"{prefix} User"},
        },
        private_key,
        algorithm="RS256",
        headers={"kid": "phase2-test-key"},
    )
    me_resp = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me_resp.status_code == status.HTTP_200_OK
    uid = uuid.UUID(me_resp.json()["id"])

    session = get_session_factory()()
    try:
        user = session.get(User, uid)
        assert user is not None
        if org_id is not None:
            user.organization_id = org_id
        if assigned_region_code is not None:
            user.assigned_region_code = assigned_region_code
        if role_name != "viewer":
            role = session.scalar(select(Role).where(Role.name == role_name))
            assert role is not None
            session.execute(delete(UserRole).where(UserRole.user_id == uid))
            session.add(UserRole(user_id=uid, role_id=role.id))
        session.commit()
    finally:
        session.close()
    return token, uid


def test_taxonomy_facility_lifecycle_verification_history_and_scope(phase4_env) -> None:
    tc, pk, register_sub, register_org_slug, created_cat_codes = phase4_env

    session = get_session_factory()()
    try:
        org_a = Organization(name="Org A Infra", slug=register_org_slug("org-a"))
        org_b = Organization(name="Org B Infra", slug=register_org_slug("org-b"))
        session.add_all([org_a, org_b])
        session.commit()
        org_a_id, org_b_id = org_a.id, org_b.id
    finally:
        session.close()

    viewer_token, _ = _provision_role_user(tc, pk, register_sub, "v-a", "viewer", org_a_id)
    surveyor_token, _ = _provision_role_user(
        tc, pk, register_sub, "s-a", "field_surveyor", org_a_id
    )
    planner_a_token, _ = _provision_role_user(
        tc, pk, register_sub, "p-a", "district_planner", org_a_id
    )
    planner_b_token, _ = _provision_role_user(
        tc, pk, register_sub, "p-b", "district_planner", org_b_id
    )
    admin_token, _ = _provision_role_user(tc, pk, register_sub, "sa", "state_admin", org_a_id)

    # Seed Phase 3 synthetic geography into Org A first
    geo_upload = tc.post(
        "/api/v1/geo/ingestion/upload",
        headers={"Authorization": f"Bearer {planner_a_token}"},
        files={"file": ("syn.geojson", GEO_FIXTURE.read_bytes(), "application/geo+json")},
        data={
            "data_source_code": "synthetic_test_fixture",
            "mode": "commit",
            "is_synthetic": "true",
        },
    )
    assert geo_upload.status_code == status.HTTP_201_CREATED

    village_resp = tc.get(
        "/api/v1/geo/entities?lgd_code=09010101",
        headers={"Authorization": f"Bearer {planner_a_token}"},
    )
    village_id = village_resp.json()["items"][0]["id"]

    block_resp = tc.get(
        "/api/v1/geo/entities?lgd_code=090101",
        headers={"Authorization": f"Bearer {planner_a_token}"},
    )
    block_id = block_resp.json()["items"][0]["id"]

    # 1. All 10 seeded taxonomy domains exist & state_admin can add a custom category/type
    tax_resp = tc.get(
        "/api/v1/infrastructure/taxonomy/categories",
        headers={"Authorization": f"Bearer {viewer_token}"},
    )
    assert tax_resp.status_code == status.HTTP_200_OK
    cats = tax_resp.json()
    assert len(cats) >= 10
    health_cat = next(c for c in cats if c["code"] == "healthcare")
    phc_type = next(t for t in health_cat["facility_types"] if t["code"] == "primary_health_centre")

    # Viewer cannot create category
    custom_code = f"custom_{uuid.uuid4().hex[:6]}"
    assert (
        tc.post(
            "/api/v1/infrastructure/taxonomy/categories",
            headers={"Authorization": f"Bearer {viewer_token}"},
            json={"code": custom_code, "name": "Custom Test Sector"},
        ).status_code
        == status.HTTP_403_FORBIDDEN
    )
    custom_cat = tc.post(
        "/api/v1/infrastructure/taxonomy/categories",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"code": custom_code, "name": "Custom Solar Cold Room Sector"},
    )
    assert custom_cat.status_code == status.HTTP_201_CREATED
    created_cat_codes.append(custom_code)

    # 2. Field surveyor submits a PHC facility with separated status, condition, capacity & coverage
    #    Viewer cannot create facilities (403)
    facility_payload = {
        "facility_name": "Synthetic Test PHC East",
        "geographic_entity_id": village_id,
        "category_id": health_cat["id"],
        "facility_type_id": phc_type["id"],
        "latitude": 20.03,
        "longitude": 78.03,
        "ownership_type": "government",
        "managing_authority": "Department of Health",
        "external_identifier": "SYN-HFR-1001",
        "operational_status": "partially_operational",
        "physical_condition": "poor",
        "attributes": {"abdm_hfr_id": "HFR-SYN-01", "emergency_24x7": False},
        "capacity_metrics": [
            {"metric_key": "beds", "numeric_value": 6, "unit": "beds"},
            {"metric_key": "doctors", "numeric_value": 1, "unit": "staff"},
        ],
        "service_coverage": {
            "households_served": 420,
            "population_served": 1950,
            "coverage_basis": "reported",
            "source_name": "Field Survey QA",
        },
        "provenance": {
            "source_type": "field_survey",
            "source_name": "Block Field Inspection Note",
            "epistemic_classification": "field_surveyed",
        },
        "is_synthetic": True,
    }
    assert (
        tc.post(
            "/api/v1/infrastructure/facilities",
            headers={"Authorization": f"Bearer {viewer_token}"},
            json=facility_payload,
        ).status_code
        == status.HTTP_403_FORBIDDEN
    )

    create_resp = tc.post(
        "/api/v1/infrastructure/facilities",
        headers={"Authorization": f"Bearer {surveyor_token}"},
        json=facility_payload,
    )
    assert create_resp.status_code == status.HTTP_201_CREATED
    fac = create_resp.json()
    fac_id = fac["id"]
    assert fac["operational_status"] == "partially_operational"
    assert fac["physical_condition"] == "poor"
    assert fac["verification_status"] == "pending_verification"
    assert len(fac["capacity_metrics"]) == 2
    assert len(fac["service_coverages"]) == 1
    assert len(fac["provenance_records"]) == 1

    # 3. Field surveyor CANNOT verify (403); Org B planner CANNOT see/mutate Org A facility (403)
    assert (
        tc.post(
            f"/api/v1/infrastructure/facilities/{fac_id}/verify",
            headers={"Authorization": f"Bearer {surveyor_token}"},
            json={"verification_status": "verified"},
        ).status_code
        == status.HTTP_403_FORBIDDEN
    )
    assert (
        tc.get(
            f"/api/v1/infrastructure/facilities/{fac_id}",
            headers={"Authorization": f"Bearer {planner_b_token}"},
        ).status_code
        == status.HTTP_403_FORBIDDEN
    )

    # 4. Geographic subtree restriction check: District 0901 vs non-existent region
    restricted_token, _ = _provision_role_user(
        tc,
        pk,
        register_sub,
        "reg-lock",
        "field_surveyor",
        org_a_id,
        assigned_region_code="9999999",
    )
    assert (
        tc.get(
            f"/api/v1/infrastructure/facilities/{fac_id}",
            headers={"Authorization": f"Bearer {restricted_token}"},
        ).status_code
        == status.HTTP_403_FORBIDDEN
    )

    # 5. Conflicting provenance source observation preserved cleanly instead of silently overwritten
    conflict_resp = tc.post(
        f"/api/v1/infrastructure/facilities/{fac_id}/provenance",
        headers={"Authorization": f"Bearer {planner_a_token}"},
        json={
            "source_type": "official_registry",
            "source_name": "District Health Registry Extract",
            "epistemic_classification": "official_unverified_recent",
            "observed_operational_status": "operational",
        },
    )
    assert conflict_resp.status_code == status.HTTP_201_CREATED
    assert conflict_resp.json()["has_conflicting_sources"] is True
    assert conflict_resp.json()["data_quality_status"] == "needs_review"

    # 6. Planner A verifies facility and resolves conflict + updates status/capacity
    verif_resp = tc.post(
        f"/api/v1/infrastructure/facilities/{fac_id}/verify",
        headers={"Authorization": f"Bearer {planner_a_token}"},
        json={
            "verification_status": "verified",
            "epistemic_classification": "official_verified",
            "apply_observed_status": "operational",
            "review_notes": "Confirmed staffing restored on re-inspection.",
        },
    )
    assert verif_resp.status_code == status.HTTP_200_OK
    assert verif_resp.json()["verification_status"] == "verified"
    assert verif_resp.json()["operational_status"] == "operational"
    # Condition was NOT auto-inferred from operational_status -> remains 'poor'
    assert verif_resp.json()["physical_condition"] == "poor"

    cond_upd = tc.patch(
        f"/api/v1/infrastructure/facilities/{fac_id}/condition",
        headers={"Authorization": f"Bearer {surveyor_token}"},
        json={"physical_condition": "fair", "condition_notes": "Roof waterproofing repaired"},
    )
    assert cond_upd.status_code == status.HTTP_200_OK
    assert cond_upd.json()["physical_condition"] == "fair"

    # History preserves all changes cleanly
    change_types = [h["change_type"] for h in cond_upd.json()["history"]]
    assert "created" in change_types
    assert "verification" in change_types
    assert "physical_condition" in change_types

    # Filtering & geo subtree lookup (querying block_id includes child village's facility!)
    dir_resp = tc.get(
        f"/api/v1/infrastructure/facilities?geographic_entity_id={block_id}&category_code=healthcare",
        headers={"Authorization": f"Bearer {viewer_token}"},
    )
    assert dir_resp.status_code == status.HTTP_200_OK
    assert dir_resp.json()["total"] == 1

    feat_resp = tc.get(
        "/api/v1/infrastructure/features?category_code=healthcare",
        headers={"Authorization": f"Bearer {viewer_token}"},
    )
    assert feat_resp.status_code == status.HTTP_200_OK
    assert len(feat_resp.json()["features"]) == 1

    sum_resp = tc.get(
        "/api/v1/infrastructure/summary",
        headers={"Authorization": f"Bearer {viewer_token}"},
    )
    assert sum_resp.status_code == status.HTTP_200_OK
    assert sum_resp.json()["total_facilities"] == 1
    assert sum_resp.json()["synthetic_facilities"] == 1


def test_csv_xlsx_geojson_ingestion_preview_commit_and_idempotency(phase4_env) -> None:
    tc, pk, register_sub, register_org_slug, _ = phase4_env

    session = get_session_factory()()
    try:
        org = Organization(name="Ingestion Org QA", slug=register_org_slug("ingest"))
        session.add(org)
        session.commit()
        org_id = org.id
    finally:
        session.close()

    surveyor_token, _ = _provision_role_user(tc, pk, register_sub, "surv", "field_surveyor", org_id)
    planner_token, _ = _provision_role_user(
        tc, pk, register_sub, "plan", "district_planner", org_id
    )

    geo_upload = tc.post(
        "/api/v1/geo/ingestion/upload",
        headers={"Authorization": f"Bearer {planner_token}"},
        files={"file": ("syn.geojson", GEO_FIXTURE.read_bytes(), "application/geo+json")},
        data={
            "data_source_code": "synthetic_test_fixture",
            "mode": "commit",
            "is_synthetic": "true",
        },
    )
    assert geo_upload.status_code == status.HTTP_201_CREATED

    # Field surveyor is blocked from uploading/committing bulk ingestion
    assert (
        tc.post(
            "/api/v1/infrastructure/ingestion/upload",
            headers={"Authorization": f"Bearer {surveyor_token}"},
            files={"file": ("a.csv", b"facility_name\nx", "text/csv")},
        ).status_code
        == status.HTTP_403_FORBIDDEN
    )

    # 1. CSV upload with custom column mapping + clean + dirty rows
    csv_content = (
        b"School Name,Sector,Type,Village LGD,UDISE,Lat,Lng,OpStatus,CondGrade,classrooms\n"
        b"Synthetic Primary School A,education,primary_school,09010101,"
        b"UDISE-001,20.04,78.04,operational,good,4\n"
        b"Duplicate UDISE School,education,primary_school,09010101,"
        b"UDISE-001,20.04,78.04,operational,good,3\n"
        b"Bad Coords School,education,primary_school,09010101,"
        b"UDISE-002,120.0,78.04,operational,good,2\n"
        b"Unknown Village School,education,primary_school,99999999,"
        b"UDISE-003,20.04,78.04,operational,good,2\n"
    )

    mapping = {
        "School Name": "facility_name",
        "Sector": "category_code",
        "Type": "facility_type_code",
        "Village LGD": "geographic_lgd_code",
        "UDISE": "external_identifier",
        "Lat": "latitude",
        "Lng": "longitude",
        "OpStatus": "operational_status",
        "CondGrade": "physical_condition",
    }

    val_resp = tc.post(
        "/api/v1/infrastructure/ingestion/upload",
        headers={"Authorization": f"Bearer {planner_token}"},
        files={"file": ("schools_qa.csv", csv_content, "text/csv")},
        data={
            "source_type": "government_dataset",
            "source_name": "UDISE+ Synthetic QA CSV",
            "epistemic_classification": "official_unverified_recent",
            "column_mapping_json": json.dumps(mapping),
            "is_synthetic": "true",
            "idempotency_key": "qa-csv-key-1",
        },
    )
    assert val_resp.status_code == status.HTTP_201_CREATED
    val_body = val_resp.json()
    batch_id = val_body["batch"]["id"]
    assert val_body["batch"]["total_records"] == 4
    assert val_body["batch"]["valid_records"] == 1
    assert val_body["batch"]["rejected_records"] == 3
    assert val_body["batch"]["duplicate_records"] == 1
    assert len(val_body["preview_rows"]) == 4
    assert len(val_body["rejections"]) == 3

    # Commit batch + test idempotent re-commit
    commit_1 = tc.post(
        f"/api/v1/infrastructure/ingestion/batches/{batch_id}/commit",
        headers={"Authorization": f"Bearer {planner_token}"},
    )
    assert commit_1.status_code == status.HTTP_200_OK
    assert commit_1.json()["batch"]["status"] == "committed"
    assert commit_1.json()["batch"]["imported_records"] == 1

    commit_2 = tc.post(
        f"/api/v1/infrastructure/ingestion/batches/{batch_id}/commit",
        headers={"Authorization": f"Bearer {planner_token}"},
    )
    assert commit_2.status_code == status.HTTP_200_OK
    assert commit_2.json()["batch"]["imported_records"] == 1

    # 2. XLSX upload with conflicting status for same external_identifier UDISE-001
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.append(
        [
            "facility_name",
            "category_code",
            "facility_type_code",
            "geographic_lgd_code",
            "external_identifier",
            "operational_status",
            "physical_condition",
        ]
    )
    ws.append(
        [
            "Synthetic Primary School A",
            "education",
            "primary_school",
            "09010101",
            "UDISE-001",
            "temporarily_non_operational",
            "poor",
        ]
    )
    xlsx_buf = io.BytesIO()
    wb.save(xlsx_buf)

    xlsx_val = tc.post(
        "/api/v1/infrastructure/ingestion/upload",
        headers={"Authorization": f"Bearer {planner_token}"},
        files={
            "file": (
                "schools_override.xlsx",
                xlsx_buf.getvalue(),
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
        data={
            "source_type": "field_survey",
            "source_name": "Field Survey Contradiction",
            "epistemic_classification": "field_surveyed",
            "is_synthetic": "true",
        },
    )
    assert xlsx_val.status_code == status.HTTP_201_CREATED
    xlsx_commit = tc.post(
        f"/api/v1/infrastructure/ingestion/batches/{xlsx_val.json()['batch']['id']}/commit",
        headers={"Authorization": f"Bearer {planner_token}"},
    )
    assert xlsx_commit.status_code == status.HTTP_200_OK
    # Conflict preserved rather than silently overwriting!
    assert xlsx_commit.json()["batch"]["conflict_records"] == 1
    assert xlsx_commit.json()["batch"]["skipped_protected_records"] == 1

    # 3. GeoJSON Point upload commits water facility
    gj = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {
                    "facility_name": "Synthetic Hand Pump North",
                    "category_code": "drinking_water",
                    "facility_type_code": "hand_pump",
                    "geographic_lgd_code": "09010101",
                    "external_identifier": "JJM-HP-77",
                    "operational_status": "operational",
                },
                "geometry": {"type": "Point", "coordinates": [78.02, 20.02]},
            }
        ],
    }
    gj_val = tc.post(
        "/api/v1/infrastructure/ingestion/upload",
        headers={"Authorization": f"Bearer {planner_token}"},
        files={"file": ("water.geojson", json.dumps(gj).encode(), "application/geo+json")},
        data={
            "source_type": "government_dataset",
            "source_name": "JJM Synthetic Export",
            "is_synthetic": "true",
        },
    )
    assert gj_val.status_code == status.HTTP_201_CREATED
    gj_commit = tc.post(
        f"/api/v1/infrastructure/ingestion/batches/{gj_val.json()['batch']['id']}/commit",
        headers={"Authorization": f"Bearer {planner_token}"},
    )
    assert gj_commit.status_code == status.HTTP_200_OK
    assert gj_commit.json()["batch"]["imported_records"] == 1

    # Audit trail recorded ingestion & facility creation cleanly
    session = get_session_factory()()
    try:
        actions = {row[0] for row in session.execute(select(AuditLog.action)).all()}
        assert "infra.ingestion_validated" in actions
        assert "infra.ingestion_committed" in actions
    finally:
        session.close()
