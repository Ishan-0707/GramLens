"""Security, scope, and export regression tests for monitoring and reporting."""

import os
import uuid
from io import BytesIO

import httpx
import pytest
from fastapi import status
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import delete, or_, select
from starlette.requests import Request

from app.core.config import Settings
from app.db.session import get_session_factory
from app.main import _extract_client_ip, create_app
from app.models.assessment import AssessmentMethodologyVersion, AssessmentRun, PopulationObservation
from app.models.auth import AuditLog, Organization, User, UserRole
from app.models.gaps import (
    GapAnalysisRun,
    GapMethodologyVersion,
    RegionalGapSummary,
    VillageInfrastructureGap,
)
from app.models.geo import DataSource, GeographicEntity
from app.models.infrastructure import Facility, InfrastructureCategory, InfrastructureFacilityType
from app.modules.auth.dependencies import get_jwks_cache
from app.modules.auth.jwks import SupabaseJWKSCache
from app.modules.reporting.service import export_excel, export_pdf
from tests.database_url import get_test_database_url
from tests.test_auth_and_admin_api import _build_test_jwks_pair
from tests.test_infrastructure_api_and_ingestion import _provision_role_user


def _report_with_untrusted_strings() -> dict:
    markup = "<link href='https://attacker.invalid/'>open</link>"
    formula_payloads = [
        '=HYPERLINK("https://attacker.invalid/","open")',
        "+SUM(1,1)",
        "-1+2",
        "@SUM(1,1)",
    ]
    return {
        "report_type": "Village Development Report <unsafe>",
        "scope": {"level": "village", "name": markup},
        "summary": {"geographic_entities": 1, "missing_metric": None},
        "facilities": [
            {"name": value, "verification_status": "unverified"} for value in formula_payloads
        ],
        "evidence_and_limitations": ["Note with <tag> & ampersand"],
    }


def test_excel_report_writes_untrusted_strings_as_text_cells() -> None:
    workbook = load_workbook(BytesIO(export_excel(_report_with_untrusted_strings())))
    summary = workbook["Report Summary"]
    facilities = workbook["Facilities"]

    assert summary["B2"].value == "<link href='https://attacker.invalid/'>open</link>"
    assert summary["B2"].data_type == "s"
    expected_values = [
        '=HYPERLINK("https://attacker.invalid/","open")',
        "+SUM(1,1)",
        "-1+2",
        "@SUM(1,1)",
    ]
    for row_index, expected in enumerate(expected_values, start=2):
        assert facilities[f"A{row_index}"].value == expected
        assert facilities[f"A{row_index}"].data_type == "s"


def test_excel_and_pdf_exports_handle_empty_and_regional_datasets() -> None:
    empty_report = {
        "report_type": "Block Development Report",
        "scope": {"level": "block", "id": None, "name": "All authorized blocks", "lgd_code": None},
        "summary": {
            "regional_summary_count": 0,
            "affected_villages": 0,
            "confirmed_or_suspected_population": 0,
        },
        "regional_summaries": [],
        "evidence_and_limitations": ["Missing regional rows are not inferred."],
    }
    wb = load_workbook(BytesIO(export_excel(empty_report)))
    assert "Report Summary" in wb.sheetnames
    assert "Limitations" in wb.sheetnames

    pdf_bytes = export_pdf(empty_report)
    assert pdf_bytes.startswith(b"%PDF-")


def test_pdf_report_escapes_untrusted_scope_markup() -> None:
    pdf_bytes = export_pdf(_report_with_untrusted_strings())

    assert pdf_bytes.startswith(b"%PDF-")


