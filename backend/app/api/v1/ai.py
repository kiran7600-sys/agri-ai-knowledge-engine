from fastapi import APIRouter, BackgroundTasks, Depends, Query

from app.core.config import Settings, get_settings
from app.schemas.ai import (
    AIStatusResponse,
    IndexEmbeddingsRequest,
    IndexEmbeddingsResponse,
    RetrievalTestLogListResponse,
    RetrievalTestRequest,
    RetrievalTestResponse,
)
from app.services.ai_service import (
    get_ai_status,
    index_missing_embeddings,
    list_test_logs,
    run_retrieval_test,
)

router = APIRouter(prefix="/ai", tags=["AI Knowledge Testing"])


@router.get("/status", response_model=AIStatusResponse, summary="Non-secret AI & embedding status")
def ai_status(settings: Settings = Depends(get_settings)) -> AIStatusResponse:
    return get_ai_status(settings)


@router.post(
    "/embeddings/index",
    response_model=IndexEmbeddingsResponse,
    summary="Generate and store pgvector embeddings for unindexed knowledge records",
)
async def index_embeddings(
    payload: IndexEmbeddingsRequest,
    settings: Settings = Depends(get_settings),
) -> IndexEmbeddingsResponse:
    return await index_missing_embeddings(settings, payload)


@router.post(
    "/test",
    response_model=RetrievalTestResponse,
    summary="Run retrieval and optional citation-grounded AI answer test",
)
async def test_knowledge_retrieval(
    payload: RetrievalTestRequest,
    background_tasks: BackgroundTasks,
    settings: Settings = Depends(get_settings),
) -> RetrievalTestResponse:
    return await run_retrieval_test(settings, payload, background_tasks=background_tasks)


@router.get(
    "/logs",
    response_model=RetrievalTestLogListResponse,
    summary="List recent AI Knowledge Testing queries",
)
def retrieval_logs(
    limit: int = Query(default=20, ge=1, le=100),
    settings: Settings = Depends(get_settings),
) -> RetrievalTestLogListResponse:
    return list_test_logs(settings, limit=limit)
