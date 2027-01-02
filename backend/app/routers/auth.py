import logging
from datetime import datetime, timezone

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import delete, select

from app.config import get_settings
from app.middleware import counted_as, rate_limit_auth, _extract_client_ip
from app.database import get_db
from app.models.notification import PushSubscription
from app.models.user import User
from app.owner import is_owner, with_admin
from app.schemas.user import UserResponse, TokenResponse, UserSelfUpdate
from app.services.accounts import sign_out_everywhere
from app.services.auth import (
    exchange_discord_code, get_discord_user, create_access_token,
    get_current_user, get_discord_guild_member, determine_user_role,
    determine_user_roles, get_discord_roles_json, create_refresh_token,
    validate_refresh_token, revoke_refresh_token, blacklist_access_token,
    decode_token, discord_is_out, end_discord_token, follow_the_server, has_ended, roles_of,
)
from app.websocket import manager

logger = logging.getLogger("app")

router = APIRouter(prefix="/auth", tags=["Authentication"])

_settings = get_settings()

# Allowlist of valid OAuth redirect URIs built from configuration.
ALLOWED_REDIRECT_URIS: frozenset[str] = frozenset(
    uri for uri in [_settings.discord_redirect_uri, _settings.companion_redirect_uri] if uri
)


@router.post("/oauth-state")
async def generate_oauth_state(_rl=Depends(rate_limit_auth)):
    """Generate a server-side CSRF nonce for Discord OAuth flow.

    Returns a UUID nonce stored in Redis with 10-minute TTL.
    The frontend must include this as the `state` parameter in the Discord authorize URL.
    """
    from app.redis import redis_client
    import uuid
    nonce = str(uuid.uuid4())
    await redis_client.setex(f"oauth_state:{nonce}", 600, "1")  # 10 min TTL
    return {"state": nonce}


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

    # Validate OAuth state parameter to prevent CSRF (server-side).
    # Uses atomic GETDEL to prevent race conditions on concurrent requests.
    from app.redis import redis_client
    if not state:
        logger.warning("[SECURITY] OAuth callback without state parameter from IP %s", client_ip)
        raise HTTPException(status_code=400, detail="Missing OAuth state parameter")

    state_key = f"oauth_state:{state}"
    state_value = await redis_client.getdel(state_key)
    if not state_value:
        logger.warning("[SECURITY] Invalid/expired OAuth state from IP %s", client_ip)
        raise HTTPException(status_code=400, detail="Invalid or expired OAuth state")

    # Check if IP is locked out
    who = counted_as(request)
    if login_tracker.is_locked_out(who):
        raise HTTPException(
            status_code=429,
            detail="Too many failed login attempts. Please try again later."
        )

    try:
        # Exchange code for Discord tokens
        tokens = await exchange_discord_code(code, redirect_uri)
        discord_access_token = tokens["access_token"]
    except HTTPException as refused:
        # Record failed attempt. That Discord is out is not one: nobody is locked out for it
        if refused.status_code != 503:
            login_tracker.record_attempt(who, success=False)
        raise

    # Get Discord user info
    try:
        discord_user = await get_discord_user(discord_access_token)
    finally:
        end_discord_token(discord_access_token)

    # Get guild member info to check roles
    member_data = unknown = None
    try:
        member_data = await get_discord_guild_member(discord_user["id"])
    except httpx.HTTPError as e:  # it cannot say it now
        unknown = e
    user_role = determine_user_role(discord_user["id"], member_data)
    user_roles = determine_user_roles(discord_user["id"], member_data)
    discord_roles_json = get_discord_roles_json(member_data)
    is_guild_member = member_data is not None
    # Neither the server nor a ban of before leaves the owner out: nobody else could let them in again
    the_owner = is_owner(discord_user["id"])

    # Find or create user
    result = await db.execute(
        select(User).where(User.discord_id == discord_user["id"])
    )
    user = result.scalar_one_or_none()

    # Before the server: the ban took them out of there too, and joining it again is not what they need
    if user and user.is_banned and not the_owner:
        raise HTTPException(
            status_code=403,
            detail="Your account has been banned. Ask an admin why."
        )

    # Block login for non-guild members, and nobody gets in while Discord does not say if they are one
    if unknown and not the_owner:
        raise discord_is_out(unknown)
    if not is_guild_member and not the_owner:
        raise HTTPException(
            status_code=403,
            detail="DISCORD_MEMBERSHIP_REQUIRED"
        )

    if not user:
        # Create new user
        avatar_url = None
        if discord_user.get("avatar"):
            avatar_url = f"https://cdn.discordapp.com/avatars/{discord_user['id']}/{discord_user['avatar']}.png"

        user = User(
            discord_id=discord_user["id"],
            discord_username=discord_user["username"],
            discord_avatar=avatar_url,
            role=user_role,
            roles=user_roles,
            is_guild_member=is_guild_member,
            discord_roles=discord_roles_json
        )
        db.add(user)
        await db.flush()
    else:
        # Update existing user info
        user.discord_username = discord_user["username"]
        if discord_user.get("avatar"):
            user.discord_avatar = f"https://cdn.discordapp.com/avatars/{discord_user['id']}/{discord_user['avatar']}.png"
        # Discord roles are authoritative — replace DB roles on login
        if is_guild_member:
            follow_the_server(user, user_roles)
            # Store all Discord roles for multi-role dashboard access
            user.discord_roles = discord_roles_json
        else:
            # Only the owner gets here. A server that does not answer looks the same as one where they are not, so they keep
            # what they had: the sync, which reads the whole list, takes away what is not true.
            follow_the_server(user, with_admin(user.discord_id, user.roles or user_roles))
        # Update guild membership status
        user.is_guild_member = is_guild_member
        if user.is_banned:  # the owner again: nobody else gets here with a ban
            user.is_banned, user.ban_reason = False, None
            from app.models.audit import AuditAction
            from app.services.audit_service import log_user_event
            await log_user_event(
                db, AuditAction.USER_UNBANNED, user, user, details={"reason": "They are the owner of the website"}, ip_address=client_ip,
            )

    await db.commit()
    await db.refresh(user)
    manager.give_roles(user.discord_id, roles_of(user))

    # Create JWT tokens
    access_token = create_access_token({"sub": user.discord_id})
    refresh_token = await create_refresh_token(user.discord_id)

    # Record successful login
    login_tracker.record_attempt(who, success=True)

    # Audit log: user login
    from app.services.audit_service import log_audit_event
    from app.models.audit import AuditAction
    await log_audit_event(
        db,
        action=AuditAction.USER_LOGIN,
        user=user,
        resource_type="user",
        resource_id=str(user.id),
        resource_name=user.discord_username,
        ip_address=client_ip,
    )
    await db.commit()

    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        user=UserResponse.model_validate(user)
    )