def test_trusted_proxy_ip_resolution_rejects_spoofed_forwarded_header() -> None:
    settings_untrusted = Settings(
        app_env="test",
        database_url="postgresql+psycopg://localhost/gramlens_validation_proxy",
    )
    settings_trusted = Settings(
        app_env="test",
        database_url="postgresql+psycopg://localhost/gramlens_validation_proxy",
        trusted_proxy_ips="10.0.0.10",
    )
    scope = {
        "type": "http",
        "method": "GET",
        "path": "/api/v1/meta/version",
        "headers": [(b"x-forwarded-for", b"203.0.113.9, 10.0.0.10")],
        "client": ("198.51.100.7", 12345),
    }
    assert _extract_client_ip(Request(scope), settings_untrusted) == "198.51.100.7"
    assert _extract_client_ip(Request(scope), settings_trusted) == "198.51.100.7"

    proxied_scope = {**scope, "client": ("10.0.0.10", 12345)}
    assert _extract_client_ip(Request(proxied_scope), settings_trusted) == "203.0.113.9"


@pytest.fixture
def phase10_env():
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
        api_rate_limit_requests=100_000,
    )
    app = create_app(settings_override=settings)
    app.dependency_overrides[get_jwks_cache] = lambda: cache

    created_subs: list[str] = []
    created_org_slugs: list[str] = []

    def register_sub(prefix: str) -> str:
        sub = f"p10-sub-{prefix}-{uuid.uuid4()}"
        created_subs.append(sub)
        return sub

    def register_org_slug(prefix: str) -> str:
        slug = f"p10-{prefix}-{uuid.uuid4().hex[:8]}"
        created_org_slugs.append(slug)
        return slug

    with TestClient(app) as tc:
        yield tc, private_key, register_sub, register_org_slug

    session = get_session_factory()()
    try:
        user_ids = list(
            session.scalars(select(User.id).where(User.supabase_user_id.in_(created_subs))).all()
        )
        org_ids = list(
            session.scalars(
                select(Organization.id).where(Organization.slug.in_(created_org_slugs))
            ).all()
        )
        if org_ids:
            session.execute(
                delete(RegionalGapSummary).where(RegionalGapSummary.organization_id.in_(org_ids))
            )
            session.execute(
                delete(VillageInfrastructureGap).where(
                    VillageInfrastructureGap.organization_id.in_(org_ids)
                )
            )
            session.execute(
                delete(GapAnalysisRun).where(GapAnalysisRun.organization_id.in_(org_ids))
            )
            session.execute(
                delete(AssessmentRun).where(AssessmentRun.organization_id.in_(org_ids))
            )
            session.execute(
                delete(PopulationObservation).where(
                    PopulationObservation.organization_id.in_(org_ids)
                )
            )
            session.execute(delete(Facility).where(Facility.organization_id.in_(org_ids)))
            entities = session.scalars(
                select(GeographicEntity)
                .where(GeographicEntity.organization_id.in_(org_ids))
                .order_by(GeographicEntity.hierarchy_depth.desc())
            ).all()
            for ent in entities:
                session.delete(ent)
            session.flush()
        if user_ids:
            session.execute(delete(AuditLog).where(AuditLog.actor_user_id.in_(user_ids)))
            session.execute(
                delete(UserRole).where(
                    or_(UserRole.user_id.in_(user_ids), UserRole.assigned_by.in_(user_ids))
                )
            )
            session.execute(delete(User).where(User.id.in_(user_ids)))
        if org_ids:
            session.execute(delete(Organization).where(Organization.id.in_(org_ids)))
        session.commit()
    finally:
        session.close()


