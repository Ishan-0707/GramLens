"""Phase 3 & Phase 9 evidence, budget planning, and development roadmap API."""

from __future__ import annotations

import math
import uuid
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import desc, select
from sqlalchemy.orm import Session, selectinload

from app.db.session import get_db_session
from app.models.auth import User
from app.models.recommendations import (
    DevelopmentBudgetPlan,
    DevelopmentPlanProject,
    DevelopmentRecommendation,
    RecommendationRun,
)
from app.modules.auth.dependencies import require_permissions
from app.modules.auth.scoping import apply_actor_scope
from app.modules.auth.service import has_role, record_audit_log
from app.modules.intelligence_analyst import grounded_analyst_answer, ml_suitability_audit
from app.modules.recommendations.planning import (
    optimize_constrained_portfolio,
    optimize_development_portfolio,
    preview_roadmap_schedule,
    schedule_portfolio,
)

router = APIRouter(prefix="/intelligence", tags=["Phase 3: Evidence & Development Planning"])

DbSessionDep = Annotated[Session, Depends(get_db_session)]
PlanningDep = Annotated[User, Depends(require_permissions("planning:simulate"))]
ReadDep = Annotated[
    User,
    Depends(require_permissions("recommendation:read", allow_public_demo_post=True)),
]


class PlanningConstraints(BaseModel):
    sector_min_inr: dict[str, float] = Field(default_factory=dict)
    sector_max_inr: dict[str, float] = Field(default_factory=dict)
    max_village_budget_share_pct: float | None = Field(default=None, gt=0, le=100)

    @model_validator(mode="after")
    def validate_sector_constraints(self) -> PlanningConstraints:
        for field_name in ("sector_min_inr", "sector_max_inr"):
            constraints = getattr(self, field_name)
            normalized: dict[str, float] = {}
            for key, value in constraints.items():
                sector = key.strip()
                if not sector or len(sector) > 64:
                    raise ValueError("Sector category codes must be 1 to 64 characters")
                if sector in normalized:
                    raise ValueError(f"Duplicate sector category code: {sector}")
                if not math.isfinite(value) or not 0 <= value <= 100_000_000_000:
                    raise ValueError(
                        "Sector allocations must be finite and between 0 and INR 100 billion"
                    )
                normalized[sector] = value
            setattr(self, field_name, normalized)
        for sector, minimum in self.sector_min_inr.items():
            maximum = self.sector_max_inr.get(sector)
            if maximum is not None and minimum > maximum:
                raise ValueError(f"Minimum allocation exceeds maximum for sector {sector}")
        return self


class PortfolioPlanningRequest(BaseModel):
    recommendation_run_id: uuid.UUID
    budget_inr: float | None = Field(default=None, ge=0)
    constraints: PlanningConstraints = Field(default_factory=PlanningConstraints)


class AnalystRequest(BaseModel):
    village_id: uuid.UUID
    question: str = Field(min_length=1, max_length=1000)


class AnnualBudget(BaseModel):
    year: int = Field(ge=2000, le=2200)
    budget_inr: float = Field(ge=0, le=100_000_000_000, allow_inf_nan=False)


class DurationInput(BaseModel):
    months: int = Field(ge=1, le=120)
    source: str = Field(min_length=1, max_length=240)

    @model_validator(mode="after")
    def normalize_source(self) -> DurationInput:
        self.source = self.source.strip()
        if not self.source:
            raise ValueError("A source is required for every supplied duration")
        return self


class PlanDependency(BaseModel):
    recommendation_id: uuid.UUID
    depends_on_recommendation_id: uuid.UUID


class RoadmapPreviewRequest(BaseModel):
    recommendation_run_id: uuid.UUID
    recommendation_ids: list[uuid.UUID] | None = Field(default=None, max_length=500)
    budget_inr: float | None = Field(
        default=None, ge=0, le=100_000_000_000, allow_inf_nan=False
    )
    constraints: PlanningConstraints = Field(default_factory=PlanningConstraints)
    annual_budgets: list[AnnualBudget] = Field(default_factory=list, max_length=30)
    duration_inputs: dict[str, DurationInput] = Field(default_factory=dict)
    dependencies: list[PlanDependency] = Field(default_factory=list, max_length=500)

    @model_validator(mode="after")
    def validate_preview_inputs(self) -> RoadmapPreviewRequest:
        years = [item.year for item in self.annual_budgets]
        if len(years) != len(set(years)):
            raise ValueError("Annual budget years must be unique")
        if any(not key for key in self.duration_inputs):
            raise ValueError("Duration input recommendation IDs cannot be blank")
        return self


class CreateBudgetPlanRequest(BaseModel):
    recommendation_run_id: uuid.UUID
    name: str = Field(min_length=1, max_length=180)
    budget_inr: float = Field(ge=0, le=100_000_000_000, allow_inf_nan=False)
    selected_recommendation_ids: list[uuid.UUID] | None = Field(default=None, max_length=500)
    constraints: PlanningConstraints = Field(default_factory=PlanningConstraints)
    annual_budgets: list[AnnualBudget] = Field(default_factory=list, max_length=30)
    duration_inputs: dict[str, DurationInput] = Field(default_factory=dict)
    dependencies: list[PlanDependency] = Field(default_factory=list, max_length=500)

    @model_validator(mode="after")
    def validate_plan_inputs(self) -> CreateBudgetPlanRequest:
        self.name = self.name.strip()
        if not self.name:
            raise ValueError("Plan name cannot be blank")
        years = [item.year for item in self.annual_budgets]
        if len(years) != len(set(years)):
            raise ValueError("Annual budget years must be unique")
        if any(not key for key in self.duration_inputs):
            raise ValueError("Duration input recommendation IDs cannot be blank")
        return self


class UpdateBudgetPlanRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=180)
    budget_inr: float | None = Field(default=None, ge=0, le=100_000_000_000, allow_inf_nan=False)
    selected_recommendation_ids: list[uuid.UUID] | None = Field(default=None, max_length=500)
    constraints: PlanningConstraints | None = None
    annual_budgets: list[AnnualBudget] | None = Field(default=None, max_length=30)
    duration_inputs: dict[str, DurationInput] | None = None
    dependencies: list[PlanDependency] | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def validate_update_inputs(self) -> UpdateBudgetPlanRequest:
        if self.name is not None:
            self.name = self.name.strip()
            if not self.name:
                raise ValueError("Plan name cannot be blank")
        if self.annual_budgets is not None:
            years = [item.year for item in self.annual_budgets]
            if len(years) != len(set(years)):
                raise ValueError("Annual budget years must be unique")
        if self.duration_inputs is not None and any(not key for key in self.duration_inputs):
            raise ValueError("Duration input recommendation IDs cannot be blank")
        return self


class UpdateProjectProgressRequest(BaseModel):
    implementation_status: Literal[
        "not_started", "in_progress", "delayed", "completed", "unable_to_verify"
    ]
    progress_pct: float | None = Field(default=None, ge=0, le=100, allow_inf_nan=False)
    progress_source: str | None = Field(default=None, max_length=240)
    progress_notes: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def validate_progress_provenance(self) -> UpdateProjectProgressRequest:
        if self.progress_source is not None:
            self.progress_source = self.progress_source.strip() or None
        if self.progress_notes is not None:
            self.progress_notes = self.progress_notes.strip() or None
        if self.implementation_status == "unable_to_verify" and self.progress_pct is not None:
            raise ValueError("Cannot record numeric progress_pct when status is unable_to_verify")
        if (
            self.progress_pct is not None
            or self.implementation_status in {"in_progress", "delayed", "completed"}
        ) and not self.progress_source:
            raise ValueError(
                "A verification source is required when recording implementation progress"
            )
        return self


class ReviewBudgetPlanRequest(BaseModel):
    decision: str = Field(pattern="^(approved|rejected)$")
    note: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def require_rejection_note(self) -> ReviewBudgetPlanRequest:
        if self.note is not None:
            self.note = self.note.strip()
        if self.decision == "rejected" and not self.note:
            raise ValueError("A review note is required when rejecting a plan")
        return self


class CompareBudgetPlansRequest(BaseModel):
    plan_a_id: uuid.UUID
    plan_b_id: uuid.UUID


def _load_scoped_recommendations(
    session: Session,
    actor: User,
    run_id: uuid.UUID,
) -> tuple[RecommendationRun, list[dict[str, object]]]:
    run = session.scalar(
        apply_actor_scope(
            session,
            select(RecommendationRun).where(RecommendationRun.id == run_id),
            RecommendationRun,
            actor,
            geography_attribute="region_entity_id",
        )
    )
    if run is None:
        raise HTTPException(status_code=404, detail="Recommendation run not found")

    items = list(
        session.scalars(
            apply_actor_scope(
                session,
                select(DevelopmentRecommendation).where(DevelopmentRecommendation.run_id == run.id),
                DevelopmentRecommendation,
                actor,
                geography_attribute="village_id",
            )
        ).all()
    )
    normalized: list[dict[str, object]] = []
    for item in items:
        cost_breakdown = item.cost_breakdown_json or {}
        normalized.append(
            {
                "recommendation_id": str(item.id),
                "intervention_title": item.intervention_title,
                "village_id": str(item.village_id),
                "facility_category_code": item.facility_category_code,
                "mutual_exclusion_group_key": item.mutual_exclusion_group_key,
                "priority_score": item.priority_score,
                "expected_beneficiaries": item.expected_beneficiaries,
                "cost_status": item.cost_status,
                "indicative_cost_inr": item.indicative_cost_inr,
                "cost_source": cost_breakdown.get("source"),
            }
        )
    return run, normalized


