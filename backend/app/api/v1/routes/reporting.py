from io import BytesIO
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.db.session import get_db_session
from app.models.auth import User
from app.modules.auth.dependencies import require_permissions
from app.modules.reporting.service import build_report, export_excel, export_pdf

router = APIRouter(prefix="/reports", tags=["Phase 10: Development Reports"])

DbSessionDep = Annotated[Session, Depends(get_db_session)]
ReportsReadDep = Annotated[User, Depends(require_permissions("reports:read"))]


@router.get("/{scope_type}")
def get_report(
    scope_type: str,
    session: DbSessionDep,
    actor: ReportsReadDep,
    scope_id: Annotated[UUID | None, Query()] = None,
) -> dict:
    try:
        return build_report(session, actor, scope_type, scope_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/{scope_type}/excel")
def export_report_excel(
    scope_type: str,
    session: DbSessionDep,
    actor: ReportsReadDep,
    scope_id: Annotated[UUID | None, Query()] = None,
):
    try:
        report = build_report(session, actor, scope_type, scope_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    content = export_excel(report)
    return StreamingResponse(
        BytesIO(content),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="gramlens-{scope_type}-report.xlsx"'
        },
    )


@router.get("/{scope_type}/pdf")
def export_report_pdf(
    scope_type: str,
    session: DbSessionDep,
    actor: ReportsReadDep,
    scope_id: Annotated[UUID | None, Query()] = None,
):
    try:
        report = build_report(session, actor, scope_type, scope_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    content = export_pdf(report)
    return StreamingResponse(
        BytesIO(content),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="gramlens-{scope_type}-report.pdf"'},
    )
