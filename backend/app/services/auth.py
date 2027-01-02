from datetime import datetime, timedelta, timezone
import asyncio
import logging
import uuid
import jwt
from jwt.exceptions import InvalidTokenError
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
import httpx

from app.config import get_settings
from app.database import get_db
from app.models.user import User, UserRole, compute_primary_role
from app.owner import with_admin
from app.redis import redis_client

logger = logging.getLogger("app")

settings = get_settings()


def _is_previous_key_valid() -> bool:
    """Check if previous_secret_key is still within the rotation window.

    Returns True only if previous_secret_key is set AND the rotation
    timestamp is within access_token_expire_minutes of now.
    """
    if not settings.previous_secret_key:
        return False
    if not settings.secret_key_rotated_at:
        # No timestamp means indefinite — log warning but allow (backward compat)
        return True
    try:
        rotated = datetime.fromisoformat(settings.secret_key_rotated_at)
        if rotated.tzinfo is None:
            rotated = rotated.replace(tzinfo=timezone.utc)
        window = timedelta(minutes=settings.access_token_expire_minutes)
        return datetime.now(timezone.utc) - rotated < window
    except (ValueError, TypeError):
        logger.error("[SECURITY] Invalid secret_key_rotated_at value: %s", settings.secret_key_rotated_at)
        return False

# Use auto_error=False to get None instead of 403 when no credentials
security = HTTPBearer(auto_error=False)

DISCORD_API_URL = "https://discord.com/api/v10"

# Redis key prefixes for token management
_REFRESH_PREFIX = "refresh:"
_BLACKLIST_PREFIX = "blacklist:"
_EVERYWHERE_PREFIX = "signed_out_everywhere:"


def _now() -> float:
    """With its fractions: somebody can sign in right after signing out everywhere (has_ended)."""
    return datetime.now(timezone.utc).timestamp()


def create_access_token(data: dict, expires_delta: timedelta | None = None) -> str:
    to_encode = data.copy()
    to_encode["type"] = "access"
    expire = datetime.now(timezone.utc) + (expires_delta or timedelta(minutes=settings.access_token_expire_minutes))
    to_encode.update({
        "exp": expire,
        "iat": _now(),
        "jti": str(uuid.uuid4()),
    })
    return jwt.encode(to_encode, settings.secret_key, algorithm=settings.algorithm)


async def create_refresh_token(discord_id: str, signed_in_at: float | None = None) -> str:
    """Create a refresh token JWT and register it in Redis. `signed_in_at`: when the session that it renews began. It carries that moment, so
    that the session has an end however many times it is renewed."""
    jti, now = str(uuid.uuid4()), _now()
    signed_in_at = signed_in_at or now
    expire = min(now + settings.refresh_token_expire_days * 86400, signed_in_at + settings.session_max_days * 86400)
    ttl_seconds = int(expire - now)
    if ttl_seconds <= 0:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Your session has ended. Sign in again")
    payload = {
        "sub": discord_id,
        "type": "refresh",
        "jti": jti,
        "exp": int(expire),
        "iat": now,
        "auth_time": signed_in_at,
    }
    token = jwt.encode(payload, settings.secret_key, algorithm=settings.algorithm)
    await redis_client.setex(f"{_REFRESH_PREFIX}{jti}", ttl_seconds, discord_id)
    return token


async def validate_refresh_token(token: str, *, consume: bool = False) -> dict:
    """Decode and validate a refresh token. Returns the payload or raises HTTPException."""
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=[settings.algorithm])
    except InvalidTokenError:
        if _is_previous_key_valid():
            try:
                payload = jwt.decode(token, settings.previous_secret_key, algorithms=[settings.algorithm])
            except InvalidTokenError:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Invalid refresh token",
                )
        else:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid refresh token",
            )

    if payload.get("type") != "refresh":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token type",
        )

    jti = payload.get("jti")
    if not jti:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid refresh token",
        )

    key = f"{_REFRESH_PREFIX}{jti}"
    subject = await (redis_client.getdel(key) if consume else redis_client.get(key))
    if not subject or subject != payload.get("sub"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token has been revoked",
        )

    return payload


