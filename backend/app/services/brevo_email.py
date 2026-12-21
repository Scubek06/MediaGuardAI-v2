"""Backend-only transactional email delivery (SMTP or Brevo HTTP API)."""

from __future__ import annotations

import asyncio
import logging
import smtplib
import ssl
from email.message import EmailMessage

import httpx

from app.core.config import Settings
from app.core.exceptions import ServiceUnavailableAppError

logger = logging.getLogger(__name__)


def _send_via_smtp(settings: Settings, email: str, otp: str, purpose: str) -> None:
    """Send verification/reset OTP over SMTP without logging credentials or code."""
    from_email = settings.smtp_from_email or settings.smtp_username
    msg = EmailMessage()
    msg["From"] = f"{settings.smtp_from_name} <{from_email}>"
    msg["To"] = email
    msg["Subject"] = f"Your MediaGuard AI {purpose} code"
    msg.set_content(
        f"Your {purpose} code is {otp}. "
        f"It expires in {settings.otp_expire_minutes} minutes."
    )
    password = settings.smtp_password.replace(" ", "")
    context = ssl.create_default_context()
    if settings.smtp_port == 465:
        with smtplib.SMTP_SSL(
            settings.smtp_host, settings.smtp_port, timeout=15, context=context
        ) as server:
            server.login(settings.smtp_username, password)
            server.send_message(msg)
    else:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as server:
            if settings.smtp_use_tls:
                server.starttls(context=context)
            server.login(settings.smtp_username, password)
            server.send_message(msg)


async def send_verification_otp(
    settings: Settings, email: str, otp: str, *, purpose: str = "verification"
) -> None:
    """Deliver an email verification code without logging credentials or code."""
    if settings.smtp_host and settings.smtp_username and settings.smtp_password:
        try:
            await asyncio.to_thread(_send_via_smtp, settings, email, otp, purpose)
            logger.info("SMTP %s email accepted", purpose)
            return
        except (smtplib.SMTPException, OSError) as exc:
            logger.warning("SMTP %s email failed (%s)", purpose, type(exc).__name__)
            raise ServiceUnavailableAppError(
                "Email verification is temporarily unavailable."
            ) from exc

    if not settings.brevo_api_key or not settings.brevo_sender_email:
        logger.warning("Brevo verification email unavailable: sender configuration missing")
        raise ServiceUnavailableAppError("Email verification is temporarily unavailable.")
    payload = {
        "sender": {"name": settings.brevo_sender_name, "email": settings.brevo_sender_email},
        "to": [{"email": email}],
        "subject": f"Your MediaGuard AI {purpose} code",
        "textContent": f"Your {purpose} code is {otp}. "
        f"It expires in {settings.otp_expire_minutes} minutes.",
    }
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(
                "https://api.brevo.com/v3/smtp/email",
                headers={"accept": "application/json", "api-key": settings.brevo_api_key},
                json=payload,
            )
            response.raise_for_status()
        logger.info("Brevo verification email accepted")
    except httpx.HTTPStatusError as exc:
        logger.warning("Brevo verification email rejected (HTTP %s)", exc.response.status_code)
        raise ServiceUnavailableAppError("Email verification is temporarily unavailable.") from exc
    except httpx.HTTPError as exc:
        logger.warning("Brevo verification email failed (%s)", type(exc).__name__)
        raise ServiceUnavailableAppError("Email verification is temporarily unavailable.") from exc
