from datetime import datetime, timezone

from app.core.config import Settings
from app.core.database import check_database_connectivity
from app.pipeline.docling_parser import is_docling_available
from app.schemas.system import (
    HealthResponse,
    IntegrationCheckResponse,
    IntegrationStatus,
    LiveCheckResult,
    SystemInfoResponse,
    TestConnectionResponse,
)
from app.storage.supabase_storage import SupabaseStorageClient


def _get_integration_status(settings: Settings) -> IntegrationStatus:
    """Return non-secret flags and public limits indicating configuration readiness."""
    return IntegrationStatus(
        database_configured=settings.is_database_configured,
        storage_configured=settings.is_storage_configured,
        ai_provider_configured=settings.is_ai_configured,
        embedding_provider_configured=settings.is_embedding_configured,
        docling_pipeline_enabled=is_docling_available(),
        supabase_project_ref=settings.supabase_project_ref,
        storage_bucket=settings.supabase_storage_bucket,
        max_upload_size_mb=settings.max_upload_size_mb,
        allowed_upload_extensions=sorted(settings.allowed_extensions_set),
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


async def run_live_integration_checks(settings: Settings) -> IntegrationCheckResponse:
    """Actively verify PostgreSQL and Supabase Storage connectivity without exposing secrets."""
    db_ok, db_msg = check_database_connectivity(settings)
    storage_client = SupabaseStorageClient(settings)
    storage_ok, storage_msg = await storage_client.check_connectivity()

    return IntegrationCheckResponse(
        checked_at=datetime.now(timezone.utc),
        database=LiveCheckResult(
            configured=settings.is_database_configured,
            connected=db_ok,
            message=db_msg,
        ),
        storage=LiveCheckResult(
            configured=settings.is_storage_configured,
            connected=storage_ok,
            message=storage_msg,
        ),
    )
