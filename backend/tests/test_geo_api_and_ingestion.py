"""Integration tests for Phase 3 geographic models, PostGIS queries, ingestion, and RBAC."""

import io
import json
import os
import tempfile
import uuid
import zipfile
from pathlib import Path

import geopandas as gpd
import httpx
import pytest
from fastapi import status
from fastapi.testclient import TestClient
from shapely.geometry import Polygon
from sqlalchemy import delete, select, text

from app.core.config import Settings
from app.db.session import get_session_factory
from app.main import create_app
from app.models.auth import AuditLog, Organization, Role, User, UserRole
from app.models.geo import GeographicEntity, GeoIngestionBatch
from app.modules.auth.dependencies import get_jwks_cache
from app.modules.auth.jwks import SupabaseJWKSCache
from tests.database_url import get_test_database_url
from tests.test_auth_and_admin_api import _build_test_jwks_pair, _make_jwt

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "synthetic_hierarchy.geojson"


@pytest.fixture
def phase3_env():
    if os.getenv("RUN_DB_INTEGRATION", "1") != "1":
        pytest.skip("DB integration disabled")

    private_key, public_jwk = _build_test_jwks_pair()
    cache = SupabaseJWKSCache(
        jwks_url="https://phase3-test.supabase.co/auth/v1/.well-known/jwks.json",
        http_client=httpx.Client(
            transport=httpx.MockTransport(
                lambda _: httpx.Response(200, json={"keys": [public_jwk]})
            )
        ),
    )
    settings = Settings(
        app_env="test",
        supabase_url="https://phase3-test.supabase.co",
        database_url=get_test_database_url(),
        auth_enabled=True,
    )
    app = create_app(settings_override=settings)
    app.dependency_overrides[get_jwks_cache] = lambda: cache

    created_subs: list[str] = []
    created_org_slugs: list[str] = []
    created_batch_ids: list[uuid.UUID] = []

    def register_sub(prefix: str) -> str:
        sub = f"geo-sub-{prefix}-{uuid.uuid4()}"
        created_subs.append(sub)
        return sub

    def register_org_slug(prefix: str) -> str:
        slug = f"geo-{prefix}-{uuid.uuid4().hex[:8]}"
        created_org_slugs.append(slug)
        return slug

    with TestClient(app) as tc:
        yield tc, private_key, register_sub, register_org_slug, created_batch_ids

    session = get_session_factory()()
    try:
        user_ids = session.scalars(
            select(User.id).where(User.supabase_user_id.in_(created_subs))
        ).all()
        if created_batch_ids:
            # Delete finest depth children first due to RESTRICT parent_id FK
            entities = session.scalars(
                select(GeographicEntity)
                .where(GeographicEntity.ingestion_batch_id.in_(created_batch_ids))
                .order_by(GeographicEntity.hierarchy_depth.desc())
            ).all()
            for ent in entities:
                session.delete(ent)
            session.flush()
            session.execute(
                delete(GeoIngestionBatch).where(GeoIngestionBatch.id.in_(created_batch_ids))
            )
        if user_ids:
            session.execute(delete(AuditLog).where(AuditLog.actor_user_id.in_(user_ids)))
            session.execute(delete(User).where(User.id.in_(user_ids)))
        if created_org_slugs:
            session.execute(delete(Organization).where(Organization.slug.in_(created_org_slugs)))
        session.commit()
    finally:
        session.close()


