"""Concrete httpx-based adapters for configurable hosted LLM and embedding APIs."""

import logging
from typing import Any

import httpx
from fastapi import status

from app.ai.base import EmbeddingProvider, LLMProvider, LLMResult
from app.core.errors import AppError

logger = logging.getLogger(__name__)


class OpenAICompatibleLLMProvider(LLMProvider):
    """Works with OpenAI, OpenRouter, Groq, Together, DeepSeek, LiteLLM, vLLM, or Ollama."""

    def __init__(
        self,
        *,
        provider_name: str,
        api_key: str,
        model_name: str,
        base_url: str,
    ) -> None:
        self.provider_name = provider_name
        self._api_key = api_key
        self.model_name = model_name
        self._base_url = base_url.rstrip("/")

    async def generate_answer(self, *, system_prompt: str, user_prompt: str) -> LLMResult:
        url = f"{self._base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.model_name,
            "temperature": 0.1,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        try:
            async with httpx.AsyncClient(timeout=60.0) as client:
                response = await client.post(url, headers=headers, json=payload)
        except httpx.HTTPError as exc:
            logger.exception("LLM request failed (%s): %s", self.provider_name, exc)
            raise AppError(
                message=f"Could not reach configured AI provider '{self.provider_name}'.",
                code="AI_PROVIDER_NETWORK_ERROR",
                status_code=status.HTTP_502_BAD_GATEWAY,
            ) from exc

        if response.status_code >= 400:
            logger.error(
                "LLM provider error [%s %s]: %s",
                self.provider_name,
                response.status_code,
                response.text[:400],
            )
            raise AppError(
                message=f"AI provider '{self.provider_name}' returned HTTP {response.status_code}.",
                code="AI_PROVIDER_ERROR",
                status_code=status.HTTP_502_BAD_GATEWAY,
            )

        data: dict[str, Any] = response.json()
        choices = data.get("choices") or []
        content = (choices[0].get("message", {}).get("content") if choices else None) or ""
        return LLMResult(text=content.strip(), provider=self.provider_name, model=self.model_name)


class OpenAICompatibleEmbeddingProvider(EmbeddingProvider):
    """Works with OpenAI and any OpenAI-compatible /embeddings endpoint."""

    def __init__(
        self,
        *,
        provider_name: str,
        api_key: str,
        model_name: str,
        base_url: str,
        dimensions: int,
    ) -> None:
        self.provider_name = provider_name
        self._api_key = api_key
        self.model_name = model_name
        self._base_url = base_url.rstrip("/")
        self.dimensions = dimensions

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        url = f"{self._base_url}/embeddings"
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        payload: dict[str, Any] = {"model": self.model_name, "input": texts}
        if self.dimensions > 0 and self.provider_name == "openai":
            payload["dimensions"] = self.dimensions

        try:
            async with httpx.AsyncClient(timeout=60.0) as client:
                response = await client.post(url, headers=headers, json=payload)
        except httpx.HTTPError as exc:
            logger.exception("Embedding request failed (%s): %s", self.provider_name, exc)
            raise AppError(
                message=f"Could not reach embedding provider '{self.provider_name}'.",
                code="EMBEDDING_PROVIDER_NETWORK_ERROR",
                status_code=status.HTTP_502_BAD_GATEWAY,
            ) from exc

        if response.status_code >= 400:
            logger.error(
                "Embedding provider error [%s %s]: %s",
                self.provider_name,
                response.status_code,
                response.text[:400],
            )
            raise AppError(
                message=f"Embedding provider '{self.provider_name}' returned HTTP {response.status_code}.",
                code="EMBEDDING_PROVIDER_ERROR",
                status_code=status.HTTP_502_BAD_GATEWAY,
            )

        data: dict[str, Any] = response.json()
        rows = sorted(data.get("data") or [], key=lambda r: r.get("index", 0))
        return [[float(x) for x in row["embedding"]] for row in rows]