async def revoke_refresh_token(jti: str) -> None:
    """Delete a refresh token from Redis, effectively revoking it."""
    await redis_client.delete(f"{_REFRESH_PREFIX}{jti}")


async def revoke_sessions(discord_id: str) -> None:
    """Every token of somebody that there is now. The access ones are not kept, so it is their hour that says it, until the last of them
    would be over by itself. Each refresh one is found by whose it is, which is all that Redis keeps of it."""
    await redis_client.setex(f"{_EVERYWHERE_PREFIX}{discord_id}", settings.access_token_expire_minutes * 60, repr(_now()))
    async for key in redis_client.scan_iter(match=f"{_REFRESH_PREFIX}*", count=500):
        if await redis_client.get(key) == discord_id:
            await redis_client.delete(key)


async def blacklist_access_token(jti: str, exp: datetime) -> None:
    """Blacklist an access token by storing its jti in Redis until it expires."""
    now = datetime.now(timezone.utc)
    # Ensure exp is tz-aware for comparison
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)
    ttl = int((exp - now).total_seconds())
    if ttl > 0:
        await redis_client.setex(f"{_BLACKLIST_PREFIX}{jti}", ttl, "1")


async def has_ended(payload: dict) -> bool:
    """Was this token ended before its time? Because they signed out with it, or everywhere since it was given."""
    out, everywhere = await redis_client.mget(
        f"{_BLACKLIST_PREFIX}{payload.get('jti')}", f"{_EVERYWHERE_PREFIX}{payload.get('sub')}",
    )
    return out is not None or (everywhere is not None and payload.get("iat", 0) <= float(everywhere))


def decode_token(token: str) -> dict:
    payload = _decode_signed_token(token)
    # Older access tokens had no purpose claim. Refresh tokens always carry one.
    if payload.get("type", "access") != "access":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token type")
    return payload


def _decode_signed_token(token: str) -> dict:
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=[settings.algorithm])
        return payload
    except InvalidTokenError:
        # During key rotation, try previous key within the rotation window
        if _is_previous_key_valid():
            try:
                payload = jwt.decode(token, settings.previous_secret_key, algorithms=[settings.algorithm])
                return payload
            except InvalidTokenError:
                pass
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token"
        )


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
    db: AsyncSession = Depends(get_db)
) -> User:
    if not credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"}
        )

    payload = decode_token(credentials.credentials)
    user_id = payload.get("sub")
    if not user_id:
        raise HTTPException(status_code=401, detail="Invalid token payload")

    # Check if this access token has been revoked (logout)
    if await has_ended(payload):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has been revoked",
        )

    result = await db.execute(select(User).where(User.discord_id == user_id))
    user = result.scalar_one_or_none()

    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    if user.is_banned:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your account has been suspended"
        )

    return user


def roles_of(user: User) -> list[str]:
    return with_admin(user.discord_id, user.roles)


def has_role(user: User, role: str) -> bool:
    """Does this account have this role? The owner is always an admin."""
    return role in roles_of(user)


def follow_the_server(user: User, roles: list[str]) -> bool:
    """Give an account the roles that the Discord server says. Whoever is no admin any more has no permission left either: others give that
    role there, and only the owner gives the permissions. True if something of the account changed."""
    now = set(roles), compute_primary_role(roles), user.admin_permissions if "admin" in roles else None
    changes = now != (set(user.roles or []), user.role, user.admin_permissions)
    if changes:
        user.roles, (_, user.role, user.admin_permissions) = roles, now
    return changes


# Whoever uses a command of the bot, and has never signed in on the web
YOU_HAVE_NO_PROFILE = "Your Discord account has no profile on the website. Sign in there once and try again"
# Whoever has one and cannot boost, on the web and in Discord
YOU_ARE_NO_BOOSTER = "You are not a booster on the website. An admin gives you the role"


