"""Structured reporting and exports from existing GramLens records."""

from __future__ import annotations

from html import escape
from io import BytesIO
from typing import Any
from uuid import UUID

from openpyxl import Workbook
from openpyxl.worksheet.worksheet import Worksheet
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.assessment import PopulationObservation
from app.models.auth import User
from app.models.gaps import RegionalGapSummary, VillageInfrastructureGap
from app.models.geo import GeographicEntity
from app.models.infrastructure import Facility
from app.models.recommendations import DevelopmentRecommendation
from app.modules.auth.scoping import apply_actor_scope, entity_in_actor_scope


def _append_excel_row(sheet: Worksheet, values: list[Any]) -> None:
    """Write all untrusted string values as text, never as spreadsheet formulas."""
    sheet.append(values)
    row_index = sheet.max_row
    for column_index, value in enumerate(values, start=1):
        cell = sheet.cell(row=row_index, column=column_index)
        if isinstance(value, str):
            cell.data_type = "s"


def _district_report(
    session: Session,
    actor: User,
    scope_id: UUID | None = None,
) -> dict[str, Any]:
    if scope_id is not None:
        district = session.get(GeographicEntity, scope_id)
        if (
            district is None
            or district.admin_level != "district"
            or not entity_in_actor_scope(session, actor, district)
        ):
            raise ValueError("The requested district was not found or is outside your scope.")
        districts = [district]
    else:
        district_stmt = apply_actor_scope(
            session,
            select(GeographicEntity).where(GeographicEntity.admin_level == "district"),
            GeographicEntity,
            actor,
            geography_attribute="id",
        )
        districts = list(
            session.scalars(district_stmt.order_by(GeographicEntity.official_name)).all()
        )

    district_ids = [district.id for district in districts]
    district_entity_ids = select(GeographicEntity.id).where(
        or_(
            GeographicEntity.id.in_(district_ids),
            GeographicEntity.district_id.in_(district_ids),
        )
    )
    entity_stmt = apply_actor_scope(
        session,
        select(func.count())
        .select_from(GeographicEntity)
        .where(GeographicEntity.id.in_(district_entity_ids)),
        GeographicEntity,
        actor,
        geography_attribute="id",
    )
    entity_count = int(session.scalar(entity_stmt) or 0)
    facility_stmt = apply_actor_scope(
        session,
        select(func.count())
        .select_from(Facility)
        .where(Facility.geographic_entity_id.in_(district_entity_ids)),
        Facility,
        actor,
    )
    facility_count = int(session.scalar(facility_stmt) or 0)
    population_rows_stmt = select(
        PopulationObservation.id,
        PopulationObservation.total_population,
        PopulationObservation.household_count,
        PopulationObservation.reference_year,
        func.row_number()
        .over(
            partition_by=PopulationObservation.geographic_entity_id,
            order_by=(
                PopulationObservation.reference_year.desc(),
                PopulationObservation.created_at.desc(),
                PopulationObservation.id.desc(),
            ),
        )
        .label("observation_rank"),
    ).where(
        PopulationObservation.geographic_entity_id.in_(district_entity_ids),
        PopulationObservation.is_active.is_(True),
        PopulationObservation.is_synthetic.is_(False),
    )
    population_rows_stmt = apply_actor_scope(
        session,
        population_rows_stmt,
        PopulationObservation,
        actor,
        geography_attribute="geographic_entity_id",
    )
    latest_populations = population_rows_stmt.subquery()
    population_stmt = select(
        func.count(latest_populations.c.id),
        func.sum(latest_populations.c.total_population),
        func.sum(latest_populations.c.household_count),
        func.min(latest_populations.c.reference_year),
        func.max(latest_populations.c.reference_year),
    ).where(latest_populations.c.observation_rank == 1)
    population = session.execute(population_stmt).one()
    gap_counts = {}
    for status_name in ("confirmed_gap", "suspected_gap", "insufficient_data", "no_identified_gap"):
        gap_stmt = (
            select(func.count())
            .select_from(VillageInfrastructureGap)
            .where(VillageInfrastructureGap.finding_status == status_name)
            .where(VillageInfrastructureGap.village_id.in_(district_entity_ids))
        )
        gap_stmt = apply_actor_scope(
            session, gap_stmt, VillageInfrastructureGap, actor, geography_attribute="village_id"
        )
        gap_counts[status_name] = int(session.scalar(gap_stmt) or 0)
    cost_stmt = apply_actor_scope(
        session,
        select(func.count())
        .select_from(DevelopmentRecommendation)
        .where(
            DevelopmentRecommendation.cost_status == "insufficient_data",
            DevelopmentRecommendation.village_id.in_(district_entity_ids),
        ),
        DevelopmentRecommendation,
        actor,
        geography_attribute="village_id",
    )
    insufficient_costs = int(session.scalar(cost_stmt) or 0)
    unverified_stmt = apply_actor_scope(
        session,
        select(func.count())
        .select_from(Facility)
        .where(
            Facility.verification_status.in_(["unverified", "pending_verification", "outdated"]),
            Facility.geographic_entity_id.in_(district_entity_ids),
        ),
        Facility,
        actor,
    )
    unverified_facilities = int(session.scalar(unverified_stmt) or 0)

    scope_name = (
        districts[0].official_name
        if len(districts) == 1
        else "All authorized districts"
        if districts
        else "No district entities in authorized scope"
    )
    return {
        "report_type": "District Development Report",
        "scope": {
            "level": "district",
            "id": str(districts[0].id) if len(districts) == 1 else None,
            "name": scope_name,
            "lgd_code": districts[0].lgd_code if len(districts) == 1 else None,
        },
        "summary": {
            "geographic_entities": entity_count,
            "facilities": facility_count,
            "population_observations": int(population[0]),
            "imported_population": population[1],
            "households": population[2],
            "population_reference_years": {
                "minimum": population[3],
                "maximum": population[4],
            },
            "gap_status_counts": gap_counts,
            "unverified_facilities": unverified_facilities,
            "recommendations_with_insufficient_cost_data": insufficient_costs,
        },
        "evidence_and_limitations": [
            (
                "Population totals use only the latest active, non-synthetic observation "
                "per geography."
            ),
            "Population reference years may vary across geographies and may be outdated.",
            "OSM and staged facility records remain unverified or staged as applicable.",
            "Suspected gaps are not confirmed gaps.",
            "Missing population and cost values remain unknown and are not estimated.",
        ],
    }


