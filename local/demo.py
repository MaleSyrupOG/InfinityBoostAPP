"""ASGI entry point mounted only by local/compose.yaml, outside the backend image."""
from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy import select

from app.config import get_settings
from app.database import engine, async_session
from app.main import app
from app.models import User
from app.models.user import compute_primary_role
from demo_profiles import PROFILES
from app.redis import redis_client
from app.services import raid_runs
from app.services.auth import create_access_token, create_refresh_token

ORIGIN = "http://127.0.0.1:13000"
settings = get_settings()
if (
    (engine.url.host, engine.url.database, engine.url.username) != ("db", "ib_local", "ib_app")
    or settings.frontend_url != ORIGIN or settings.discord_bot_token or settings.discord_client_secret
    or settings.bot_webhook_url != "http://bot:8080"
):
    raise RuntimeError("Local profiles require the isolated Compose project")


def _demo_account(profile: str, request: Request) -> tuple:
    if request.headers.get("origin") != ORIGIN or request.headers.get("x-local-demo") != "1":
        raise HTTPException(403, "Local browser required")
    if profile not in PROFILES:
        raise HTTPException(404, "Unknown profile")
    return PROFILES[profile]


@app.post("/local/server-admin/{profile}", include_in_schema=False)
async def local_server_admin(profile: str, admin: bool, request: Request):
    """The Discord server says who is an admin, and here there is none: this account gets the role, or loses it, as when the
    website follows the server."""
    subject, _, _ = _demo_account(profile, request)
    async with async_session.begin() as db:
        user = await db.scalar(select(User).where(User.discord_id == subject).with_for_update())
        user.roles = [role for role in user.roles if role != "admin"] + (["admin"] if admin else [])
        user.role = compute_primary_role(user.roles)
    return {"roles": user.roles}


@app.post("/local/raid-seats/{profile}", include_in_schema=False)
async def local_raid_seats(profile: str, on_sale: bool, request: Request):
    """An admin opens the sale of the seats of the raid runs, or closes it. Everywhere else it says "Coming soon" until a run can be played
    to its end: this is for bot_check.py."""
    _, role, _ = _demo_account(profile, request)
    if role.value != "admin":
        raise HTTPException(403, "Only an admin opens the sale")
    raid_runs.SEATS_ON_SALE = on_sale
    return {"on_sale": raid_runs.SEATS_ON_SALE}


@app.post("/local/session/{profile}", include_in_schema=False)
async def local_session(profile: str, request: Request):
    subject, role, _ = _demo_account(profile, request)
    async with async_session() as db:
        user = await db.scalar(select(User).where(User.discord_id == subject))
        if not user or user.is_banned or role.value not in user.roles:
            raise HTTPException(403, "Demo profile disabled")
    # These synthetic IDs do not belong to a real guild. Skip live role refresh.
    await redis_client.setex(f"role_sync:{subject}", settings.refresh_token_expire_days * 86400, "1")
    return JSONResponse({
        "access_token": create_access_token({"sub": subject}),
        "refresh_token": await create_refresh_token(subject),
    }, headers={"Cache-Control": "no-store"})
