"""Abstract interfaces for provider-agnostic LLM and embedding services."""

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(slots=True)
class LLMResult:
    """Normalized answer returned by any configured hosted LLM provider."""

    text: str
    provider: str
    model: str


class LLMProvider(ABC):
    """Contract for hosted LLM providers (OpenAI-compatible, Gemini, Anthropic, etc.)."""

    provider_name: str
    model_name: str

    @abstractmethod
    async def generate_answer(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        timeout_seconds: float | None = None,
        max_output_tokens: int | None = None,
        json_mode: bool = False,
    ) -> LLMResult:
        """Generate a grounded text response."""


class EmbeddingProvider(ABC):
    """Contract for hosted text embedding providers."""

    provider_name: str
    model_name: str
    dimensions: int

    @abstractmethod
    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Return one embedding vector per input string."""