def _select_explicit_recommendations(
    normalized: list[dict[str, object]],
    requested_ids: list[uuid.UUID],
    budget_inr: float | None,
) -> dict[str, Any]:
    by_id = {str(item["recommendation_id"]): item for item in normalized}
    unique_ids: list[str] = []
    seen: set[str] = set()
    for raw_id in requested_ids:
        key = str(raw_id)
        if key not in seen:
            seen.add(key)
            unique_ids.append(key)

    missing = [key for key in unique_ids if key not in by_id]
    if missing:
        raise HTTPException(
            status_code=404,
            detail="One or more requested recommendations were not found in this run or scope",
        )

    chosen_items = [by_id[key] for key in unique_ids]
    groups: dict[str, str] = {}
    selected: list[dict[str, Any]] = []
    missing_cost_inputs: list[dict[str, Any]] = []
    sector_allocations: dict[str, float] = {}
    villages: set[str] = set()
    total_cost = 0.0
    costed_count = 0
    for item in chosen_items:
        rec_id = str(item["recommendation_id"])
        group_key = str(item.get("mutual_exclusion_group_key") or rec_id)
        if group_key in groups:
            raise HTTPException(
                status_code=422,
                detail=f"Mutually exclusive alternatives selected in group {group_key}",
            )
        groups[group_key] = rec_id
        cost_val = item.get("indicative_cost_inr")
        cost_status = str(item.get("cost_status") or "insufficient_data")
        cost_source = str(item.get("cost_source") or "").strip()
        has_valid_cost = (
            isinstance(cost_val, (int, float))
            and math.isfinite(float(cost_val))
            and float(cost_val) >= 0
            and cost_status in {"estimated", "user_configured"}
            and bool(cost_source)
        )
        entry = {
            **item,
            "cost_inr": float(cost_val) if has_valid_cost else None,
            "cost_status": cost_status,
            "cost_source": cost_source or None,
        }
        selected.append(entry)
        if has_valid_cost:
            costed_count += 1
            total_cost += float(cost_val)
            sector = str(item.get("facility_category_code") or "unknown")
            sector_allocations[sector] = sector_allocations.get(sector, 0.0) + float(cost_val)
        else:
            missing_cost_inputs.append(
                {
                    "recommendation_id": rec_id,
                    "intervention_title": item.get("intervention_title"),
                    "cost_status": cost_status,
                }
            )
        if item.get("village_id"):
            villages.add(str(item["village_id"]))

    if budget_inr is not None and total_cost > budget_inr:
        raise HTTPException(
            status_code=422,
            detail=(
                f"Selected costed projects (INR {total_cost:,.0f}) exceed "
                f"the supplied budget ceiling (INR {budget_inr:,.0f})"
            ),
        )

    excluded = [
        {
            "recommendation_id": item["recommendation_id"],
            "reason": "Not included in the planner-selected roadmap set.",
        }
        for item in normalized
        if str(item["recommendation_id"]) not in seen
    ]
    return {
        "status": (
            "calculated"
            if selected and len(missing_cost_inputs) == 0 and costed_count == len(selected)
            else ("insufficient_cost_data" if not costed_count else "partially_calculated")
        ),
        "selected": selected,
        "excluded": excluded,
        "missing_cost_inputs": missing_cost_inputs,
        "budget_inr": budget_inr,
        "total_cost_inr": total_cost if costed_count else None,
        "remaining_budget_inr": (
            max(0.0, budget_inr - total_cost) if budget_inr is not None and costed_count else None
        ),
        "deduplicated_beneficiary_count": len(villages),
        "beneficiary_estimate_status": (
            "deduplicated_village_count" if villages else "insufficient_data"
        ),
        "sector_allocations_inr": sector_allocations,
        "method": "Planner-curated roadmap selection",
        "limitations": [
            (
                "Projects without source-backed costs remain unschedulable "
                "until cost inputs are recorded."
            ),
            (
                "Beneficiary counts reflect distinct target villages, "
                "not duplicate intervention tallies."
            ),
        ],
    }


