from datetime import datetime, timezone

from app.core.config import Settings
from app.schemas.system import (
    HealthResponse,
    IntegrationStatus,
    SystemInfoResponse,
    TestConnectionResponse,
)


def _get_integration_status(settings: Settings) -> IntegrationStatus:
    """Return non-secret boolean flags indicating whether future integrations are configured."""
    return IntegrationStatus(
        database_configured=settings.is_database_configured,
        storage_configured=settings.is_storage_configured,
        ai_provider_configured=settings.is_ai_configured,
        docling_pipeline_enabled=False,
    )


def get_health_status(settings: Settings) -> HealthResponse:
    return HealthResponse(
        status="ok",
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
        timestamp=datetime.now(timezone.utc),
    )


def get_system_info(settings: Settings) -> SystemInfoResponse:
    return SystemInfoResponse(
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
        api_prefix=settings.api_v1_prefix,
        integrations=_get_integration_status(settings),
    )


def build_test_connection_response(settings: Settings) -> TestConnectionResponse:
    return TestConnectionResponse(
        connected=True,
        message="FastAPI backend is reachable and responding.",
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
        timestamp=datetime.now(timezone.utc),
        integrations=_get_integration_status(settings),
    )
