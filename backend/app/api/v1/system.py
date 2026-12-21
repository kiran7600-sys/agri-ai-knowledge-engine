from fastapi import APIRouter, Depends

from app.core.config import Settings, get_settings
from app.schemas.system import (
    IntegrationCheckResponse,
    SystemInfoResponse,
    TestConnectionResponse,
)
from app.services.system_service import (
    build_test_connection_response,
    get_system_info,
    run_live_integration_checks,
)

router = APIRouter(prefix="/system", tags=["System"])


@router.get(
    "/test-connection",
    response_model=TestConnectionResponse,
    summary="Frontend-to-backend connectivity test",
)
async def test_connection(
    settings: Settings = Depends(get_settings),
) -> TestConnectionResponse:
    """Verify that the frontend can communicate with the FastAPI backend."""
    return build_test_connection_response(settings)


@router.get(
    "/info",
    response_model=SystemInfoResponse,
    summary="Non-secret system configuration summary",
)
async def system_info(settings: Settings = Depends(get_settings)) -> SystemInfoResponse:
    """Return service metadata and boolean integration status flags (never secrets)."""
    return get_system_info(settings)


@router.get(
    "/integrations/check",
    response_model=IntegrationCheckResponse,
    summary="Verify live Supabase PostgreSQL and Storage connectivity",
)
async def check_integrations(
    settings: Settings = Depends(get_settings),
) -> IntegrationCheckResponse:
    """Actively probe configured Supabase PostgreSQL and Storage connections."""
    return await run_live_integration_checks(settings)
