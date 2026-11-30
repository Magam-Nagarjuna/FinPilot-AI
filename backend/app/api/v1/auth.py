"""Authentication and user profile REST endpoints with HttpOnly refresh cookie support."""

from typing import Literal, cast
from urllib.parse import urlparse

from fastapi import APIRouter, Body, Depends, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.exceptions import AppException
from app.core.security import decode_access_token, get_current_active_user, rate_limit_auth
from app.models.user import User
from app.schemas.user import (
    AuthResponse,
    ChangePasswordRequest,
    LoginRequest,
    LogoutRequest,
    MessageResponse,
    RefreshTokenRequest,
    TokenPairResponse,
    UserCreate,
    UserRead,
    UserUpdate,
)
from app.services import auth_service

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _set_refresh_cookie(response: Response, refresh_token: str) -> None:
    samesite = cast(Literal["lax", "strict", "none"], settings.REFRESH_COOKIE_SAMESITE.lower())
    secure = settings.REFRESH_COOKIE_SECURE
    response.set_cookie(
        key=settings.REFRESH_COOKIE_NAME,
        value=refresh_token,
        max_age=settings.REFRESH_TOKEN_EXPIRE_DAYS * 86400,
        httponly=True,
        secure=secure,
        samesite=samesite,
        path=settings.REFRESH_COOKIE_PATH,
    )


def _clear_refresh_cookie(response: Response) -> None:
    samesite = cast(Literal["lax", "strict", "none"], settings.REFRESH_COOKIE_SAMESITE.lower())
    secure = settings.REFRESH_COOKIE_SECURE
    response.delete_cookie(
        key=settings.REFRESH_COOKIE_NAME,
        path=settings.REFRESH_COOKIE_PATH,
        httponly=True,
        secure=secure,
        samesite=samesite,
    )


def _allowed_csrf_origins(request: Request) -> set[str]:
    allowed = {origin.rstrip("/") for origin in settings.CORS_ORIGINS if origin.strip()}
    if request.url.scheme and request.url.netloc:
        allowed.add(f"{request.url.scheme}://{request.url.netloc}")
    return allowed


def _enforce_cookie_csrf(request: Request, *, used_cookie: bool) -> None:
    """Validate Origin/Referer and Fetch Metadata for cookie-authenticated auth routes."""
    allowed = _allowed_csrf_origins(request)
    origin = (request.headers.get("origin") or "").strip().rstrip("/")
    if origin:
        if origin not in allowed:
            raise AppException(
                message="Request origin is not authorized for session authentication.",
                status_code=status.HTTP_403_FORBIDDEN,
                error_code="csrf_origin_rejected",
            )
        return

    referer = (request.headers.get("referer") or "").strip()
    if referer:
        parsed_ref = urlparse(referer)
        ref_origin = f"{parsed_ref.scheme}://{parsed_ref.netloc}".rstrip("/")
        if ref_origin not in allowed:
            raise AppException(
                message="Request referer is not authorized for session authentication.",
                status_code=status.HTTP_403_FORBIDDEN,
                error_code="csrf_origin_rejected",
            )
        return

    sec_fetch_site = (request.headers.get("sec-fetch-site") or "").strip().lower()
    if sec_fetch_site == "cross-site":
        raise AppException(
            message="Cross-site cookie authentication requests are not permitted.",
            status_code=status.HTTP_403_FORBIDDEN,
            error_code="csrf_rejected",
        )

    if used_cookie and settings.APP_ENV.lower() == "production":
        if not (request.headers.get("x-requested-with") or "").strip():
            raise AppException(
                message="Missing trusted origin or custom CSRF header for cookie authentication.",
                status_code=status.HTTP_403_FORBIDDEN,
                error_code="csrf_header_required",
            )


