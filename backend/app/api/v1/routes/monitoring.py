from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db.session import get_db_session
from app.models.auth import User
from app.modules.auth.dependencies import require_permissions
from app.modules.monitoring.service import build_monitoring_summary, list_assessment_history

router = APIRouter(prefix="/monitoring", tags=["Phase 10: Monitoring"])

DbSessionDep = Annotated[Session, Depends(get_db_session)]
MonitoringReadDep = Annotated[User, Depends(require_permissions("monitoring:read"))]


@router.get("/summary")
def get_monitoring_summary(
    session: DbSessionDep,
    actor: MonitoringReadDep,
    include_synthetic: Annotated[bool, Query()] = False,
) -> dict:
    return build_monitoring_summary(session, actor, include_synthetic=include_synthetic)


@router.get("/alerts")
def get_monitoring_alerts(
    session: DbSessionDep,
    actor: MonitoringReadDep,
    include_synthetic: Annotated[bool, Query()] = False,
) -> dict:
    summary = build_monitoring_summary(session, actor, include_synthetic=include_synthetic)
    return {"alerts": summary["alerts"]}


@router.get("/history/assessments")
def get_assessment_history(
    session: DbSessionDep,
    actor: MonitoringReadDep,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> dict:
    return {"items": list_assessment_history(session, actor, limit=limit)}
