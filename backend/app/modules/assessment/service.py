"""Domain services for Phase 5 assessment methodology, population, profiles & reporting."""

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.exceptions import AppError
from app.models.assessment import (
    AssessmentCriterion,
    AssessmentMethodologyVersion,
    AssessmentMetricCalculation,
    AssessmentRun,
    AssessmentTemplate,
    FacilityAssessment,
    PopulationObservation,
    RegionalProfileSnapshot,
    VillageProfileSnapshot,
)
from app.models.auth import User
from app.models.geo import GeographicEntity
from app.models.infrastructure import Facility, InfrastructureCategory
from app.modules.assessment.capacity_demand import compute_village_capacity_demand_metrics
from app.modules.assessment.engine import evaluate_facility_assessment
from app.modules.assessment.schemas import (
    AssessmentCriterionItem,
    AssessmentDashboardSummaryResponse,
    AssessmentMethodologyVersionItem,
    AssessmentReviewRequest,
    AssessmentTemplateItem,
    CalculatedMetricItem,
    CriterionCreateRequest,
    FacilityAssessmentCreateRequest,
    FacilityAssessmentItem,
    FacilityAssessmentUpdateRequest,
    MethodologyVersionCreateRequest,
    PaginatedAssessmentsResponse,
    PopulationObservationCreateRequest,
    PopulationObservationItem,
    RegionalProfileResponse,
    TemplateCreateRequest,
    VillageProfileHistoryItem,
    VillageProfileResponse,
)
from app.modules.auth.service import record_audit_log
from app.modules.infrastructure.service import (
    _get_assigned_region_entity_ids,
    ensure_facility_accessible,
    ensure_geo_entity_accessible,
    is_platform_global_actor,
)


def _confidence_tier_for_score(score: float) -> str:
    if score >= 0.78:
        return "high"
    if score >= 0.50:
        return "medium"
    if score > 0.0:
        return "low"
    return "insufficient"


def _apply_entity_scope(stmt, model, session: Session, actor: User, *, include_synthetic: bool):
    if not include_synthetic:
        stmt = stmt.where(model.is_synthetic.is_(False))
    if not is_platform_global_actor(actor):
        if actor.organization_id is not None:
            stmt = stmt.where(
                or_(
                    model.organization_id.is_(None),
                    model.organization_id == actor.organization_id,
                )
            )
        else:
            stmt = stmt.where(model.organization_id.is_(None))
        if actor.assigned_region_code and actor.assigned_region_code.strip():
            allowed_roots = _get_assigned_region_entity_ids(
                session, actor.assigned_region_code.strip()
            )
            if not allowed_roots:
                stmt = stmt.where(model.id.is_(None))
            else:
                path_clauses = [
                    GeographicEntity.hierarchy_path.ilike(f"%{str(rid)}%") for rid in allowed_roots
                ]
                allowed_subq = select(GeographicEntity.id).where(
                    GeographicEntity.is_active.is_(True),
                    or_(GeographicEntity.id.in_(allowed_roots), *path_clauses),
                )
                stmt = stmt.where(model.geographic_entity_id.in_(allowed_subq))
    return stmt


def _get_methodology_version(
    session: Session, version_code: str | None = None
) -> AssessmentMethodologyVersion:
    if version_code:
        v = session.scalar(
            select(AssessmentMethodologyVersion).where(
                AssessmentMethodologyVersion.version_code == version_code.strip()
            )
        )
    else:
        v = session.scalar(
            select(AssessmentMethodologyVersion)
            .where(AssessmentMethodologyVersion.is_default.is_(True))
            .order_by(AssessmentMethodologyVersion.created_at.desc())
        )
    if v is None:
        raise AppError(
            code="METHODOLOGY_NOT_FOUND",
            message="Requested assessment methodology version was not found.",
            status_code=404,
        )
    return v


# ---------------------------------------------------------------------------
# Methodology, Templates & Criteria
# ---------------------------------------------------------------------------
def list_methodology_versions(session: Session) -> list[AssessmentMethodologyVersionItem]:
    rows = session.scalars(
        select(AssessmentMethodologyVersion).order_by(
            AssessmentMethodologyVersion.is_default.desc(),
            AssessmentMethodologyVersion.created_at.desc(),
        )
    ).all()
    return [
        AssessmentMethodologyVersionItem(
            id=r.id,
            version_code=r.version_code,
            name=r.name,
            description=r.description,
            scoring_policy_json=r.scoring_policy_json,
            is_active=r.is_active,
            is_default=r.is_default,
            created_at=r.created_at,
        )
        for r in rows
    ]


def _to_template_item(t: AssessmentTemplate, version_code: str) -> AssessmentTemplateItem:
    return AssessmentTemplateItem(
        id=t.id,
        methodology_version_id=t.methodology_version_id,
        methodology_version_code=version_code,
        category_id=t.category_id,
        category_code=t.category_code,
        code=t.code,
        name=t.name,
        description=t.description,
        checklist_schema_json=t.checklist_schema_json,
        is_system=t.is_system,
        is_active=t.is_active,
        criteria=[
            AssessmentCriterionItem(
                id=c.id,
                criterion_code=c.criterion_code,
                name=c.name,
                description=c.description,
                applicable_facility_type_codes=list(c.applicable_facility_type_codes or []),
                measurement_definition=c.measurement_definition,
                data_type=c.data_type,
                unit=c.unit,
                assessment_method=c.assessment_method,
                acceptable_values_json=c.acceptable_values_json,
                threshold_json=c.threshold_json,
                threshold_authority_type=c.threshold_authority_type,
                threshold_source=c.threshold_source,
                threshold_publication_date=c.threshold_publication_date,
                threshold_applicability=c.threshold_applicability,
                required_evidence=c.required_evidence,
                freshness_max_days=c.freshness_max_days,
                confidence_requirement=c.confidence_requirement,
                weight=c.weight,
                display_order=c.display_order,
            )
            for c in t.criteria
        ],
    )


def list_assessment_templates(
    session: Session,
    *,
    methodology_version_code: str | None = None,
    category_code: str | None = None,
) -> list[AssessmentTemplateItem]:
    meth = _get_methodology_version(session, methodology_version_code)
    stmt = (
        select(AssessmentTemplate)
        .options(selectinload(AssessmentTemplate.criteria))
        .where(
            AssessmentTemplate.methodology_version_id == meth.id,
            AssessmentTemplate.is_active.is_(True),
        )
    )
    if category_code:
        stmt = stmt.where(AssessmentTemplate.category_code == category_code.strip())
    rows = session.scalars(stmt.order_by(AssessmentTemplate.category_code.asc())).all()
    return [_to_template_item(t, meth.version_code) for t in rows]


