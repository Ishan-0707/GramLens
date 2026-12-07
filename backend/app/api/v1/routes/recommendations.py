"""FastAPI router for Phase 8 Development Recommendations & Impact Simulation."""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.db.session import get_db_session
from app.models.auth import User
from app.modules.auth.dependencies import require_permissions
from app.modules.recommendations.schemas import (
    DevelopmentRecommendationItem,
    ImpactSimulationCreateRequest,
    PaginatedRecommendationsResponse,
    RecommendationDashboardSummaryResponse,
    RecommendationMethodologyCreateRequest,
    RecommendationMethodologyItem,
    RecommendationRunDetailResponse,
    RecommendationRunRequest,
    RecommendationRunSummaryResponse,
    ScenarioComparisonResponse,
    SimulationScenarioDetailResponse,
    SimulationScenarioSummaryResponse,
)
from app.modules.recommendations.service import (
    compare_impact_scenarios,
    create_impact_simulation_scenario,
    create_recommendation_methodology,
    generate_recommendation_run,
    get_impact_simulation_detail,
    get_recommendation_dashboard_summary,
    get_recommendation_item_detail,
    get_recommendation_run_detail,
    get_recommendations_geojson,
    list_impact_simulations,
    list_recommendation_methodologies,
    list_recommendation_runs,
    list_recommendations_paginated,
)

router = APIRouter(tags=["Phase 8: Recommendations & Impact Simulation"])

DbSessionDep = Annotated[Session, Depends(get_db_session)]
RecReadDep = Annotated[User, Depends(require_permissions("recommendation:read"))]
RecGenerateDep = Annotated[User, Depends(require_permissions("recommendation:generate"))]
RecMethodManageDep = Annotated[
    User, Depends(require_permissions("recommendation:methodology:manage"))
]
SimRunDep = Annotated[User, Depends(require_permissions("simulation:run"))]


@router.get(
    "/recommendations/dashboard",
    response_model=RecommendationDashboardSummaryResponse,
    summary="Recommendations & Impact Simulation workspace summary & Khordha readiness",
)
def get_recommendations_dashboard(
    session: DbSessionDep,
    actor: RecReadDep,
    include_synthetic: Annotated[bool, Query()] = True,
) -> RecommendationDashboardSummaryResponse:
    return get_recommendation_dashboard_summary(session, actor, include_synthetic=include_synthetic)


@router.get(
    "/recommendations/methodology/versions",
    response_model=list[RecommendationMethodologyItem],
    summary="List versioned recommendation priority weights & cost norm catalogs",
)
def get_recommendation_methodologies(
    session: DbSessionDep,
    _: RecReadDep,
) -> list[RecommendationMethodologyItem]:
    return list_recommendation_methodologies(session)


@router.post(
    "/recommendations/methodology/versions",
    response_model=RecommendationMethodologyItem,
    status_code=status.HTTP_201_CREATED,
    summary="Create custom recommendation scoring & verified unit-cost norm catalog",
)
def post_recommendation_methodology(
    request: Request,
    payload: RecommendationMethodologyCreateRequest,
    session: DbSessionDep,
    actor: RecMethodManageDep,
) -> RecommendationMethodologyItem:
    ip = request.client.host if request.client else None
    return create_recommendation_methodology(session, actor=actor, payload=payload, ip_address=ip)


@router.post(
    "/recommendations/runs",
    response_model=RecommendationRunDetailResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Generate traceable candidate recommendations from a Phase 7 gap detection run",
)
def post_recommendation_run(
    request: Request,
    payload: RecommendationRunRequest,
    session: DbSessionDep,
    actor: RecGenerateDep,
) -> RecommendationRunDetailResponse:
    ip = request.client.host if request.client else None
    return generate_recommendation_run(session, actor=actor, payload=payload, ip_address=ip)


@router.get(
    "/recommendations/runs",
    response_model=list[RecommendationRunSummaryResponse],
    summary="List accessible recommendation generation runs",
)
def get_recommendation_runs(
    session: DbSessionDep,
    actor: RecReadDep,
    include_synthetic: Annotated[bool, Query()] = True,
) -> list[RecommendationRunSummaryResponse]:
    return list_recommendation_runs(session, actor, include_synthetic=include_synthetic)