@router.post(
    "/register",
    response_model=AuthResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new user account",
    dependencies=[Depends(rate_limit_auth("register"))],
)
async def register(
    payload: UserCreate,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> AuthResponse:
    """Register a standard user account and issue access and refresh tokens."""
    auth_res = await auth_service.register_user(db, payload)
    _set_refresh_cookie(response, auth_res.refresh_token)
    return auth_res


@router.post(
    "/login",
    response_model=AuthResponse,
    status_code=status.HTTP_200_OK,
    summary="Authenticate with email and password",
    dependencies=[Depends(rate_limit_auth("login"))],
)
async def login(
    payload: LoginRequest,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> AuthResponse:
    """Authenticate an active user and issue JWT access and refresh tokens."""
    auth_res = await auth_service.authenticate_user(db, payload)
    _set_refresh_cookie(response, auth_res.refresh_token)
    return auth_res


@router.post(
    "/refresh",
    response_model=TokenPairResponse,
    status_code=status.HTTP_200_OK,
    summary="Rotate refresh token and issue new access token",
    dependencies=[Depends(rate_limit_auth("refresh"))],
)
async def refresh(
    request: Request,
    response: Response,
    payload: RefreshTokenRequest | None = Body(default=None),
    db: AsyncSession = Depends(get_db),
) -> TokenPairResponse:
    """Atomically rotate a refresh token supplied in JSON body or HttpOnly cookie."""
    body_token = payload.refresh_token if payload and payload.refresh_token else None
    cookie_token = request.cookies.get(settings.REFRESH_COOKIE_NAME)
    raw_token = body_token or cookie_token
    _enforce_cookie_csrf(request, used_cookie=(body_token is None and cookie_token is not None))
    if not raw_token:
        _clear_refresh_cookie(response)
        raise AppException(
            message="Refresh token was not provided.",
            status_code=status.HTTP_401_UNAUTHORIZED,
            error_code="invalid_refresh_token",
        )

    try:
        rotated = await auth_service.rotate_refresh_token(db, raw_token)
    except AppException:
        _clear_refresh_cookie(response)
        raise

    _set_refresh_cookie(response, rotated.refresh_token)
    return rotated


@router.post(
    "/logout",
    response_model=MessageResponse,
    status_code=status.HTTP_200_OK,
    summary="Logout and revoke refresh session",
)
async def logout(
    request: Request,
    response: Response,
    payload: LogoutRequest | None = Body(default=None),
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    """Revoke the submitted refresh token (from body or HttpOnly cookie) and clear cookie."""
    body_token = payload.refresh_token if payload and payload.refresh_token else None
    cookie_token = request.cookies.get(settings.REFRESH_COOKIE_NAME)
    raw_token = body_token or cookie_token
    _enforce_cookie_csrf(request, used_cookie=(body_token is None and cookie_token is not None))
    if not raw_token:
        _clear_refresh_cookie(response)
        raise AppException(
            message="Refresh session not found for current user.",
            status_code=status.HTTP_401_UNAUTHORIZED,
            error_code="invalid_refresh_token",
        )

    access_token_jti: str | None = None
    access_token_exp: int | None = None
    auth_header = request.headers.get("authorization", "")
    if auth_header.lower().startswith("bearer "):
        raw_access = auth_header[7:].strip()
        if raw_access:
            decoded = decode_access_token(raw_access)
            jti_val = decoded.get("jti")
            exp_val = decoded.get("exp")
            access_token_jti = str(jti_val) if jti_val else None
            access_token_exp = int(exp_val) if exp_val is not None else None

    try:
        await auth_service.logout_user(
            db,
            current_user,
            raw_token,
            access_token_jti=access_token_jti,
            access_token_exp=access_token_exp,
        )
    finally:
        _clear_refresh_cookie(response)
    return MessageResponse(message="Logged out successfully.")


@router.get(
    "/me",
    response_model=UserRead,
    status_code=status.HTTP_200_OK,
    summary="Retrieve authenticated user profile",
)
async def get_me(
    current_user: User = Depends(get_current_active_user),
) -> UserRead:
    """Return profile details for the authenticated active user."""
    return UserRead.model_validate(current_user)


@router.patch(
    "/me",
    response_model=UserRead,
    status_code=status.HTTP_200_OK,
    summary="Update authenticated user profile",
)
async def update_me(
    payload: UserUpdate,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> UserRead:
    """Update allowed profile metadata for the authenticated active user."""
    return await auth_service.update_user_profile(db, current_user, payload)


@router.post(
    "/change-password",
    response_model=MessageResponse,
    status_code=status.HTTP_200_OK,
    summary="Change password and revoke active refresh sessions",
    dependencies=[Depends(rate_limit_auth("change_password"))],
)
async def change_password(
    payload: ChangePasswordRequest,
    response: Response,
    current_user: User = Depends(get_current_active_user),
    db: AsyncSession = Depends(get_db),
) -> MessageResponse:
    """Verify current password, update password hash, and revoke all refresh tokens."""
    await auth_service.change_user_password(db, current_user, payload)
    _clear_refresh_cookie(response)
    return MessageResponse(message="Password updated and active sessions revoked.")