def create_methodology_version(
    session: Session,
    *,
    actor: User,
    payload: MethodologyVersionCreateRequest,
    ip_address: str | None = None,
) -> AssessmentMethodologyVersionItem:
    dup = session.scalar(
        select(AssessmentMethodologyVersion).where(
            AssessmentMethodologyVersion.version_code == payload.version_code.strip()
        )
    )
    if dup is not None:
        raise AppError(
            code="METHODOLOGY_VERSION_EXISTS",
            message=f"Methodology version '{payload.version_code}' already exists.",
            status_code=409,
        )

    source_meth: AssessmentMethodologyVersion | None = None
    if payload.clone_from_version_code:
        source_meth = _get_methodology_version(session, payload.clone_from_version_code)

    if payload.make_default:
        existing_defaults = session.scalars(
            select(AssessmentMethodologyVersion).where(
                AssessmentMethodologyVersion.is_default.is_(True)
            )
        ).all()
        for ed in existing_defaults:
            ed.is_default = False

    new_meth = AssessmentMethodologyVersion(
        version_code=payload.version_code.strip(),
        name=payload.name.strip(),
        description=payload.description.strip(),
        scoring_policy_json=(
            dict(source_meth.scoring_policy_json) if source_meth is not None else {}
        ),
        is_active=True,
        is_default=payload.make_default,
        created_by=actor.id,
    )
    session.add(new_meth)
    session.flush()

    if source_meth is not None:
        src_templates = session.scalars(
            select(AssessmentTemplate)
            .options(selectinload(AssessmentTemplate.criteria))
            .where(AssessmentTemplate.methodology_version_id == source_meth.id)
        ).all()
        for src_t in src_templates:
            cloned_t = AssessmentTemplate(
                methodology_version_id=new_meth.id,
                category_id=src_t.category_id,
                category_code=src_t.category_code,
                code=src_t.code,
                name=src_t.name,
                description=src_t.description,
                checklist_schema_json=dict(src_t.checklist_schema_json),
                is_system=False,
                is_active=src_t.is_active,
            )
            session.add(cloned_t)
            session.flush()
            for sc in src_t.criteria:
                session.add(
                    AssessmentCriterion(
                        template_id=cloned_t.id,
                        criterion_code=sc.criterion_code,
                        name=sc.name,
                        description=sc.description,
                        applicable_facility_type_codes=list(
                            sc.applicable_facility_type_codes or []
                        ),
                        measurement_definition=sc.measurement_definition,
                        data_type=sc.data_type,
                        unit=sc.unit,
                        assessment_method=sc.assessment_method,
                        acceptable_values_json=dict(sc.acceptable_values_json),
                        threshold_json=dict(sc.threshold_json),
                        threshold_authority_type=sc.threshold_authority_type,
                        threshold_source=sc.threshold_source,
                        threshold_publication_date=sc.threshold_publication_date,
                        threshold_applicability=sc.threshold_applicability,
                        required_evidence=sc.required_evidence,
                        freshness_max_days=sc.freshness_max_days,
                        confidence_requirement=sc.confidence_requirement,
                        weight=sc.weight,
                        display_order=sc.display_order,
                    )
                )

    record_audit_log(
        session,
        actor_user_id=actor.id,
        action="assessment.methodology_created",
        resource_type="assessment_methodology_version",
        resource_id=str(new_meth.id),
        details={
            "version_code": new_meth.version_code,
            "cloned_from": payload.clone_from_version_code,
            "make_default": payload.make_default,
        },
        ip_address=ip_address,
    )
    session.commit()
    session.refresh(new_meth)
    return AssessmentMethodologyVersionItem(
        id=new_meth.id,
        version_code=new_meth.version_code,
        name=new_meth.name,
        description=new_meth.description,
        scoring_policy_json=new_meth.scoring_policy_json,
        is_active=new_meth.is_active,
        is_default=new_meth.is_default,
        created_at=new_meth.created_at,
    )


def create_assessment_template(
    session: Session,
    *,
    actor: User,
    payload: TemplateCreateRequest,
    ip_address: str | None = None,
) -> AssessmentTemplateItem:
    meth = _get_methodology_version(session, payload.methodology_version_code)
    cat = session.scalar(
        select(InfrastructureCategory).where(
            InfrastructureCategory.code == payload.category_code.strip()
        )
    )
    if cat is None:
        raise AppError(
            code="CATEGORY_NOT_FOUND",
            message=f"Infrastructure category '{payload.category_code}' not found.",
            status_code=404,
        )
    dup = session.scalar(
        select(AssessmentTemplate).where(
            AssessmentTemplate.methodology_version_id == meth.id,
            AssessmentTemplate.code == payload.code.strip(),
        )
    )
    if dup is not None:
        raise AppError(
            code="TEMPLATE_EXISTS",
            message=f"Template '{payload.code}' already exists in version '{meth.version_code}'.",
            status_code=409,
        )

    tpl = AssessmentTemplate(
        methodology_version_id=meth.id,
        category_id=cat.id,
        category_code=cat.code,
        code=payload.code.strip(),
        name=payload.name.strip(),
        description=payload.description.strip(),
        checklist_schema_json=payload.checklist_schema_json,
        is_system=False,
        is_active=True,
    )
    session.add(tpl)
    session.flush()

    for idx, c in enumerate(payload.criteria):
        session.add(
            AssessmentCriterion(
                template_id=tpl.id,
                criterion_code=c.criterion_code.strip(),
                name=c.name.strip(),
                description=c.description.strip(),
                applicable_facility_type_codes=c.applicable_facility_type_codes,
                measurement_definition=c.measurement_definition.strip(),
                data_type=c.data_type,
                unit=c.unit,
                assessment_method=c.assessment_method,
                acceptable_values_json=c.acceptable_values_json,
                threshold_json=c.threshold_json,
                threshold_authority_type=c.threshold_authority_type,
                threshold_source=c.threshold_source,
                threshold_publication_date=c.threshold_publication_date,
                threshold_applicability=c.threshold_applicability,
                required_evidence=c.required_evidence.strip(),
                freshness_max_days=c.freshness_max_days,
                confidence_requirement=c.confidence_requirement,
                weight=c.weight,
                display_order=(idx + 1) * 10,
            )
        )

    record_audit_log(
        session,
        actor_user_id=actor.id,
        action="assessment.template_created",
        resource_type="assessment_template",
        resource_id=str(tpl.id),
        details={"code": tpl.code, "category_code": cat.code, "version": meth.version_code},
        ip_address=ip_address,
    )
    session.commit()
    loaded = session.scalar(
        select(AssessmentTemplate)
        .options(selectinload(AssessmentTemplate.criteria))
        .where(AssessmentTemplate.id == tpl.id)
    )
    assert loaded is not None
    return _to_template_item(loaded, meth.version_code)


def add_criterion_to_template(
    session: Session,
    *,
    actor: User,
    template_id: uuid.UUID,
    payload: CriterionCreateRequest,
    ip_address: str | None = None,
) -> AssessmentTemplateItem:
    tpl = session.scalar(
        select(AssessmentTemplate)
        .options(
            selectinload(AssessmentTemplate.criteria),
            selectinload(AssessmentTemplate.methodology_version),
        )
        .where(AssessmentTemplate.id == template_id)
    )
    if tpl is None:
        raise AppError(
            code="TEMPLATE_NOT_FOUND", message="Assessment template not found.", status_code=404
        )
    if any(c.criterion_code == payload.criterion_code.strip() for c in tpl.criteria):
        raise AppError(
            code="CRITERION_EXISTS",
            message=f"Criterion '{payload.criterion_code}' already exists in template.",
            status_code=409,
        )
    next_order = (max((c.display_order for c in tpl.criteria), default=0) or 0) + 10
    session.add(
        AssessmentCriterion(
            template_id=tpl.id,
            criterion_code=payload.criterion_code.strip(),
            name=payload.name.strip(),
            description=payload.description.strip(),
            applicable_facility_type_codes=payload.applicable_facility_type_codes,
            measurement_definition=payload.measurement_definition.strip(),
            data_type=payload.data_type,
            unit=payload.unit,
            assessment_method=payload.assessment_method,
            acceptable_values_json=payload.acceptable_values_json,
            threshold_json=payload.threshold_json,
            threshold_authority_type=payload.threshold_authority_type,
            threshold_source=payload.threshold_source,
            threshold_publication_date=payload.threshold_publication_date,
            threshold_applicability=payload.threshold_applicability,
            required_evidence=payload.required_evidence.strip(),
            freshness_max_days=payload.freshness_max_days,
            confidence_requirement=payload.confidence_requirement,
            weight=payload.weight,
            display_order=next_order,
        )
    )
    record_audit_log(
        session,
        actor_user_id=actor.id,
        action="assessment.criterion_added",
        resource_type="assessment_template",
        resource_id=str(tpl.id),
        details={"criterion_code": payload.criterion_code.strip()},
        ip_address=ip_address,
    )
    session.commit()
    reloaded = session.scalar(
        select(AssessmentTemplate)
        .options(
            selectinload(AssessmentTemplate.criteria),
            selectinload(AssessmentTemplate.methodology_version),
        )
        .where(AssessmentTemplate.id == tpl.id)
    )
    assert reloaded is not None
    return _to_template_item(reloaded, reloaded.methodology_version.version_code)


# ---------------------------------------------------------------------------
# Population & Service Demand Observations
# ---------------------------------------------------------------------------
def _to_pop_item(row: PopulationObservation, geo_name: str) -> PopulationObservationItem:
    age_years = datetime.now(UTC).year - row.reference_year
    is_outdated = age_years > 5 or row.epistemic_classification == "official_outdated"
    warning = (
        f"Reference year {row.reference_year} is {age_years} years old."
        if is_outdated
        else None
    )
    return PopulationObservationItem(
        id=row.id,
        geographic_entity_id=row.geographic_entity_id,
        geographic_entity_name=geo_name,
        reference_year=row.reference_year,
        observation_period=row.observation_period,
        measurement_definition=row.measurement_definition,
        total_population=row.total_population,
        household_count=row.household_count,
        school_age_population=row.school_age_population,
        healthcare_target_population=row.healthcare_target_population,
        drinking_water_households=row.drinking_water_households,
        agricultural_households=row.agricultural_households,
        age_distribution_json=row.age_distribution_json,
        demand_indicators_json=row.demand_indicators_json,
        source_name=row.source_name,
        source_type=row.source_type,
        collection_date=row.collection_date,
        publication_date=row.publication_date,
        verification_status=row.verification_status,
        epistemic_classification=row.epistemic_classification,
        confidence_level=row.confidence_level,
        is_outdated=is_outdated,
        age_warning=warning,
        notes=row.notes,
        is_synthetic=row.is_synthetic,
        created_at=row.created_at,
    )