def _compute_plan_snapshot(
    *,
    normalized: list[dict[str, object]],
    budget_inr: float | None,
    constraints: PlanningConstraints,
    annual_budgets_list: list[AnnualBudget],
    duration_inputs_map: dict[str, DurationInput],
    dependencies_list: list[PlanDependency],
    selected_recommendation_ids: list[uuid.UUID] | None = None,
    prune_unselected_schedule_inputs: bool = False,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    constraint_data = constraints.model_dump(mode="json", exclude_none=True)
    if selected_recommendation_ids is not None:
        result = _select_explicit_recommendations(
            normalized=normalized,
            requested_ids=selected_recommendation_ids,
            budget_inr=budget_inr,
        )
    else:
        try:
            if any(constraint_data.values()):
                result = optimize_constrained_portfolio(
                    interventions=normalized,
                    budget_inr=budget_inr,
                    sector_min_inr=constraints.sector_min_inr,
                    sector_max_inr=constraints.sector_max_inr,
                    max_village_budget_share_pct=constraints.max_village_budget_share_pct,
                )
            else:
                result = optimize_development_portfolio(
                    interventions=normalized,
                    budget_inr=budget_inr,
                )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    selected = result.get("selected", [])
    if not isinstance(selected, list):
        raise HTTPException(status_code=500, detail="Planning engine returned an invalid result")
    selected_ids = {str(item.get("recommendation_id")) for item in selected}
    annual_budgets = {item.year: item.budget_inr for item in annual_budgets_list}
    duration_inputs = {
        recommendation_id: item.model_dump(mode="json")
        for recommendation_id, item in duration_inputs_map.items()
        if not prune_unselected_schedule_inputs or recommendation_id in selected_ids
    }
    dependency_inputs = [
        {
            "recommendation_id": str(item.recommendation_id),
            "depends_on_recommendation_id": str(item.depends_on_recommendation_id),
        }
        for item in dependencies_list
        if not prune_unselected_schedule_inputs
        or (
            str(item.recommendation_id) in selected_ids
            and str(item.depends_on_recommendation_id) in selected_ids
        )
    ]
    try:
        schedule_result = schedule_portfolio(
            selected=selected,
            annual_budgets=annual_budgets,
            duration_inputs=duration_inputs,
            dependencies=dependency_inputs,
        )
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    schedule = {
        "inputs": {
            "annual_budgets": [item.model_dump(mode="json") for item in annual_budgets_list],
            "duration_inputs": duration_inputs,
            "dependencies": dependency_inputs,
        },
        "result": schedule_result,
    }
    return constraint_data, schedule, result


def _sync_plan_projects(
    session: Session,
    plan: DevelopmentBudgetPlan,
    normalized: list[dict[str, object]],
    schedule: dict[str, Any],
    result: dict[str, Any],
) -> None:
    """Persist normalized roadmap project rows aligned with the plan snapshot."""
    norm_by_id = {str(item["recommendation_id"]): item for item in normalized}
    selected = result.get("selected", []) if isinstance(result, dict) else []
    sched_inputs = (schedule or {}).get("inputs", {})
    sched_result = (schedule or {}).get("result", {})
    duration_inputs = sched_inputs.get("duration_inputs", {})
    dep_edges = sched_inputs.get("dependencies", [])

    deps_by_id: dict[str, list[str]] = {}
    for edge in dep_edges:
        rec_id = str(edge.get("recommendation_id") or "")
        parent_id = str(edge.get("depends_on_recommendation_id") or "")
        if rec_id and parent_id:
            deps_by_id.setdefault(rec_id, []).append(parent_id)

    scheduled_by_id = {
        str(item.get("recommendation_id")): item
        for item in sched_result.get("scheduled", [])
        if isinstance(item, dict) and item.get("recommendation_id")
    }
    unscheduled_reasons = {
        str(item.get("recommendation_id")): str(item.get("reason") or "")
        for item in sched_result.get("unscheduled", [])
        if isinstance(item, dict) and item.get("recommendation_id")
    }
    conflict_ids = {
        str(item.get("recommendation_id"))
        for item in sched_result.get("conflicts", [])
        if isinstance(item, dict) and item.get("recommendation_id")
    }

    existing_rows = {
        str(row.recommendation_id): row
        for row in session.scalars(
            select(DevelopmentPlanProject).where(DevelopmentPlanProject.plan_id == plan.id)
        ).all()
    }
    keep_ids: set[str] = set()

    for sel in selected:
        if not isinstance(sel, dict) or not sel.get("recommendation_id"):
            continue
        rec_id = str(sel["recommendation_id"])
        src = norm_by_id.get(rec_id, {})
        village_raw = sel.get("village_id") or src.get("village_id")
        if not village_raw:
            continue
        keep_ids.add(rec_id)
        sched_entry = scheduled_by_id.get(rec_id)
        dur_entry = duration_inputs.get(rec_id)
        is_sched = sched_entry is not None
        sched_status = (
            "scheduled"
            if is_sched
            else ("conflict" if rec_id in conflict_ids else "unscheduled")
        )
        cost_raw = sel.get("cost_inr")
        cost_val = float(cost_raw) if isinstance(cost_raw, (int, float)) else None
        priority_raw = (
            sel.get("priority_score")
            if sel.get("priority_score") is not None
            else src.get("priority_score")
        )
        priority_val = float(priority_raw) if isinstance(priority_raw, (int, float)) else None
        ben_raw = (
            sel.get("expected_beneficiaries")
            if sel.get("expected_beneficiaries") is not None
            else src.get("expected_beneficiaries")
        )
        ben_val = int(ben_raw) if isinstance(ben_raw, int) else None

        existing = existing_rows.get(rec_id)
        if existing is None:
            row = DevelopmentPlanProject(
                plan_id=plan.id,
                recommendation_id=uuid.UUID(rec_id),
                organization_id=plan.organization_id,
                village_id=uuid.UUID(str(village_raw)),
                intervention_title=str(
                    sel.get("intervention_title") or src.get("intervention_title") or "Intervention"
                )[:220],
                facility_category_code=str(
                    sel.get("facility_category_code")
                    or src.get("facility_category_code")
                    or "unknown"
                )[:64],
                priority_score=priority_val,
                expected_beneficiaries=ben_val,
                cost_inr=cost_val,
                cost_status=str(
                    sel.get("cost_status") or src.get("cost_status") or "insufficient_data"
                )[:24],
                cost_source=(
                    str(sel.get("cost_source") or src.get("cost_source") or "").strip()[:240]
                    or None
                ),
                duration_months=(
                    int(dur_entry["months"])
                    if isinstance(dur_entry, dict) and isinstance(dur_entry.get("months"), int)
                    else None
                ),
                duration_source=(
                    str(dur_entry.get("source") or "").strip()[:240] or None
                    if isinstance(dur_entry, dict)
                    else None
                ),
                depends_on_ids_json=sorted(set(deps_by_id.get(rec_id, []))),
                scheduled_start_year=(
                    int(sched_entry["start_year"]) if is_sched else None
                ),
                scheduled_start_month=(
                    int(sched_entry.get("start_month", 1)) if is_sched else None
                ),
                scheduled_end_year=int(sched_entry["end_year"]) if is_sched else None,
                scheduled_end_month=(
                    int(sched_entry.get("end_month", 12)) if is_sched else None
                ),
                schedule_status=sched_status,
                schedule_reason=unscheduled_reasons.get(rec_id) if not is_sched else None,
                implementation_status="not_started" if is_sched else "unable_to_verify",
                is_synthetic=plan.is_synthetic,
            )
            session.add(row)
        else:
            existing.intervention_title = str(
                sel.get("intervention_title")
                or src.get("intervention_title")
                or existing.intervention_title
            )[:220]
            existing.facility_category_code = str(
                sel.get("facility_category_code")
                or src.get("facility_category_code")
                or existing.facility_category_code
            )[:64]
            existing.priority_score = priority_val
            existing.expected_beneficiaries = ben_val
            existing.cost_inr = cost_val
            existing.cost_status = str(
                sel.get("cost_status") or src.get("cost_status") or "insufficient_data"
            )[:24]
            existing.cost_source = (
                str(sel.get("cost_source") or src.get("cost_source") or "").strip()[:240] or None
            )
            existing.duration_months = (
                int(dur_entry["months"])
                if isinstance(dur_entry, dict) and isinstance(dur_entry.get("months"), int)
                else None
            )
            existing.duration_source = (
                str(dur_entry.get("source") or "").strip()[:240] or None
                if isinstance(dur_entry, dict)
                else None
            )
            existing.depends_on_ids_json = sorted(set(deps_by_id.get(rec_id, [])))
            existing.scheduled_start_year = int(sched_entry["start_year"]) if is_sched else None
            existing.scheduled_start_month = (
                int(sched_entry.get("start_month", 1)) if is_sched else None
            )
            existing.scheduled_end_year = int(sched_entry["end_year"]) if is_sched else None
            existing.scheduled_end_month = (
                int(sched_entry.get("end_month", 12)) if is_sched else None
            )
            existing.schedule_status = sched_status
            existing.schedule_reason = unscheduled_reasons.get(rec_id) if not is_sched else None

    for rec_id, row in existing_rows.items():
        if rec_id not in keep_ids:
            session.delete(row)


@router.post(
    "/planning/optimize", summary="Cost-aware deterministic development portfolio planning"
)
def optimize_portfolio(
    payload: PortfolioPlanningRequest,
    session: DbSessionDep,
    actor: PlanningDep,
) -> dict[str, Any]:
    _, normalized = _load_scoped_recommendations(session, actor, payload.recommendation_run_id)
    constraint_data = payload.constraints.model_dump(mode="json", exclude_none=True)
    try:
        if any(constraint_data.values()):
            return optimize_constrained_portfolio(
                interventions=normalized,
                budget_inr=payload.budget_inr,
                sector_min_inr=payload.constraints.sector_min_inr,
                sector_max_inr=payload.constraints.sector_max_inr,
                max_village_budget_share_pct=payload.constraints.max_village_budget_share_pct,
            )
        return optimize_development_portfolio(
            interventions=normalized, budget_inr=payload.budget_inr
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post(
    "/planning/schedule/preview",
    summary="Preview multi-year development roadmap schedule and conflict checks",
)
def preview_schedule_endpoint(
    payload: RoadmapPreviewRequest,
    session: DbSessionDep,
    actor: PlanningDep,
) -> dict[str, Any]:
    _, normalized = _load_scoped_recommendations(session, actor, payload.recommendation_run_id)
    if payload.recommendation_ids is not None:
        selection_result = _select_explicit_recommendations(
            normalized=normalized,
            requested_ids=payload.recommendation_ids,
            budget_inr=payload.budget_inr,
        )
    else:
        constraint_data = payload.constraints.model_dump(mode="json", exclude_none=True)
        try:
            if any(constraint_data.values()):
                selection_result = optimize_constrained_portfolio(
                    interventions=normalized,
                    budget_inr=payload.budget_inr,
                    sector_min_inr=payload.constraints.sector_min_inr,
                    sector_max_inr=payload.constraints.sector_max_inr,
                    max_village_budget_share_pct=payload.constraints.max_village_budget_share_pct,
                )
            else:
                selection_result = optimize_development_portfolio(
                    interventions=normalized, budget_inr=payload.budget_inr
                )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    selected = selection_result.get("selected", [])
    annual_budgets = {item.year: item.budget_inr for item in payload.annual_budgets}
    duration_inputs = {
        rec_id: item.model_dump(mode="json")
        for rec_id, item in payload.duration_inputs.items()
    }
    dependency_inputs = [
        {
            "recommendation_id": str(item.recommendation_id),
            "depends_on_recommendation_id": str(item.depends_on_recommendation_id),
        }
        for item in payload.dependencies
    ]
    schedule_result = preview_roadmap_schedule(
        selected=selected,
        annual_budgets=annual_budgets,
        duration_inputs=duration_inputs,
        dependencies=dependency_inputs,
    )
    return {
        "optimization_status": selection_result.get("status"),
        "selected": selected,
        "missing_cost_inputs": selection_result.get("missing_cost_inputs", []),
        "total_cost_inr": selection_result.get("total_cost_inr"),
        "deduplicated_beneficiary_count": selection_result.get("deduplicated_beneficiary_count"),
        "schedule": schedule_result,
    }


def _plan_query(session: Session, actor: User):
    statement = select(DevelopmentBudgetPlan).options(
        selectinload(DevelopmentBudgetPlan.projects)
    )
    if not has_role(actor, "super_admin"):
        if actor.organization_id is None:
            return statement.where(DevelopmentBudgetPlan.id.is_(None))
        statement = statement.where(DevelopmentBudgetPlan.organization_id == actor.organization_id)
    return apply_actor_scope(
        session,
        statement,
        DevelopmentBudgetPlan,
        actor,
        geography_attribute="region_entity_id",
    )


def _project_response(proj: DevelopmentPlanProject) -> dict[str, Any]:
    start_period = (
        f"FY{proj.scheduled_start_year}-M{proj.scheduled_start_month or 1:02d}"
        if proj.scheduled_start_year is not None
        else None
    )
    end_period = (
        f"FY{proj.scheduled_end_year}-M{proj.scheduled_end_month or 12:02d}"
        if proj.scheduled_end_year is not None
        else None
    )
    return {
        "id": str(proj.id),
        "plan_id": str(proj.plan_id),
        "recommendation_id": str(proj.recommendation_id),
        "village_id": str(proj.village_id),
        "intervention_title": proj.intervention_title,
        "facility_category_code": proj.facility_category_code,
        "priority_score": proj.priority_score,
        "expected_beneficiaries": proj.expected_beneficiaries,
        "cost_inr": proj.cost_inr,
        "cost_status": proj.cost_status,
        "cost_source": proj.cost_source,
        "duration_months": proj.duration_months,
        "duration_source": proj.duration_source,
        "depends_on_recommendation_ids": proj.depends_on_ids_json or [],
        "scheduled_start_year": proj.scheduled_start_year,
        "scheduled_start_month": proj.scheduled_start_month,
        "scheduled_end_year": proj.scheduled_end_year,
        "scheduled_end_month": proj.scheduled_end_month,
        "start_period": start_period,
        "end_period": end_period,
        "schedule_status": proj.schedule_status,
        "schedule_reason": proj.schedule_reason,
        "implementation_status": proj.implementation_status,
        "progress_pct": proj.progress_pct,
        "progress_source": proj.progress_source,
        "progress_notes": proj.progress_notes,
        "status_updated_at": (
            proj.status_updated_at.isoformat() if proj.status_updated_at else None
        ),
    }


def _plan_response(plan: DevelopmentBudgetPlan) -> dict[str, Any]:
    projects = [_project_response(p) for p in sorted(
        plan.projects,
        key=lambda item: (
            item.scheduled_start_year if item.scheduled_start_year is not None else 9999,
            -(float(item.priority_score) if item.priority_score is not None else 0.0),
            item.intervention_title,
        ),
    )]
    sched_res = (plan.schedule_json or {}).get("result", {})
    status_counts: dict[str, int] = {}
    for proj in projects:
        st = proj["implementation_status"]
        status_counts[st] = status_counts.get(st, 0) + 1
    scheduled_projects = [p for p in projects if p["schedule_status"] == "scheduled"]
    scheduled_villages = {p["village_id"] for p in scheduled_projects if p["village_id"]}
    verified_progress = [p["progress_pct"] for p in projects if p["progress_pct"] is not None]
    roadmap_summary = {
        "total_projects": len(projects),
        "scheduled_count": len(scheduled_projects),
        "unscheduled_count": sum(1 for p in projects if p["schedule_status"] == "unscheduled"),
        "conflict_count": len(sched_res.get("conflicts", [])),
        "total_scheduled_cost_inr": sum(
            float(p["cost_inr"])
            for p in scheduled_projects
            if isinstance(p["cost_inr"], (int, float))
        ),
        "scheduled_beneficiary_villages": len(scheduled_villages),
        "verified_progress_count": len(verified_progress),
        "average_verified_progress_pct": (
            round(sum(verified_progress) / len(verified_progress), 1)
            if verified_progress
            else None
        ),
        "implementation_status_counts": status_counts,
        "yearly_allocations": sched_res.get("yearly_allocations", []),
    }
    return {
        "id": str(plan.id),
        "name": plan.name,
        "status": plan.status,
        "organization_id": str(plan.organization_id) if plan.organization_id else None,
        "region_entity_id": str(plan.region_entity_id) if plan.region_entity_id else None,
        "recommendation_run_id": str(plan.recommendation_run_id),
        "budget_inr": plan.budget_inr,
        "constraints": plan.constraints_json,
        "schedule": plan.schedule_json,
        "result": plan.result_json,
        "projects": projects,
        "roadmap_summary": roadmap_summary,
        "is_synthetic": plan.is_synthetic,
        "created_at": plan.created_at.isoformat() if plan.created_at else None,
        "updated_at": plan.updated_at.isoformat() if plan.updated_at else None,
        "created_by": str(plan.created_by) if plan.created_by else None,
        "reviewed_by": str(plan.reviewed_by) if plan.reviewed_by else None,
        "review_note": plan.review_note,
        "reviewed_at": plan.reviewed_at.isoformat() if plan.reviewed_at else None,
    }


def _reload_plan(
    session: DbSessionDep, actor: User, plan: DevelopmentBudgetPlan
) -> dict[str, Any]:
    refreshed = session.scalar(
        _plan_query(session, actor).where(DevelopmentBudgetPlan.id == plan.id)
    )
    return _plan_response(refreshed or plan)


@router.post(
    "/planning/plans", status_code=201, summary="Create a persisted budget and development plan"
)
def create_budget_plan(
    payload: CreateBudgetPlanRequest,
    session: DbSessionDep,
    actor: PlanningDep,
) -> dict[str, Any]:
    run, normalized = _load_scoped_recommendations(session, actor, payload.recommendation_run_id)
    if not has_role(actor, "super_admin"):
        if actor.organization_id is None:
            raise HTTPException(status_code=404, detail="Recommendation run not found")
        if run.organization_id is not None and run.organization_id != actor.organization_id:
            raise HTTPException(status_code=404, detail="Recommendation run not found")

    constraint_data, schedule, result = _compute_plan_snapshot(
        normalized=normalized,
        budget_inr=payload.budget_inr,
        constraints=payload.constraints,
        annual_budgets_list=payload.annual_budgets,
        duration_inputs_map=payload.duration_inputs,
        dependencies_list=payload.dependencies,
        selected_recommendation_ids=payload.selected_recommendation_ids,
    )

    plan_org_id = (
        run.organization_id
        if has_role(actor, "super_admin")
        else (run.organization_id or actor.organization_id)
    )
    plan = DevelopmentBudgetPlan(
        organization_id=plan_org_id,
        region_entity_id=run.region_entity_id,
        recommendation_run_id=run.id,
        name=payload.name,
        status="draft",
        budget_inr=payload.budget_inr,
        constraints_json=constraint_data,
        schedule_json=schedule,
        result_json=result,
        is_synthetic=run.is_synthetic,
        created_by=actor.id,
    )
    session.add(plan)
    session.flush()
    _sync_plan_projects(session, plan, normalized, schedule, result)
    record_audit_log(
        session,
        actor_user_id=actor.id,
        action="development_budget_plan.created",
        resource_type="development_budget_plan",
        resource_id=str(plan.id),
        details={"recommendation_run_id": str(run.id), "status": plan.status},
    )
    session.commit()
    return _reload_plan(session, actor, plan)


@router.patch(
    "/planning/plans/{plan_id}",
    summary="Update a draft budget and development plan and recompute its snapshot",
)
def update_budget_plan(
    plan_id: uuid.UUID,
    payload: UpdateBudgetPlanRequest,
    session: DbSessionDep,
    actor: PlanningDep,
) -> dict[str, Any]:
    plan = session.scalar(_plan_query(session, actor).where(DevelopmentBudgetPlan.id == plan_id))
    if plan is None:
        raise HTTPException(status_code=404, detail="Development plan not found")
    if plan.created_by != actor.id and not has_role(actor, "super_admin"):
        raise HTTPException(status_code=403, detail="Only the plan creator can update this draft")
    if plan.status != "draft":
        raise HTTPException(status_code=409, detail="Only draft plans can be updated")

    _, normalized = _load_scoped_recommendations(session, actor, plan.recommendation_run_id)
    stored_inputs = (plan.schedule_json or {}).get("inputs", {})
    constraints = (
        payload.constraints
        if payload.constraints is not None
        else PlanningConstraints.model_validate(plan.constraints_json or {})
    )
    annual_budgets = (
        payload.annual_budgets
        if payload.annual_budgets is not None
        else [
            AnnualBudget.model_validate(item)
            for item in stored_inputs.get("annual_budgets", [])
        ]
    )
    duration_inputs = (
        payload.duration_inputs
        if payload.duration_inputs is not None
        else {
            key: DurationInput.model_validate(val)
            for key, val in stored_inputs.get("duration_inputs", {}).items()
        }
    )
    dependencies = (
        payload.dependencies
        if payload.dependencies is not None
        else [
            PlanDependency.model_validate(item)
            for item in stored_inputs.get("dependencies", [])
        ]
    )
    budget_inr = payload.budget_inr if payload.budget_inr is not None else plan.budget_inr
    constraint_data, schedule, result = _compute_plan_snapshot(
        normalized=normalized,
        budget_inr=budget_inr,
        constraints=constraints,
        annual_budgets_list=annual_budgets,
        duration_inputs_map=duration_inputs,
        dependencies_list=dependencies,
        selected_recommendation_ids=payload.selected_recommendation_ids,
        prune_unselected_schedule_inputs=(
            payload.duration_inputs is None and payload.dependencies is None
        ),
    )

    if payload.name is not None:
        plan.name = payload.name
    plan.budget_inr = budget_inr
    plan.constraints_json = constraint_data
    plan.schedule_json = schedule
    plan.result_json = result
    _sync_plan_projects(session, plan, normalized, schedule, result)
    record_audit_log(
        session,
        actor_user_id=actor.id,
        action="development_budget_plan.updated",
        resource_type="development_budget_plan",
        resource_id=str(plan.id),
        details={"budget_inr": plan.budget_inr, "status": plan.status},
    )
    session.commit()
    return _reload_plan(session, actor, plan)


@router.patch(
    "/planning/plans/{plan_id}/projects/{recommendation_id}/progress",
    summary="Update persisted implementation status and verified progress for a roadmap project",
)
def update_roadmap_project_progress(
    plan_id: uuid.UUID,
    recommendation_id: uuid.UUID,
    payload: UpdateProjectProgressRequest,
    session: DbSessionDep,
    actor: PlanningDep,
) -> dict[str, Any]:
    plan = session.scalar(_plan_query(session, actor).where(DevelopmentBudgetPlan.id == plan_id))
    if plan is None:
        raise HTTPException(status_code=404, detail="Development plan not found")
    project = session.scalar(
        select(DevelopmentPlanProject).where(
            DevelopmentPlanProject.plan_id == plan.id,
            DevelopmentPlanProject.recommendation_id == recommendation_id,
        )
    )
    if project is None:
        raise HTTPException(status_code=404, detail="Roadmap project not found in this plan")

    project.implementation_status = payload.implementation_status
    project.progress_pct = payload.progress_pct
    project.progress_source = payload.progress_source
    project.progress_notes = payload.progress_notes
    project.status_updated_by = actor.id
    project.status_updated_at = datetime.now(UTC)

    record_audit_log(
        session,
        actor_user_id=actor.id,
        action="development_roadmap_project.progress_updated",
        resource_type="development_plan_project",
        resource_id=str(project.id),
        details={
            "plan_id": str(plan.id),
            "recommendation_id": str(recommendation_id),
            "implementation_status": payload.implementation_status,
            "progress_pct": payload.progress_pct,
            "progress_source": payload.progress_source,
        },
    )
    session.commit()
    return _reload_plan(session, actor, plan)


@router.get("/planning/plans", summary="List persisted development plans and roadmaps in scope")
def list_budget_plans(
    session: DbSessionDep,
    actor: ReadDep,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[dict[str, Any]]:
    plans = session.scalars(
        _plan_query(session, actor)
        .order_by(desc(DevelopmentBudgetPlan.created_at))
        .limit(limit)
        .offset(offset)
    ).all()
    return [_plan_response(plan) for plan in plans]


@router.get("/planning/plans/{plan_id}", summary="Get a persisted development plan / roadmap")
def get_budget_plan(
    plan_id: uuid.UUID,
    session: DbSessionDep,
    actor: ReadDep,
) -> dict[str, Any]:
    plan = session.scalar(_plan_query(session, actor).where(DevelopmentBudgetPlan.id == plan_id))
    if plan is None:
        raise HTTPException(status_code=404, detail="Development plan not found")
    return _plan_response(plan)


@router.post(
    "/planning/plans/compare",
    summary="Compare two persisted development plan / roadmap snapshots",
)
def compare_budget_plans(
    payload: CompareBudgetPlansRequest,
    session: DbSessionDep,
    actor: ReadDep,
) -> dict[str, Any]:
    plan_ids = {payload.plan_a_id, payload.plan_b_id}
    if len(plan_ids) != 2:
        raise HTTPException(status_code=422, detail="Two distinct plan IDs are required")
    plans = session.scalars(
        _plan_query(session, actor).where(DevelopmentBudgetPlan.id.in_(plan_ids))
    ).all()
    if len(plans) != 2:
        raise HTTPException(status_code=404, detail="Development plan not found")
    plan_a = next(plan for plan in plans if plan.id == payload.plan_a_id)
    plan_b = next(plan for plan in plans if plan.id == payload.plan_b_id)
    if (
        plan_a.organization_id != plan_b.organization_id
        or plan_a.region_entity_id != plan_b.region_entity_id
    ):
        raise HTTPException(
            status_code=422,
            detail="Plans must belong to the same organization and geographic scope",
        )
    items_a = {
        str(item.get("recommendation_id")): item
        for item in plan_a.result_json.get("selected", [])
        if isinstance(item, dict) and item.get("recommendation_id")
    }
    items_b = {
        str(item.get("recommendation_id")): item
        for item in plan_b.result_json.get("selected", [])
        if isinstance(item, dict) and item.get("recommendation_id")
    }
    selected_a = set(items_a)
    selected_b = set(items_b)
    total_cost_a = plan_a.result_json.get("total_cost_inr")
    total_cost_b = plan_b.result_json.get("total_cost_inr")
    beneficiaries_a = plan_a.result_json.get("deduplicated_beneficiary_count")
    beneficiaries_b = plan_b.result_json.get("deduplicated_beneficiary_count")
    sched_a = {
        str(item.get("recommendation_id")): item
        for item in (plan_a.schedule_json or {}).get("result", {}).get("scheduled", [])
        if isinstance(item, dict) and item.get("recommendation_id")
    }
    sched_b = {
        str(item.get("recommendation_id")): item
        for item in (plan_b.schedule_json or {}).get("result", {}).get("scheduled", [])
        if isinstance(item, dict) and item.get("recommendation_id")
    }
    years_a = sorted(
        {int(item["start_year"]) for item in sched_a.values() if item.get("start_year")}
    )
    years_b = sorted(
        {int(item["start_year"]) for item in sched_b.values() if item.get("start_year")}
    )
    item_diffs = []
    for rec_id in sorted(selected_a | selected_b):
        in_a = rec_id in selected_a
        in_b = rec_id in selected_b
        ref = items_b.get(rec_id) if in_b else items_a.get(rec_id)
        item_diffs.append(
            {
                "recommendation_id": rec_id,
                "intervention_title": ref.get("intervention_title") if ref else None,
                "facility_category_code": ref.get("facility_category_code") if ref else None,
                "cost_inr": ref.get("cost_inr") if ref else None,
                "plan_a_start_year": (
                    sched_a[rec_id].get("start_year") if rec_id in sched_a else None
                ),
                "plan_b_start_year": (
                    sched_b[rec_id].get("start_year") if rec_id in sched_b else None
                ),
                "membership": (
                    "shared"
                    if (in_a and in_b)
                    else ("only_in_a" if in_a else "only_in_b")
                ),
            }
        )
    return {
        "plan_a": _plan_response(plan_a),
        "plan_b": _plan_response(plan_b),
        "only_in_a": sorted(selected_a - selected_b),
        "only_in_b": sorted(selected_b - selected_a),
        "shared_recommendations": sorted(selected_a & selected_b),
        "budget_delta_inr": (
            plan_b.budget_inr - plan_a.budget_inr
            if plan_a.budget_inr is not None and plan_b.budget_inr is not None
            else None
        ),
        "plan_a_total_cost_inr": total_cost_a,
        "plan_b_total_cost_inr": total_cost_b,
        "cost_delta_inr": (
            total_cost_b - total_cost_a
            if isinstance(total_cost_a, (int, float)) and isinstance(total_cost_b, (int, float))
            else None
        ),
        "plan_a_beneficiaries": beneficiaries_a,
        "plan_b_beneficiaries": beneficiaries_b,
        "beneficiary_delta": (
            beneficiaries_b - beneficiaries_a
            if isinstance(beneficiaries_a, int) and isinstance(beneficiaries_b, int)
            else None
        ),
        "plan_a_scheduled_count": len(sched_a),
        "plan_b_scheduled_count": len(sched_b),
        "plan_a_schedule_years": years_a,
        "plan_b_schedule_years": years_b,
        "item_diffs": item_diffs,
    }


@router.post("/planning/plans/{plan_id}/submit", summary="Submit a draft plan for approval")
def submit_budget_plan(
    plan_id: uuid.UUID,
    session: DbSessionDep,
    actor: PlanningDep,
) -> dict[str, Any]:
    plan = session.scalar(_plan_query(session, actor).where(DevelopmentBudgetPlan.id == plan_id))
    if plan is None:
        raise HTTPException(status_code=404, detail="Development plan not found")
    if plan.created_by != actor.id:
        raise HTTPException(status_code=403, detail="Only the plan creator can submit it")
    if plan.status != "draft":
        raise HTTPException(status_code=409, detail="Only draft plans can be submitted")
    plan.status = "pending_review"
    record_audit_log(
        session,
        actor_user_id=actor.id,
        action="development_budget_plan.submitted",
        resource_type="development_budget_plan",
        resource_id=str(plan.id),
        details={"status": plan.status},
    )
    session.commit()
    return _reload_plan(session, actor, plan)


@router.post("/planning/plans/{plan_id}/review", summary="Approve or reject a submitted plan")
def review_budget_plan(
    plan_id: uuid.UUID,
    payload: ReviewBudgetPlanRequest,
    session: DbSessionDep,
    actor: Annotated[User, Depends(require_permissions("projects:approve"))],
) -> dict[str, Any]:
    plan = session.scalar(_plan_query(session, actor).where(DevelopmentBudgetPlan.id == plan_id))
    if plan is None:
        raise HTTPException(status_code=404, detail="Development plan not found")
    if plan.status != "pending_review":
        raise HTTPException(status_code=409, detail="Only submitted plans can be reviewed")
    if plan.created_by == actor.id:
        raise HTTPException(status_code=403, detail="Plan creators cannot approve their own plans")
    plan.status = payload.decision
    plan.reviewed_by = actor.id
    plan.review_note = payload.note
    plan.reviewed_at = datetime.now(UTC)
    record_audit_log(
        session,
        actor_user_id=actor.id,
        action=f"development_budget_plan.{payload.decision}",
        resource_type="development_budget_plan",
        resource_id=str(plan.id),
        details={"status": plan.status, "review_note": plan.review_note},
    )
    session.commit()
    return _reload_plan(session, actor, plan)


@router.get("/ml-suitability", summary="Evidence audit for current ML suitability")
def get_ml_suitability(
    session: DbSessionDep,
    actor: ReadDep,
) -> dict[str, Any]:
    return ml_suitability_audit(session, actor)


@router.post("/analyst/village", summary="Read-only evidence-grounded village development analyst")
def analyst_village(
    payload: AnalystRequest,
    session: DbSessionDep,
    actor: ReadDep,
) -> dict[str, Any]:
    return grounded_analyst_answer(
        session,
        actor=actor,
        village_id=payload.village_id,
        question=payload.question,
    )
