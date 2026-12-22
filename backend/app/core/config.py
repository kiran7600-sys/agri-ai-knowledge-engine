from functools import lru_cache
from typing import List
from urllib.parse import urlparse

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    app_name: str = "Agri AI Knowledge Engine API"
    app_env: str = "development"
    app_version: str = "0.5.0"
    debug: bool = False
    log_level: str = "INFO"
    api_v1_prefix: str = "/api/v1"

    # Server & CORS
    host: str = "127.0.0.1"
    port: int = 8000
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    # Single-admin authentication (Option A)
    # In production (APP_ENV=production), ADMIN_ACCESS_TOKEN MUST be set (fail-closed).
    admin_access_token: str = ""
    admin_session_ttl_hours: int = 168

    # Supabase PostgreSQL & Storage (secret values are never returned in API responses)
    supabase_url: str = ""
    supabase_publishable_key: str = ""
    supabase_service_role_key: str = ""
    supabase_storage_bucket: str = "agri-source-documents"
    database_url: str = ""

    # Upload policy
    max_upload_size_mb: int = 50
    allowed_upload_extensions: str = ".pdf,.docx,.xlsx,.txt,.md,.csv,.png,.jpg,.jpeg,.webp"

    # Future AI / embedding integrations
    ai_provider: str = ""
    ai_api_key: str = ""
    ai_model: str = ""
    ai_base_url: str = ""

    embedding_provider: str = ""
    embedding_api_key: str = ""
    embedding_model: str = ""
    embedding_dimensions: str = ""

    # Retrieval precision & reranking defaults (configurable via backend/.env)
    retrieval_min_vector_score: float = 0.50
    retrieval_relative_vector_gap: float = 0.12
    retrieval_rerank_mode: str = "hybrid"

    @property
    def is_production(self) -> bool:
        return self.app_env.strip().lower() == "production"

    @property
    def is_admin_auth_configured(self) -> bool:
        return bool(self.admin_access_token.strip())

    @property
    def is_admin_auth_required(self) -> bool:
        return self.is_production or self.is_admin_auth_configured

    @property
    def cors_origins_list(self) -> List[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def allowed_extensions_set(self) -> set[str]:
        return {
            ext.strip().lower() if ext.strip().startswith(".") else f".{ext.strip().lower()}"
            for ext in self.allowed_upload_extensions.split(",")
            if ext.strip()
        }

    @property
    def max_upload_size_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024

    @property
    def supabase_project_ref(self) -> str | None:
        raw = self.supabase_url.strip()
        if not raw:
            return None
        host = urlparse(raw).hostname or ""
        if host.endswith(".supabase.co"):
            return host.split(".")[0]
        return None

    @property
    def is_database_configured(self) -> bool:
        db_url = self.database_url.strip()
        if not db_url:
            return False
        if "[YOUR-DATABASE-PASSWORD]" in db_url:
            return False
        return True

    @property
    def is_storage_configured(self) -> bool:
        return bool(self.supabase_url.strip() and self.supabase_service_role_key.strip())

    @property
    def is_ai_configured(self) -> bool:
        return bool(self.ai_provider.strip() and self.ai_api_key.strip() and self.ai_model.strip())

    @property
    def effective_embedding_provider(self) -> str:
        return self.embedding_provider.strip().lower()

    @property
    def effective_embedding_api_key(self) -> str:
        if self.embedding_api_key.strip():
            return self.embedding_api_key.strip()
        if (
            self.effective_embedding_provider
            and self.effective_embedding_provider == self.ai_provider.strip().lower()
        ):
            return self.ai_api_key.strip()
        return ""

    @property
    def embedding_dimensions_int(self) -> int:
        raw = self.embedding_dimensions.strip()
        if not raw:
            return 1536
        try:
            value = int(raw)
            return value if value > 0 else 1536
        except ValueError:
            return 1536

    @property
    def is_embedding_configured(self) -> bool:
        return bool(
            self.effective_embedding_provider
            and self.effective_embedding_api_key
            and self.embedding_model.strip()
        )


@lru_cache
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