def create_population_observation(
    session: Session,
    *,
    actor: User,
    payload: PopulationObservationCreateRequest,
    ip_address: str | None = None,
) -> PopulationObservationItem:
    geo = session.get(GeographicEntity, payload.geographic_entity_id)
    if geo is None:
        raise AppError(
            code="GEO_ENTITY_NOT_FOUND", message="Geographic entity not found.", status_code=404
        )
    ensure_geo_entity_accessible(session, actor, geo)

    target_org = actor.organization_id if not is_platform_global_actor(actor) else (
        payload.organization_id or geo.organization_id or actor.organization_id
    )
    age_years = datetime.now(UTC).year - payload.reference_year
    epistemic = payload.epistemic_classification
    if age_years > 5 and epistemic == "official_verified":
        epistemic = "official_outdated"

    verif = (
        "verified"
        if epistemic in {"official_verified", "official_outdated"}
        else "pending_verification"
    )
    conf_level = (
        "medium"
        if epistemic == "official_outdated"
        else ("high" if epistemic == "official_verified" else "low")
    )

    obs = PopulationObservation(
        organization_id=target_org,
        geographic_entity_id=geo.id,
        reference_year=payload.reference_year,
        observation_period=payload.observation_period.strip(),
        measurement_definition=payload.measurement_definition.strip(),
        total_population=payload.total_population,
        household_count=payload.household_count,
        school_age_population=payload.school_age_population,
        healthcare_target_population=payload.healthcare_target_population,
        drinking_water_households=payload.drinking_water_households,
        agricultural_households=payload.agricultural_households,
        age_distribution_json=payload.age_distribution_json,
        demand_indicators_json=payload.demand_indicators_json,
        source_name=payload.source_name.strip(),
        source_type=payload.source_type,
        collection_date=payload.collection_date,
        publication_date=payload.publication_date,
        verification_status=verif,
        epistemic_classification=epistemic,
        confidence_level=conf_level,
        notes=payload.notes.strip() if payload.notes else None,
        is_synthetic=payload.is_synthetic or geo.is_synthetic,
        is_active=True,
        created_by=actor.id,
    )
    session.add(obs)
    session.flush()
    record_audit_log(
        session,
        actor_user_id=actor.id,
        action="assessment.population_recorded",
        resource_type="population_observation",
        resource_id=str(obs.id),
        details={
            "geographic_entity_id": str(geo.id),
            "reference_year": obs.reference_year,
            "source_name": obs.source_name,
        },
        ip_address=ip_address,
    )
    session.commit()
    session.refresh(obs)
    return _to_pop_item(obs, geo.official_name)


def list_population_observations(
    session: Session,
    actor: User,
    *,
    geographic_entity_id: uuid.UUID | None = None,
    include_synthetic: bool = True,
) -> list[PopulationObservationItem]:
    stmt = select(PopulationObservation, GeographicEntity.official_name).join(
        GeographicEntity, PopulationObservation.geographic_entity_id == GeographicEntity.id
    )
    stmt = stmt.where(PopulationObservation.is_active.is_(True))
    stmt = _apply_entity_scope(
        stmt, PopulationObservation, session, actor, include_synthetic=include_synthetic
    )
    if geographic_entity_id is not None:
        stmt = stmt.where(PopulationObservation.geographic_entity_id == geographic_entity_id)

    rows = session.execute(
        stmt.order_by(
            PopulationObservation.reference_year.desc(),
            PopulationObservation.created_at.desc(),
        )
    ).all()
    return [_to_pop_item(pop, gname) for pop, gname in rows]


# ---------------------------------------------------------------------------
# Facility Assessments (Checklist, Draft/Submit, Maker-Checker Approval)
# ---------------------------------------------------------------------------
def _to_assessment_item(
    fa: FacilityAssessment,
    *,
    fac: Facility,
    geo_name: str,
    tpl_code: str,
    meth_code: str,
) -> FacilityAssessmentItem:
    return FacilityAssessmentItem(
        id=fa.id,
        facility_id=fa.facility_id,
        facility_name=fac.facility_name,
        category_code=fac.category.code,
        facility_type_name=fac.facility_type.name,
        geographic_entity_id=fa.geographic_entity_id,
        geographic_entity_name=geo_name,
        template_id=fa.template_id,
        template_code=tpl_code,
        methodology_version_code=meth_code,
        version_number=fa.version_number,
        assessor_user_id=fa.assessor_user_id,
        assessment_date=fa.assessment_date,
        workflow_status=fa.workflow_status,  # type: ignore[arg-type]
        verification_status=fa.verification_status,
        structural_condition=fa.structural_condition,  # type: ignore[arg-type]
        functional_condition=fa.functional_condition,  # type: ignore[arg-type]
        operational_readiness=fa.operational_readiness,  # type: ignore[arg-type]
        maintenance_requirement=fa.maintenance_requirement,  # type: ignore[arg-type]
        deficiencies=list(fa.deficiencies_json or []),
        critical_defects=list(fa.critical_defects_json or []),
        observations=dict(fa.observations_json or {}),
        evidence_refs=list(fa.evidence_refs_json or []),
        field_remarks=fa.field_remarks,
        review_notes=fa.review_notes,
        reviewed_by=fa.reviewed_by,
        reviewed_at=fa.reviewed_at,
        condition_score=fa.condition_score,
        readiness_score=fa.readiness_score,
        score_breakdown=dict(fa.score_breakdown_json or {}),
        score_status=fa.score_status,
        confidence_score=fa.confidence_score,
        confidence_tier=fa.confidence_tier,  # type: ignore[arg-type]
        confidence_breakdown=dict(fa.confidence_breakdown_json or {}),
        is_synthetic=fa.is_synthetic,
        created_at=fa.created_at,
        updated_at=fa.updated_at,
    )


def _load_facility_with_relations(session: Session, facility_id: uuid.UUID) -> Facility:
    fac = session.scalar(
        select(Facility)
        .options(
            selectinload(Facility.category),
            selectinload(Facility.facility_type),
            selectinload(Facility.geographic_entity),
            selectinload(Facility.provenance_records),
            selectinload(Facility.capacity_metrics),
            selectinload(Facility.service_coverages),
        )
        .where(Facility.id == facility_id)
    )
    if fac is None:
        raise AppError(
            code="FACILITY_NOT_FOUND", message="Referenced facility not found.", status_code=404
        )
    return fac


