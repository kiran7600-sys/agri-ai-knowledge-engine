from fastapi import APIRouter

from app.api.v1 import ai, documents, health, jobs, knowledge, system

api_v1_router = APIRouter()
api_v1_router.include_router(health.router)
api_v1_router.include_router(system.router)
api_v1_router.include_router(documents.router)
api_v1_router.include_router(jobs.router)
api_v1_router.include_router(knowledge.router)
api_v1_router.include_router(ai.router)