def _setup_user_with_role(
    client: TestClient,
    private_key,
    register_sub,
    prefix: str,
    role_name: str,
    org_id: uuid.UUID | None = None,
    aal: str | None = None,
) -> tuple[str, uuid.UUID]:
    sub = register_sub(prefix)
    email = f"{prefix}-{uuid.uuid4().hex[:6]}@gramlens.test"
    token = _make_jwt(private_key, sub=sub, email=email, full_name=f"{prefix} User")
    # Update issuer inside token to match phase3_env
    import time

    import jwt

    now = int(time.time())
    claims = {
        "sub": sub,
        "email": email,
        "iss": "https://phase3-test.supabase.co/auth/v1",
        "aud": "authenticated",
        "iat": now - 10,
        "exp": now + 3600,
        "user_metadata": {"full_name": f"{prefix} User"},
    }
    if aal is not None:
        claims["aal"] = aal
    token = jwt.encode(
        claims,
        private_key,
        algorithm="RS256",
        headers={"kid": "phase2-test-key"},
    )
    me_resp = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me_resp.status_code == status.HTTP_200_OK
    user_id = uuid.UUID(me_resp.json()["id"])

    if role_name != "viewer" or org_id is not None:
        session = get_session_factory()()
        try:
            user = session.get(User, user_id)
            assert user is not None
            if org_id is not None:
                user.organization_id = org_id
            if role_name != "viewer":
                target_role = session.scalar(select(Role).where(Role.name == role_name))
                assert target_role is not None
                session.execute(delete(UserRole).where(UserRole.user_id == user_id))
                session.add(UserRole(user_id=user_id, role_id=target_role.id))
            session.commit()
        finally:
            session.close()
    return token, user_id


def test_postgis_spatial_indexes_and_unauthenticated_rejection(phase3_env) -> None:
    tc, _, _, _, _ = phase3_env

    # Unauthenticated calls must fail closed with 401
    assert tc.get("/api/v1/geo/status").status_code == status.HTTP_401_UNAUTHORIZED
    assert tc.get("/api/v1/geo/entities").status_code == status.HTTP_401_UNAUTHORIZED
    assert (
        tc.post(
            "/api/v1/geo/ingestion/upload",
            files={"file": ("x.geojson", b"{}", "application/geo+json")},
            data={"data_source_code": "synthetic_test_fixture"},
        ).status_code
        == status.HTTP_401_UNAUTHORIZED
    )

    session = get_session_factory()()
    try:
        idx_names = {
            row[0]
            for row in session.execute(
                text("SELECT indexname FROM pg_indexes WHERE tablename = 'geographic_entities'")
            ).all()
        }
        assert "ix_geo_entities_boundary_gist" in idx_names
        assert "ix_geo_entities_centroid_gist" in idx_names
        assert "uq_geo_entities_scope_level_lgd" in idx_names
    finally:
        session.close()