def create_facility_assessment(
    session: Session,
    *,
    actor: User,
    payload: FacilityAssessmentCreateRequest,
    ip_address: str | None = None,
) -> FacilityAssessmentItem:
    fac = _load_facility_with_relations(session, payload.facility_id)
    ensure_facility_accessible(session, actor, fac, for_mutation=True)

    meth = _get_methodology_version(session, payload.methodology_version_code)
    if payload.template_id is not None:
        tpl = session.scalar(
            select(AssessmentTemplate)
            .options(selectinload(AssessmentTemplate.criteria))
            .where(AssessmentTemplate.id == payload.template_id)
        )
    else:
        tpl = session.scalar(
            select(AssessmentTemplate)
            .options(selectinload(AssessmentTemplate.criteria))
            .where(
                AssessmentTemplate.methodology_version_id == meth.id,
                AssessmentTemplate.category_code == fac.category.code,
                AssessmentTemplate.is_active.is_(True),
            )
        )
    if tpl is None:
        raise AppError(
            code="TEMPLATE_NOT_FOUND",
            message=f"No active assessment template found for category '{fac.category.code}'.",
            status_code=404,
        )

    max_ver = (
        session.scalar(
            select(func.max(FacilityAssessment.version_number)).where(
                FacilityAssessment.facility_id == fac.id
            )
        )
        or 0
    )
    assess_date = payload.assessment_date or datetime.now(UTC).date()
    wf_status = "submitted" if payload.submit_immediately else "draft"
    verif_status = "pending_verification" if payload.submit_immediately else "unverified"
    ev_list = [e.model_dump(mode="json") for e in payload.evidence_refs]
    has_conflict = any(p.is_conflicting for p in fac.provenance_records)

    evaluated = evaluate_facility_assessment(
        facility=fac,
        criteria=list(tpl.criteria),
        methodology_version_code=meth.version_code,
        assessment_date=assess_date,
        structural_condition=payload.structural_condition,
        functional_condition=payload.functional_condition,
        operational_readiness=payload.operational_readiness,
        maintenance_requirement=payload.maintenance_requirement,
        observations=payload.observations,
        evidence_refs=ev_list,
        verification_status=verif_status,
        critical_defects=payload.critical_defects,
        has_conflicting_sources=has_conflict,
    )

    fa = FacilityAssessment(
        organization_id=fac.organization_id,
        facility_id=fac.id,
        geographic_entity_id=fac.geographic_entity_id,
        template_id=tpl.id,
        methodology_version_id=meth.id,
        version_number=int(max_ver) + 1,
        assessor_user_id=actor.id,
        assessment_date=assess_date,
        workflow_status=wf_status,
        verification_status=verif_status,
        structural_condition=payload.structural_condition,
        functional_condition=payload.functional_condition,
        operational_readiness=payload.operational_readiness,
        maintenance_requirement=payload.maintenance_requirement,
        deficiencies_json=payload.deficiencies,
        critical_defects_json=payload.critical_defects,
        observations_json=payload.observations,
        evidence_refs_json=ev_list,
        field_remarks=payload.field_remarks,
        condition_score=evaluated["condition_score"],
        readiness_score=evaluated["readiness_score"],
        score_breakdown_json=evaluated["score_breakdown_json"],
        score_status=evaluated["score_status"],
        confidence_score=evaluated["confidence_score"],
        confidence_tier=evaluated["confidence_tier"],
        confidence_breakdown_json=evaluated["confidence_breakdown_json"],
        is_synthetic=fac.is_synthetic,
    )
    session.add(fa)
    session.flush()
    record_audit_log(
        session,
        actor_user_id=actor.id,
        action="assessment.facility_created",
        resource_type="facility_assessment",
        resource_id=str(fa.id),
        details={
            "facility_id": str(fac.id),
            "workflow_status": fa.workflow_status,
            "version_number": fa.version_number,
        },
        ip_address=ip_address,
    )
    session.commit()
    session.refresh(fa)
    return _to_assessment_item(
        fa,
        fac=fac,
        geo_name=fac.geographic_entity.official_name,
        tpl_code=tpl.code,
        meth_code=meth.version_code,
    )


def update_facility_assessment(
    session: Session,
    *,
    actor: User,
    assessment_id: uuid.UUID,
    payload: FacilityAssessmentUpdateRequest,
    submit_for_review: bool = False,
    ip_address: str | None = None,
) -> FacilityAssessmentItem:
    fa = session.get(FacilityAssessment, assessment_id)
    if fa is None:
        raise AppError(
            code="ASSESSMENT_NOT_FOUND", message="Facility assessment not found.", status_code=404
        )
    fac = _load_facility_with_relations(session, fa.facility_id)
    ensure_facility_accessible(session, actor, fac, for_mutation=True)

    if fa.workflow_status not in {"draft", "rejected"}:
        raise AppError(
            code="ASSESSMENT_LOCKED",
            message=(
                f"Assessments in status '{fa.workflow_status}' cannot be edited "
                "in place; create a new version."
            ),
            status_code=status.HTTP_409_CONFLICT,
        )

    if payload.structural_condition is not None:
        fa.structural_condition = payload.structural_condition
    if payload.functional_condition is not None:
        fa.functional_condition = payload.functional_condition
    if payload.operational_readiness is not None:
        fa.operational_readiness = payload.operational_readiness
    if payload.maintenance_requirement is not None:
        fa.maintenance_requirement = payload.maintenance_requirement
    if payload.deficiencies is not None:
        fa.deficiencies_json = payload.deficiencies
    if payload.critical_defects is not None:
        fa.critical_defects_json = payload.critical_defects
    if payload.observations is not None:
        fa.observations_json = payload.observations
    if payload.evidence_refs is not None:
        fa.evidence_refs_json = [e.model_dump(mode="json") for e in payload.evidence_refs]
    if payload.field_remarks is not None:
        fa.field_remarks = payload.field_remarks

    if submit_for_review:
        fa.workflow_status = "submitted"
        fa.verification_status = "pending_verification"

    tpl = session.scalar(
        select(AssessmentTemplate)
        .options(
            selectinload(AssessmentTemplate.criteria),
            selectinload(AssessmentTemplate.methodology_version),
        )
        .where(AssessmentTemplate.id == fa.template_id)
    )
    assert tpl is not None
    has_conflict = any(p.is_conflicting for p in fac.provenance_records)
    evaluated = evaluate_facility_assessment(
        facility=fac,
        criteria=list(tpl.criteria),
        methodology_version_code=tpl.methodology_version.version_code,
        assessment_date=fa.assessment_date,
        structural_condition=fa.structural_condition,
        functional_condition=fa.functional_condition,
        operational_readiness=fa.operational_readiness,
        maintenance_requirement=fa.maintenance_requirement,
        observations=fa.observations_json,
        evidence_refs=list(fa.evidence_refs_json or []),
        verification_status=fa.verification_status,
        critical_defects=list(fa.critical_defects_json or []),
        has_conflicting_sources=has_conflict,
    )
    fa.condition_score = evaluated["condition_score"]
    fa.readiness_score = evaluated["readiness_score"]
    fa.score_breakdown_json = evaluated["score_breakdown_json"]
    fa.score_status = evaluated["score_status"]
    fa.confidence_score = evaluated["confidence_score"]
    fa.confidence_tier = evaluated["confidence_tier"]
    fa.confidence_breakdown_json = evaluated["confidence_breakdown_json"]

    record_audit_log(
        session,
        actor_user_id=actor.id,
        action="assessment.facility_updated",
        resource_type="facility_assessment",
        resource_id=str(fa.id),
        details={"workflow_status": fa.workflow_status},
        ip_address=ip_address,
    )
    session.commit()
    session.refresh(fa)
    return _to_assessment_item(
        fa,
        fac=fac,
        geo_name=fac.geographic_entity.official_name,
        tpl_code=tpl.code,
        meth_code=tpl.methodology_version.version_code,
    )


def review_facility_assessment(
    session: Session,
    *,
    actor: User,
    assessment_id: uuid.UUID,
    payload: AssessmentReviewRequest,
    ip_address: str | None = None,
) -> FacilityAssessmentItem:
    fa = session.get(FacilityAssessment, assessment_id)
    if fa is None:
        raise AppError(
            code="ASSESSMENT_NOT_FOUND", message="Facility assessment not found.", status_code=404
        )
    fac = _load_facility_with_relations(session, fa.facility_id)
    ensure_facility_accessible(session, actor, fac, for_mutation=True)

    # Maker-checker separation: author cannot approve their own assessment unless state/super admin
    if (
        payload.decision == "approved"
        and fa.assessor_user_id == actor.id
        and not is_platform_global_actor(actor)
    ):
        raise AppError(
            code="MAKER_CHECKER_VIOLATION",
            message="Assessors cannot approve their own facility assessment submissions.",
            status_code=403,
        )

    if payload.decision == "approved":
        prior_approved = session.scalars(
            select(FacilityAssessment).where(
                FacilityAssessment.facility_id == fac.id,
                FacilityAssessment.id != fa.id,
                FacilityAssessment.workflow_status == "approved",
            )
        ).all()
        for prev in prior_approved:
            prev.workflow_status = "superseded"
        fa.workflow_status = "approved"
        fa.verification_status = "verified"
    else:
        fa.workflow_status = "rejected"
        fa.verification_status = "rejected"

    fa.reviewed_by = actor.id
    fa.reviewed_at = datetime.now(UTC)
    fa.review_notes = payload.review_notes.strip() if payload.review_notes else None

    tpl = session.scalar(
        select(AssessmentTemplate)
        .options(
            selectinload(AssessmentTemplate.criteria),
            selectinload(AssessmentTemplate.methodology_version),
        )
        .where(AssessmentTemplate.id == fa.template_id)
    )
    assert tpl is not None
    has_conflict = any(p.is_conflicting for p in fac.provenance_records)
    evaluated = evaluate_facility_assessment(
        facility=fac,
        criteria=list(tpl.criteria),
        methodology_version_code=tpl.methodology_version.version_code,
        assessment_date=fa.assessment_date,
        structural_condition=fa.structural_condition,
        functional_condition=fa.functional_condition,
        operational_readiness=fa.operational_readiness,
        maintenance_requirement=fa.maintenance_requirement,
        observations=fa.observations_json,
        evidence_refs=list(fa.evidence_refs_json or []),
        verification_status=fa.verification_status,
        critical_defects=list(fa.critical_defects_json or []),
        has_conflicting_sources=has_conflict,
    )
    fa.condition_score = evaluated["condition_score"]
    fa.readiness_score = evaluated["readiness_score"]
    fa.score_breakdown_json = evaluated["score_breakdown_json"]
    fa.score_status = evaluated["score_status"]
    fa.confidence_score = evaluated["confidence_score"]
    fa.confidence_tier = evaluated["confidence_tier"]
    fa.confidence_breakdown_json = evaluated["confidence_breakdown_json"]

    record_audit_log(
        session,
        actor_user_id=actor.id,
        action=f"assessment.{payload.decision}",
        resource_type="facility_assessment",
        resource_id=str(fa.id),
        details={"facility_id": str(fac.id), "review_notes": fa.review_notes},
        ip_address=ip_address,
    )
    session.commit()
    session.refresh(fa)
    return _to_assessment_item(
        fa,
        fac=fac,
        geo_name=fac.geographic_entity.official_name,
        tpl_code=tpl.code,
        meth_code=tpl.methodology_version.version_code,
    )


