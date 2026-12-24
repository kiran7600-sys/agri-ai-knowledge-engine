"""Concrete httpx-based adapters for configurable hosted LLM and embedding APIs.

Uses a shared per-event-loop httpx.AsyncClient with HTTP keep-alive connection pooling,
stage-appropriate timeouts, and bounded single retry on transient 503/connection resets.
"""

import asyncio
import json
import logging
import random
import re
from typing import Any
import weakref

import httpx
from fastapi import status

from app.ai.base import EmbeddingProvider, LLMProvider, LLMResult
from app.core.errors import AppError

logger = logging.getLogger(__name__)

_DEFAULT_LLM_TIMEOUT = 30.0
_DEFAULT_EMBED_TIMEOUT = 15.0
_RETRYABLE_STATUS_CODES = {429, 503}

_http_clients: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, httpx.AsyncClient] = (
    weakref.WeakKeyDictionary()
)


def _build_timeout(read_seconds: float) -> httpx.Timeout:
    return httpx.Timeout(connect=5.0, read=read_seconds, write=10.0, pool=5.0)


def get_http_client() -> httpx.AsyncClient:
    """Return a shared keep-alive AsyncClient bound to the current running event loop."""
    loop = asyncio.get_running_loop()
    client = _http_clients.get(loop)
    if client is None or client.is_closed:
        client = httpx.AsyncClient(
            timeout=_build_timeout(_DEFAULT_LLM_TIMEOUT),
            limits=httpx.Limits(
                max_keepalive_connections=10,
                max_connections=20,
                keepalive_expiry=60.0,
            ),
        )
        _http_clients[loop] = client
    return client


async def close_http_client() -> None:
    """Close the keep-alive AsyncClient for the current event loop if present."""
    loop = asyncio.get_running_loop()
    client = _http_clients.pop(loop, None)
    if client is not None and not client.is_closed:
        await client.aclose()


