import asyncio
import logging
import random
from typing import Any

import httpx
from fastapi import status

from app.ai.providers import get_http_client
from app.core.config import Settings
from app.core.errors import AppError

logger = logging.getLogger(__name__)

_UPLOAD_TIMEOUT = httpx.Timeout(connect=15.0, read=120.0, write=180.0, pool=15.0)
_INFO_TIMEOUT = httpx.Timeout(connect=10.0, read=15.0, write=10.0, pool=10.0)
_DOWNLOAD_TIMEOUT = httpx.Timeout(connect=15.0, read=120.0, write=30.0, pool=15.0)
_DEFAULT_TIMEOUT = httpx.Timeout(connect=10.0, read=25.0, write=15.0, pool=10.0)
_UPLOAD_MAX_RETRIES = 2


class SupabaseStorageClient:
    """Thin async REST client for Supabase Storage using server-side credentials only."""

    def __init__(self, settings: Settings) -> None:
        self._base_url = settings.supabase_url.strip().rstrip("/")
        self._service_key = settings.supabase_service_role_key.strip()
        self._bucket = settings.supabase_storage_bucket.strip()
        self._configured = settings.is_storage_configured

    @property
    def bucket(self) -> str:
        return self._bucket

    def _ensure_configured(self) -> None:
        if not self._configured:
            raise AppError(
                message=(
                    "Supabase Storage is not configured yet. Set SUPABASE_URL and "
                    "SUPABASE_SERVICE_ROLE_KEY in backend/.env and restart the backend."
                ),
                code="STORAGE_NOT_CONFIGURED",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

    def _auth_headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        headers = {
            "apikey": self._service_key,
        }
        # New opaque Supabase secret keys (sb_secret_...) must NOT be sent as Bearer JWTs.
        # Legacy service_role keys (eyJ...) require both apikey and Authorization: Bearer.
        if not self._service_key.startswith("sb_"):
            headers["Authorization"] = f"Bearer {self._service_key}"
        if extra:
            headers.update(extra)
        return headers

    async def _object_exists_with_size(
        self,
        object_path: str,
        *,
        expected_size: int,
    ) -> bool:
        """Check whether Supabase Storage already persisted this exact object (post-error reconciliation)."""
        url = f"{self._base_url}/storage/v1/object/info/authenticated/{self._bucket}/{object_path}"
        client = get_http_client()
        try:
            response = await client.get(url, headers=self._auth_headers(), timeout=_INFO_TIMEOUT)
        except httpx.HTTPError as exc:
            logger.warning("Storage object reconciliation check failed for %s: %s", object_path, exc)
            return False

        if response.status_code != 200:
            return False

        try:
            data: dict[str, Any] = response.json()
            stored_size = data.get("size")
            if stored_size is None:
                stored_size = (data.get("metadata") or {}).get("size")
            if stored_size is not None and int(stored_size) == expected_size:
                return True
        except (TypeError, ValueError, KeyError):
            return False
        return False

    async def upload_immutable_object(
        self,
        object_path: str,
        content: bytes,
        content_type: str,
    ) -> None:
        """Upload an original document immutably with timeout tuning, reconciliation, and bounded retry."""
        self._ensure_configured()
        url = f"{self._base_url}/storage/v1/object/{self._bucket}/{object_path}"
        headers = self._auth_headers(
            {
                "Content-Type": content_type,
                "x-upsert": "false",
            }
        )
        client = get_http_client()
        expected_size = len(content)
        last_exc: httpx.HTTPError | None = None

        for attempt in range(_UPLOAD_MAX_RETRIES + 1):
            try:
                response = await client.post(
                    url,
                    content=content,
                    headers=headers,
                    timeout=_UPLOAD_TIMEOUT,
                )
            except httpx.HTTPError as exc:
                last_exc = exc
                logger.warning(
                    "Supabase Storage upload error (attempt %d/%d, %s): %s",
                    attempt + 1,
                    _UPLOAD_MAX_RETRIES + 1,
                    type(exc).__name__,
                    exc,
                )
                # Reconcile before retrying: Supabase may have already saved the object even if
                # response headers dropped mid-flight (prevents false 502s and orphaned files).
                if await self._object_exists_with_size(object_path, expected_size=expected_size):
                    logger.info(
                        "Reconciled upload success for %s (%d bytes) after %s",
                        object_path,
                        expected_size,
                        type(exc).__name__,
                    )
                    return

                if attempt < _UPLOAD_MAX_RETRIES:
                    is_dns = "getaddrinfo" in str(exc).lower()
                    base_delay = 3.0 if is_dns else 1.0
                    delay = (base_delay * (attempt + 1)) + random.uniform(0.0, 0.5)
                    logger.info("Retrying Supabase Storage upload for %s in %.2fs", object_path, delay)
                    await asyncio.sleep(delay)
                    continue
                break

            if response.status_code in (200, 201):
                return

            # If a retry raced with an earlier attempt that succeeded server-side, verify size and accept.
            if attempt > 0 and response.status_code in (400, 409):
                if await self._object_exists_with_size(object_path, expected_size=expected_size):
                    logger.info(
                        "Reconciled upload conflict (%s) for %s (%d bytes) on retry %d",
                        response.status_code,
                        object_path,
                        expected_size,
                        attempt + 1,
                    )
                    return

            if response.status_code >= 500 and attempt < _UPLOAD_MAX_RETRIES:
                delay = (1.0 * (attempt + 1)) + random.uniform(0.0, 0.5)
                logger.warning(
                    "Supabase Storage returned HTTP %s (attempt %d/%d); retrying in %.2fs",
                    response.status_code,
                    attempt + 1,
                    _UPLOAD_MAX_RETRIES + 1,
                    delay,
                )
                await asyncio.sleep(delay)
                continue

            logger.error(
                "Supabase Storage upload failed [%s]: %s",
                response.status_code,
                response.text[:500],
            )
            raise AppError(
                message=(
                    f"Supabase Storage rejected the upload (HTTP {response.status_code}). "
                    "Verify the bucket exists and the server key is valid."
                ),
                code="STORAGE_UPLOAD_FAILED",
                status_code=status.HTTP_502_BAD_GATEWAY,
            )

        logger.error("Supabase Storage upload exhausted retries (%s): %s", type(last_exc).__name__, last_exc)
        if isinstance(last_exc, httpx.TimeoutException):
            user_message = (
                "Timed out while uploading the file to Supabase Storage. "
                "Please check your network speed and try again."
            )
        elif "getaddrinfo" in str(last_exc).lower():
            user_message = (
                "Lost internet/DNS connection to Supabase Storage during upload. "
                "Check your Wi-Fi/hotspot stability (or upload from the cloud-deployed backend) and try again."
            )
        else:
            user_message = (
                "Network connection dropped while uploading the file to Supabase Storage. "
                "Please try again."
            )
        raise AppError(
            message=user_message,
            code="STORAGE_NETWORK_ERROR",
            status_code=status.HTTP_502_BAD_GATEWAY,
        ) from last_exc

    async def delete_object(self, object_path: str) -> None:
        """Remove an object (used for rollback when a DB insert fails or explicit cleanup)."""
        self._ensure_configured()
        url = f"{self._base_url}/storage/v1/object/{self._bucket}"
        headers = self._auth_headers({"Content-Type": "application/json"})
        client = get_http_client()

        response = await client.request(
            "DELETE",
            url,
            headers=headers,
            json={"prefixes": [object_path]},
            timeout=_DEFAULT_TIMEOUT,
        )
        if response.status_code not in (200, 204):
            logger.error(
                "Rollback delete failed for %s [%s]: %s",
                object_path,
                response.status_code,
                response.text[:300],
            )

    async def download_object(self, object_path: str) -> bytes:
        """Download an immutable original document's raw bytes from private storage."""
        self._ensure_configured()
        url = f"{self._base_url}/storage/v1/object/authenticated/{self._bucket}/{object_path}"
        headers = self._auth_headers()
        client = get_http_client()

        try:
            response = await client.get(url, headers=headers, timeout=_DOWNLOAD_TIMEOUT)
        except httpx.HTTPError as exc:
            logger.exception("Supabase Storage download network error: %s", exc)
            raise AppError(
                message="Failed to reach Supabase Storage while downloading the document.",
                code="STORAGE_NETWORK_ERROR",
                status_code=status.HTTP_502_BAD_GATEWAY,
            ) from exc

        if response.status_code != 200:
            logger.error(
                "Supabase Storage download failed for %s [%s]: %s",
                object_path,
                response.status_code,
                response.text[:500],
            )
            raise AppError(
                message=(
                    f"Supabase Storage could not download the original document "
                    f"(HTTP {response.status_code})."
                ),
                code="STORAGE_DOWNLOAD_FAILED",
                status_code=status.HTTP_502_BAD_GATEWAY,
            )
        return response.content

    async def create_signed_upload_url(self, object_path: str) -> str:
        """Create a short-lived signed upload URL so browsers can upload directly to Supabase Storage."""
        self._ensure_configured()
        url = f"{self._base_url}/storage/v1/object/upload/sign/{self._bucket}/{object_path}"
        headers = self._auth_headers(
            {
                "Content-Type": "application/json",
                "x-upsert": "false",
            }
        )
        client = get_http_client()

        try:
            response = await client.post(url, headers=headers, json={}, timeout=_DEFAULT_TIMEOUT)
        except httpx.HTTPError as exc:
            logger.exception("Supabase Storage signed upload URL network error: %s", exc)
            raise AppError(
                message="Failed to reach Supabase Storage to prepare direct upload.",
                code="STORAGE_NETWORK_ERROR",
                status_code=status.HTTP_502_BAD_GATEWAY,
            ) from exc

        if response.status_code != 200:
            logger.error(
                "Supabase Storage upload sign failed [%s]: %s",
                response.status_code,
                response.text[:500],
            )
            raise AppError(
                message=f"Failed to create signed upload URL (HTTP {response.status_code}).",
                code="STORAGE_UPLOAD_SIGN_FAILED",
                status_code=status.HTTP_502_BAD_GATEWAY,
            )

        payload: dict[str, Any] = response.json()
        signed_path = payload.get("url") or payload.get("signedURL") or payload.get("signedUrl")
        if not signed_path:
            raise AppError(
                message="Supabase Storage did not return a signed upload URL.",
                code="STORAGE_SIGN_INVALID_RESPONSE",
                status_code=status.HTTP_502_BAD_GATEWAY,
            )

        if signed_path.startswith("http"):
            return signed_path
        if signed_path.startswith("/storage/v1"):
            return f"{self._base_url}{signed_path}"
        if not signed_path.startswith("/"):
            signed_path = f"/{signed_path}"
        return f"{self._base_url}/storage/v1{signed_path}"

    async def create_signed_download_url(
        self,
        object_path: str,
        expires_in_seconds: int = 300,
    ) -> str:
        """Create a short-lived signed download URL for an original document."""
        self._ensure_configured()
        url = f"{self._base_url}/storage/v1/object/sign/{self._bucket}/{object_path}"
        headers = self._auth_headers({"Content-Type": "application/json"})
        client = get_http_client()

        try:
            response = await client.post(
                url,
                headers=headers,
                json={"expiresIn": expires_in_seconds},
                timeout=_DEFAULT_TIMEOUT,
            )
        except httpx.HTTPError as exc:
            logger.exception("Supabase Storage signed URL network error: %s", exc)
            raise AppError(
                message="Failed to reach Supabase Storage to create download URL.",
                code="STORAGE_NETWORK_ERROR",
                status_code=status.HTTP_502_BAD_GATEWAY,
            ) from exc

        if response.status_code != 200:
            logger.error(
                "Supabase Storage sign failed [%s]: %s",
                response.status_code,
                response.text[:500],
            )
            raise AppError(
                message=f"Failed to generate signed download URL (HTTP {response.status_code}).",
                code="STORAGE_SIGN_FAILED",
                status_code=status.HTTP_502_BAD_GATEWAY,
            )

        payload: dict[str, Any] = response.json()
        signed_path = payload.get("signedURL") or payload.get("signedUrl")
        if not signed_path:
            raise AppError(
                message="Supabase Storage did not return a signed URL.",
                code="STORAGE_SIGN_INVALID_RESPONSE",
                status_code=status.HTTP_502_BAD_GATEWAY,
            )

        if signed_path.startswith("http"):
            return signed_path
        if signed_path.startswith("/storage/v1"):
            return f"{self._base_url}{signed_path}"
        return f"{self._base_url}/storage/v1{signed_path}"

    async def check_connectivity(self) -> tuple[bool, str]:
        """Verify Supabase Storage access and bucket existence."""
        if not self._configured:
            return (
                False,
                "SUPABASE_URL or SUPABASE_SERVICE_ROLE_KEY is not configured in backend/.env.",
            )
        if self._service_key.startswith("sb_publishable_"):
            return (
                False,
                "SUPABASE_SERVICE_ROLE_KEY is set to a publishable key (sb_publishable_...). "
                "Replace it with your secret key (sb_secret_...) or legacy service_role JWT.",
            )

        url = f"{self._base_url}/storage/v1/bucket/{self._bucket}"
        client = get_http_client()
        try:
            response = await client.get(url, headers=self._auth_headers(), timeout=_INFO_TIMEOUT)
        except httpx.HTTPError as exc:
            logger.warning("Storage connectivity check failed: %s", exc)
            return False, f"Network error reaching Supabase Storage: {type(exc).__name__}."

        if response.status_code == 200:
            return True, f"Connected (bucket '{self._bucket}' exists)."
        if response.status_code == 404:
            return (
                False,
                f"Authenticated, but bucket '{self._bucket}' does not exist (run 0002_storage_bucket.sql).",
            )
        if response.status_code in (401, 403):
            return False, "Authentication failed — check SUPABASE_SERVICE_ROLE_KEY."
        return False, f"Unexpected Storage response (HTTP {response.status_code})."