def test_geojson_validation_commit_hierarchy_spatial_and_rbac(phase3_env) -> None:
    tc, pk, register_sub, register_org_slug, created_batch_ids = phase3_env

    session = get_session_factory()()
    try:
        org_a = Organization(name="District A Test", slug=register_org_slug("org-a"))
        org_b = Organization(name="District B Test", slug=register_org_slug("org-b"))
        session.add_all([org_a, org_b])
        session.commit()
        org_a_id, org_b_id = org_a.id, org_b.id
    finally:
        session.close()

    viewer_token, _ = _setup_user_with_role(tc, pk, register_sub, "viewer-a", "viewer", org_a_id)
    planner_a_token, _ = _setup_user_with_role(
        tc, pk, register_sub, "planner-a", "district_planner", org_a_id
    )
    planner_b_token, _ = _setup_user_with_role(
        tc, pk, register_sub, "planner-b", "district_planner", org_b_id
    )

    # Viewer can read sources & status, but is blocked from ingestion (403)
    src_resp = tc.get("/api/v1/geo/sources", headers={"Authorization": f"Bearer {viewer_token}"})
    assert src_resp.status_code == status.HTTP_200_OK
    assert any(s["code"] == "lgd_official" for s in src_resp.json())

    status_resp = tc.get("/api/v1/geo/status", headers={"Authorization": f"Bearer {viewer_token}"})
    assert status_resp.status_code == status.HTTP_200_OK
    assert status_resp.json()["pilot_district_status"] == "KHORDHA_ODISHA_PENDING_DATA"

    raw_geojson = FIXTURE_PATH.read_bytes()
    forbidden_upload = tc.post(
        "/api/v1/geo/ingestion/upload",
        headers={"Authorization": f"Bearer {viewer_token}"},
        files={"file": ("synthetic_hierarchy.geojson", raw_geojson, "application/geo+json")},
        data={"data_source_code": "synthetic_test_fixture", "mode": "validate_only"},
    )
    assert forbidden_upload.status_code == status.HTTP_403_FORBIDDEN

    # Planner A runs dry-run validate_only
    val_resp = tc.post(
        "/api/v1/geo/ingestion/upload",
        headers={"Authorization": f"Bearer {planner_a_token}"},
        files={"file": ("synthetic_hierarchy.geojson", raw_geojson, "application/geo+json")},
        data={
            "data_source_code": "synthetic_test_fixture",
            "mode": "validate_only",
            "is_synthetic": "true",
        },
    )
    assert val_resp.status_code == status.HTTP_201_CREATED
    val_body = val_resp.json()
    created_batch_ids.append(uuid.UUID(val_body["batch"]["id"]))
    assert val_body["batch"]["mode"] == "validate_only"
    assert val_body["batch"]["total_records"] == 5
    assert val_body["batch"]["valid_records"] == 5
    assert val_body["batch"]["missing_identifiers"] == 1
    assert val_body["batch"]["imported_records"] == 0

    # Planner A commits synthetic hierarchy into Org A
    commit_resp = tc.post(
        "/api/v1/geo/ingestion/upload",
        headers={"Authorization": f"Bearer {planner_a_token}"},
        files={"file": ("synthetic_hierarchy.geojson", raw_geojson, "application/geo+json")},
        data={
            "data_source_code": "synthetic_test_fixture",
            "mode": "commit",
            "is_synthetic": "true",
        },
    )
    assert commit_resp.status_code == status.HTTP_201_CREATED
    commit_body = commit_resp.json()
    commit_batch_id = uuid.UUID(commit_body["batch"]["id"])
    created_batch_ids.append(commit_batch_id)
    assert commit_body["batch"]["imported_records"] == 5
    assert commit_body["batch"]["is_synthetic"] is True

    # Leading-zero LGD search + alias search
    lgd_search = tc.get(
        "/api/v1/geo/entities?lgd_code=09",
        headers={"Authorization": f"Bearer {viewer_token}"},
    )
    assert lgd_search.status_code == status.HTTP_200_OK
    assert lgd_search.json()["total"] == 1
    state_entity = lgd_search.json()["items"][0]
    assert state_entity["lgd_code"] == "09"
    assert state_entity["is_synthetic"] is True

    alias_search = tc.get(
        "/api/v1/geo/entities?q=Purba+Synthetic",
        headers={"Authorization": f"Bearer {viewer_token}"},
    )
    assert alias_search.status_code == status.HTTP_200_OK
    assert alias_search.json()["items"][0]["official_name"] == "Synthetic Village East"
    village_id = alias_search.json()["items"][0]["id"]

    # Entity detail shows ancestor breadcrumb chain
    detail = tc.get(
        f"/api/v1/geo/entities/{village_id}",
        headers={"Authorization": f"Bearer {viewer_token}"},
    )
    assert detail.status_code == status.HTTP_200_OK
    ancestor_names = [a["official_name"] for a in detail.json()["ancestors"]]
    assert ancestor_names == [
        "Synthetic Test State",
        "Synthetic Test District Alpha",
        "Synthetic Test Block North",
    ]

    # Spatial bbox feature query returns GeoJSON FeatureCollection
    feat_resp = tc.get(
        "/api/v1/geo/features?bbox=77.9,19.9,78.3,20.3&include_synthetic=true",
        headers={"Authorization": f"Bearer {viewer_token}"},
    )
    assert feat_resp.status_code == status.HTTP_200_OK
    assert feat_resp.json()["type"] == "FeatureCollection"
    assert len(feat_resp.json()["features"]) == 5

    # Spatial PostGIS point-in-polygon lookup returns full hierarchy stack
    pip_resp = tc.get(
        "/api/v1/geo/spatial/point-lookup?lng=78.03&lat=20.03&include_synthetic=true",
        headers={"Authorization": f"Bearer {viewer_token}"},
    )
    assert pip_resp.status_code == status.HTTP_200_OK
    matched_levels = [m["admin_level"] for m in pip_resp.json()["matches"]]
    assert matched_levels == ["state", "district", "block", "village"]

    # Org B planner MUST NOT see Org A's tenant entities or ingestion batch
    org_b_search = tc.get(
        "/api/v1/geo/entities?lgd_code=09010101",
        headers={"Authorization": f"Bearer {planner_b_token}"},
    )
    assert org_b_search.status_code == status.HTTP_200_OK
    assert org_b_search.json()["total"] == 0

    assert (
        tc.get(
            f"/api/v1/geo/entities/{village_id}",
            headers={"Authorization": f"Bearer {planner_b_token}"},
        ).status_code
        == status.HTTP_403_FORBIDDEN
    )
    assert (
        tc.get(
            f"/api/v1/geo/ingestion/batches/{commit_batch_id}",
            headers={"Authorization": f"Bearer {planner_b_token}"},
        ).status_code
        == status.HTTP_403_FORBIDDEN
    )

    # Audit log recorded geo.ingestion_committed
    session = get_session_factory()()
    try:
        logs = session.scalars(
            select(AuditLog).where(AuditLog.resource_id == str(commit_batch_id))
        ).all()
        assert len(logs) == 1
        assert logs[0].action == "geo.ingestion_committed"
    finally:
        session.close()


