"""Single-admin authentication (Option A) using signed expiring HMAC-SHA256 session tokens.

No database table or external auth dependency required:
- Raw ADMIN_ACCESS_TOKEN is verified server-side only (constant-time hmac.compare_digest).
- Browser stores only the short-lived signed session token (never the raw password/token).
- Rotating ADMIN_ACCESS_TOKEN automatically invalidates all existing session tokens.
- In production (APP_ENV=production), leaving ADMIN_ACCESS_TOKEN blank fails closed (HTTP 503).
"""

import base64
from collections import defaultdict, deque
import hashlib
import hmac
import json
import threading
import time

from fastapi import Depends, Request, status

from app.core.config import Settings, get_settings
from app.core.errors import AppError

_TOKEN_PREFIX = "agri_sess."
_MAX_FAILED_ATTEMPTS = 10
_RATE_WINDOW_SECONDS = 300.0

_rate_lock = threading.Lock()
_failed_attempts: dict[str, deque[float]] = defaultdict(deque)


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(raw: str) -> bytes:
    padding = "=" * ((4 - len(raw) % 4) % 4)
    return base64.urlsafe_b64decode(raw + padding)


def _signing_key(admin_secret: str) -> bytes:
    return hashlib.sha256(f"agri-ai-session:{admin_secret}".encode("utf-8")).digest()


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
    if forwarded:
        return forwarded
    return request.client.host if request.client else "unknown"


def check_login_rate_limit(request: Request) -> None:
    """Reject repeated failed login attempts from the same IP within a sliding window."""
    ip = _client_ip(request)
    now = time.monotonic()
    with _rate_lock:
        bucket = _failed_attempts[ip]
        while bucket and (now - bucket[0]) > _RATE_WINDOW_SECONDS:
            bucket.popleft()
        if len(bucket) >= _MAX_FAILED_ATTEMPTS:
            raise AppError(
                message="Too many failed sign-in attempts. Please wait 5 minutes and try again.",
                code="RATE_LIMITED",
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            )


def record_failed_login(request: Request) -> None:
    ip = _client_ip(request)
    now = time.monotonic()
    with _rate_lock:
        _failed_attempts[ip].append(now)


def clear_failed_logins(request: Request) -> None:
    ip = _client_ip(request)
    with _rate_lock:
        _failed_attempts.pop(ip, None)


def verify_admin_password(settings: Settings, candidate: str) -> bool:
    expected = settings.admin_access_token.strip()
    if not expected:
        return False
    return hmac.compare_digest(candidate.encode("utf-8"), expected.encode("utf-8"))


def create_session_token(settings: Settings) -> tuple[str, int]:
    """Mint a signed expiring session token; returns (token, expires_at_unix)."""
    secret = settings.admin_access_token.strip()
    ttl_hours = max(1, min(int(settings.admin_session_ttl_hours), 720))
    now = int(time.time())
    exp = now + ttl_hours * 3600
    payload_bytes = json.dumps(
        {"sub": "admin", "iat": now, "exp": exp},
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    payload_b64 = _b64url_encode(payload_bytes)
    sig = hmac.new(_signing_key(secret), payload_b64.encode("ascii"), hashlib.sha256).digest()
    token = f"{_TOKEN_PREFIX}{payload_b64}.{_b64url_encode(sig)}"
    return token, exp


def verify_session_token(settings: Settings, token: str) -> bool:
    """Verify either a signed session token or (for CLI/scripts) the raw admin token."""
    secret = settings.admin_access_token.strip()
    if not secret or not token:
        return False

    # Allow direct API key usage for server-to-server scripts/curl
    if not token.startswith(_TOKEN_PREFIX):
        return hmac.compare_digest(token.encode("utf-8"), secret.encode("utf-8"))

    body = token[len(_TOKEN_PREFIX) :]
    parts = body.split(".")
    if len(parts) != 2:
        return False
    payload_b64, sig_b64 = parts

    expected_sig = hmac.new(
        _signing_key(secret),
        payload_b64.encode("ascii"),
        hashlib.sha256,
    ).digest()
    try:
        actual_sig = _b64url_decode(sig_b64)
    except Exception:
        return False

    if not hmac.compare_digest(actual_sig, expected_sig):
        return False

    try:
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except Exception:
        return False

    exp = payload.get("exp")
    return (
        isinstance(payload, dict)
        and payload.get("sub") == "admin"
        and isinstance(exp, int)
        and exp > int(time.time())
    )


def _extract_bearer_token(request: Request) -> str:
    auth_header = request.headers.get("Authorization", "").strip()
    if auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip()
    alt_header = request.headers.get("X-Admin-Token", "").strip()
    return alt_header


def require_admin(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> None:
    """FastAPI dependency enforcing single-admin authentication on protected routes."""
    if not settings.is_admin_auth_configured:
        if settings.is_production:
            raise AppError(
                message=(
                    "Admin authentication is not configured on this production deployment. "
                    "Set ADMIN_ACCESS_TOKEN on the backend host."
                ),
                code="ADMIN_AUTH_NOT_CONFIGURED",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        # Local development convenience when ADMIN_ACCESS_TOKEN is unset
        return

    token = _extract_bearer_token(request)
    if not token or not verify_session_token(settings, token):
        raise AppError(
            message="Authentication required. Please sign in to access Agri AI Knowledge Engine.",
            code="UNAUTHORIZED",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