def _village_report(session: Session, actor: User, village_id: UUID) -> dict[str, Any]:
    village = session.get(GeographicEntity, village_id)
    if (
        village is None
        or village.admin_level != "village"
        or not entity_in_actor_scope(session, actor, village)
    ):
        raise ValueError("The requested village was not found or is outside your scope.")

    population_stmt = apply_actor_scope(
        session,
        select(PopulationObservation).where(
            PopulationObservation.geographic_entity_id == village_id
        ),
        PopulationObservation,
        actor,
        geography_attribute="geographic_entity_id",
    )
    population_rows = list(session.scalars(population_stmt).all())
    facility_stmt = apply_actor_scope(
        session,
        select(Facility).where(Facility.geographic_entity_id == village_id),
        Facility,
        actor,
    )
    facilities = list(session.scalars(facility_stmt).all())
    gap_stmt = apply_actor_scope(
        session,
        select(VillageInfrastructureGap).where(VillageInfrastructureGap.village_id == village_id),
        VillageInfrastructureGap,
        actor,
        geography_attribute="village_id",
    )
    gaps = list(session.scalars(gap_stmt).all())
    recommendation_stmt = apply_actor_scope(
        session,
        select(DevelopmentRecommendation).where(DevelopmentRecommendation.village_id == village_id),
        DevelopmentRecommendation,
        actor,
        geography_attribute="village_id",
    )
    recommendations = list(session.scalars(recommendation_stmt).all())

    return {
        "report_type": "Village Development Report",
        "scope": {
            "level": "village",
            "id": str(village_id),
            "name": village.official_name,
            "lgd_code": village.lgd_code,
        },
        "summary": {
            "population_observations": len(population_rows),
            "facilities": len(facilities),
            "gap_evaluations": len(gaps),
            "recommendations": len(recommendations),
        },
        "population": [
            {
                "reference_year": row.reference_year,
                "population": row.total_population,
                "households": row.household_count,
                "verification_status": row.verification_status,
                "epistemic_classification": row.epistemic_classification,
                "source_name": row.source_name,
            }
            for row in population_rows
        ],
        "facilities": [
            {
                "name": row.facility_name,
                "operational_status": row.operational_status,
                "physical_condition": row.physical_condition,
                "verification_status": row.verification_status,
            }
            for row in facilities
        ],
        "gaps": [
            {
                "category": row.facility_category_code,
                "status": row.finding_status,
                "gap_type": row.gap_type,
                "severity": row.severity_band,
                "confidence": row.confidence_score,
            }
            for row in gaps
        ],
        "recommendations": [
            {
                "title": row.intervention_title,
                "priority": row.priority_band,
                "cost_status": row.cost_status,
                "beneficiaries": row.expected_beneficiaries,
            }
            for row in recommendations
        ],
        "evidence_and_limitations": [
            "Missing values are shown as unavailable.",
            "Suspected gaps are not confirmed gaps.",
            "Unknown costs remain unknown.",
        ],
    }