class GeminiLLMProvider(LLMProvider):
    """Google Gemini REST API adapter."""

    def __init__(self, *, api_key: str, model_name: str, base_url: str | None = None) -> None:
        self.provider_name = "gemini"
        self._api_key = api_key
        self.model_name = model_name
        self._base_url = (base_url or "https://generativelanguage.googleapis.com/v1beta").rstrip("/")

    async def generate_answer(self, *, system_prompt: str, user_prompt: str) -> LLMResult:
        url = f"{self._base_url}/models/{self.model_name}:generateContent"
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {"temperature": 0.1},
        }
        try:
            async with httpx.AsyncClient(timeout=60.0) as client:
                response = await client.post(
                    url,
                    headers={"x-goog-api-key": self._api_key, "Content-Type": "application/json"},
                    json=payload,
                )
        except httpx.HTTPError as exc:
            logger.exception("Gemini LLM request failed: %s", exc)
            raise AppError(
                message="Could not reach configured Gemini API endpoint.",
                code="AI_PROVIDER_NETWORK_ERROR",
                status_code=status.HTTP_502_BAD_GATEWAY,
            ) from exc

        if response.status_code >= 400:
            logger.error("Gemini LLM error [%s]: %s", response.status_code, response.text[:400])
            raise AppError(
                message=f"Gemini API returned HTTP {response.status_code}.",
                code="AI_PROVIDER_ERROR",
                status_code=status.HTTP_502_BAD_GATEWAY,
            )

        data: dict[str, Any] = response.json()
        candidates = data.get("candidates") or []
        parts = (candidates[0].get("content", {}).get("parts") if candidates else None) or []
        text = "".join(p.get("text", "") for p in parts)
        return LLMResult(text=text.strip(), provider=self.provider_name, model=self.model_name)


class GeminiEmbeddingProvider(EmbeddingProvider):
    """Google Gemini text embedding adapter."""

    def __init__(
        self,
        *,
        api_key: str,
        model_name: str,
        dimensions: int,
        base_url: str | None = None,
    ) -> None:
        self.provider_name = "gemini"
        self._api_key = api_key
        self.model_name = model_name
        self.dimensions = dimensions
        self._base_url = (base_url or "https://generativelanguage.googleapis.com/v1beta").rstrip("/")

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        url = f"{self._base_url}/models/{self.model_name}:embedContent"
        async with httpx.AsyncClient(timeout=60.0) as client:
            for text in texts:
                payload: dict[str, Any] = {
                    "model": f"models/{self.model_name}",
                    "content": {"parts": [{"text": text}]},
                }
                if self.dimensions > 0:
                    payload["outputDimensionality"] = self.dimensions
                try:
                    response = await client.post(
                        url,
                        headers={"x-goog-api-key": self._api_key, "Content-Type": "application/json"},
                        json=payload,
                    )
                except httpx.HTTPError as exc:
                    logger.exception("Gemini embedding request failed: %s", exc)
                    raise AppError(
                        message="Could not reach Gemini embedding API.",
                        code="EMBEDDING_PROVIDER_NETWORK_ERROR",
                        status_code=status.HTTP_502_BAD_GATEWAY,
                    ) from exc

                if response.status_code >= 400:
                    logger.error(
                        "Gemini embedding error [%s]: %s",
                        response.status_code,
                        response.text[:400],
                    )
                    raise AppError(
                        message=f"Gemini embedding API returned HTTP {response.status_code}.",
                        code="EMBEDDING_PROVIDER_ERROR",
                        status_code=status.HTTP_502_BAD_GATEWAY,
                    )
                values = response.json().get("embedding", {}).get("values") or []
                vectors.append([float(v) for v in values])
        return vectors


class AnthropicLLMProvider(LLMProvider):
    """Anthropic Messages API adapter."""

    def __init__(self, *, api_key: str, model_name: str, base_url: str | None = None) -> None:
        self.provider_name = "anthropic"
        self._api_key = api_key
        self.model_name = model_name
        self._base_url = (base_url or "https://api.anthropic.com").rstrip("/")

    async def generate_answer(self, *, system_prompt: str, user_prompt: str) -> LLMResult:
        url = f"{self._base_url}/v1/messages"
        payload = {
            "model": self.model_name,
            "max_tokens": 1024,
            "temperature": 0.1,
            "system": system_prompt,
            "messages": [{"role": "user", "content": user_prompt}],
        }
        try:
            async with httpx.AsyncClient(timeout=60.0) as client:
                response = await client.post(
                    url,
                    headers={
                        "x-api-key": self._api_key,
                        "anthropic-version": "2023-06-01",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                )
        except httpx.HTTPError as exc:
            logger.exception("Anthropic LLM request failed: %s", exc)
            raise AppError(
                message="Could not reach configured Anthropic API endpoint.",
                code="AI_PROVIDER_NETWORK_ERROR",
                status_code=status.HTTP_502_BAD_GATEWAY,
            ) from exc

        if response.status_code >= 400:
            logger.error("Anthropic API error [%s]: %s", response.status_code, response.text[:400])
            raise AppError(
                message=f"Anthropic API returned HTTP {response.status_code}.",
                code="AI_PROVIDER_ERROR",
                status_code=status.HTTP_502_BAD_GATEWAY,
            )

        blocks = response.json().get("content") or []
        text = "".join(b.get("text", "") for b in blocks if b.get("type") == "text")
        return LLMResult(text=text.strip(), provider=self.provider_name, model=self.model_name)