async def _post_with_retry(
    *,
    url: str,
    headers: dict[str, str],
    json_payload: dict[str, Any],
    read_timeout: float,
    max_retries: int = 1,
    provider_label: str,
) -> httpx.Response:
    """POST using the shared keep-alive client with bounded retry on 503/429/disconnect."""
    client = get_http_client()
    timeout = _build_timeout(read_timeout)
    last_exc: Exception | None = None

    for attempt in range(max_retries + 1):
        try:
            response = await client.post(url, headers=headers, json=json_payload, timeout=timeout)
        except (httpx.RemoteProtocolError, httpx.ConnectError) as exc:
            last_exc = exc
            if attempt < max_retries:
                delay = 0.4 + random.uniform(0.0, 0.3)
                logger.warning(
                    "Transient connection error calling %s (%s); retrying in %.2fs",
                    provider_label,
                    type(exc).__name__,
                    delay,
                )
                await asyncio.sleep(delay)
                continue
            raise
        except httpx.HTTPError:
            raise

        if response.status_code in _RETRYABLE_STATUS_CODES and attempt < max_retries:
            delay = 0.6 + random.uniform(0.0, 0.4)
            logger.warning(
                "%s returned HTTP %s; retrying once in %.2fs",
                provider_label,
                response.status_code,
                delay,
            )
            await asyncio.sleep(delay)
            continue

        return response

    if last_exc is not None:
        raise last_exc
    raise RuntimeError("Unexpected retry loop exit")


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

    async def generate_answer(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        timeout_seconds: float | None = None,
        max_output_tokens: int | None = None,
        json_mode: bool = False,
    ) -> LLMResult:
        url = f"{self._base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        payload: dict[str, Any] = {
            "model": self.model_name,
            "temperature": 0.1,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        if max_output_tokens is not None:
            payload["max_tokens"] = max_output_tokens
        if json_mode and self.provider_name == "openai":
            payload["response_format"] = {"type": "json_object"}
        try:
            response = await _post_with_retry(
                url=url,
                headers=headers,
                json_payload=payload,
                read_timeout=timeout_seconds or _DEFAULT_LLM_TIMEOUT,
                provider_label=self.provider_name,
            )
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
            response = await _post_with_retry(
                url=url,
                headers=headers,
                json_payload=payload,
                read_timeout=_DEFAULT_EMBED_TIMEOUT,
                provider_label=f"{self.provider_name}-embeddings",
            )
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

    async def generate_answer(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        timeout_seconds: float | None = None,
        max_output_tokens: int | None = None,
        json_mode: bool = False,
    ) -> LLMResult:
        url = f"{self._base_url}/models/{self.model_name}:generateContent"
        generation_config: dict[str, Any] = {"temperature": 0.1}
        if max_output_tokens is not None:
            generation_config["maxOutputTokens"] = max_output_tokens
        if json_mode:
            generation_config["responseMimeType"] = "application/json"
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": generation_config,
        }
        try:
            response = await _post_with_retry(
                url=url,
                headers={"x-goog-api-key": self._api_key, "Content-Type": "application/json"},
                json_payload=payload,
                read_timeout=timeout_seconds or _DEFAULT_LLM_TIMEOUT,
                provider_label="gemini",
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


_GEMINI_BATCH_EMBED_SIZE = 100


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

    def _build_embed_request(self, text: str) -> dict[str, Any]:
        req: dict[str, Any] = {
            "model": f"models/{self.model_name}",
            "content": {"parts": [{"text": text}]},
        }
        if self.dimensions > 0:
            req["outputDimensionality"] = self.dimensions
        return req

    def _raise_for_embedding_error(self, response: httpx.Response) -> None:
        if response.status_code == 429:
            raw_body = response.text
            logger.warning("Gemini embedding rate limit [429]: %s", raw_body[:1000])
            user_msg = self._format_429_message(raw_body)
            raise AppError(
                message=user_msg,
                code="EMBEDDING_RATE_LIMITED",
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            )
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

    @staticmethod
    def _format_429_message(raw_body: str) -> str:
        """Distinguish Gemini daily free-tier quota exhaustion from 100-RPM per-minute throttling."""
        raw_msg = ""
        quota_ids: list[str] = []
        quota_val = ""
        try:
            err_obj = (json.loads(raw_body) or {}).get("error") or {}
            raw_msg = str(err_obj.get("message") or "")
            for detail in err_obj.get("details") or []:
                for v in detail.get("violations") or []:
                    if v.get("quotaId"):
                        quota_ids.append(str(v["quotaId"]))
                    if not quota_val and v.get("quotaValue"):
                        quota_val = str(v["quotaValue"])
        except Exception:
            raw_msg = raw_body[:400]

        combined = f"{raw_msg} {' '.join(quota_ids)}".lower()
        retry_match = re.search(r"retry in ([0-9a-z]+?)(?:\.\d+)?s\b", raw_msg, re.IGNORECASE)
        retry_hint = f" Retry in {retry_match.group(1)}s." if retry_match else ""

        if "perday" in combined or "per day" in combined:
            limit_text = f" ({quota_val}/day)" if quota_val else ""
            return (
                f"Gemini free-tier daily embedding quota{limit_text} exceeded.{retry_hint} "
                "Existing embeddings are preserved and Auto/Hybrid search will still use keyword search "
                "for remaining chapters until the daily quota resets (midnight Pacific Time / 1:30 PM IST)."
            )
        return (
            f"Gemini embedding per-minute rate limit reached (HTTP 429).{retry_hint} "
            "Free-tier keys allow ~100 embeddings/minute; wait ~60 seconds and try again."
        )

    async def _embed_single(self, text: str) -> list[float]:
        url = f"{self._base_url}/models/{self.model_name}:embedContent"
        headers = {"x-goog-api-key": self._api_key, "Content-Type": "application/json"}
        try:
            response = await _post_with_retry(
                url=url,
                headers=headers,
                json_payload=self._build_embed_request(text),
                read_timeout=_DEFAULT_EMBED_TIMEOUT,
                provider_label="gemini-embeddings",
            )
        except httpx.HTTPError as exc:
            logger.exception("Gemini embedding request failed: %s", exc)
            raise AppError(
                message="Could not reach Gemini embedding API.",
                code="EMBEDDING_PROVIDER_NETWORK_ERROR",
                status_code=status.HTTP_502_BAD_GATEWAY,
            ) from exc

        self._raise_for_embedding_error(response)
        values = response.json().get("embedding", {}).get("values") or []
        return [float(v) for v in values]

    async def _embed_batch(self, batch_texts: list[str]) -> list[list[float]]:
        url = f"{self._base_url}/models/{self.model_name}:batchEmbedContents"
        headers = {"x-goog-api-key": self._api_key, "Content-Type": "application/json"}
        payload = {"requests": [self._build_embed_request(t) for t in batch_texts]}
        try:
            response = await _post_with_retry(
                url=url,
                headers=headers,
                json_payload=payload,
                read_timeout=max(_DEFAULT_EMBED_TIMEOUT, 30.0),
                max_retries=2,
                provider_label="gemini-batch-embeddings",
            )
        except httpx.HTTPError as exc:
            logger.exception("Gemini batch embedding request failed: %s", exc)
            raise AppError(
                message="Could not reach Gemini embedding API.",
                code="EMBEDDING_PROVIDER_NETWORK_ERROR",
                status_code=status.HTTP_502_BAD_GATEWAY,
            ) from exc

        self._raise_for_embedding_error(response)
        entries = response.json().get("embeddings") or []
        return [[float(v) for v in (item.get("values") or [])] for item in entries]

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        if len(texts) == 1:
            return [await self._embed_single(texts[0])]

        vectors: list[list[float]] = []
        for idx in range(0, len(texts), _GEMINI_BATCH_EMBED_SIZE):
            batch = texts[idx : idx + _GEMINI_BATCH_EMBED_SIZE]
            vectors.extend(await self._embed_batch(batch))
            if idx + _GEMINI_BATCH_EMBED_SIZE < len(texts):
                await asyncio.sleep(0.25)
        return vectors


class AnthropicLLMProvider(LLMProvider):
    """Anthropic Messages API adapter."""

    def __init__(self, *, api_key: str, model_name: str, base_url: str | None = None) -> None:
        self.provider_name = "anthropic"
        self._api_key = api_key
        self.model_name = model_name
        self._base_url = (base_url or "https://api.anthropic.com").rstrip("/")

    async def generate_answer(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        timeout_seconds: float | None = None,
        max_output_tokens: int | None = None,
        json_mode: bool = False,
    ) -> LLMResult:
        del json_mode  # Anthropic relies on system prompt JSON instruction
        url = f"{self._base_url}/v1/messages"
        payload = {
            "model": self.model_name,
            "max_tokens": max_output_tokens or 2048,
            "temperature": 0.1,
            "system": system_prompt,
            "messages": [{"role": "user", "content": user_prompt}],
        }
        try:
            response = await _post_with_retry(
                url=url,
                headers={
                    "x-api-key": self._api_key,
                    "anthropic-version": "2023-06-01",
                    "Content-Type": "application/json",
                },
                json_payload=payload,
                read_timeout=timeout_seconds or _DEFAULT_LLM_TIMEOUT,
                provider_label="anthropic",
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