def _regional_report(
    session: Session,
    actor: User,
    scope_type: str,
    scope_id: UUID | None = None,
) -> dict[str, Any]:
    level = "gram_panchayat" if scope_type == "gram_panchayat" else "block"
    level_name = "Gram Panchayat" if level == "gram_panchayat" else "Block"

    entity = session.get(GeographicEntity, scope_id) if scope_id is not None else None
    if scope_id is not None and (
        entity is None
        or entity.admin_level != level
        or not entity_in_actor_scope(session, actor, entity)
    ):
        raise ValueError(
            f"The requested {level_name.lower()} was not found or is outside your scope."
        )

    stmt = select(RegionalGapSummary).where(RegionalGapSummary.admin_level == level)
    if scope_id is not None:
        stmt = stmt.where(RegionalGapSummary.region_entity_id == scope_id)
    stmt = apply_actor_scope(
        session,
        stmt,
        RegionalGapSummary,
        actor,
        geography_attribute="region_entity_id",
    )
    summaries = list(session.scalars(stmt.order_by(RegionalGapSummary.generated_at.desc())).all())

    unique_summaries: dict[str, RegionalGapSummary] = {}
    for summary in summaries:
        key = str(summary.region_entity_id)
        if key not in unique_summaries:
            unique_summaries[key] = summary

    region_ids = {summary.region_entity_id for summary in unique_summaries.values()}
    region_entities = (
        {
            geo.id: geo
            for geo in session.scalars(
                select(GeographicEntity).where(GeographicEntity.id.in_(region_ids))
            ).all()
        }
        if region_ids
        else {}
    )

    return {
        "report_type": f"{level_name} Development Report",
        "scope": {
            "level": level,
            "id": str(scope_id) if scope_id is not None else None,
            "name": (
                entity.official_name
                if entity is not None
                else f"All authorized {level_name.lower()}s"
            ),
            "lgd_code": entity.lgd_code if entity is not None else None,
        },
        "summary": {
            "regional_summary_count": len(unique_summaries),
            "affected_villages": sum(
                int(summary.affected_villages_count) for summary in unique_summaries.values()
            ),
            "confirmed_or_suspected_population": sum(
                int(summary.affected_population_confirmed_or_suspected or 0)
                for summary in unique_summaries.values()
            ),
        },
        "regional_summaries": [
            {
                "region_name": (
                    region_entities[summary.region_entity_id].official_name
                    if summary.region_entity_id in region_entities
                    else str(summary.region_entity_id)
                ),
                "lgd_code": (
                    region_entities[summary.region_entity_id].lgd_code
                    if summary.region_entity_id in region_entities
                    else None
                ),
                "total_villages": summary.total_villages_count,
                "affected_villages": summary.affected_villages_count,
                "confirmed_gaps": summary.confirmed_gap_evaluations,
                "suspected_gaps": summary.suspected_gap_evaluations,
                "insufficient_data": summary.insufficient_data_evaluations,
                "data_completeness_pct": summary.data_completeness_pct,
                "generated_at": summary.generated_at.isoformat(),
            }
            for summary in unique_summaries.values()
        ],
        "evidence_and_limitations": [
            "Regional comparisons are based on persisted gap-run rollups.",
            "Missing regional rows are not inferred or replaced by zero.",
            "Suspected gaps remain distinct from confirmed gaps.",
        ],
    }