def test_shapefile_geopackage_rejections_and_verified_protection(phase3_env) -> None:
    tc, pk, register_sub, register_org_slug, created_batch_ids = phase3_env

    session = get_session_factory()()
    try:
        org = Organization(name="Validation Lab Org", slug=register_org_slug("val"))
        session.add(org)
        session.commit()
        org_id = org.id
    finally:
        session.close()

    admin_token, _ = _setup_user_with_role(tc, pk, register_sub, "state-val", "state_admin", org_id)

    # Build a zipped ESRI Shapefile and a GeoPackage using GeoPandas
    gdf = gpd.GeoDataFrame(
        {
            "official_name": ["Shapefile Test District"],
            "admin_level": ["district"],
            "lgd_code": ["0777"],
        },
        geometry=[Polygon([(79.0, 21.0), (79.1, 21.0), (79.1, 21.1), (79.0, 21.1)])],
        crs="EPSG:4326",
    )

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        shp_dir = tmp / "shp"
        shp_dir.mkdir()
        shp_path = shp_dir / "test_dist.shp"
        gdf.to_file(shp_path)

        valid_zip = io.BytesIO()
        bad_zip = io.BytesIO()
        with zipfile.ZipFile(valid_zip, "w") as zf_ok, zipfile.ZipFile(bad_zip, "w") as zf_bad:
            for p in shp_dir.iterdir():
                zf_ok.write(p, arcname=p.name)
                if p.suffix.lower() != ".dbf":
                    zf_bad.write(p, arcname=p.name)

        gpkg_path = tmp / "test_dist.gpkg"
        gdf.to_file(gpkg_path, driver="GPKG")
        gpkg_bytes = gpkg_path.read_bytes()

    # Broken shapefile missing .dbf must fail clearly with 422
    bad_shp_resp = tc.post(
        "/api/v1/geo/ingestion/upload",
        headers={"Authorization": f"Bearer {admin_token}"},
        files={"file": ("broken_shp.zip", bad_zip.getvalue(), "application/zip")},
        data={"data_source_code": "synthetic_test_fixture", "mode": "validate_only"},
    )
    assert bad_shp_resp.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
    assert bad_shp_resp.json()["error"]["code"] == "INVALID_SHAPEFILE_ARCHIVE"

    # Valid zipped shapefile commits cleanly
    ok_shp_resp = tc.post(
        "/api/v1/geo/ingestion/upload",
        headers={"Authorization": f"Bearer {admin_token}"},
        files={"file": ("valid_shp.zip", valid_zip.getvalue(), "application/zip")},
        data={
            "data_source_code": "gov_gis_boundary",
            "epistemic_tier": "verified",
            "mode": "commit",
            "organization_id": str(org_id),
        },
    )
    assert ok_shp_resp.status_code == status.HTTP_201_CREATED
    shp_batch = ok_shp_resp.json()["batch"]
    created_batch_ids.append(uuid.UUID(shp_batch["id"]))
    assert shp_batch["file_format"] == "shapefile"
    assert shp_batch["imported_records"] == 1

    # Lower-quality 'estimated' upload MUST NOT overwrite verified record
    lower_resp = tc.post(
        "/api/v1/geo/ingestion/upload",
        headers={"Authorization": f"Bearer {admin_token}"},
        files={"file": ("lower_override.gpkg", gpkg_bytes, "application/geopackage+sqlite3")},
        data={
            "data_source_code": "osm_reference",
            "epistemic_tier": "estimated",
            "mode": "commit",
            "organization_id": str(org_id),
        },
    )
    assert lower_resp.status_code == status.HTTP_201_CREATED
    lower_body = lower_resp.json()
    created_batch_ids.append(uuid.UUID(lower_body["batch"]["id"]))
    assert lower_body["batch"]["file_format"] == "geopackage"
    assert lower_body["batch"]["skipped_lower_quality"] == 1
    assert lower_body["rejections"][0]["rejection_code"] == "PROTECTED_VERIFIED_RECORD"

    # Batch containing duplicate LGD + bad geometry + missing parent preserves all rejection reasons
    dirty_fc = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {
                    "official_name": "Valid A",
                    "admin_level": "block",
                    "lgd_code": "8801",
                },
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [
                        [[79.0, 21.0], [79.02, 21.0], [79.02, 21.02], [79.0, 21.02], [79.0, 21.0]]
                    ],
                },
            },
            {
                "type": "Feature",
                "properties": {
                    "official_name": "Dup A",
                    "admin_level": "block",
                    "lgd_code": "8801",
                },
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [
                        [[79.0, 21.0], [79.02, 21.0], [79.02, 21.02], [79.0, 21.02], [79.0, 21.0]]
                    ],
                },
            },
            {
                "type": "Feature",
                "properties": {
                    "official_name": "Bad Parent Village",
                    "admin_level": "village",
                    "lgd_code": "8802",
                    "parent_lgd_code": "9999999",
                },
                "geometry": None,
            },
            {
                "type": "Feature",
                "properties": {
                    "official_name": "Bad Line",
                    "admin_level": "village",
                    "lgd_code": "8803",
                },
                "geometry": {"type": "LineString", "coordinates": [[79.0, 21.0], [79.1, 21.1]]},
            },
        ],
    }
    dirty_resp = tc.post(
        "/api/v1/geo/ingestion/upload",
        headers={"Authorization": f"Bearer {admin_token}"},
        files={"file": ("dirty.geojson", json.dumps(dirty_fc).encode(), "application/geo+json")},
        data={
            "data_source_code": "synthetic_test_fixture",
            "mode": "commit",
            "organization_id": str(org_id),
        },
    )
    assert dirty_resp.status_code == status.HTTP_201_CREATED
    dirty_body = dirty_resp.json()
    created_batch_ids.append(uuid.UUID(dirty_body["batch"]["id"]))
    assert dirty_body["batch"]["duplicate_records"] == 1
    assert dirty_body["batch"]["missing_parents"] == 1
    assert dirty_body["batch"]["invalid_geometries"] == 1
    assert dirty_body["batch"]["rejected_records"] == 3
    assert dirty_body["batch"]["imported_records"] == 1


