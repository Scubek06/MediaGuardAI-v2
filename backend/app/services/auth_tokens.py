"""OTP and opaque refresh-session primitives."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.exceptions import UnauthorizedError
from app.models.entities import RefreshSession, User


def generate_otp() -> str:
    """Generate an unbiased six-digit OTP using the operating system CSPRNG."""
    return f"{secrets.randbelow(1_000_000):06d}"


def otp_digest(otp: str, pepper: str) -> str:
    """Keyed digest prevents a database-only attacker from brute-forcing six digits."""
    return hmac.new(pepper.encode("utf-8"), otp.encode("ascii"), hashlib.sha256).hexdigest()


def generate_refresh_token() -> str:
    return secrets.token_urlsafe(48)


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


async def issue_refresh_session(
    session: AsyncSession, user: User, settings: Settings
) -> tuple[RefreshSession, str]:
    raw = generate_refresh_token()
    row = RefreshSession(
        user_id=user.id,
        token_hash=token_digest(raw),
        expires_at=datetime.now(UTC) + timedelta(days=settings.refresh_token_expire_days),
    )
    session.add(row)
    await session.flush()
    return row, raw


async def rotate_refresh_session(
    session: AsyncSession, raw: str, settings: Settings
) -> tuple[User, RefreshSession, str]:
    digest = token_digest(raw)
    row = (
        await session.execute(
            select(RefreshSession).where(RefreshSession.token_hash == digest).with_for_update()
        )
    ).scalar_one_or_none()
    now = datetime.now(UTC)
    if row is None or row.revoked_at is not None or _as_utc(row.expires_at) <= now:
        raise UnauthorizedError("Invalid or expired refresh token.")
    user = (await session.execute(select(User).where(User.id == row.user_id))).scalar_one_or_none()
    if user is None or not user.is_active or user.email_verified_at is None:
        row.revoked_at = now
        raise UnauthorizedError("User account is not eligible to authenticate.")
    row.revoked_at = now
    replacement, replacement_raw = await issue_refresh_session(session, user, settings)
    return user, replacement, replacement_raw


async def revoke_refresh_session(session: AsyncSession, raw: str) -> None:
    row = (
        await session.execute(
            select(RefreshSession)
            .where(RefreshSession.token_hash == token_digest(raw))
            .with_for_update()
        )
    ).scalar_one_or_none()
    if row is not None and row.revoked_at is None:
        row.revoked_at = datetime.now(UTC)