def list_facility_assessments(
    session: Session,
    actor: User,
    *,
    facility_id: uuid.UUID | None = None,
    geographic_entity_id: uuid.UUID | None = None,
    workflow_status: str | None = None,
    include_synthetic: bool = True,
    page: int = 1,
    page_size: int = 20,
) -> PaginatedAssessmentsResponse:
    stmt = (
        select(FacilityAssessment)
        .options()
        .where(FacilityAssessment.id.is_not(None))
    )
    stmt = _apply_entity_scope(
        stmt, FacilityAssessment, session, actor, include_synthetic=include_synthetic
    )
    if facility_id is not None:
        stmt = stmt.where(FacilityAssessment.facility_id == facility_id)
    if geographic_entity_id is not None:
        stmt = stmt.where(FacilityAssessment.geographic_entity_id == geographic_entity_id)
    if workflow_status:
        stmt = stmt.where(FacilityAssessment.workflow_status == workflow_status.strip())

    total = int(session.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    offset = (page - 1) * page_size
    rows = session.scalars(
        stmt.order_by(FacilityAssessment.updated_at.desc()).offset(offset).limit(page_size)
    ).all()

    items: list[FacilityAssessmentItem] = []
    for fa in rows:
        fac = _load_facility_with_relations(session, fa.facility_id)
        tpl = session.scalar(
            select(AssessmentTemplate)
            .options(selectinload(AssessmentTemplate.methodology_version))
            .where(AssessmentTemplate.id == fa.template_id)
        )
        assert tpl is not None
        items.append(
            _to_assessment_item(
                fa,
                fac=fac,
                geo_name=fac.geographic_entity.official_name,
                tpl_code=tpl.code,
                meth_code=tpl.methodology_version.version_code,
            )
        )

    return PaginatedAssessmentsResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        has_next=(offset + len(items)) < total,
    )