def test_verified_lgd_status_entities_region_scoping_and_demo_readonly(phase3_env) -> None:
    from geoalchemy2.shape import from_shape

    from app.models.geo import DataSource

    tc, pk, register_sub, register_org_slug, created_batch_ids = phase3_env

    session = get_session_factory()()
    created_entity_ids: list[uuid.UUID] = []
    try:
        org_pilot = Organization(
            name="Pilot Scope Org",
            slug=register_org_slug("pilot-scope"),
            region_code="386",
        )
        org_other = Organization(
            name="Other Scope Org",
            slug=register_org_slug("other-scope"),
        )
        session.add_all([org_pilot, org_other])
        session.flush()

        gov_source = session.scalar(
            select(DataSource).where(DataSource.code == "gov_gis_boundary")
        )
        assert gov_source is not None

        batch = GeoIngestionBatch(
            organization_id=org_pilot.id,
            data_source_id=gov_source.id,
            filename="pilot_verified_lgd.geojson",
            file_format="geojson",
            file_checksum_sha256="a" * 64,
            source_crs="EPSG:4326",
            mode="commit",
            status="committed",
            epistemic_tier="verified",
            is_synthetic=False,
            total_records=3,
            valid_records=3,
            imported_records=3,
        )
        session.add(batch)
        session.flush()
        created_batch_ids.append(batch.id)

        state_id = uuid.uuid4()
        dist_id = uuid.uuid4()
        block_id = uuid.uuid4()
        dist_poly = Polygon([(85.5, 19.8), (85.8, 19.8), (85.8, 20.1), (85.5, 20.1)])
        block_poly = Polygon([(85.55, 19.85), (85.65, 19.85), (85.65, 19.95), (85.55, 19.95)])

        state_ent = GeographicEntity(
            id=state_id,
            organization_id=org_pilot.id,
            admin_level="state",
            official_name="Odisha Test State",
            normalized_name="odisha test state",
            lgd_code="2199",
            lgd_status="verified",
            external_source_code="LGD_STATE:2199",
            hierarchy_depth=0,
            hierarchy_path=str(state_id),
            geometry_status="missing",
            data_source_id=gov_source.id,
            ingestion_batch_id=batch.id,
            epistemic_tier="verified",
            verification_status="verified",
            confidence_score=1.0,
            is_synthetic=False,
            is_active=True,
        )
        dist_ent = GeographicEntity(
            id=dist_id,
            organization_id=org_pilot.id,
            admin_level="district",
            official_name="Khordha Test District",
            normalized_name="khordha test district",
            lgd_code="38699",
            lgd_status="verified",
            census_code="2117",
            external_source_code="ORAMS_DIST:38699",
            parent_id=state_id,
            state_id=state_id,
            hierarchy_depth=1,
            hierarchy_path=f"{state_id}/{dist_id}",
            boundary_geom=from_shape(dist_poly, srid=4326),
            boundary_simplified_geom=from_shape(dist_poly, srid=4326),
            centroid_geom=from_shape(dist_poly.centroid, srid=4326),
            area_sq_km=100.0,
            area_source="calculated_epsg7755",
            geometry_status="valid",
            data_source_id=gov_source.id,
            ingestion_batch_id=batch.id,
            epistemic_tier="verified",
            verification_status="verified",
            confidence_score=0.95,
            is_synthetic=False,
            is_active=True,
        )
        block_ent = GeographicEntity(
            id=block_id,
            organization_id=org_pilot.id,
            admin_level="block",
            official_name="Banapur Test Block",
            normalized_name="banapur test block",
            lgd_code=None,
            lgd_status="unavailable",
            census_code="0170",
            external_source_code="ORAMS_BLK:BANAPUR_TEST",
            parent_id=dist_id,
            state_id=state_id,
            district_id=dist_id,
            hierarchy_depth=2,
            hierarchy_path=f"{state_id}/{dist_id}/{block_id}",
            boundary_geom=from_shape(block_poly, srid=4326),
            boundary_simplified_geom=from_shape(block_poly, srid=4326),
            centroid_geom=from_shape(block_poly.centroid, srid=4326),
            area_sq_km=25.0,
            area_source="calculated_epsg7755",
            geometry_status="valid",
            data_source_id=gov_source.id,
            ingestion_batch_id=batch.id,
            epistemic_tier="verified",
            verification_status="verified",
            confidence_score=0.95,
            is_synthetic=False,
            is_active=True,
        )
        session.add_all([state_ent, dist_ent, block_ent])
        session.commit()
        created_entity_ids = [block_id, dist_id, state_id]
        org_pilot_id, org_other_id = org_pilot.id, org_other.id
    finally:
        session.close()

    owner_token, _ = _setup_user_with_role(
        tc, pk, register_sub, "owner-lgd", "super_admin", aal="aal2"
    )
    demo_token, _ = _setup_user_with_role(
        tc, pk, register_sub, "demo-lgd", "public_demo", org_pilot_id
    )
    other_token, _ = _setup_user_with_role(
        tc, pk, register_sub, "other-lgd", "viewer", org_other_id
    )
    region_token, region_uid = _setup_user_with_role(
        tc, pk, register_sub, "region-lgd", "viewer", org_pilot_id
    )
    session = get_session_factory()()
    try:
        reg_user = session.get(User, region_uid)
        assert reg_user is not None
        reg_user.assigned_region_code = "38699"
        session.commit()
    finally:
        session.close()

    for tok in (owner_token, demo_token):
        hdr = {"Authorization": f"Bearer {tok}"}
        root_resp = tc.get("/api/v1/geo/entities?root_only=true", headers=hdr)
        assert root_resp.status_code == status.HTTP_200_OK
        assert any(item["id"] == str(state_id) for item in root_resp.json()["items"])

        q_resp = tc.get("/api/v1/geo/entities?q=Khordha+Test", headers=hdr)
        assert q_resp.status_code == status.HTTP_200_OK
        assert q_resp.json()["items"][0]["lgd_status"] == "verified"

        lgd_resp = tc.get("/api/v1/geo/entities?q=38699", headers=hdr)
        assert lgd_resp.status_code == status.HTTP_200_OK
        assert lgd_resp.json()["items"][0]["id"] == str(dist_id)

        feat_resp = tc.get("/api/v1/geo/features?bbox=85.4,19.7,85.9,20.2", headers=hdr)
        assert feat_resp.status_code == status.HTTP_200_OK
        assert any(f["id"] == str(dist_id) for f in feat_resp.json()["features"])

        detail_resp = tc.get(f"/api/v1/geo/entities/{dist_id}", headers=hdr)
        assert detail_resp.status_code == status.HTTP_200_OK
        assert detail_resp.json()["lgd_status"] == "verified"

        bnd_resp = tc.get(f"/api/v1/geo/entities/{dist_id}/boundary", headers=hdr)
        assert bnd_resp.status_code == status.HTTP_200_OK

        pip_resp = tc.get("/api/v1/geo/spatial/point-lookup?lng=85.6&lat=19.9", headers=hdr)
        assert pip_resp.status_code == status.HTTP_200_OK
        assert {m["id"] for m in pip_resp.json()["matches"]} >= {str(dist_id), str(block_id)}

    # Public demo remains strictly read-only
    demo_upload = tc.post(
        "/api/v1/geo/ingestion/upload",
        headers={"Authorization": f"Bearer {demo_token}"},
        files={"file": ("x.geojson", b"{}", "application/geo+json")},
        data={"data_source_code": "synthetic_test_fixture"},
    )
    assert demo_upload.status_code == status.HTTP_403_FORBIDDEN

    # Other organization cannot see pilot org's entities
    other_hdr = {"Authorization": f"Bearer {other_token}"}
    other_q = tc.get("/api/v1/geo/entities?q=Khordha+Test", headers=other_hdr)
    assert other_q.status_code == status.HTTP_200_OK
    assert other_q.json()["total"] == 0
    assert (
        tc.get(f"/api/v1/geo/entities/{dist_id}", headers=other_hdr).status_code
        == status.HTTP_403_FORBIDDEN
    )

    # Region-scoped user (38699) sees Khordha Test District as root and cannot access State (2199)
    reg_hdr = {"Authorization": f"Bearer {region_token}"}
    reg_root = tc.get("/api/v1/geo/entities?root_only=true", headers=reg_hdr)
    assert reg_root.status_code == status.HTTP_200_OK
    assert [item["id"] for item in reg_root.json()["items"]] == [str(dist_id)]
    assert (
        tc.get(f"/api/v1/geo/entities/{state_id}", headers=reg_hdr).status_code
        == status.HTTP_403_FORBIDDEN
    )
    assert (
        tc.get(f"/api/v1/geo/entities/{block_id}", headers=reg_hdr).status_code
        == status.HTTP_200_OK
    )

    # Ensure cleanup handles explicit entity list cleanly (created_batch_ids already cleans them)
    assert len(created_entity_ids) == 3