async def discord_account(db: AsyncSession, discord_id: str) -> User:
    """Whoever uses a command of the bot. What they can do depends on their account, as on the web."""
    user = await db.scalar(select(User).where(User.discord_id == discord_id))
    if not user:
        raise HTTPException(403, YOU_HAVE_NO_PROFILE)
    return user


ACCOUNT_IS_SUSPENDED = "Their account is suspended"
# For who names somebody as the booster of an order, on the web or in Discord.
NOT_A_BOOSTER = (
    "They are not a booster on the website, so they cannot have an order. They can apply (/apply-booster, or Join Team on the "
    "website), or an admin can give them the Booster role in Users"
)


def refuse_unless_booster(user: User) -> None:
    """Who boosts, or manages who does. The routes of the bot call it too: no session stops the others in Discord."""
    if user.is_banned:
        raise HTTPException(status_code=403, detail="Your account has been suspended")
    if not (has_role(user, "booster") or has_role(user, "admin")):
        raise HTTPException(status_code=403, detail=YOU_ARE_NO_BOOSTER)


async def get_admin_user(user: User = Depends(get_current_user)) -> User:
    if not has_role(user, "admin"):
        raise HTTPException(status_code=403, detail="Admin access required")
    return user


async def get_booster_or_admin(user: User = Depends(get_current_user)) -> User:
    refuse_unless_booster(user)
    return user


async def get_advertiser_or_admin(user: User = Depends(get_current_user)) -> User:
    if not (has_role(user, "advertiser") or has_role(user, "admin")):
        raise HTTPException(status_code=403, detail="Advertiser or admin access required")
    return user


def discord_is_out(error: httpx.HTTPError) -> HTTPException:
    """Discord failed, or did not answer, while somebody signed in. It is nothing of theirs: neither their account nor the server."""
    logger.warning("Discord did not say who signs in: %s", (
        error.response.status_code if isinstance(error, httpx.HTTPStatusError) else type(error).__name__
    ))
    return HTTPException(503, "Discord does not answer now. Try again in a minute.", headers={"Retry-After": "60"})


async def _ask_who_signs_in(method: str, path: str, refused: str, **sent) -> dict:
    """What Discord says of somebody who signs in. `refused`: it does not take what they brought. Any other error is its own."""
    try:
        async with httpx.AsyncClient() as client:
            response = await client.request(method, f"{DISCORD_API_URL}{path}", **sent)
        if response.status_code == 429 or response.is_server_error:
            response.raise_for_status()
    except httpx.HTTPError as e:
        raise discord_is_out(e)
    if response.status_code != 200:
        raise HTTPException(status_code=400, detail=refused)
    return response.json()


async def exchange_discord_code(code: str, redirect_uri: str | None = None) -> dict:
    """Exchange Discord OAuth code for tokens."""
    return await _ask_who_signs_in(
        "POST", "/oauth2/token", "Failed to exchange Discord code",
        data={
            "client_id": settings.discord_client_id,
            "client_secret": settings.discord_client_secret,
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri or settings.discord_redirect_uri,
        },
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )


async def get_discord_user(access_token: str) -> dict:
    """Get Discord user info from access token."""
    return await _ask_who_signs_in(
        "GET", "/users/@me", "Failed to get Discord user", headers={"Authorization": f"Bearer {access_token}"},
    )


# The ones that Discord is ending: asyncio only keeps a weak reference to a task.
on_their_way: set[asyncio.Task] = set()


async def _end_discord_token(token: str) -> None:
    try:
        async with httpx.AsyncClient() as client:
            answer = await client.post(
                f"{DISCORD_API_URL}/oauth2/token/revoke",
                data={"token": token, "client_id": settings.discord_client_id, "client_secret": settings.discord_client_secret},
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                timeout=5.0,
            )
        if answer.status_code != 200:
            logger.warning("Discord did not end the token of a sign-in: %s", answer.status_code)
    except httpx.HTTPError as e:
        logger.warning("Discord did not end the token of a sign-in: %s", type(e).__name__)


