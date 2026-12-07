"""Reusable organization and assigned-region query scoping."""

from typing import Any

from sqlalchemy import false, or_, select
from sqlalchemy.orm import Session

from app.models.auth import User
from app.models.geo import GeographicEntity
from app.modules.auth.service import has_role


def _region_entity_ids(session: Session, actor: User):
    region_code = (actor.assigned_region_code or "").strip()
    if not region_code:
        return None

    roots = session.scalars(
        select(GeographicEntity.id).where(
            GeographicEntity.is_active.is_(True),
            (GeographicEntity.lgd_code == region_code)
            | (GeographicEntity.external_source_code == region_code),
        )
    ).all()
    if not roots:
        return ()

    path_clauses = [GeographicEntity.hierarchy_path.ilike(f"%{root_id}%") for root_id in roots]
    return select(GeographicEntity.id).where(or_(GeographicEntity.id.in_(roots), *path_clauses))


def apply_actor_scope(
    session: Session,
    statement: Any,
    model: type,
    actor: User,
    *,
    geography_attribute: str | None = None,
) -> Any:
    """Restrict a model query to its actor's organization and assigned region."""
    if has_role(actor, "super_admin"):
        return statement

    if hasattr(model, "organization_id"):
        organization_column = model.organization_id
        if actor.organization_id is None:
            statement = statement.where(organization_column.is_(None))
        else:
            statement = statement.where(
                or_(
                    organization_column.is_(None),
                    organization_column == actor.organization_id,
                )
            )

    allowed_geo_ids = _region_entity_ids(session, actor)
    if allowed_geo_ids is None:
        return statement
    if allowed_geo_ids == ():
        return statement.where(false())
    geo_column = (
        getattr(model, geography_attribute)
        if geography_attribute
        else next(
            (
                getattr(model, attribute)
                for attribute in ("geographic_entity_id", "village_id", "region_entity_id")
                if hasattr(model, attribute)
            ),
            None,
        )
    )
    if geo_column is not None:
        statement = statement.where(geo_column.in_(allowed_geo_ids))
    elif model is GeographicEntity:
        statement = statement.where(GeographicEntity.id.in_(allowed_geo_ids))
    return statement


def entity_in_actor_scope(session: Session, actor: User, entity: GeographicEntity) -> bool:
    """Check organization and geographic scope before returning entity-specific data."""
    if has_role(actor, "super_admin"):
        return True
    if entity.organization_id is not None and entity.organization_id != actor.organization_id:
        return False
    allowed_geo_ids = _region_entity_ids(session, actor)
    if allowed_geo_ids is None:
        return True
    if allowed_geo_ids == ():
        return False
    return (
        session.scalar(
            select(GeographicEntity.id)
            .where(GeographicEntity.id == entity.id)
            .where(GeographicEntity.id.in_(allowed_geo_ids))
        )
        is not None
    )
