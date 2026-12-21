"""Authentication (Argon2id + JWT), 4-role RBAC, project isolation, and audit logging."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pwdlib import PasswordHash
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_app_settings
from app.core.config import Settings
from app.core.exceptions import ForbiddenError, NotFoundError, UnauthorizedError
from app.db.session import get_db_session
from app.models.entities import AuditLog, Project, RefreshSession, User
from app.schemas.contracts import UserRole

_PASSWORD_HASHER = PasswordHash.recommended()
_BEARER_SCHEME = HTTPBearer(auto_error=False)


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _PASSWORD_HASHER.hash(plain_password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plaintext password against a stored Argon2id hash."""
    try:
        return _PASSWORD_HASHER.verify(plain_password, hashed_password)
    except Exception:
        return False


def create_token(
    *,
    user_id: str,
    email: str,
    role: str,
    token_type: str,
    settings: Settings,
    expires_delta: timedelta,
    session_id: str | None = None,
) -> str:
    """Create a signed JWT access or refresh token."""
    now = datetime.now(UTC)
    payload: dict[str, Any] = {
        "sub": user_id,
        "email": email,
        "role": role,
        "type": token_type,
        "iat": int(now.timestamp()),
        "exp": int((now + expires_delta).timestamp()),
    }
    if session_id is not None:
        payload["sid"] = session_id
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def decode_token(
    token: str, settings: Settings, *, expected_type: str = "access"
) -> dict[str, Any]:
    """Decode and validate a JWT token."""
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
        )
    except jwt.PyJWTError as exc:
        raise UnauthorizedError("Invalid or expired authentication token.") from exc

    if payload.get("type") != expected_type or not payload.get("sub"):
        raise UnauthorizedError("Invalid token type.")
    return dict(payload)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_BEARER_SCHEME),
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
) -> User:
    """Resolve and verify the currently authenticated active user."""
    if credentials is None or not credentials.credentials:
        raise UnauthorizedError("Authentication credentials were not provided.")

    payload = decode_token(credentials.credentials, settings, expected_type="access")
    user_id = str(payload["sub"])
    session_id = payload.get("sid")
    if not session_id:
        raise UnauthorizedError("Invalid or revoked authentication session.")
    auth_session = (
        await session.execute(
            select(RefreshSession).where(
                RefreshSession.id == str(session_id),
                RefreshSession.user_id == user_id,
                RefreshSession.revoked_at.is_(None),
                RefreshSession.expires_at > datetime.now(UTC),
            )
        )
    ).scalar_one_or_none()
    if auth_session is None:
        raise UnauthorizedError("Invalid or revoked authentication session.")
    result = await session.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if user is None or not user.is_active or user.email_verified_at is None:
        raise UnauthorizedError("User account not found or inactive.")
    return user


def require_roles(*allowed_roles: UserRole) -> Any:
    """FastAPI dependency factory enforcing 4-role RBAC (SRS Sec 2.3)."""

    async def _role_guard(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role == "admin":
            return current_user
        if current_user.role not in allowed_roles:
            raise ForbiddenError(
                f"Role '{current_user.role}' is not permitted to perform this action.",
                details={"required_roles": list(allowed_roles)},
            )
        return current_user

    return _role_guard


async def verify_project_access(
    project_id: str,
    current_user: User,
    session: AsyncSession,
) -> Project:
    """Enforce project existence and ownership isolation (admins bypass ownership)."""
    result = await session.execute(select(Project).where(Project.id == project_id))
    project = result.scalar_one_or_none()
    if project is None:
        raise NotFoundError(f"Project '{project_id}' not found.")
    if current_user.role != "admin" and project.owner_id != current_user.id:
        raise ForbiddenError(
            "You do not have access to this project.",
            details={"project_id": project_id},
        )
    return project


async def record_audit_log(
    session: AsyncSession,
    *,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    user_id: str | None = None,
    project_id: str | None = None,
    details: dict[str, Any] | None = None,
    request: Request | None = None,
) -> AuditLog:
    """Append an immutable audit log entry inside the active DB session."""
    ip_address = request.client.host if request and request.client else None
    entry = AuditLog(
        user_id=user_id,
        project_id=project_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        details=details or {},
        ip_address=ip_address,
    )
    session.add(entry)
    return entry
