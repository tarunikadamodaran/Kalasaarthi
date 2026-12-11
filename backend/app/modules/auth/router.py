"""Authentication REST routes."""

from fastapi import APIRouter, HTTPException, Request, Response, status

from app.core.security import (
    CSRF_COOKIE_NAME,
    REFRESH_COOKIE_NAME,
    clear_auth_cookies,
    generate_csrf_token,
    set_auth_cookies,
)
from app.models import User
from app.modules.auth.dependencies import (
    AppSettings,
    CurrentUser,
    DbSession,
    RedisClient,
    verify_csrf_for_request,
)
from app.modules.auth.schemas import (
    AuthSessionResponse,
    AuthUserOut,
    BuyerLoginRequest,
    BuyerRegisterRequest,
    OtpDispatchResponse,
    OtpRequestPayload,
    OtpVerifyPayload,
)
from app.modules.auth.service import (
    login_with_email,
    register_buyer,
    request_phone_otp,
    revoke_refresh_session,
    rotate_refresh_session,
    verify_phone_otp,
)
from app.modules.notifications.sms import get_sms_provider

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _to_user_out(user: User) -> AuthUserOut:
    return AuthUserOut(
        id=user.id,
        role=user.role,
        email=user.email,
        phone=user.phone,
        full_name=user.full_name,
        preferred_language=user.preferred_language,
        consent_given_at=user.consent_given_at,
    )


@router.get("/csrf")
async def get_csrf_token(
    response: Response,
    settings: AppSettings,
) -> dict[str, str]:
    """Issue a fresh CSRF token cookie and return its value."""
    token = generate_csrf_token(settings)
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=token,
        max_age=settings.refresh_token_expire_days * 86400,
        httponly=False,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )
    return {"csrf_token": token}


@router.post("/register", response_model=AuthSessionResponse, status_code=status.HTTP_201_CREATED)
async def register(
    payload: BuyerRegisterRequest,
    request: Request,
    response: Response,
    db: DbSession,
    redis: RedisClient,
    settings: AppSettings,
) -> AuthSessionResponse:
    """Register a buyer account with email and password."""
    user, access_token, raw_refresh, csrf_token = await register_buyer(
        db,
        redis,
        email=str(payload.email),
        password=payload.password,
        full_name=payload.full_name,
        preferred_language=payload.preferred_language,
        accepted_terms=payload.accepted_terms,
        ip_address=_client_ip(request),
        user_agent=request.headers.get("User-Agent"),
        settings=settings,
    )
    set_auth_cookies(
        response=response,
        access_token=access_token,
        refresh_token=raw_refresh,
        csrf_token=csrf_token,
        settings=settings,
    )
    return AuthSessionResponse(
        user=_to_user_out(user),
        access_token=access_token,
        csrf_token=csrf_token,
    )


@router.post("/login", response_model=AuthSessionResponse)
async def login(
    payload: BuyerLoginRequest,
    request: Request,
    response: Response,
    db: DbSession,
    redis: RedisClient,
    settings: AppSettings,
) -> AuthSessionResponse:
    """Authenticate buyer or admin with email and password."""
    user, access_token, raw_refresh, csrf_token = await login_with_email(
        db,
        redis,
        email=str(payload.email),
        password=payload.password,
        ip_address=_client_ip(request),
        user_agent=request.headers.get("User-Agent"),
        settings=settings,
    )
    set_auth_cookies(
        response=response,
        access_token=access_token,
        refresh_token=raw_refresh,
        csrf_token=csrf_token,
        settings=settings,
    )
    return AuthSessionResponse(
        user=_to_user_out(user),
        access_token=access_token,
        csrf_token=csrf_token,
    )


@router.post("/otp/request", response_model=OtpDispatchResponse)
async def otp_request(
    payload: OtpRequestPayload,
    request: Request,
    redis: RedisClient,
    settings: AppSettings,
) -> OtpDispatchResponse:
    """Send a 6-digit login OTP to an artisan's phone number."""
    sms_provider = get_sms_provider(settings)
    ttl = await request_phone_otp(
        redis,
        sms_provider,
        phone=payload.phone,
        preferred_language=payload.preferred_language,
        ip_address=_client_ip(request),
        settings=settings,
    )
    return OtpDispatchResponse(sent=True, expires_in_seconds=ttl)


@router.post("/otp/verify", response_model=AuthSessionResponse)
async def otp_verify(
    payload: OtpVerifyPayload,
    request: Request,
    response: Response,
    db: DbSession,
    redis: RedisClient,
    settings: AppSettings,
) -> AuthSessionResponse:
    """Verify artisan phone OTP and establish authenticated session."""
    user, access_token, raw_refresh, csrf_token = await verify_phone_otp(
        db,
        redis,
        phone=payload.phone,
        code=payload.code,
        full_name=payload.full_name,
        preferred_language=payload.preferred_language,
        accepted_terms=payload.accepted_terms,
        ip_address=_client_ip(request),
        user_agent=request.headers.get("User-Agent"),
        settings=settings,
    )
    set_auth_cookies(
        response=response,
        access_token=access_token,
        refresh_token=raw_refresh,
        csrf_token=csrf_token,
        settings=settings,
    )
    return AuthSessionResponse(
        user=_to_user_out(user),
        access_token=access_token,
        csrf_token=csrf_token,
    )


@router.post("/refresh", response_model=AuthSessionResponse)
async def refresh(
    request: Request,
    response: Response,
    db: DbSession,
    settings: AppSettings,
) -> AuthSessionResponse:
    """Rotate refresh token cookie with CSRF enforcement and reuse detection."""
    verify_csrf_for_request(request, settings)
    raw_refresh = request.cookies.get(REFRESH_COOKIE_NAME)
    if not raw_refresh:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing refresh token",
        )
    try:
        user, access_token, new_refresh, csrf_token = await rotate_refresh_session(
            db,
            raw_refresh_token=raw_refresh,
            ip_address=_client_ip(request),
            user_agent=request.headers.get("User-Agent"),
            settings=settings,
        )
    except HTTPException:
        clear_auth_cookies(response, settings)
        raise

    set_auth_cookies(
        response=response,
        access_token=access_token,
        refresh_token=new_refresh,
        csrf_token=csrf_token,
        settings=settings,
    )
    return AuthSessionResponse(
        user=_to_user_out(user),
        access_token=access_token,
        csrf_token=csrf_token,
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    request: Request,
    response: Response,
    db: DbSession,
    settings: AppSettings,
) -> None:
    """Revoke refresh token family and clear authentication cookies."""
    if REFRESH_COOKIE_NAME in request.cookies:
        verify_csrf_for_request(request, settings)
        await revoke_refresh_session(db, raw_refresh_token=request.cookies.get(REFRESH_COOKIE_NAME))
    clear_auth_cookies(response, settings)


@router.get("/me", response_model=AuthUserOut)
async def auth_me(current_user: CurrentUser) -> AuthUserOut:
    """Return currently authenticated user profile."""
    return _to_user_out(current_user)