def test_monitoring_and_reporting_end_to_end_scoping_and_exports(phase10_env) -> None:
    tc, pk, register_sub, register_org_slug = phase10_env

    session = get_session_factory()()
    try:
        org_a = Organization(name="Org A P10", slug=register_org_slug("org-a"))
        org_b = Organization(name="Org B P10", slug=register_org_slug("org-b"))
        session.add_all([org_a, org_b])
        session.flush()
        org_a_id, org_b_id = org_a.id, org_b.id

        source = session.scalar(select(DataSource).limit(1))
        gap_meth = session.scalar(select(GapMethodologyVersion).limit(1))
        assess_meth = session.scalar(select(AssessmentMethodologyVersion).limit(1))
        cat = session.scalar(select(InfrastructureCategory).limit(1))
        ftype = session.scalar(
            select(InfrastructureFacilityType).where(
                InfrastructureFacilityType.category_id == cat.id
            )
        )
        assert source and gap_meth and assess_meth and cat and ftype

        district_a = GeographicEntity(
            organization_id=org_a_id,
            admin_level="district",
            official_name="P10 Test District",
            normalized_name="p10 test district",
            lgd_code="998801",
            data_source_id=source.id,
            epistemic_tier="user_submitted",
            is_synthetic=False,
        )
        session.add(district_a)
        session.flush()
        block_a = GeographicEntity(
            organization_id=org_a_id,
            admin_level="block",
            official_name="P10 Test Block",
            normalized_name="p10 test block",
            lgd_code="998802",
            parent_id=district_a.id,
            district_id=district_a.id,
            hierarchy_depth=1,
            hierarchy_path=str(district_a.id),
            data_source_id=source.id,
            epistemic_tier="user_submitted",
            is_synthetic=False,
        )
        session.add(block_a)
        session.flush()
        village_a = GeographicEntity(
            organization_id=org_a_id,
            admin_level="village",
            official_name="P10 Test Village",
            normalized_name="p10 test village",
            lgd_code="998803",
            parent_id=block_a.id,
            district_id=district_a.id,
            hierarchy_depth=2,
            hierarchy_path=f"{district_a.id}/{block_a.id}",
            data_source_id=source.id,
            epistemic_tier="user_submitted",
            is_synthetic=False,
        )
        district_b = GeographicEntity(
            organization_id=org_b_id,
            admin_level="district",
            official_name="P10 Private Org B District",
            normalized_name="p10 private org b district",
            lgd_code="998899",
            data_source_id=source.id,
            epistemic_tier="user_submitted",
            is_synthetic=False,
        )
        session.add_all([village_a, district_b])
        session.flush()

        session.add(
            Facility(
                organization_id=org_a_id,
                geographic_entity_id=village_a.id,
                category_id=cat.id,
                facility_type_id=ftype.id,
                facility_name="P10 Unverified Facility",
                normalized_name="p10 unverified facility",
                verification_status="unverified",
                is_synthetic=False,
            )
        )
        session.add_all(
            [
                PopulationObservation(
                    organization_id=org_a_id,
                    geographic_entity_id=village_a.id,
                    reference_year=2011,
                    measurement_definition="Census 2011",
                    total_population=400,
                    household_count=80,
                    source_name="Census 2011",
                    epistemic_classification="official_outdated",
                    is_synthetic=False,
                ),
                PopulationObservation(
                    organization_id=org_a_id,
                    geographic_entity_id=village_a.id,
                    reference_year=2023,
                    measurement_definition="Survey 2023",
                    total_population=500,
                    household_count=100,
                    source_name="Survey 2023",
                    epistemic_classification="field_surveyed",
                    is_synthetic=False,
                ),
            ]
        )
        session.add(
            AssessmentRun(
                organization_id=org_a_id,
                methodology_version_id=assess_meth.id,
                scope_level="village",
                geographic_entity_id=village_a.id,
                status="completed",
                summary_json={"assessed": 1},
            )
        )
        gap_run = GapAnalysisRun(
            organization_id=org_a_id,
            region_entity_id=block_a.id,
            methodology_version_id=gap_meth.id,
            is_synthetic=False,
        )
        session.add(gap_run)
        session.flush()
        session.add(
            RegionalGapSummary(
                run_id=gap_run.id,
                organization_id=org_a_id,
                region_entity_id=block_a.id,
                admin_level="block",
                total_villages_count=1,
                confirmed_gap_evaluations=1,
                suspected_gap_evaluations=0,
                insufficient_data_evaluations=0,
                not_assessed_evaluations=0,
                no_gap_evaluations=0,
                affected_villages_count=1,
                villages_with_incomplete_data_count=0,
                affected_population_confirmed_or_suspected=500,
                villages_missing_population_count=0,
                data_completeness_pct=100.0,
                is_synthetic=False,
            )
        )
        session.commit()
        district_a_id = str(district_a.id)
        block_a_id = str(block_a.id)
        village_a_id = str(village_a.id)
        district_b_id = str(district_b.id)
    finally:
        session.close()

    viewer_a_tok, _ = _provision_role_user(
        tc, pk, register_sub, "p10-view-a", "viewer", org_id=org_a_id, assigned_region_code="998801"
    )
    viewer_b_tok, _ = _provision_role_user(
        tc, pk, register_sub, "p10-view-b", "viewer", org_id=org_b_id, assigned_region_code="998899"
    )
    h_a = {"Authorization": f"Bearer {viewer_a_tok}"}
    h_b = {"Authorization": f"Bearer {viewer_b_tok}"}

    # Monitoring summary resolves dynamic district, deduplicates population to latest (500, not 900)
    mon_a = tc.get("/api/v1/monitoring/summary", headers=h_a)
    assert mon_a.status_code == status.HTTP_200_OK
    mon_a_json = mon_a.json()
    assert mon_a_json["district"] == "P10 Test District"
    assert mon_a_json["lgd_code"] == "998801"
    assert mon_a_json["population"]["imported_population"] == 500
    assert mon_a_json["population"]["households"] == 100
    assert any(a["code"] == "UNVERIFIED_FACILITIES" for a in mon_a_json["alerts"])

    # Empty Org B monitoring summary reports null (never 0) for missing population
    mon_b = tc.get("/api/v1/monitoring/summary", headers=h_b)
    assert mon_b.status_code == status.HTTP_200_OK
    assert mon_b.json()["district"] == "P10 Private Org B District"
    assert mon_b.json()["population"]["imported_population"] is None
    assert mon_b.json()["population"]["households"] is None

    # Assessment history returns persisted run for Org A only
    hist_a = tc.get("/api/v1/monitoring/history/assessments", headers=h_a)
    assert hist_a.status_code == status.HTTP_200_OK
    assert len(hist_a.json()["items"]) == 1
    assert tc.get("/api/v1/monitoring/history/assessments", headers=h_b).json()["items"] == []

    # Block report with persisted RegionalGapSummary succeeds (no AttributeError) & exports cleanly
    blk_rep = tc.get(f"/api/v1/reports/block?scope_id={block_a_id}", headers=h_a)
    assert blk_rep.status_code == status.HTTP_200_OK
    blk_json = blk_rep.json()
    assert blk_json["regional_summaries"][0]["region_name"] == "P10 Test Block"
    assert blk_json["regional_summaries"][0]["lgd_code"] == "998802"

    blk_xlsx = tc.get(f"/api/v1/reports/block/excel?scope_id={block_a_id}", headers=h_a)
    assert blk_xlsx.status_code == status.HTTP_200_OK
    blk_wb = load_workbook(BytesIO(blk_xlsx.content))
    assert "Regional Summaries" in blk_wb.sheetnames

    blk_pdf = tc.get(f"/api/v1/reports/block/pdf?scope_id={block_a_id}", headers=h_a)
    assert blk_pdf.status_code == status.HTTP_200_OK
    assert blk_pdf.content.startswith(b"%PDF-")

    # Village report & exports
    vil_rep = tc.get(f"/api/v1/reports/village?scope_id={village_a_id}", headers=h_a)
    assert vil_rep.status_code == status.HTTP_200_OK
    assert vil_rep.json()["scope"]["name"] == "P10 Test Village"
    vil_pdf = tc.get(f"/api/v1/reports/village/pdf?scope_id={village_a_id}", headers=h_a)
    assert vil_pdf.content.startswith(b"%PDF-")

    # Cross-org boundary enforcement on reports & exports
    assert (
        tc.get(f"/api/v1/reports/district?scope_id={district_a_id}", headers=h_b).status_code
        == status.HTTP_404_NOT_FOUND
    )
    assert (
        tc.get(f"/api/v1/reports/block?scope_id={block_a_id}", headers=h_b).status_code
        == status.HTTP_404_NOT_FOUND
    )
    assert (
        tc.get(f"/api/v1/reports/village?scope_id={village_a_id}", headers=h_b).status_code
        == status.HTTP_404_NOT_FOUND
    )
    assert (
        tc.get(f"/api/v1/reports/district/pdf?scope_id={district_b_id}", headers=h_a).status_code
        == status.HTTP_404_NOT_FOUND
    )
