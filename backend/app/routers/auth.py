import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.config import get_settings
from app.middleware import rate_limit_auth, _extract_client_ip
from app.database import get_db
from app.models.user import User, UserRole
from app.schemas.user import UserResponse, TokenResponse, UserSelfUpdate
from app.services.auth import (
    exchange_discord_code, get_discord_user, create_access_token,
    get_current_user, get_discord_guild_member, determine_user_role,
    get_discord_roles_json
)

logger = logging.getLogger("app")

router = APIRouter(prefix="/auth", tags=["Authentication"])

_settings = get_settings()

# Allowlist of valid OAuth redirect URIs built from configuration.
ALLOWED_REDIRECT_URIS: frozenset[str] = frozenset(
    uri for uri in [_settings.discord_redirect_uri] if uri
)


@router.post("/discord", response_model=TokenResponse)
async def discord_callback(
    request: Request,
    code: str = Query(..., max_length=100),
    redirect_uri: str | None = Query(None, max_length=500),
    state: str | None = Query(None, max_length=256),
    db: AsyncSession = Depends(get_db),
    _rl=Depends(rate_limit_auth),
):
    """Exchange Discord OAuth code for JWT token."""
    from app.main import login_tracker

    client_ip = _extract_client_ip(request)

    # Validate redirect_uri against allowlist
    if redirect_uri and redirect_uri not in ALLOWED_REDIRECT_URIS:
        raise HTTPException(status_code=400, detail="Invalid redirect URI")

    # Validate OAuth state parameter to prevent CSRF.
    # The frontend must generate a random state, store it in sessionStorage,
    # include it in the Discord authorize URL, and send it back here.
    if not state:
        logger.warning(
            "[SECURITY] OAuth callback without state parameter from IP %s",
            client_ip,
        )

    # Check if IP is locked out
    if login_tracker.is_locked_out(client_ip):
        raise HTTPException(
            status_code=429,
            detail="Too many failed login attempts. Please try again later."
        )

    try:
        # Exchange code for Discord tokens
        tokens = await exchange_discord_code(code, redirect_uri)
        discord_access_token = tokens["access_token"]
    except HTTPException:
        # Record failed attempt
        login_tracker.record_attempt(client_ip, success=False)
        raise

    # Get Discord user info
    discord_user = await get_discord_user(discord_access_token)

    # Get guild member info to check roles
    member_data = await get_discord_guild_member(discord_user["id"])
    user_role = determine_user_role(member_data)
    discord_roles_json = get_discord_roles_json(member_data)
    is_guild_member = member_data is not None

    # Block login for non-guild members
    if not is_guild_member:
        raise HTTPException(
            status_code=403,
            detail="DISCORD_MEMBERSHIP_REQUIRED"
        )

    # Find or create user
    result = await db.execute(
        select(User).where(User.discord_id == discord_user["id"])
    )
    user = result.scalar_one_or_none()

    if not user:
        # Create new user
        avatar_url = None
        if discord_user.get("avatar"):
            avatar_url = f"https://cdn.discordapp.com/avatars/{discord_user['id']}/{discord_user['avatar']}.png"

        user = User(
            discord_id=discord_user["id"],
            discord_username=discord_user["username"],
            discord_avatar=avatar_url,
            email=discord_user.get("email"),
            role=user_role,
            is_guild_member=is_guild_member,
            discord_roles=discord_roles_json
        )
        db.add(user)
        await db.flush()
    else:
        # Check if user is banned
        if user.is_banned:
            raise HTTPException(
                status_code=403,
                detail="Your account has been banned. Contact support for details."
            )

        # Update existing user info
        user.discord_username = discord_user["username"]
        if discord_user.get("avatar"):
            user.discord_avatar = f"https://cdn.discordapp.com/avatars/{discord_user['id']}/{discord_user['avatar']}.png"
        # Always update role based on current Discord roles
        user.role = user_role
        # Update guild membership status
        user.is_guild_member = is_guild_member
        # Store all Discord roles for multi-role dashboard access
        user.discord_roles = discord_roles_json

    await db.commit()
    await db.refresh(user)

    # Create JWT token
    access_token = create_access_token({"sub": user.discord_id})

    # Record successful login
    login_tracker.record_attempt(client_ip, success=True)

    return TokenResponse(
        access_token=access_token,
        user=UserResponse.model_validate(user)
    )


@router.get("/me", response_model=UserResponse)
async def get_me(user: User = Depends(get_current_user)):
    """Get current authenticated user."""
    return UserResponse.model_validate(user)


@router.patch("/me", response_model=UserResponse)
async def update_me(
    updates: UserSelfUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Update current user's profile."""
    # Users can update their own profile fields
    if updates.battle_tag is not None:
        user.battle_tag = updates.battle_tag
    if updates.email is not None:
        user.email = updates.email
    if updates.email_order_updates is not None:
        user.email_order_updates = updates.email_order_updates
    if updates.email_marketing is not None:
        user.email_marketing = updates.email_marketing
    if updates.wow_roles is not None:
        user.wow_roles = updates.wow_roles

    await db.commit()
    await db.refresh(user)
    return UserResponse.model_validate(user)


