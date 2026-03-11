from datetime import datetime, timedelta, timezone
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
from app.models.user import User, UserRole

settings = get_settings()

# Use auto_error=False to get None instead of 403 when no credentials
security = HTTPBearer(auto_error=False)

DISCORD_API_URL = "https://discord.com/api/v10"


def create_access_token(data: dict, expires_delta: timedelta | None = None) -> str:
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + (expires_delta or timedelta(minutes=settings.access_token_expire_minutes))
    to_encode.update({
        "exp": expire,
        "iat": datetime.now(timezone.utc),
        "jti": str(uuid.uuid4()),
    })
    return jwt.encode(to_encode, settings.secret_key, algorithm=settings.algorithm)


def decode_token(token: str) -> dict:
    try:
        payload = jwt.decode(token, settings.secret_key, algorithms=[settings.algorithm])
        return payload
    except InvalidTokenError:
        # During key rotation, try previous key as fallback
        if settings.previous_secret_key:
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


async def get_admin_user(user: User = Depends(get_current_user)) -> User:
    if user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Admin access required")
    return user


async def get_booster_or_admin(user: User = Depends(get_current_user)) -> User:
    if user.role not in [UserRole.BOOSTER, UserRole.ADMIN]:
        raise HTTPException(status_code=403, detail="Booster or admin access required")
    return user


async def get_advertiser_or_admin(user: User = Depends(get_current_user)) -> User:
    if user.role not in [UserRole.ADVERTISER, UserRole.ADMIN]:
        raise HTTPException(status_code=403, detail="Advertiser or admin access required")
    return user


async def exchange_discord_code(code: str, redirect_uri: str | None = None) -> dict:
    """Exchange Discord OAuth code for tokens."""
    async with httpx.AsyncClient() as client:
        response = await client.post(
            f"{DISCORD_API_URL}/oauth2/token",
            data={
                "client_id": settings.discord_client_id,
                "client_secret": settings.discord_client_secret,
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": redirect_uri or settings.discord_redirect_uri,
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"}
        )
        if response.status_code != 200:
            raise HTTPException(status_code=400, detail="Failed to exchange Discord code")
        return response.json()


async def get_discord_user(access_token: str) -> dict:
    """Get Discord user info from access token."""
    async with httpx.AsyncClient() as client:
        response = await client.get(
            f"{DISCORD_API_URL}/users/@me",
            headers={"Authorization": f"Bearer {access_token}"}
        )
        if response.status_code != 200:
            raise HTTPException(status_code=400, detail="Failed to get Discord user")
        return response.json()


async def get_discord_guild_member(user_id: str) -> dict | None:
    """Get Discord guild member info using the bot token to check roles."""
    if not settings.discord_bot_token or not settings.discord_guild_id:
        return None

    async with httpx.AsyncClient() as client:
        response = await client.get(
            f"{DISCORD_API_URL}/guilds/{settings.discord_guild_id}/members/{user_id}",
            headers={"Authorization": f"Bot {settings.discord_bot_token}"}
        )
        if response.status_code == 200:
            return response.json()
        return None


def determine_user_role(member_data: dict | None) -> UserRole:
    """Determine user role based on their Discord server roles.

    Priority: ADMIN > BOOSTER > ADVERTISER > CUSTOMER
    Note: discord_roles is stored separately to allow multi-role dashboard access.
    """
    if not member_data:
        return UserRole.CUSTOMER

    member_roles = member_data.get("roles", [])

    # Check for admin role (highest priority)
    if settings.admin_role_id and settings.admin_role_id in member_roles:
        return UserRole.ADMIN

    # Check for booster role
    if settings.booster_role_id and settings.booster_role_id in member_roles:
        return UserRole.BOOSTER

    # Check for advertiser role
    if settings.advertiser_role_id and settings.advertiser_role_id in member_roles:
        return UserRole.ADVERTISER

    return UserRole.CUSTOMER


def get_discord_roles_json(member_data: dict | None) -> str | None:
    """Get Discord roles as JSON string for storage."""
    import json
    if not member_data:
        return None
    member_roles = member_data.get("roles", [])
    if member_roles:
        return json.dumps(member_roles)
    return None