def build_report(
    session: Session,
    actor: User,
    scope_type: str,
    scope_id: UUID | None = None,
) -> dict[str, Any]:
    normalized = scope_type.lower()
    if normalized == "village" and scope_id is not None:
        return _village_report(session, actor, scope_id)
    if normalized in {"gram_panchayat", "block"}:
        return _regional_report(session, actor, normalized, scope_id)
    if normalized == "district":
        return _district_report(session, actor, scope_id)
    raise ValueError("Unsupported report scope")


def export_excel(report: dict[str, Any]) -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Report Summary"
    _append_excel_row(sheet, ["GramLens report", report["report_type"]])
    _append_excel_row(
        sheet, ["Scope", report["scope"].get("name") or report["scope"].get("level")]
    )
    _append_excel_row(sheet, [])

    summary = report.get("summary", {})
    for key, value in summary.items():
        if isinstance(value, dict):
            _append_excel_row(sheet, [key])
            for nested_key, nested_value in value.items():
                _append_excel_row(sheet, [nested_key, nested_value])
        else:
            _append_excel_row(sheet, [key, value])

    for section_name in (
        "regional_summaries",
        "population",
        "facilities",
        "gaps",
        "recommendations",
    ):
        rows = report.get(section_name)
        if not isinstance(rows, list) or not rows:
            continue
        section = workbook.create_sheet(section_name.replace("_", " ").title()[:31])
        headers = list(rows[0].keys())
        _append_excel_row(section, headers)
        for row in rows:
            _append_excel_row(section, [row.get(key) for key in headers])

    limitations = report.get("evidence_and_limitations") or report.get("limitations") or []
    if limitations:
        lim_sheet = workbook.create_sheet("Limitations")
        _append_excel_row(lim_sheet, ["Evidence and limitations"])
        for item in limitations:
            _append_excel_row(lim_sheet, [str(item)])

    buffer = BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def _pdf_cell(value: Any, style: Any) -> Paragraph:
    text = "Unavailable" if value is None else str(value)
    return Paragraph(escape(text), style)


def export_pdf(report: dict[str, Any]) -> bytes:
    buffer = BytesIO()
    document = SimpleDocTemplate(buffer, pagesize=A4)
    styles = getSampleStyleSheet()
    cell_style = styles["Normal"]
    report_type = escape(str(report["report_type"]))
    scope_name = escape(str(report["scope"].get("name") or report["scope"].get("level")))
    story = [
        Paragraph("GramLens", styles["Title"]),
        Paragraph(report_type, styles["Heading1"]),
        Paragraph(f"Scope: {scope_name}", styles["Normal"]),
        Spacer(1, 12),
    ]

    summary = report.get("summary")
    if isinstance(summary, dict) and summary:
        story.append(Paragraph("Summary", styles["Heading2"]))
        rows = [[_pdf_cell("Metric", cell_style), _pdf_cell("Value", cell_style)]]
        for key, value in summary.items():
            if isinstance(value, dict):
                formatted = ", ".join(
                    f"{nested_key}: {'Unavailable' if nested_value is None else nested_value}"
                    for nested_key, nested_value in value.items()
                )
            else:
                formatted = "Unavailable" if value is None else str(value)
            rows.append([_pdf_cell(key, cell_style), _pdf_cell(formatted, cell_style)])
        story.append(Table(rows, repeatRows=1))
    else:
        story.append(Paragraph("No summary metrics available in this scope.", styles["Normal"]))

    for section_name in (
        "regional_summaries",
        "population",
        "facilities",
        "gaps",
        "recommendations",
    ):
        rows = report.get(section_name)
        if not isinstance(rows, list):
            continue
        title = escape(section_name.replace("_", " ").title())
        story.append(Spacer(1, 12))
        story.append(Paragraph(title, styles["Heading2"]))
        if not rows:
            story.append(Paragraph("No records available in this scope.", styles["Normal"]))
            continue
        headers = list(rows[0].keys())
        table_rows = [[_pdf_cell(col, cell_style) for col in headers]]
        for item in rows[:100]:
            table_rows.append([_pdf_cell(item.get(col), cell_style) for col in headers])
        story.append(Table(table_rows, repeatRows=1))

    limitations = report.get("evidence_and_limitations") or report.get("limitations") or []
    if limitations:
        story.append(Spacer(1, 12))
        story.append(Paragraph("Evidence and limitations", styles["Heading2"]))
        for item in limitations:
            story.append(Paragraph(f"- {escape(str(item))}", styles["Normal"]))

    document.build(story)
    return buffer.getvalue()
