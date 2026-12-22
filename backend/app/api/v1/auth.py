"""Admin authentication endpoints (Option A: single-admin password/token -> signed session)."""

from fastapi import APIRouter, Depends, Request, status
from pydantic import BaseModel, Field

from app.core.auth import (
    check_login_rate_limit,
    clear_failed_logins,
    create_session_token,
    record_failed_login,
    require_admin,
    verify_admin_password,
)
from app.core.config import Settings, get_settings
from app.core.errors import AppError

router = APIRouter(prefix="/auth", tags=["Authentication"])


class AuthStatusResponse(BaseModel):
    auth_required: bool
    configured: bool


class LoginRequest(BaseModel):
    password: str = Field(..., min_length=1, max_length=500)


class LoginResponse(BaseModel):
    session_token: str
    expires_at: int
    role: str = "admin"


class LogoutResponse(BaseModel):
    ok: bool = True


class MeResponse(BaseModel):
    authenticated: bool
    role: str = "admin"


@router.get("/status", response_model=AuthStatusResponse, summary="Check whether admin login is required")
def auth_status(settings: Settings = Depends(get_settings)) -> AuthStatusResponse:
    return AuthStatusResponse(
        auth_required=settings.is_admin_auth_required,
        configured=settings.is_admin_auth_configured,
    )


@router.post("/login", response_model=LoginResponse, summary="Sign in with admin access password")
def login(
    payload: LoginRequest,
    request: Request,
    settings: Settings = Depends(get_settings),
) -> LoginResponse:
    if not settings.is_admin_auth_configured:
        raise AppError(
            message=(
                "Admin authentication is not configured yet. "
                "Set ADMIN_ACCESS_TOKEN on the backend server."
            ),
            code="ADMIN_AUTH_NOT_CONFIGURED",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    check_login_rate_limit(request)

    if not verify_admin_password(settings, payload.password):
        record_failed_login(request)
        raise AppError(
            message="Invalid access password.",
            code="INVALID_CREDENTIALS",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    clear_failed_logins(request)
    token, expires_at = create_session_token(settings)
    return LoginResponse(session_token=token, expires_at=expires_at)


@router.post("/logout", response_model=LogoutResponse, summary="Sign out (client clears session token)")
def logout() -> LogoutResponse:
    return LogoutResponse(ok=True)


@router.get(
    "/me",
    response_model=MeResponse,
    dependencies=[Depends(require_admin)],
    summary="Verify the active admin session token",
)
def me() -> MeResponse:
    return MeResponse(authenticated=True)