# ---------------------------------------------------------------------------
# Reproducible 7-Section Village Profile & Regional Hierarchical Rollup
# ---------------------------------------------------------------------------
def _assemble_village_snapshot(
    session: Session,
    *,
    actor: User,
    village: GeographicEntity,
    meth: AssessmentMethodologyVersion,
    run_id: uuid.UUID,
    persist: bool = True,
) -> VillageProfileResponse:
    ensure_geo_entity_accessible(session, actor, village)
    if village.admin_level != "village":
        raise AppError(
            code="NOT_A_VILLAGE",
            message="Village profiles require a geographic entity with admin_level='village'.",
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )

    # Ancestor chain for Section A (Geographic Identity)
    ancestors_by_level: dict[str, dict[str, Any]] = {}
    if village.hierarchy_path:
        path_ids = [uuid.UUID(p) for p in village.hierarchy_path.split("/") if p]
        anc_rows = session.scalars(
            select(GeographicEntity).where(GeographicEntity.id.in_(path_ids))
        ).all()
        for anc in anc_rows:
            ancestors_by_level[anc.admin_level] = {
                "id": str(anc.id),
                "official_name": anc.official_name,
                "lgd_code": anc.lgd_code,
            }

    facilities = list(
        session.scalars(
            select(Facility)
            .options(
                selectinload(Facility.category),
                selectinload(Facility.facility_type),
                selectinload(Facility.capacity_metrics),
                selectinload(Facility.service_coverages),
                selectinload(Facility.provenance_records),
            )
            .where(
                Facility.geographic_entity_id == village.id,
                Facility.is_active.is_(True),
            )
        ).all()
    )

    latest_pop = session.scalar(
        select(PopulationObservation)
        .where(
            PopulationObservation.geographic_entity_id == village.id,
            PopulationObservation.is_active.is_(True),
        )
        .order_by(
            PopulationObservation.reference_year.desc(),
            PopulationObservation.created_at.desc(),
        )
    )

    # Latest non-superseded facility assessments per facility
    all_fa_rows = list(
        session.scalars(
            select(FacilityAssessment)
            .where(
                FacilityAssessment.geographic_entity_id == village.id,
                FacilityAssessment.workflow_status != "superseded",
            )
            .order_by(
                FacilityAssessment.version_number.desc(),
                FacilityAssessment.created_at.desc(),
            )
        ).all()
    )
    latest_fa_by_fac: dict[uuid.UUID, FacilityAssessment] = {}
    for fa in all_fa_rows:
        if fa.facility_id not in latest_fa_by_fac:
            latest_fa_by_fac[fa.facility_id] = fa

    # Section B: Infrastructure Inventory
    by_category: dict[str, int] = {}
    by_type: dict[str, int] = {}
    op_dist: dict[str, int] = {}
    cond_dist: dict[str, int] = {}
    verif_dist: dict[str, int] = {}
    conflicting_fac_count = 0
    verified_fac_count = 0

    for fac in facilities:
        by_category[fac.category.code] = by_category.get(fac.category.code, 0) + 1
        by_type[fac.facility_type.name] = by_type.get(fac.facility_type.name, 0) + 1
        op_dist[fac.operational_status] = op_dist.get(fac.operational_status, 0) + 1
        cond_dist[fac.physical_condition] = cond_dist.get(fac.physical_condition, 0) + 1
        verif_dist[fac.verification_status] = verif_dist.get(fac.verification_status, 0) + 1
        if fac.verification_status == "verified":
            verified_fac_count += 1
        if any(p.is_conflicting for p in fac.provenance_records):
            conflicting_fac_count += 1

    # Section C: Capacity & Demand calculations (traceable, non-fabricated)
    raw_metrics = compute_village_capacity_demand_metrics(
        facilities=facilities,
        population=latest_pop,
        methodology_version_code=meth.version_code,
    )
    calculated_metrics = [
        CalculatedMetricItem(
            metric_code=m["metric_code"],
            metric_name=m["metric_name"],
            category_code=m["category_code"],
            state=m["state"],  # type: ignore[arg-type]
            numeric_value=m["numeric_value"],
            unit=m["unit"],
            formula=m["formula"],
            inputs=m["inputs"],
            input_sources=m["input_sources"],
            reference_dates=m["reference_dates"],
            methodology_version_code=m["methodology_version_code"],
            confidence_tier=m["confidence_tier"],  # type: ignore[arg-type]
            limitations=m["limitations"],
            calculated_at=m["calculated_at"],
        )
        for m in raw_metrics
    ]

    if persist:
        for m in raw_metrics:
            session.add(
                AssessmentMetricCalculation(
                    organization_id=village.organization_id or actor.organization_id,
                    assessment_run_id=run_id,
                    geographic_entity_id=village.id,
                    category_code=m["category_code"],
                    metric_code=m["metric_code"],
                    metric_name=m["metric_name"],
                    state=m["state"],
                    numeric_value=m["numeric_value"],
                    unit=m["unit"],
                    formula=m["formula"],
                    inputs_json=m["inputs"],
                    input_sources_json=m["input_sources"],
                    reference_dates_json=m["reference_dates"],
                    methodology_version_code=m["methodology_version_code"],
                    confidence_tier=m["confidence_tier"],
                    limitations_json=m["limitations"],
                    calculated_at=m["calculated_at"],
                )
            )

    # Section D: Assessment Summaries
    assessment_items: list[FacilityAssessmentItem] = []
    assessed_cats: set[str] = set()
    category_summaries: dict[str, dict[str, Any]] = {}
    for fac in facilities:
        c_code = fac.category.code
        summary = category_summaries.setdefault(
            c_code,
            {
                "category_code": c_code,
                "category_name": fac.category.name,
                "facility_count": 0,
                "assessed_count": 0,
                "approved_count": 0,
                "condition_scores": [],
                "readiness_scores": [],
            },
        )
        summary["facility_count"] += 1
        fa = latest_fa_by_fac.get(fac.id)
        if fa is not None:
            assessed_cats.add(c_code)
            summary["assessed_count"] += 1
            if fa.workflow_status == "approved":
                summary["approved_count"] += 1
            if fa.condition_score is not None:
                summary["condition_scores"].append(fa.condition_score)
            if fa.readiness_score is not None:
                summary["readiness_scores"].append(fa.readiness_score)
            tpl = session.scalar(
                select(AssessmentTemplate).where(AssessmentTemplate.id == fa.template_id)
            )
            assessment_items.append(
                _to_assessment_item(
                    fa,
                    fac=fac,
                    geo_name=village.official_name,
                    tpl_code=tpl.code if tpl else "",
                    meth_code=meth.version_code,
                )
            )

    cat_summary_list: list[dict[str, Any]] = []
    for cs in category_summaries.values():
        c_scores = cs.pop("condition_scores")
        r_scores = cs.pop("readiness_scores")
        cs["avg_condition_score"] = (
            round(sum(c_scores) / len(c_scores), 2) if c_scores else None
        )
        cs["avg_readiness_score"] = (
            round(sum(r_scores) / len(r_scores), 2) if r_scores else None
        )
        cat_summary_list.append(cs)

    # Section E & F: Population & Data Reliability
    pop_profile: dict[str, Any] = (
        _to_pop_item(latest_pop, village.official_name).model_dump(mode="json")
        if latest_pop is not None
        else {
            "status": "unavailable",
            "warning": "No population record available; capacity demand denominators omitted.",
        }
    )

    missing_items: list[str] = []
    if latest_pop is None:
        missing_items.append("population_observation")
    if not facilities:
        missing_items.append("facility_inventory")
    unassessed_facs = [f.facility_name for f in facilities if f.id not in latest_fa_by_fac]
    if unassessed_facs:
        missing_items.append(f"unassessed_facilities:{len(unassessed_facs)}")

    completeness_components = [
        1.0 if village.geometry_status in {"valid", "repaired"} else 0.0,
        1.0 if latest_pop is not None else 0.0,
        (len(latest_fa_by_fac) / len(facilities)) if facilities else 0.0,
        min(1.0, len(verified_fac_count and [1] or [])),
    ]
    data_completeness_pct = round(
        (sum(completeness_components) / len(completeness_components)) * 100.0, 2
    )

    if assessment_items:
        conf_score = round(
            sum(a.confidence_score for a in assessment_items) / len(assessment_items), 3
        )
        conf_tier = _confidence_tier_for_score(conf_score)
    else:
        conf_score = 0.25 if latest_pop is not None or facilities else 0.0
        conf_tier = "insufficient" if conf_score < 0.3 else "low"

    if not facilities and latest_pop is None:
        prof_status = "unassessed"
    elif facilities and len(latest_fa_by_fac) == len(facilities) and latest_pop is not None:
        prof_status = "assessed"
    else:
        prof_status = "partially_assessed"

    max_snap_ver = (
        session.scalar(
            select(func.max(VillageProfileSnapshot.version_number)).where(
                VillageProfileSnapshot.geographic_entity_id == village.id
            )
        )
        or 0
    )

    geo_identity = {
        "village_name": village.official_name,
        "lgd_code": village.lgd_code,
        "lgd_status": village.lgd_status,
        "boundary_available": village.geometry_status in {"valid", "repaired"},
        "geometry_status": village.geometry_status,
        "gram_panchayat": ancestors_by_level.get("gram_panchayat"),
        "block": ancestors_by_level.get("block"),
        "district": ancestors_by_level.get("district"),
        "state": ancestors_by_level.get("state"),
    }
    inventory_json = {
        "total_facilities": len(facilities),
        "by_category": by_category,
        "by_type": by_type,
        "operational_status_distribution": op_dist,
        "physical_condition_distribution": cond_dist,
        "verification_status_distribution": verif_dist,
    }
    service_cap_json = {
        "metrics": [m.model_dump(mode="json") for m in calculated_metrics],
        "missing_capacity_count": sum(1 for f in facilities if not f.capacity_metrics),
    }
    infra_assess_json = {
        "category_summaries": cat_summary_list,
        "assessed_facility_count": len(latest_fa_by_fac),
        "unassessed_facility_count": len(unassessed_facs),
    }
    reliability_json = {
        "verified_facilities": verified_fac_count,
        "unverified_or_pending_facilities": len(facilities) - verified_fac_count,
        "conflicting_sources_count": conflicting_fac_count,
        "population_outdated": bool(
            latest_pop and (datetime.now(UTC).year - latest_pop.reference_year) > 5
        ),
        "missing_inputs": missing_items,
        "accessibility_excluded_note": "Road-network accessibility & E2SFCA deferred to Phase 6.",
    }

    snap = VillageProfileSnapshot(
        organization_id=village.organization_id or actor.organization_id,
        geographic_entity_id=village.id,
        methodology_version_id=meth.id,
        assessment_run_id=run_id,
        version_number=int(max_snap_ver) + 1,
        profile_status=prof_status,
        geographic_identity_json=geo_identity,
        infrastructure_inventory_json=inventory_json,
        service_capacity_json=service_cap_json,
        infrastructure_assessment_json=infra_assess_json,
        population_profile_json=pop_profile,
        data_reliability_json=reliability_json,
        confidence_score=conf_score,
        confidence_tier=conf_tier,
        data_completeness_pct=data_completeness_pct,
        assessed_categories_count=len(assessed_cats),
        total_facilities_count=len(facilities),
        verified_facilities_count=verified_fac_count,
        generated_by=actor.id,
        is_synthetic=village.is_synthetic,
    )
    session.add(snap)
    session.flush()

    return VillageProfileResponse(
        id=snap.id,
        geographic_entity_id=village.id,
        village_name=village.official_name,
        lgd_code=village.lgd_code,
        methodology_version_code=meth.version_code,
        version_number=snap.version_number,
        profile_status=snap.profile_status,
        geographic_identity=geo_identity,
        infrastructure_inventory=inventory_json,
        service_capacity=service_cap_json,
        infrastructure_assessment=infra_assess_json,
        population_profile=pop_profile,
        data_reliability=reliability_json,
        calculated_metrics=calculated_metrics,
        facility_assessments=assessment_items,
        confidence_score=conf_score,
        confidence_tier=conf_tier,  # type: ignore[arg-type]
        data_completeness_pct=data_completeness_pct,
        assessed_categories_count=len(assessed_cats),
        total_facilities_count=len(facilities),
        verified_facilities_count=verified_fac_count,
        is_synthetic=snap.is_synthetic,
        generated_at=snap.generated_at,
    )


def generate_village_profile(
    session: Session,
    *,
    actor: User,
    village_id: uuid.UUID,
    methodology_version_code: str | None = None,
    ip_address: str | None = None,
) -> VillageProfileResponse:
    village = session.get(GeographicEntity, village_id)
    if village is None:
        raise AppError(code="GEO_ENTITY_NOT_FOUND", message="Village not found.", status_code=404)
    meth = _get_methodology_version(session, methodology_version_code)

    run = AssessmentRun(
        organization_id=village.organization_id or actor.organization_id,
        methodology_version_id=meth.id,
        scope_level="village",
        geographic_entity_id=village.id,
        status="completed",
        triggered_by=actor.id,
    )
    session.add(run)
    session.flush()

    profile = _assemble_village_snapshot(
        session, actor=actor, village=village, meth=meth, run_id=run.id, persist=True
    )
    run.summary_json = {
        "profile_status": profile.profile_status,
        "confidence_tier": profile.confidence_tier,
        "data_completeness_pct": profile.data_completeness_pct,
    }
    record_audit_log(
        session,
        actor_user_id=actor.id,
        action="assessment.village_profile_generated",
        resource_type="village_profile_snapshot",
        resource_id=str(profile.id),
        details={
            "village_id": str(village.id),
            "version_number": profile.version_number,
            "methodology": meth.version_code,
        },
        ip_address=ip_address,
    )
    session.commit()
    return profile


