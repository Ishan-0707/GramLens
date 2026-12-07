"""API v1 router registration."""

from fastapi import APIRouter

from app.api.v1.routes.accessibility import router as accessibility_router
from app.api.v1.routes.admin import router as admin_router
from app.api.v1.routes.assessment import router as assessment_router
from app.api.v1.routes.auth import router as auth_router
from app.api.v1.routes.gaps import router as gaps_router
from app.api.v1.routes.geo import router as geo_router
from app.api.v1.routes.health import router as health_router
from app.api.v1.routes.infrastructure import router as infra_router
from app.api.v1.routes.intelligence import router as intelligence_router
from app.api.v1.routes.monitoring import router as monitoring_router
from app.api.v1.routes.recommendations import router as recommendations_router
from app.api.v1.routes.reporting import router as reporting_router

api_v1_router = APIRouter()
api_v1_router.include_router(health_router)
api_v1_router.include_router(auth_router)
api_v1_router.include_router(admin_router)
api_v1_router.include_router(geo_router)
api_v1_router.include_router(infra_router)
api_v1_router.include_router(assessment_router)
api_v1_router.include_router(accessibility_router)
api_v1_router.include_router(gaps_router)
api_v1_router.include_router(recommendations_router)
api_v1_router.include_router(intelligence_router)
api_v1_router.include_router(monitoring_router)
api_v1_router.include_router(reporting_router)
