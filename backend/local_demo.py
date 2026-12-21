"""Start a loopback-only, offline demo in a private local workspace."""

import asyncio
import os
import secrets
from datetime import UTC, datetime
from pathlib import Path

HOME = Path(__file__).resolve().parent / ".local-demo"
EMAIL = "reviewer@example.com"
ADMIN = "approval@example.com"


async def prepare():
    from sqlalchemy import select

    from app.core.security import hash_password
    from app.db.session import DatabaseManager
    from app.models.entities import User

    db = DatabaseManager(os.environ["DATABASE_URL"])
    await db.init_models()
    async with db.session_factory() as session:
        if not await session.scalar(select(User).where(User.email == EMAIL)):
            password = secrets.token_urlsafe(20)
            session.add(
                User(
                    email=EMAIL,
                    full_name="Sample Reviewer",
                    role="producer",
                    hashed_password=hash_password(password),
                    email_verified_at=datetime.now(UTC),
                )
            )
            (HOME / "password.txt").write_text(password, encoding="utf8")
            await session.commit()
        if not await session.scalar(select(User).where(User.email == ADMIN)):
            password = secrets.token_urlsafe(20)
            session.add(
                User(
                    email=ADMIN,
                    full_name="Sample Approver",
                    role="admin",
                    hashed_password=hash_password(password),
                    email_verified_at=datetime.now(UTC),
                )
            )
            (HOME / "approver.txt").write_text(password, encoding="utf8")
            await session.commit()
    await db.dispose()


if __name__ == "__main__":
    import uvicorn

    HOME.mkdir(mode=0o700, exist_ok=True)
    os.environ.update(
        APP_ENV="development",
        JWT_SECRET_KEY=secrets.token_urlsafe(48),
        DATABASE_URL="sqlite+aiosqlite:///" + (HOME / "demo.db").as_posix(),
        SYNC_DATABASE_URL="sqlite+pysqlite:///" + (HOME / "demo.db").as_posix(),
        STORAGE_ROOT=str(HOME / "storage"),
        DEGRADED_MODE="true",
        HF_HUB_OFFLINE="1",
        OLLAMA_BASE_URL="http://127.0.0.1:11434",
        BREVO_API_KEY="",
        DEV_OTP_PREVIEW="true",
        YOUTUBE_API_KEY="",
        CORS_ORIGINS="http://127.0.0.1:5173,http://localhost:5173",
        PROVIDER_CONFIG_PATH=str(HOME.parent / "config/providers.yaml"),
    )
    asyncio.run(prepare())
    uvicorn.run("app.main:app", host="127.0.0.1", port=8000)
