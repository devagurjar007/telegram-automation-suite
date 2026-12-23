"""Authentication routes: password login, Control Bot magic token login, TOTP 2FA, logout, me."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    AuthContext,
    get_app_settings,
    get_auth_context,
    get_cipher,
    get_client_ip,
)
from app.config import Settings
from app.core.crypto import SecretCipher
from app.core.security import hash_token
from app.db.session import get_db
from app.schemas.auth import (
    AuthMeResponse,
    LoginRequest,
    MagicLoginRequest,
    TotpSetupResponse,
    TotpVerifyRequest,
)
from app.schemas.common import MessageResponse
from app.services.auth_service import AuthService, serialize_staff_user

router = APIRouter(prefix="/auth", tags=["auth"])


def _set_auth_cookies(response: Response, settings: Settings, session_token: str, csrf_token: str) -> None:
    response.set_cookie(
        key=settings.cookie_name,
        value=session_token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        max_age=settings.session_ttl_seconds,
        path="/",
    )
    response.set_cookie(
        key=settings.csrf_cookie_name,
        value=csrf_token,
        httponly=False,
        secure=settings.cookie_secure,
        samesite="lax",
        max_age=settings.session_ttl_seconds,
        path="/",
    )


def _clear_auth_cookies(response: Response, settings: Settings) -> None:
    response.delete_cookie(key=settings.cookie_name, path="/")
    response.delete_cookie(key=settings.csrf_cookie_name, path="/")


@router.post("/login", response_model=AuthMeResponse)
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
    cipher: SecretCipher = Depends(get_cipher),
) -> AuthMeResponse:
    ip = get_client_ip(request)
    limiter = request.app.state.rate_limiter
    redis_client = getattr(request.app.state, "redis", None)
    allowed, retry_after = await limiter.check(
        f"login:{ip}:{payload.email.lower()}",
        limit=settings.login_rate_limit_max,
        window_seconds=settings.login_rate_limit_window_seconds,
        redis_client=redis_client,
    )
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Too many login attempts. Retry in {retry_after} seconds.",
        )

    svc = AuthService(db, settings, cipher)
    user, raw_session, raw_csrf = await svc.login_password(
        email=payload.email,
        password=payload.password,
        totp_code=payload.totp_code,
        ip_address=ip,
        user_agent=request.headers.get("user-agent"),
    )
    _set_auth_cookies(response, settings, raw_session, raw_csrf)
    return AuthMeResponse(user=serialize_staff_user(user), csrf_token=raw_csrf)


@router.post("/magic", response_model=AuthMeResponse)
async def magic_login(
    payload: MagicLoginRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
    cipher: SecretCipher = Depends(get_cipher),
) -> AuthMeResponse:
    ip = get_client_ip(request)
    limiter = request.app.state.rate_limiter
    redis_client = getattr(request.app.state, "redis", None)
    allowed, retry_after = await limiter.check(
        f"magic:{ip}",
        limit=settings.login_rate_limit_max,
        window_seconds=settings.login_rate_limit_window_seconds,
        redis_client=redis_client,
    )
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Too many attempts. Retry in {retry_after} seconds.",
        )

    svc = AuthService(db, settings, cipher)
    user, raw_session, raw_csrf = await svc.consume_magic_link(
        raw_token=payload.token.strip(),
        ip_address=ip,
        user_agent=request.headers.get("user-agent"),
    )
    _set_auth_cookies(response, settings, raw_session, raw_csrf)
    return AuthMeResponse(user=serialize_staff_user(user), csrf_token=raw_csrf)


@router.post("/logout", response_model=MessageResponse)
async def logout(
    request: Request,
    response: Response,
    ctx: AuthContext = Depends(get_auth_context),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
    cipher: SecretCipher = Depends(get_cipher),
) -> MessageResponse:
    await AuthService(db, settings, cipher).revoke_session(
        ctx.session, ctx.user, get_client_ip(request)
    )
    _clear_auth_cookies(response, settings)
    return MessageResponse(message="Signed out")


@router.get("/me", response_model=AuthMeResponse)
async def me(
    request: Request,
    ctx: AuthContext = Depends(get_auth_context),
    settings: Settings = Depends(get_app_settings),
) -> AuthMeResponse:
    # Return the non-secret CSRF token cookie if present and matching; otherwise instruct frontend
    csrf_cookie = request.cookies.get(settings.csrf_cookie_name, "")
    valid_csrf = csrf_cookie if (csrf_cookie and hash_token(csrf_cookie) == ctx.session.csrf_token_hash) else ""
    return AuthMeResponse(user=serialize_staff_user(ctx.user), csrf_token=valid_csrf)


@router.post("/totp/setup", response_model=TotpSetupResponse)
async def totp_setup(
    ctx: AuthContext = Depends(get_auth_context),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
    cipher: SecretCipher = Depends(get_cipher),
) -> TotpSetupResponse:
    secret, uri = await AuthService(db, settings, cipher).begin_totp_setup(ctx.user)
    return TotpSetupResponse(secret=secret, otpauth_uri=uri)


@router.post("/totp/enable", response_model=MessageResponse)
async def totp_enable(
    payload: TotpVerifyRequest,
    request: Request,
    ctx: AuthContext = Depends(get_auth_context),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
    cipher: SecretCipher = Depends(get_cipher),
) -> MessageResponse:
    await AuthService(db, settings, cipher).enable_totp(
        ctx.user, payload.code, get_client_ip(request)
    )
    return MessageResponse(message="Two-factor authentication enabled")


@router.post("/totp/disable", response_model=MessageResponse)
async def totp_disable(
    payload: TotpVerifyRequest,
    request: Request,
    ctx: AuthContext = Depends(get_auth_context),
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
    cipher: SecretCipher = Depends(get_cipher),
) -> MessageResponse:
    await AuthService(db, settings, cipher).disable_totp(
        ctx.user, payload.code, get_client_ip(request)
    )
    return MessageResponse(message="Two-factor authentication disabled")