@router.get(
    "/recommendations/runs/{run_id}",
    response_model=RecommendationRunDetailResponse,
    summary="Fetch recommendation run metadata & top ranked candidate interventions",
)
def get_recommendation_run(
    run_id: uuid.UUID,
    session: DbSessionDep,
    actor: RecReadDep,
) -> RecommendationRunDetailResponse:
    return get_recommendation_run_detail(session, actor, run_id)


@router.get(
    "/recommendations/runs/{run_id}/items",
    response_model=PaginatedRecommendationsResponse,
    summary="List & filter candidate interventions for a recommendation run",
)
def get_recommendation_run_items(
    run_id: uuid.UUID,
    session: DbSessionDep,
    actor: RecReadDep,
    eligibility_status: Annotated[str | None, Query()] = None,
    intervention_category: Annotated[str | None, Query()] = None,
    cost_status: Annotated[str | None, Query()] = None,
    priority_band: Annotated[str | None, Query()] = None,
    facility_category_code: Annotated[str | None, Query()] = None,
    only_primary: Annotated[bool, Query()] = False,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 25,
) -> PaginatedRecommendationsResponse:
    return list_recommendations_paginated(
        session,
        actor,
        run_id=run_id,
        eligibility_status=eligibility_status,
        intervention_category=intervention_category,
        cost_status=cost_status,
        priority_band=priority_band,
        facility_category_code=facility_category_code,
        only_primary=only_primary,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/recommendations/runs/{run_id}/geojson",
    summary="GeoJSON overlay of Proposed / Simulated intervention locations",
)
def get_recommendation_run_geojson(
    run_id: uuid.UUID,
    session: DbSessionDep,
    actor: RecReadDep,
    include_alternatives: Annotated[bool, Query()] = False,
) -> dict[str, Any]:
    return get_recommendations_geojson(
        session, actor, run_id=run_id, include_alternatives=include_alternatives
    )


@router.get(
    "/recommendations/items/{recommendation_id}",
    response_model=DevelopmentRecommendationItem,
    summary="Inspect single candidate intervention with 10-point traceability & cost breakdown",
)
def get_single_recommendation_item(
    recommendation_id: uuid.UUID,
    session: DbSessionDep,
    actor: RecReadDep,
) -> DevelopmentRecommendationItem:
    return get_recommendation_item_detail(session, actor, recommendation_id)


@router.post(
    "/scenarios",
    response_model=SimulationScenarioDetailResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create & execute a non-destructive counterfactual Impact Simulation scenario",
)
def post_simulation_scenario(
    request: Request,
    payload: ImpactSimulationCreateRequest,
    session: DbSessionDep,
    actor: SimRunDep,
) -> SimulationScenarioDetailResponse:
    ip = request.client.host if request.client else None
    return create_impact_simulation_scenario(session, actor=actor, payload=payload, ip_address=ip)


@router.get(
    "/scenarios",
    response_model=list[SimulationScenarioSummaryResponse],
    summary="List accessible counterfactual Impact Simulation scenarios",
)
def get_simulation_scenarios(
    session: DbSessionDep,
    actor: RecReadDep,
    include_synthetic: Annotated[bool, Query()] = True,
) -> list[SimulationScenarioSummaryResponse]:
    return list_impact_simulations(session, actor, include_synthetic=include_synthetic)


@router.get(
    "/scenarios/compare",
    response_model=ScenarioComparisonResponse,
    summary="Side-by-side comparison of two counterfactual Impact Simulation scenarios",
)
def get_scenarios_comparison(
    scenario_a: Annotated[uuid.UUID, Query()],
    scenario_b: Annotated[uuid.UUID, Query()],
    session: DbSessionDep,
    actor: RecReadDep,
) -> ScenarioComparisonResponse:
    return compare_impact_scenarios(
        session, actor, scenario_a_id=scenario_a, scenario_b_id=scenario_b
    )


@router.get(
    "/scenarios/{scenario_id}",
    response_model=SimulationScenarioDetailResponse,
    summary="Inspect a counterfactual Impact Simulation scenario & per-village deltas",
)
def get_simulation_scenario(
    scenario_id: uuid.UUID,
    session: DbSessionDep,
    actor: RecReadDep,
) -> SimulationScenarioDetailResponse:
    return get_impact_simulation_detail(session, actor, scenario_id)