def get_latest_village_profile(
    session: Session, actor: User, village_id: uuid.UUID
) -> VillageProfileResponse:
    village = session.get(GeographicEntity, village_id)
    if village is None:
        raise AppError(code="GEO_ENTITY_NOT_FOUND", message="Village not found.", status_code=404)
    ensure_geo_entity_accessible(session, actor, village)
    snap = session.scalar(
        select(VillageProfileSnapshot)
        .options()
        .where(VillageProfileSnapshot.geographic_entity_id == village.id)
        .order_by(VillageProfileSnapshot.version_number.desc())
    )
    if snap is None:
        raise AppError(
            code="VILLAGE_PROFILE_NOT_FOUND",
            message="No persisted profile snapshot exists yet for this village.",
            status_code=404,
        )
    meth = session.get(AssessmentMethodologyVersion, snap.methodology_version_id)
    mcode = meth.version_code if meth else "v1.0-phase5"
    metrics_raw = (snap.service_capacity_json or {}).get("metrics") or []
    calculated_metrics = [
        CalculatedMetricItem(
            metric_code=m["metric_code"],
            metric_name=m["metric_name"],
            category_code=m["category_code"],
            state=m["state"],
            numeric_value=m.get("numeric_value"),
            unit=m.get("unit", ""),
            formula=m.get("formula", ""),
            inputs=m.get("inputs", {}),
            input_sources=m.get("input_sources", []),
            reference_dates=m.get("reference_dates", {}),
            methodology_version_code=m.get("methodology_version_code", mcode),
            confidence_tier=m.get("confidence_tier", "insufficient"),
            limitations=m.get("limitations", []),
            calculated_at=m.get("calculated_at") or snap.generated_at,
        )
        for m in metrics_raw
    ]
    all_fa = session.scalars(
        select(FacilityAssessment)
        .where(
            FacilityAssessment.geographic_entity_id == village.id,
            FacilityAssessment.workflow_status != "superseded",
        )
        .order_by(FacilityAssessment.version_number.desc())
    ).all()
    latest_fa_by_fac: dict[uuid.UUID, FacilityAssessment] = {}
    for fa in all_fa:
        if fa.facility_id not in latest_fa_by_fac:
            latest_fa_by_fac[fa.facility_id] = fa
    assessment_items: list[FacilityAssessmentItem] = []
    for fa in latest_fa_by_fac.values():
        fac = _load_facility_with_relations(session, fa.facility_id)
        tpl = session.scalar(
            select(AssessmentTemplate).where(AssessmentTemplate.id == fa.template_id)
        )
        assessment_items.append(
            _to_assessment_item(
                fa,
                fac=fac,
                geo_name=village.official_name,
                tpl_code=tpl.code if tpl else "",
                meth_code=mcode,
            )
        )
    return VillageProfileResponse(
        id=snap.id,
        geographic_entity_id=village.id,
        village_name=village.official_name,
        lgd_code=village.lgd_code,
        methodology_version_code=mcode,
        version_number=snap.version_number,
        profile_status=snap.profile_status,
        geographic_identity=snap.geographic_identity_json,
        infrastructure_inventory=snap.infrastructure_inventory_json,
        service_capacity=snap.service_capacity_json,
        infrastructure_assessment=snap.infrastructure_assessment_json,
        population_profile=snap.population_profile_json,
        data_reliability=snap.data_reliability_json,
        calculated_metrics=calculated_metrics,
        facility_assessments=assessment_items,
        confidence_score=snap.confidence_score,
        confidence_tier=snap.confidence_tier,  # type: ignore[arg-type]
        data_completeness_pct=snap.data_completeness_pct,
        assessed_categories_count=snap.assessed_categories_count,
        total_facilities_count=snap.total_facilities_count,
        verified_facilities_count=snap.verified_facilities_count,
        is_synthetic=snap.is_synthetic,
        generated_at=snap.generated_at,
    )


def get_village_profile_history(
    session: Session, actor: User, village_id: uuid.UUID
) -> list[VillageProfileHistoryItem]:
    village = session.get(GeographicEntity, village_id)
    if village is None:
        raise AppError(code="GEO_ENTITY_NOT_FOUND", message="Village not found.", status_code=404)
    ensure_geo_entity_accessible(session, actor, village)

    rows = session.execute(
        select(VillageProfileSnapshot, AssessmentMethodologyVersion.version_code)
        .join(
            AssessmentMethodologyVersion,
            VillageProfileSnapshot.methodology_version_id == AssessmentMethodologyVersion.id,
        )
        .where(VillageProfileSnapshot.geographic_entity_id == village.id)
        .order_by(VillageProfileSnapshot.version_number.desc())
    ).all()
    return [
        VillageProfileHistoryItem(
            id=snap.id,
            version_number=snap.version_number,
            methodology_version_code=mcode,
            profile_status=snap.profile_status,
            confidence_score=snap.confidence_score,
            confidence_tier=snap.confidence_tier,  # type: ignore[arg-type]
            data_completeness_pct=snap.data_completeness_pct,
            total_facilities_count=snap.total_facilities_count,
            verified_facilities_count=snap.verified_facilities_count,
            assessed_categories_count=snap.assessed_categories_count,
            generated_at=snap.generated_at,
        )
        for snap, mcode in rows
    ]


