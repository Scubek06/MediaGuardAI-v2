"""Authentication and user session endpoints (FR-M6-07, NFR-S-01)."""

from __future__ import annotations

import hmac
from datetime import UTC, datetime, timedelta
from typing import cast

from fastapi import APIRouter, BackgroundTasks, Depends, Request, status
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_app_settings
from app.core.config import Settings
from app.core.exceptions import ForbiddenError, UnauthorizedError, ValidationAppError
from app.core.security import (
    create_token,
    get_current_user,
    hash_password,
    record_audit_log,
    verify_password,
)
from app.db.session import get_db_session
from app.models.entities import RefreshSession, User
from app.schemas.auth import (
    EmailVerificationResponse,
    LoginRequest,
    LogoutResponse,
    ProfileEdit,
    RefreshRequest,
    RegisterRequest,
    RegistrationResponse,
    ResendOtpRequest,
    ResetPassword,
    TokenResponse,
    UserResponse,
    VerifyEmailRequest,
)
from app.schemas.contracts import UserRole
from app.services.auth_tokens import (
    generate_otp,
    issue_refresh_session,
    otp_digest,
    revoke_refresh_session,
    rotate_refresh_session,
)
from app.services.brevo_email import send_verification_otp

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _to_user_response(user: User) -> UserResponse:
    return UserResponse(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=cast(UserRole, user.role),
        is_active=user.is_active,
        created_at=user.created_at,
    )


def _issue_tokens(
    user: User, settings: Settings, refresh_session: RefreshSession, refresh_token: str
) -> TokenResponse:
    access = create_token(
        user_id=user.id,
        email=user.email,
        role=user.role,
        token_type="access",
        settings=settings,
        expires_delta=timedelta(minutes=settings.access_token_expire_minutes),
        session_id=refresh_session.id,
    )
    return TokenResponse(
        access_token=access,
        refresh_token=refresh_token,
        expires_in_seconds=settings.access_token_expire_minutes * 60,
        user=_to_user_response(user),
    )


@router.post(
    "/register",
    response_model=RegistrationResponse,
    response_model_exclude_none=True,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Register a new platform user",
)
async def register_user(
    payload: RegisterRequest,
    request: Request,
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
) -> RegistrationResponse:
    """Create an unverified producer account and send an email OTP; no tokens are issued."""
    email_normalized = payload.email.strip().lower()
    existing = await session.execute(select(User).where(User.email == email_normalized))
    if existing.scalar_one_or_none() is not None:
        raise ValidationAppError("An account with this email already exists.")

    now = datetime.now(UTC)
    otp = generate_otp()
    user = User(
        email=email_normalized,
        hashed_password=hash_password(payload.password),
        full_name=payload.full_name.strip(),
        role=payload.role,
        is_active=True,
        otp_hash=otp_digest(otp, settings.jwt_secret_key),
        otp_expires_at=now + timedelta(minutes=settings.otp_expire_minutes),
        otp_resend_after=now + timedelta(seconds=settings.otp_resend_cooldown_seconds),
        otp_attempts=0,
    )
    session.add(user)
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise ValidationAppError("An account with this email already exists.") from exc
    await record_audit_log(
        session,
        action="user.registered",
        resource_type="user",
        resource_id=user.id,
        user_id=user.id,
        details={"role": user.role},
        request=request,
    )
    mail_configured = bool(
        settings.brevo_api_key
        or (settings.smtp_host and settings.smtp_username and settings.smtp_password)
    )
    use_dev_preview = (
        settings.dev_otp_preview
        and settings.app_env == "development"
        and not mail_configured
    )
    if not use_dev_preview:
        await send_verification_otp(settings, user.email, otp)
    await session.commit()
    if use_dev_preview:
        return RegistrationResponse(
            message=(
                "Local offline mode: email delivery is disabled. "
                "Use the verification code below."
            ),
            email=user.email,
            dev_otp=otp,
        )
    return RegistrationResponse(message="Verification code sent.", email=user.email)


