from fastapi import APIRouter, Depends

from app.api.v1 import ai, auth, documents, health, jobs, knowledge, system
from app.core.auth import require_admin

api_v1_router = APIRouter()

# Public endpoints (health probe & login flow)
api_v1_router.include_router(health.router)
api_v1_router.include_router(auth.router)

# Protected admin endpoints
_admin_dep = [Depends(require_admin)]
api_v1_router.include_router(system.router, dependencies=_admin_dep)
api_v1_router.include_router(documents.router, dependencies=_admin_dep)
api_v1_router.include_router(jobs.router, dependencies=_admin_dep)
api_v1_router.include_router(knowledge.router, dependencies=_admin_dep)
api_v1_router.include_router(ai.router, dependencies=_admin_dep)