@router.get("/me", response_model=UserResponse)
async def get_me(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get current authenticated user with live Discord role sync."""
    # Skip Discord API call if we synced recently (60s TTL) to avoid rate limits
    from app.redis import redis_client
    cache_key = f"role_sync:{user.discord_id}"
    recently_synced = await redis_client.exists(cache_key)
    if recently_synced:
        return UserResponse.model_validate(user)

    await db.commit()  # it only read: Discord can take seconds, and needs no connection
    try:
        member_data = await get_discord_guild_member(user.discord_id)
    except httpx.HTTPError as e:  # what is saved is what there is, and Discord is asked again in a minute
        logger.warning("Discord did not say the roles of somebody: %s", type(e).__name__)
        await redis_client.setex(cache_key, 60, "1")
        return UserResponse.model_validate(user)
    if member_data is not None:
        new_role = determine_user_role(user.discord_id, member_data)
        new_roles = determine_user_roles(user.discord_id, member_data)
        new_roles_json = get_discord_roles_json(member_data)
        if user.role != new_role:
            logger.info(
                "[ROLE_SYNC] User %s role changed: %s -> %s",
                user.discord_id, user.role.value, new_role.value,
            )
        # Discord roles are authoritative — replace DB roles on sync
        # If a role is revoked in Discord, it is revoked in the webapp
        changed = follow_the_server(user, new_roles)
        if user.discord_roles != new_roles_json:
            user.discord_roles = new_roles_json
            changed = True
        if not user.is_guild_member:
            user.is_guild_member = True
            changed = True
        if changed:
            await db.commit()
            await db.refresh(user)
            manager.give_roles(user.discord_id, roles_of(user))
    elif user.is_guild_member:
        # User left the guild
        user.is_guild_member = False
        await db.commit()
        await db.refresh(user)

    # Cache sync timestamp to avoid hitting Discord API on every /me call
    await redis_client.setex(cache_key, 60, "1")

    return UserResponse.model_validate(user)


@router.patch("/me", response_model=UserResponse)
async def update_me(
    updates: UserSelfUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Update current user's profile. What is not sent stays. An email or a Battle.net tag that is sent empty is taken off."""
    if "battle_tag" in updates.model_fields_set:
        user.battle_tag = updates.battle_tag
    if "email" in updates.model_fields_set:
        if updates.email != user.email:
            logger.info(
                "[SECURITY] Email change for user %s: %s -> %s",
                user.discord_id,
                user.email or "(none)",
                updates.email or "(none)",
            )
        user.email = updates.email
    if updates.email_order_updates is not None:
        user.email_order_updates = updates.email_order_updates
    if updates.wow_roles is not None:
        user.wow_roles = updates.wow_roles

    await db.commit()
    await db.refresh(user)
    return UserResponse.model_validate(user)


class RefreshRequest(BaseModel):
    refresh_token: str = Field(..., max_length=2048)


class LogoutRequest(BaseModel):
    refresh_token: str | None = Field(None, max_length=2048)
    push_endpoint: str | None = Field(None, max_length=2048)  # where this browser gets their notices, if it does


_bearer = HTTPBearer(auto_error=False)


@router.post("/refresh", response_model=TokenResponse)
async def refresh_tokens(
    body: RefreshRequest,
    db: AsyncSession = Depends(get_db),
):
    """Exchange a valid refresh token for a new access token (with token rotation)."""
    payload = await validate_refresh_token(body.refresh_token)
    discord_id: str = payload["sub"]

    # Verify the user still exists and is not banned
    result = await db.execute(select(User).where(User.discord_id == discord_id))
    user = result.scalar_one_or_none()

    # Used up only now: if the read fails, the session is not over and the web asks again with the same token
    await validate_refresh_token(body.refresh_token, consume=True)
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    if user.is_banned:
        raise HTTPException(status_code=403, detail="Your account has been suspended")

    # The previous grant was consumed atomically before issuing this pair. A session of before does not say when it began.
    new_refresh_token = await create_refresh_token(discord_id, payload.get("auth_time") or payload.get("iat"))
    new_access_token = create_access_token({"sub": discord_id})
    if await has_ended(payload):  # they signed out everywhere meanwhile, when neither of the two was there to be ended
        await validate_refresh_token(new_refresh_token, consume=True)
        raise HTTPException(status_code=401, detail="Refresh token has been revoked")

    return TokenResponse(
        access_token=new_access_token,
        refresh_token=new_refresh_token,
        user=UserResponse.model_validate(user),
    )


@router.post("/logout", status_code=200)
async def logout(
    body: LogoutRequest | None = None,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: AsyncSession = Depends(get_db),
):
    """Revoke the current access token and optionally the refresh token, and stop sending their notices to this browser."""
    who = None  # either of the two says it: a page that nobody used signs out with an access token that is over already
    # Blacklist the access token so it cannot be reused
    if credentials:
        try:
            payload = decode_token(credentials.credentials)
            who = payload.get("sub")
            jti = payload.get("jti")
            exp_ts = payload.get("exp")
            if jti and exp_ts:
                exp_dt = datetime.fromtimestamp(exp_ts, tz=timezone.utc)
                await blacklist_access_token(jti, exp_dt)
        except HTTPException:
            # Token already invalid / expired — nothing to blacklist
            pass

    # Revoke the refresh token if provided
    if body and body.refresh_token:
        try:
            rf_payload = await validate_refresh_token(body.refresh_token)
            who = who or rf_payload["sub"]
            rf_jti = rf_payload.get("jti")
            if rf_jti:
                await revoke_refresh_token(rf_jti)
        except HTTPException:
            # Refresh token already invalid — nothing to revoke
            pass

    if who and body and body.push_endpoint:
        await db.execute(delete(PushSubscription).where(
            PushSubscription.endpoint == body.push_endpoint, PushSubscription.user_id == select(User.id).where(User.discord_id == who).scalar_subquery(),
        ))
        await db.commit()

    return {"detail": "Logged out successfully"}


@router.post("/logout-everywhere")
async def logout_everywhere(request: Request, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """End every session of whoever asks, also this one."""
    await sign_out_everywhere(db, user, by=user, ip_address=_extract_client_ip(request))
    return {"detail": "Signed out everywhere"}