@router.post("/verify-email", response_model=EmailVerificationResponse)
async def verify_email(
    payload: VerifyEmailRequest,
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
) -> EmailVerificationResponse:
    user = (
        await session.execute(
            select(User).where(User.email == payload.email.strip().lower()).with_for_update()
        )
    ).scalar_one_or_none()
    if user is None or user.email_verified_at is not None or user.otp_hash is None:
        raise UnauthorizedError("Invalid or expired verification code.")
    now = datetime.now(UTC)
    expires = user.otp_expires_at
    if (
        expires is None
        or (expires.replace(tzinfo=UTC) if expires.tzinfo is None else expires) <= now
    ):
        user.otp_hash = None
        await session.commit()
        raise UnauthorizedError("Invalid or expired verification code.")
    if user.otp_attempts >= settings.otp_max_attempts:
        raise UnauthorizedError("Invalid or expired verification code.")
    if not hmac.compare_digest(user.otp_hash, otp_digest(payload.otp, settings.jwt_secret_key)):
        user.otp_attempts += 1
        await session.commit()
        raise UnauthorizedError("Invalid or expired verification code.")
    user.email_verified_at = now
    user.otp_hash = None
    user.otp_expires_at = None
    user.otp_resend_after = None
    await session.commit()
    return EmailVerificationResponse(
        message="Email verified. You can now sign in.", email=user.email
    )


@router.post(
    "/resend-verification",
    response_model=RegistrationResponse,
    response_model_exclude_none=True,
)
async def resend_verification(
    payload: ResendOtpRequest,
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
) -> RegistrationResponse:
    user = (
        await session.execute(
            select(User).where(User.email == payload.email.strip().lower()).with_for_update()
        )
    ).scalar_one_or_none()
    if user is None or user.email_verified_at is not None:
        raise ValidationAppError("Verification request cannot be processed at this time.")
    if user.otp_attempts >= settings.otp_max_attempts:
        raise ValidationAppError("Verification request cannot be processed at this time.")
    now = datetime.now(UTC)
    cooldown = user.otp_resend_after
    if (
        cooldown is not None
        and (cooldown.replace(tzinfo=UTC) if cooldown.tzinfo is None else cooldown) > now
    ):
        raise ValidationAppError("Verification request cannot be processed at this time.")
    window = user.otp_resend_window_started_at
    if window is None or (
        now - (window.replace(tzinfo=UTC) if window.tzinfo is None else window)
    ) >= timedelta(hours=1):
        user.otp_resend_count = 0
        user.otp_resend_window_started_at = now
    if user.otp_resend_count >= settings.otp_resends_per_hour:
        raise ValidationAppError("Verification request cannot be processed at this time.")
    otp = generate_otp()
    user.otp_hash = otp_digest(otp, settings.jwt_secret_key)
    user.otp_expires_at = now + timedelta(minutes=settings.otp_expire_minutes)
    user.otp_resend_after = now + timedelta(seconds=settings.otp_resend_cooldown_seconds)
    user.otp_resend_count += 1
    mail_configured = bool(
        settings.brevo_api_key
        or (settings.smtp_host and settings.smtp_username and settings.smtp_password)
    )
    use_dev_preview = (
        settings.dev_otp_preview
        and settings.app_env == "development"
        and not mail_configured
    )
    if not use_dev_preview:
        await send_verification_otp(settings, user.email, otp)
    await session.commit()
    if use_dev_preview:
        return RegistrationResponse(
            message=(
                "Local offline mode: email delivery is disabled. "
                "Use the verification code below."
            ),
            email=user.email,
            dev_otp=otp,
        )
    return RegistrationResponse(message="Verification code sent.", email=user.email)


@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Authenticate with email and password",
)
async def login(
    payload: LoginRequest,
    request: Request,
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
) -> TokenResponse:
    """Validate credentials and issue JWT access and refresh tokens."""
    email_normalized = payload.email.strip().lower()
    res = await session.execute(select(User).where(User.email == email_normalized))
    user = res.scalar_one_or_none()
    if user is None or not verify_password(payload.password, user.hashed_password):
        raise UnauthorizedError("Invalid email or password.")
    if not user.is_active:
        raise ForbiddenError("User account is disabled.")

    await record_audit_log(
        session,
        action="user.login",
        resource_type="user",
        resource_id=user.id,
        user_id=user.id,
        request=request,
    )
    await session.commit()
    if user.email_verified_at is None:
        raise UnauthorizedError("Email verification is required before signing in.")
    refresh_session, raw = await issue_refresh_session(session, user, settings)
    await session.commit()
    return _issue_tokens(user, settings, refresh_session, raw)


@router.post(
    "/refresh",
    response_model=TokenResponse,
    summary="Exchange a refresh token for a fresh token pair",
)
async def refresh_tokens(
    payload: RefreshRequest,
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
) -> TokenResponse:
    """Validate refresh token and issue updated access/refresh tokens."""
    user, replacement, raw = await rotate_refresh_session(session, payload.refresh_token, settings)
    await session.commit()
    return _issue_tokens(user, settings, replacement, raw)


