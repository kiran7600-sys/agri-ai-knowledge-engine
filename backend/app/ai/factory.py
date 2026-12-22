"""Factory building configured LLM and embedding providers purely from environment settings."""

from fastapi import status

from app.ai.base import EmbeddingProvider, LLMProvider
from app.ai.providers import (
    AnthropicLLMProvider,
    GeminiEmbeddingProvider,
    GeminiLLMProvider,
    OpenAICompatibleEmbeddingProvider,
    OpenAICompatibleLLMProvider,
)
from app.core.config import Settings
from app.core.errors import AppError

SCHEMA_VECTOR_DIMENSIONS = 1536


def create_llm_provider(settings: Settings) -> LLMProvider:
    if not settings.is_ai_configured:
        raise AppError(
            message=(
                "No hosted LLM provider is configured. Set AI_PROVIDER, AI_API_KEY, and "
                "AI_MODEL in backend/.env and restart the backend."
            ),
            code="AI_NOT_CONFIGURED",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    provider = settings.ai_provider.strip().lower()
    api_key = settings.ai_api_key.strip()
    model = settings.ai_model.strip()
    base_url = settings.ai_base_url.strip()

    if provider == "openai":
        return OpenAICompatibleLLMProvider(
            provider_name="openai",
            api_key=api_key,
            model_name=model,
            base_url=base_url or "https://api.openai.com/v1",
        )
    if provider == "openai_compatible":
        if not base_url:
            raise AppError(
                message="AI_BASE_URL is required when AI_PROVIDER=openai_compatible.",
                code="AI_CONFIG_INVALID",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        return OpenAICompatibleLLMProvider(
            provider_name="openai_compatible",
            api_key=api_key,
            model_name=model,
            base_url=base_url,
        )
    if provider == "gemini":
        return GeminiLLMProvider(api_key=api_key, model_name=model, base_url=base_url or None)
    if provider == "anthropic":
        return AnthropicLLMProvider(api_key=api_key, model_name=model, base_url=base_url or None)

    raise AppError(
        message=(
            f"Unsupported AI_PROVIDER '{provider}'. Supported values: "
            "openai, openai_compatible, gemini, anthropic."
        ),
        code="UNSUPPORTED_AI_PROVIDER",
        status_code=status.HTTP_400_BAD_REQUEST,
    )


def create_embedding_provider(settings: Settings) -> EmbeddingProvider:
    if not settings.is_embedding_configured:
        raise AppError(
            message=(
                "No embedding provider is configured. Set EMBEDDING_PROVIDER, "
                "EMBEDDING_API_KEY, and EMBEDDING_MODEL in backend/.env and restart the backend."
            ),
            code="EMBEDDING_NOT_CONFIGURED",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    provider = settings.effective_embedding_provider
    api_key = settings.effective_embedding_api_key
    model = settings.embedding_model.strip()
    base_url = settings.ai_base_url.strip()
    dimensions = settings.embedding_dimensions_int

    if provider == "openai":
        return OpenAICompatibleEmbeddingProvider(
            provider_name="openai",
            api_key=api_key,
            model_name=model,
            base_url=base_url or "https://api.openai.com/v1",
            dimensions=dimensions,
        )
    if provider == "openai_compatible":
        if not base_url:
            raise AppError(
                message="AI_BASE_URL is required when EMBEDDING_PROVIDER=openai_compatible.",
                code="EMBEDDING_CONFIG_INVALID",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        return OpenAICompatibleEmbeddingProvider(
            provider_name="openai_compatible",
            api_key=api_key,
            model_name=model,
            base_url=base_url,
            dimensions=dimensions,
        )
    if provider == "gemini":
        return GeminiEmbeddingProvider(
            api_key=api_key,
            model_name=model,
            dimensions=dimensions,
            base_url=base_url or None,
        )

    raise AppError(
        message=(
            f"Unsupported EMBEDDING_PROVIDER '{provider}'. Supported values: "
            "openai, openai_compatible, gemini."
        ),
        code="UNSUPPORTED_EMBEDDING_PROVIDER",
        status_code=status.HTTP_400_BAD_REQUEST,
    )
