import logging
from typing import Any

import httpx
from fastapi import status

from app.core.config import Settings
from app.core.errors import AppError

logger = logging.getLogger(__name__)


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

    async def upload_immutable_object(
        self,
        object_path: str,
        content: bytes,
        content_type: str,
    ) -> None:
        """Upload an original document without overwriting any existing object."""
        self._ensure_configured()
        url = f"{self._base_url}/storage/v1/object/{self._bucket}/{object_path}"
        headers = self._auth_headers(
            {
                "Content-Type": content_type,
                "x-upsert": "false",
            }
        )

        try:
            async with httpx.AsyncClient(timeout=60.0) as client:
                response = await client.post(url, content=content, headers=headers)
        except httpx.HTTPError as exc:
            logger.exception("Supabase Storage upload network error: %s", exc)
            raise AppError(
                message="Failed to reach Supabase Storage during upload.",
                code="STORAGE_NETWORK_ERROR",
                status_code=status.HTTP_502_BAD_GATEWAY,
            ) from exc

        if response.status_code not in (200, 201):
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

    async def delete_object(self, object_path: str) -> None:
        """Remove an object (used only for rollback when a DB insert fails)."""
        self._ensure_configured()
        url = f"{self._base_url}/storage/v1/object/{self._bucket}"
        headers = self._auth_headers({"Content-Type": "application/json"})

        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.request(
                "DELETE",
                url,
                headers=headers,
                json={"prefixes": [object_path]},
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

        try:
            async with httpx.AsyncClient(timeout=120.0) as client:
                response = await client.get(url, headers=headers)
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

    async def create_signed_download_url(
        self,
        object_path: str,
        expires_in_seconds: int = 300,
    ) -> str:
        """Create a short-lived signed download URL for an original document."""
        self._ensure_configured()
        url = f"{self._base_url}/storage/v1/object/sign/{self._bucket}/{object_path}"
        headers = self._auth_headers({"Content-Type": "application/json"})

        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                response = await client.post(
                    url,
                    headers=headers,
                    json={"expiresIn": expires_in_seconds},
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
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.get(url, headers=self._auth_headers())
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