@router.post("/logout", response_model=LogoutResponse)
async def logout(
    payload: RefreshRequest,
    session: AsyncSession = Depends(get_db_session),
) -> LogoutResponse:
    await revoke_refresh_session(session, payload.refresh_token)
    await session.commit()
    return LogoutResponse()


@router.get(
    "/me",
    response_model=UserResponse,
    summary="Return the currently authenticated user profile",
)
async def get_me(current_user: User = Depends(get_current_user)) -> UserResponse:
    """Return authenticated user details."""
    return _to_user_response(current_user)


@router.patch("/me")
async def edit_profile(
    payload: ProfileEdit,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> UserResponse:
    if len(payload.full_name.strip()) < 2:
        raise ValidationAppError("Enter a name with at least two characters.")
    user.full_name = payload.full_name.strip()
    await record_audit_log(session, action="profile.updated", resource_type="user", user_id=user.id)
    await session.commit()
    return _to_user_response(user)


async def deliver_reset(settings: Settings, email: str, code: str) -> None:
    from app.core.exceptions import ServiceUnavailableAppError

    try:
        await send_verification_otp(settings, email, code, purpose="password reset")
    except ServiceUnavailableAppError:
        # Delivery failures are logged by the mail service. Keep account existence private.
        return


@router.post("/forgot-password")
async def forgot_password(
    payload: ResendOtpRequest,
    background: BackgroundTasks,
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, str]:
    result = {"message": "If eligible, you will receive a password reset code."}
    user = await session.scalar(
        select(User)
        .where(
            User.email == payload.email.lower(),
            User.email_verified_at.is_not(None),
            User.is_active.is_(True),
        )
        .with_for_update()
    )
    now = datetime.now(UTC)
    if not user or (user.otp_resend_after and user.otp_resend_after.replace(tzinfo=UTC) > now):
        return result
    if not user.otp_resend_window_started_at or user.otp_resend_window_started_at.replace(
        tzinfo=UTC
    ) <= now - timedelta(hours=1):
        user.otp_resend_window_started_at = now
        user.otp_resend_count = 0
    if user.otp_resend_count >= settings.otp_resends_per_hour:
        return result
    code = generate_otp()
    user.otp_hash = otp_digest(f"reset:{user.id}:{code}", settings.jwt_secret_key)
    user.otp_expires_at = now + timedelta(minutes=settings.otp_expire_minutes)
    user.otp_attempts = 0
    user.otp_resend_count += 1
    user.otp_resend_after = now + timedelta(seconds=settings.otp_resend_cooldown_seconds)
    await session.commit()
    background.add_task(deliver_reset, settings, user.email, code)
    return result


@router.post("/reset-password")
async def reset_password(
    payload: ResetPassword,
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, str]:
    invalid = ValidationAppError("Invalid or expired reset code.")
    now = datetime.now(UTC)
    user = await session.scalar(
        select(User)
        .where(
            User.email == payload.email.lower(),
            User.email_verified_at.is_not(None),
            User.is_active.is_(True),
            User.otp_expires_at > now,
            User.otp_attempts < settings.otp_max_attempts,
        )
        .with_for_update()
    )
    if not user or not user.otp_hash or not payload.otp.isascii():
        raise invalid
    if not hmac.compare_digest(
        user.otp_hash, otp_digest(f"reset:{user.id}:{payload.otp}", settings.jwt_secret_key)
    ):
        await session.execute(
            update(User)
            .where(User.id == user.id, User.otp_hash == user.otp_hash)
            .values(otp_attempts=User.otp_attempts + 1)
        )
        await session.commit()
        raise invalid
    changed = await session.scalar(
        update(User)
        .where(
            User.id == user.id,
            User.otp_hash == user.otp_hash,
            User.otp_attempts < settings.otp_max_attempts,
        )
        .values(hashed_password=hash_password(payload.password), otp_hash=None, otp_expires_at=None)
        .returning(User.id)
    )
    if not changed:
        raise invalid
    await session.execute(
        update(RefreshSession)
        .where(RefreshSession.user_id == user.id, RefreshSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    await record_audit_log(session, action="password.reset", resource_type="user", user_id=user.id)
    await session.commit()
    return {"message": "Password updated. Sign in again."}
