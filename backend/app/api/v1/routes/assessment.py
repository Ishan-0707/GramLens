"""Phase 5 FastAPI endpoints for assessments, population demand, profiles & Khordha readiness."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.db.session import get_db_session
from app.models.auth import User
from app.modules.assessment.pilot_khordha import build_khordha_pilot_readiness
from app.modules.assessment.schemas import (
    AssessmentDashboardSummaryResponse,
    AssessmentMethodologyVersionItem,
    AssessmentReviewRequest,
    AssessmentTemplateItem,
    CriterionCreateRequest,
    FacilityAssessmentCreateRequest,
    FacilityAssessmentItem,
    FacilityAssessmentUpdateRequest,
    KhordhaPilotReadinessResponse,
    MethodologyVersionCreateRequest,
    PaginatedAssessmentsResponse,
    PopulationObservationCreateRequest,
    PopulationObservationItem,
    RegionalProfileResponse,
    TemplateCreateRequest,
    VillageProfileHistoryItem,
    VillageProfileResponse,
)
from app.modules.assessment.service import (
    add_criterion_to_template,
    create_assessment_template,
    create_facility_assessment,
    create_methodology_version,
    create_population_observation,
    generate_regional_profile,
    generate_village_profile,
    get_assessment_dashboard_summary,
    get_latest_village_profile,
    get_village_profile_history,
    list_assessment_templates,
    list_facility_assessments,
    list_methodology_versions,
    list_population_observations,
    review_facility_assessment,
    update_facility_assessment,
)
from app.modules.auth.dependencies import require_permissions

router = APIRouter(prefix="/assessments", tags=["Assessments & Village Profiling"])

DbSessionDep = Annotated[Session, Depends(get_db_session)]

AssessReadDep = Annotated[User, Depends(require_permissions("assessment:read"))]
AssessCreateDep = Annotated[User, Depends(require_permissions("assessment:create"))]
AssessApproveDep = Annotated[User, Depends(require_permissions("assessment:approve"))]
MethodologyManageDep = Annotated[
    User, Depends(require_permissions("assessment:methodology:manage"))
]
PopulationManageDep = Annotated[User, Depends(require_permissions("population:manage"))]
ProfileGenerateDep = Annotated[User, Depends(require_permissions("profile:generate"))]


# ---------------------------------------------------------------------------
# Dashboard Reporting & Khordha Pilot Readiness
# ---------------------------------------------------------------------------
@router.get(
    "/dashboard",
    response_model=AssessmentDashboardSummaryResponse,
    summary="Assessment dashboard coverage, completeness, and confidence summary",
)
def get_dashboard_summary(
    session: DbSessionDep,
    actor: AssessReadDep,
    include_synthetic: Annotated[bool, Query()] = True,
) -> AssessmentDashboardSummaryResponse:
    return get_assessment_dashboard_summary(session, actor, include_synthetic=include_synthetic)


@router.get(
    "/pilot/khordha",
    response_model=KhordhaPilotReadinessResponse,
    summary="Khordha district (Odisha) pilot data availability and onboarding readiness",
)
def get_khordha_pilot_readiness(
    session: DbSessionDep,
    _actor: AssessReadDep,
    include_synthetic: Annotated[bool, Query()] = True,
) -> KhordhaPilotReadinessResponse:
    return build_khordha_pilot_readiness(session, include_synthetic=include_synthetic)


# ---------------------------------------------------------------------------
# Methodology Versions, Templates & Criteria
# ---------------------------------------------------------------------------
@router.get(
    "/methodology/versions",
    response_model=list[AssessmentMethodologyVersionItem],
    summary="List assessment methodology versions",
)
def get_methodology_versions(
    session: DbSessionDep, _actor: AssessReadDep
) -> list[AssessmentMethodologyVersionItem]:
    return list_methodology_versions(session)


@router.post(
    "/methodology/versions",
    response_model=AssessmentMethodologyVersionItem,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new versioned assessment methodology",
)
def post_methodology_version(
    request: Request,
    payload: MethodologyVersionCreateRequest,
    session: DbSessionDep,
    actor: MethodologyManageDep,
) -> AssessmentMethodologyVersionItem:
    ip = request.client.host if request.client else None
    return create_methodology_version(session, actor=actor, payload=payload, ip_address=ip)


@router.get(
    "/templates",
    response_model=list[AssessmentTemplateItem],
    summary="List category-specific assessment templates and criteria",
)
def get_templates(
    session: DbSessionDep,
    _actor: AssessReadDep,
    methodology_version_code: Annotated[str | None, Query()] = None,
    category_code: Annotated[str | None, Query()] = None,
) -> list[AssessmentTemplateItem]:
    return list_assessment_templates(
        session,
        methodology_version_code=methodology_version_code,
        category_code=category_code,
    )


@router.post(
    "/templates",
    response_model=AssessmentTemplateItem,
    status_code=status.HTTP_201_CREATED,
    summary="Create a configurable assessment template",
)
def post_template(
    request: Request,
    payload: TemplateCreateRequest,
    session: DbSessionDep,
    actor: MethodologyManageDep,
) -> AssessmentTemplateItem:
    ip = request.client.host if request.client else None
    return create_assessment_template(session, actor=actor, payload=payload, ip_address=ip)


@router.post(
    "/templates/{template_id}/criteria",
    response_model=AssessmentTemplateItem,
    status_code=status.HTTP_201_CREATED,
    summary="Add a criterion with thresholds and evidence rules to a template",
)
def post_template_criterion(
    template_id: uuid.UUID,
    request: Request,
    payload: CriterionCreateRequest,
    session: DbSessionDep,
    actor: MethodologyManageDep,
) -> AssessmentTemplateItem:
    ip = request.client.host if request.client else None
    return add_criterion_to_template(
        session, actor=actor, template_id=template_id, payload=payload, ip_address=ip
    )


# ---------------------------------------------------------------------------
# Population & Service Demand Observations
# ---------------------------------------------------------------------------
@router.get(
    "/population",
    response_model=list[PopulationObservationItem],
    summary="Retrieve geographic demographic and service-demand records",
)
def get_population_records(
    session: DbSessionDep,
    actor: AssessReadDep,
    geographic_entity_id: Annotated[uuid.UUID | None, Query()] = None,
    include_synthetic: Annotated[bool, Query()] = True,
) -> list[PopulationObservationItem]:
    return list_population_observations(
        session,
        actor,
        geographic_entity_id=geographic_entity_id,
        include_synthetic=include_synthetic,
    )


@router.post(
    "/population",
    response_model=PopulationObservationItem,
    status_code=status.HTTP_201_CREATED,
    summary="Record demographic and demand inputs with explicit source and reference year",
)
def post_population_record(
    request: Request,
    payload: PopulationObservationCreateRequest,
    session: DbSessionDep,
    actor: PopulationManageDep,
) -> PopulationObservationItem:
    ip = request.client.host if request.client else None
    return create_population_observation(session, actor=actor, payload=payload, ip_address=ip)


# ---------------------------------------------------------------------------
# Facility Condition & Readiness Assessments
# ---------------------------------------------------------------------------
@router.get(
    "/facilities",
    response_model=PaginatedAssessmentsResponse,
    summary="List facility condition and operational readiness assessments",
)
def get_facility_assessments(
    session: DbSessionDep,
    actor: AssessReadDep,
    facility_id: Annotated[uuid.UUID | None, Query()] = None,
    geographic_entity_id: Annotated[uuid.UUID | None, Query()] = None,
    workflow_status: Annotated[str | None, Query()] = None,
    include_synthetic: Annotated[bool, Query()] = True,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> PaginatedAssessmentsResponse:
    return list_facility_assessments(
        session,
        actor,
        facility_id=facility_id,
        geographic_entity_id=geographic_entity_id,
        workflow_status=workflow_status,
        include_synthetic=include_synthetic,
        page=page,
        page_size=page_size,
    )


@router.post(
    "/facilities",
    response_model=FacilityAssessmentItem,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new facility condition & readiness assessment",
)
def post_facility_assessment(
    request: Request,
    payload: FacilityAssessmentCreateRequest,
    session: DbSessionDep,
    actor: AssessCreateDep,
) -> FacilityAssessmentItem:
    ip = request.client.host if request.client else None
    return create_facility_assessment(session, actor=actor, payload=payload, ip_address=ip)


@router.patch(
    "/facilities/{assessment_id}",
    response_model=FacilityAssessmentItem,
    summary="Update draft facility assessment observations or submit for review",
)
def patch_facility_assessment(
    assessment_id: uuid.UUID,
    request: Request,
    payload: FacilityAssessmentUpdateRequest,
    session: DbSessionDep,
    actor: AssessCreateDep,
    submit: Annotated[bool, Query()] = False,
) -> FacilityAssessmentItem:
    ip = request.client.host if request.client else None
    return update_facility_assessment(
        session,
        actor=actor,
        assessment_id=assessment_id,
        payload=payload,
        submit_for_review=submit,
        ip_address=ip,
    )


@router.post(
    "/facilities/{assessment_id}/review",
    response_model=FacilityAssessmentItem,
    summary="Maker-checker approval or rejection of a submitted facility assessment",
)
def post_review_facility_assessment(
    assessment_id: uuid.UUID,
    request: Request,
    payload: AssessmentReviewRequest,
    session: DbSessionDep,
    actor: AssessApproveDep,
) -> FacilityAssessmentItem:
    ip = request.client.host if request.client else None
    return review_facility_assessment(
        session, actor=actor, assessment_id=assessment_id, payload=payload, ip_address=ip
    )


# ---------------------------------------------------------------------------
# Village & Regional Profile Generation & History
# ---------------------------------------------------------------------------
@router.get(
    "/villages/{village_id}/profile",
    response_model=VillageProfileResponse,
    summary="Retrieve latest persisted 7-section village profile snapshot",
)
def get_village_profile(
    village_id: uuid.UUID,
    session: DbSessionDep,
    actor: AssessReadDep,
) -> VillageProfileResponse:
    return get_latest_village_profile(session, actor, village_id)


@router.post(
    "/villages/{village_id}/profile",
    response_model=VillageProfileResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Generate and persist a reproducible 7-section village profile snapshot",
)
def post_generate_village_profile(
    village_id: uuid.UUID,
    request: Request,
    session: DbSessionDep,
    actor: ProfileGenerateDep,
    methodology_version_code: Annotated[str | None, Query()] = None,
) -> VillageProfileResponse:
    ip = request.client.host if request.client else None
    return generate_village_profile(
        session,
        actor=actor,
        village_id=village_id,
        methodology_version_code=methodology_version_code,
        ip_address=ip,
    )


@router.get(
    "/villages/{village_id}/history",
    response_model=list[VillageProfileHistoryItem],
    summary="Retrieve historical village profile versions",
)
def get_village_history(
    village_id: uuid.UUID,
    session: DbSessionDep,
    actor: AssessReadDep,
) -> list[VillageProfileHistoryItem]:
    return get_village_profile_history(session, actor, village_id)


@router.post(
    "/regions/{region_id}/profile",
    response_model=RegionalProfileResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Generate aggregated GP, Block, or District regional profile snapshot",
)
def post_generate_regional_profile(
    region_id: uuid.UUID,
    request: Request,
    session: DbSessionDep,
    actor: ProfileGenerateDep,
    methodology_version_code: Annotated[str | None, Query()] = None,
    include_synthetic: Annotated[bool, Query()] = True,
) -> RegionalProfileResponse:
    ip = request.client.host if request.client else None
    return generate_regional_profile(
        session,
        actor=actor,
        region_id=region_id,
        methodology_version_code=methodology_version_code,
        include_synthetic=include_synthetic,
        ip_address=ip,
    )