def end_discord_token(token: str) -> None:
    """It says who signs in, once, and nothing else needs it: it is not kept. On its own, so that nobody waits for Discord."""
    if not settings.discord_client_secret:  # Discord gives none without it, nor takes one back
        return
    ending = asyncio.create_task(_end_discord_token(token))
    on_their_way.add(ending)
    ending.add_done_callback(on_their_way.discard)


async def get_discord_guild_member(user_id: str) -> dict | None:
    """Get Discord guild member info using the bot token to check roles. None: they are not in the server.

    Raises httpx.HTTPError if Discord does not say it: it does not answer, or it answers that it cannot.
    """
    if not settings.discord_bot_token or not settings.discord_guild_id:
        return None

    async with httpx.AsyncClient() as client:
        response = await client.get(
            f"{DISCORD_API_URL}/guilds/{settings.discord_guild_id}/members/{user_id}",
            headers={"Authorization": f"Bot {settings.discord_bot_token}"}
        )
        if response.status_code == 404:
            return None
        response.raise_for_status()
        return response.json()


# Why somebody has to be in the server, as they read it.
FOR_THEIR_ORDER = (
    "The customer must be a member of our Discord server, where their payment ticket opens. Ask them to join it, and then create "
    "the order"
)
TO_APPLY = (
    "You must be a member of our Discord server to apply: an admin answers you there. Join it, and then send your application"
)


async def refuse_outside_the_server(discord_id: str, why: str = FOR_THEIR_ORDER) -> None:
    """An order that an advertiser books is paid in a ticket of the Discord server: its customer has to be there. So does
    whoever applies to work here, because their role is of the server.

    Only when Discord says that they are not. If it does not answer, or this copy has no server, it goes on: whoever has no
    ticket is told to the admins (open_payment_ticket).
    """
    if not settings.discord_bot_token or not settings.discord_guild_id:
        return
    try:
        async with httpx.AsyncClient() as client:
            response = await client.get(
                f"{DISCORD_API_URL}/guilds/{settings.discord_guild_id}/members/{discord_id}",
                headers={"Authorization": f"Bot {settings.discord_bot_token}"},
            )
    except httpx.HTTPError as e:
        logger.warning("Discord did not say if somebody is in the server: %s", type(e).__name__)
        return
    if response.status_code == 404:
        raise HTTPException(400, why)


def determine_user_roles(discord_id: str, member_data: dict | None) -> list[str]:
    """Build the full roles array based on Discord guild roles.

    Customer is always present. Additional roles are additive based on
    which Discord role IDs the member has. The owner is an admin without it.
    """
    roles = ["customer"]
    if not member_data:
        return with_admin(discord_id, roles)

    member_roles = member_data.get("roles", [])

    if settings.booster_role_id and settings.booster_role_id in member_roles:
        roles.append("booster")

    if settings.advertiser_role_id and settings.advertiser_role_id in member_roles:
        roles.append("advertiser")

    if settings.admin_role_id and settings.admin_role_id in member_roles:
        roles.append("admin")

    return with_admin(discord_id, roles)


def determine_user_role(discord_id: str, member_data: dict | None) -> UserRole:
    """Determine primary user role based on their Discord server roles.

    Priority: ADMIN > ADVERTISER > BOOSTER > CUSTOMER
    Kept for backward compatibility — use determine_user_roles() for the full list.
    """
    return compute_primary_role(determine_user_roles(discord_id, member_data))


def get_discord_roles_json(member_data: dict | None) -> str | None:
    """Get Discord roles as JSON string for storage."""
    import json
    if not member_data:
        return None
    member_roles = member_data.get("roles", [])
    if member_roles:
        return json.dumps(member_roles)
    return None
