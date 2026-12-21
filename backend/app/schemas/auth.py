"""Authentication, user management, and admin request/response schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field

from app.schemas.contracts import UserRole


class RegisterRequest(BaseModel):
    """User registration request."""

    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=2, max_length=255)
    role: Literal["producer"] = "producer"


class VerifyEmailRequest(BaseModel):
    email: EmailStr
    otp: str = Field(pattern=r"^\d{6}$")


class ResendOtpRequest(BaseModel):
    email: EmailStr


class LoginRequest(BaseModel):
    """JSON credential login request."""

    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class RefreshRequest(BaseModel):
    """Refresh token exchange request."""

    refresh_token: str = Field(min_length=10)


class RegistrationResponse(BaseModel):
    message: str
    email: EmailStr
    dev_otp: str | None = None


class EmailVerificationResponse(BaseModel):
    message: str
    email: EmailStr


class LogoutResponse(BaseModel):
    message: str = "Signed out."


class UserResponse(BaseModel):
    """Public user profile payload (never includes password hash)."""

    id: str
    email: str
    full_name: str
    role: UserRole
    is_active: bool
    created_at: datetime


class TokenResponse(BaseModel):
    """JWT access + refresh token pair and user profile."""

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in_seconds: int
    user: UserResponse


class AdminUserUpdateRequest(BaseModel):
    """Admin user role or active-status update."""

    role: UserRole | None = None
    is_active: bool | None = None


class AdminProviderOverrideRequest(BaseModel):
    """Admin provider routing override payload (FR-G-11)."""

    disable_providers: list[str] = Field(default_factory=list)
    enable_providers: list[str] = Field(default_factory=list)
    force_provider: str | None = None
    clear_force: bool = False
    order: list[str] | None = None
    reset_circuits: bool = False


class ResetPassword(VerifyEmailRequest):
    password: str = Field(min_length=8, max_length=128)


class ProfileEdit(BaseModel):
    full_name: str = Field(min_length=2, max_length=255)
