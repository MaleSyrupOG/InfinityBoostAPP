"""ASGI entry point mounted only by local/compose.yaml, outside the backend image."""
from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy import select

from app.config import get_settings
from app.database import engine, async_session
from app.main import app
from app.models import User, UserRole
from app.redis import redis_client
from app.services.auth import create_access_token, create_refresh_token

ORIGIN = "http://127.0.0.1:13000"
settings = get_settings()
if (
    (engine.url.host, engine.url.database, engine.url.username) != ("db", "ib_local", "ib_app")
    or settings.frontend_url != ORIGIN or settings.discord_bot_token or settings.discord_client_secret
    or settings.bot_webhook_url != "http://bot:8080"
):
    raise RuntimeError("Local profiles require the isolated Compose project")

PROFILES = {role.value: f"90000000000000000{i}" for i, role in enumerate(UserRole, 1)}


@app.post("/local/session/{profile}", include_in_schema=False)
async def local_session(profile: str, request: Request):
    if request.headers.get("origin") != ORIGIN or request.headers.get("x-local-demo") != "1":
        raise HTTPException(403, "Local browser required")
    subject = PROFILES.get(profile)
    if not subject:
        raise HTTPException(404, "Unknown profile")
    async with async_session() as db:
        user = await db.scalar(select(User).where(User.discord_id == subject))
        if not user or user.is_banned or profile not in user.roles:
            raise HTTPException(403, "Demo profile disabled")
    # These synthetic IDs do not belong to a real guild. Skip live role refresh.
    await redis_client.setex(f"role_sync:{subject}", settings.refresh_token_expire_days * 86400, "1")
    return JSONResponse({
        "access_token": create_access_token({"sub": subject}),
        "refresh_token": await create_refresh_token(subject),
    }, headers={"Cache-Control": "no-store"})