def generate_regional_profile(
    session: Session,
    *,
    actor: User,
    region_id: uuid.UUID,
    methodology_version_code: str | None = None,
    include_synthetic: bool = True,
    ip_address: str | None = None,
) -> RegionalProfileResponse:
    region = session.get(GeographicEntity, region_id)
    if region is None:
        raise AppError(code="GEO_ENTITY_NOT_FOUND", message="Region not found.", status_code=404)
    ensure_geo_entity_accessible(session, actor, region)
    meth = _get_methodology_version(session, methodology_version_code)

    v_stmt = select(GeographicEntity).where(
        GeographicEntity.is_active.is_(True),
        GeographicEntity.admin_level == "village",
        or_(
            GeographicEntity.id == region.id,
            GeographicEntity.hierarchy_path.ilike(f"%{str(region.id)}%"),
        ),
    )
    if not include_synthetic:
        v_stmt = v_stmt.where(GeographicEntity.is_synthetic.is_(False))
    if not is_platform_global_actor(actor):
        if actor.organization_id is not None:
            v_stmt = v_stmt.where(
                or_(
                    GeographicEntity.organization_id.is_(None),
                    GeographicEntity.organization_id == actor.organization_id,
                )
            )
        else:
            v_stmt = v_stmt.where(GeographicEntity.organization_id.is_(None))
    villages = list(session.scalars(v_stmt).all())

    run = AssessmentRun(
        organization_id=region.organization_id or actor.organization_id,
        methodology_version_id=meth.id,
        scope_level=region.admin_level,
        geographic_entity_id=region.id,
        status="completed",
        triggered_by=actor.id,
    )
    session.add(run)
    session.flush()

    v_ids = [v.id for v in villages]
    latest_snaps: dict[uuid.UUID, VillageProfileSnapshot] = {}
    if v_ids:
        all_snaps = session.scalars(
            select(VillageProfileSnapshot)
            .where(VillageProfileSnapshot.geographic_entity_id.in_(v_ids))
            .order_by(VillageProfileSnapshot.version_number.desc())
        ).all()
        for s in all_snaps:
            if s.geographic_entity_id not in latest_snaps:
                latest_snaps[s.geographic_entity_id] = s

    assessed_v = 0
    partial_v = 0
    unassessed_v = 0
    conf_dist: dict[str, int] = {"high": 0, "medium": 0, "low": 0, "insufficient": 0}
    inv_by_cat: dict[str, int] = {}
    op_dist: dict[str, int] = {}
    cond_dist: dict[str, int] = {}
    completeness_vals: list[float] = []
    pop_sum = 0
    hh_sum = 0
    pop_recorded_villages = 0

    for v in villages:
        snap = latest_snaps.get(v.id)
        if snap is None:
            unassessed_v += 1
            conf_dist["insufficient"] += 1
            completeness_vals.append(0.0)
            continue
        if snap.profile_status == "assessed":
            assessed_v += 1
        elif snap.profile_status == "partially_assessed":
            partial_v += 1
        else:
            unassessed_v += 1

        conf_dist[snap.confidence_tier] = conf_dist.get(snap.confidence_tier, 0) + 1
        completeness_vals.append(snap.data_completeness_pct)

        for cat_c, cnt in (snap.infrastructure_inventory_json.get("by_category") or {}).items():
            inv_by_cat[cat_c] = inv_by_cat.get(cat_c, 0) + int(cnt)
        for op_k, cnt in (
            snap.infrastructure_inventory_json.get("operational_status_distribution") or {}
        ).items():
            op_dist[op_k] = op_dist.get(op_k, 0) + int(cnt)
        for c_k, cnt in (
            snap.infrastructure_inventory_json.get("physical_condition_distribution") or {}
        ).items():
            cond_dist[c_k] = cond_dist.get(c_k, 0) + int(cnt)

        p_prof = snap.population_profile_json or {}
        if p_prof.get("total_population") is not None:
            pop_sum += int(p_prof["total_population"])
            pop_recorded_villages += 1
        if p_prof.get("household_count") is not None:
            hh_sum += int(p_prof["household_count"])

    avg_completeness = (
        round(sum(completeness_vals) / len(completeness_vals), 2) if completeness_vals else 0.0
    )
    max_reg_ver = (
        session.scalar(
            select(func.max(RegionalProfileSnapshot.version_number)).where(
                RegionalProfileSnapshot.geographic_entity_id == region.id
            )
        )
        or 0
    )
    agg_note = (
        "Aggregated strictly from persisted child village profiles; unassessed villages are "
        "counted separately (0% completeness) rather than omitting them or "
        "inventing synthetic scores."
    )

    reg = RegionalProfileSnapshot(
        organization_id=region.organization_id or actor.organization_id,
        geographic_entity_id=region.id,
        admin_level=region.admin_level,
        methodology_version_id=meth.id,
        assessment_run_id=run.id,
        version_number=int(max_reg_ver) + 1,
        total_villages=len(villages),
        assessed_villages=assessed_v,
        partially_assessed_villages=partial_v,
        unassessed_villages=unassessed_v,
        aggregation_method_note=agg_note,
        inventory_summary_json={"by_category": inv_by_cat},
        condition_distribution_json=cond_dist,
        operational_distribution_json=op_dist,
        capacity_demand_summary_json={"villages_with_snapshots": len(latest_snaps)},
        population_coverage_json={
            "documented_population_sum": pop_sum if pop_recorded_villages > 0 else None,
            "documented_households_sum": hh_sum if pop_recorded_villages > 0 else None,
            "villages_with_population_record": pop_recorded_villages,
        },
        data_completeness_pct=avg_completeness,
        confidence_distribution_json=conf_dist,
        generated_by=actor.id,
        is_synthetic=region.is_synthetic,
    )
    session.add(reg)
    record_audit_log(
        session,
        actor_user_id=actor.id,
        action="assessment.regional_profile_generated",
        resource_type="regional_profile_snapshot",
        resource_id=str(reg.id),
        details={"region_id": str(region.id), "admin_level": region.admin_level},
        ip_address=ip_address,
    )
    session.commit()
    session.refresh(reg)

    return RegionalProfileResponse(
        id=reg.id,
        geographic_entity_id=region.id,
        region_name=region.official_name,
        admin_level=reg.admin_level,
        lgd_code=region.lgd_code,
        methodology_version_code=meth.version_code,
        version_number=reg.version_number,
        total_villages=reg.total_villages,
        assessed_villages=reg.assessed_villages,
        partially_assessed_villages=reg.partially_assessed_villages,
        unassessed_villages=reg.unassessed_villages,
        aggregation_method_note=reg.aggregation_method_note,
        inventory_summary=reg.inventory_summary_json,
        condition_distribution=reg.condition_distribution_json,
        operational_distribution=reg.operational_distribution_json,
        capacity_demand_summary=reg.capacity_demand_summary_json,
        population_coverage=reg.population_coverage_json,
        data_completeness_pct=reg.data_completeness_pct,
        confidence_distribution=reg.confidence_distribution_json,
        is_synthetic=reg.is_synthetic,
        generated_at=reg.generated_at,
    )


def get_assessment_dashboard_summary(
    session: Session, actor: User, *, include_synthetic: bool = True
) -> AssessmentDashboardSummaryResponse:
    meth = _get_methodology_version(session, None)

    v_stmt = select(GeographicEntity).where(
        GeographicEntity.is_active.is_(True), GeographicEntity.admin_level == "village"
    )
    if not include_synthetic:
        v_stmt = v_stmt.where(GeographicEntity.is_synthetic.is_(False))
    if not is_platform_global_actor(actor):
        if actor.organization_id is not None:
            v_stmt = v_stmt.where(
                or_(
                    GeographicEntity.organization_id.is_(None),
                    GeographicEntity.organization_id == actor.organization_id,
                )
            )
        else:
            v_stmt = v_stmt.where(GeographicEntity.organization_id.is_(None))
    villages = session.scalars(v_stmt).all()
    v_ids = [v.id for v in villages]

    latest_snaps: dict[uuid.UUID, VillageProfileSnapshot] = {}
    if v_ids:
        all_snaps = session.scalars(
            select(VillageProfileSnapshot)
            .where(VillageProfileSnapshot.geographic_entity_id.in_(v_ids))
            .order_by(VillageProfileSnapshot.version_number.desc())
        ).all()
        for s in all_snaps:
            if s.geographic_entity_id not in latest_snaps:
                latest_snaps[s.geographic_entity_id] = s

    assessed_v = sum(1 for s in latest_snaps.values() if s.profile_status == "assessed")
    partial_v = sum(1 for s in latest_snaps.values() if s.profile_status == "partially_assessed")
    unassessed_v = max(0, len(villages) - assessed_v - partial_v)
    avg_comp = (
        round(sum(s.data_completeness_pct for s in latest_snaps.values()) / len(villages), 2)
        if villages
        else 0.0
    )

    fa_stmt = _apply_entity_scope(
        select(FacilityAssessment),
        FacilityAssessment,
        session,
        actor,
        include_synthetic=include_synthetic,
    ).where(FacilityAssessment.workflow_status != "superseded")
    assessments = session.scalars(fa_stmt).all()

    conf_dist = {"high": 0, "medium": 0, "low": 0, "insufficient": 0}
    wf_counts = {"draft": 0, "submitted": 0, "approved": 0, "rejected": 0}
    for a in assessments:
        conf_dist[a.confidence_tier] = conf_dist.get(a.confidence_tier, 0) + 1
        if a.workflow_status in wf_counts:
            wf_counts[a.workflow_status] += 1

    cat_stmt = (
        select(
            InfrastructureCategory.code,
            InfrastructureCategory.name,
            func.count(FacilityAssessment.id),
            func.avg(FacilityAssessment.condition_score),
        )
        .join(Facility, Facility.category_id == InfrastructureCategory.id)
        .join(FacilityAssessment, FacilityAssessment.facility_id == Facility.id)
        .where(FacilityAssessment.workflow_status != "superseded")
        .group_by(InfrastructureCategory.code, InfrastructureCategory.name)
    )
    cat_stmt = _apply_entity_scope(
        cat_stmt, FacilityAssessment, session, actor, include_synthetic=include_synthetic
    )
    cat_rows = session.execute(cat_stmt).all()

    cat_summaries = [
        {
            "category_code": code,
            "category_name": name,
            "assessed_facilities": int(cnt),
            "avg_condition_score": round(float(avg_c), 2) if avg_c is not None else None,
        }
        for code, name, cnt, avg_c in cat_rows
    ]

    return AssessmentDashboardSummaryResponse(
        total_villages=len(villages),
        assessed_villages=assessed_v,
        partially_assessed_villages=partial_v,
        unassessed_villages=unassessed_v,
        total_assessments=len(assessments),
        draft_assessments=wf_counts["draft"],
        pending_review_assessments=wf_counts["submitted"],
        approved_assessments=wf_counts["approved"],
        rejected_assessments=wf_counts["rejected"],
        avg_data_completeness_pct=avg_comp,
        confidence_distribution=conf_dist,
        category_summaries=cat_summaries,
        methodology_version_code=meth.version_code,
    )
