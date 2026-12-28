"""Admin user management endpoints."""

from pydantic import BaseModel, Field
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, or_
from uuid import UUID

from app.database import get_db
from app.models.user import User, UserRole
from app.models.customer import Referral
from app.models.order import Order
from app.schemas.user import UserResponse, AdminUserUpdate
from app.services.auth import get_admin_user, has_role
from app.services.bot_webhook import has_bot, tell_bot
from app.permissions import require_permission, MANAGE_USERS, MANAGE_ORDERS

router = APIRouter()


@router.get("/users", response_model=list[UserResponse])
async def list_users(
    role: UserRole | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    admin: User = require_permission(MANAGE_USERS),
    db: AsyncSession = Depends(get_db),
):
    """List all users."""
    query = select(User)
    if role:
        query = query.where(User.roles.contains([role]))
    query = query.order_by(User.created_at.desc())
    query = query.offset((page - 1) * page_size).limit(page_size)

    result = await db.execute(query)
    users = result.scalars().all()

    return [UserResponse.model_validate(u) for u in users]


class UpdatedUser(UserResponse):
    # Whether Discord has the new roles too: if it does not, they go back to what it says in some minutes. None: there was
    # nothing to change there.
    roles_in_discord: bool | None = None


@router.patch("/users/{user_id}", response_model=UpdatedUser)
async def update_user(
    user_id: UUID,
    data: AdminUserUpdate,
    admin: User = require_permission(MANAGE_USERS),
    db: AsyncSession = Depends(get_db),
):
    """Update user role or details (admin only). Who is an admin is decided in the Discord server, and is not changed here."""
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()

    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    _ADMIN_USER_ALLOWED_FIELDS = {
        "battle_tag", "email", "is_available", "is_banned",
        "ban_reason", "email_order_updates",
        "email_marketing", "wow_roles",
    }  # advertiser_tier excluded: use /admin/tiers/override/{user_id} for audited tier changes
    update_data = data.model_dump(exclude_unset=True)

    # Handle roles update: accept `roles` array (preferred) or legacy `role` string
    from app.models.user import compute_primary_role, build_roles_from_single
    old_roles = list(user.roles or [])
    new_roles = update_data.get("roles") or (build_roles_from_single(update_data["role"]) if "role" in update_data else old_roles)
    if ("admin" in new_roles) != has_role(user, "admin"):
        raise HTTPException(400, "The admin role is given and taken away in the Discord server. The website follows it")

    for field, value in update_data.items():
        if field in _ADMIN_USER_ALLOWED_FIELDS:
            setattr(user, field, value)
    changes_roles = set(new_roles) != set(old_roles)
    if changes_roles:
        user.roles = new_roles
        user.role = compute_primary_role(user.roles)

    await db.commit()
    await db.refresh(user)

    updated = UpdatedUser.model_validate(user)
    if changes_roles and has_bot():
        await db.commit()  # it only read: the bot can take seconds, and needs no connection
        # Here it is saved, and the server decides: the admin reads if they have to do it there by hand.
        answer = await tell_bot("role-change", {
            "discord_id": user.discord_id, "old_roles": old_roles, "new_roles": new_roles,
        })
        updated.roles_in_discord = bool(answer and answer.get("success"))
    return updated


class UpdatePermissionsRequest(BaseModel):
    permissions: list[str] = Field(..., min_length=1)


@router.patch("/users/{user_id}/permissions")
async def update_admin_permissions(
    user_id: UUID,
    data: UpdatePermissionsRequest,
    admin: User = require_permission(MANAGE_USERS),
    db: AsyncSession = Depends(get_db),
):
    """Update an admin user's granular permissions. Only superadmins can do this."""
    from app.permissions import SUPERADMIN, ALL_PERMISSIONS

    # Only superadmins can modify permissions
    admin_perms = admin.admin_permissions or []
    if SUPERADMIN not in admin_perms:
        raise HTTPException(status_code=403, detail="Only superadmins can modify permissions")

    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    if not has_role(user, "admin"):
        raise HTTPException(status_code=400, detail="User is not an admin")
    if user.id == admin.id:
        raise HTTPException(status_code=400, detail="Cannot modify your own permissions")

    # Validate all permissions are known
    valid = set(ALL_PERMISSIONS + [SUPERADMIN])
    for p in data.permissions:
        if p not in valid:
            raise HTTPException(status_code=400, detail=f"Unknown permission: {p}")

    old_permissions = list(user.admin_permissions or [])
    user.admin_permissions = data.permissions
    await db.commit()

    # Audit log: permission changes are security-sensitive and must be tracked
    from app.services.audit_service import log_audit_event
    from app.models.audit import AuditAction
    await log_audit_event(
        db,
        action=AuditAction.ADMIN_SETTING_CHANGED,
        user=admin,
        resource_type="admin_permissions",
        resource_id=str(user.id),
        resource_name=user.discord_username,
        details={
            "old_permissions": old_permissions,
            "new_permissions": data.permissions,
            "target_user": str(user.id),
        },
    )
    await db.commit()

    return {"message": "Permissions updated", "permissions": data.permissions}


@router.get("/boosters", response_model=list[UserResponse])
async def list_boosters(
    available_only: bool = False,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    admin: User = require_permission(MANAGE_ORDERS),
    db: AsyncSession = Depends(get_db),
):
    """List all boosters and admins (who can also be assigned to orders)."""
    query = select(User).where(
        or_(
            User.roles.contains(["booster"]),
            User.roles.contains(["admin"]),
        )
    )
    if available_only:
        query = query.where(User.is_available == True)

    query = query.offset((page - 1) * page_size).limit(page_size)

    result = await db.execute(query)
    boosters = result.scalars().all()

    return [UserResponse.model_validate(b) for b in boosters]


@router.post("/users/{user_id}/ban")
async def ban_user(
    user_id: UUID,
    ban: bool = True,
    reason: str | None = Query(None, max_length=500),
    admin: User = require_permission(MANAGE_USERS),
    db: AsyncSession = Depends(get_db),
):
    """Ban or unban a user. Also bans/unbans from Discord server."""
    if str(user_id) == str(admin.id):
        raise HTTPException(status_code=400, detail="Cannot ban yourself")

    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()

    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    if has_role(user, "admin"):
        raise HTTPException(status_code=400, detail="Cannot ban an admin")

    user.is_banned = ban
    user.ban_reason = reason if ban else None

    await db.commit()

    # Here it is saved, whatever Discord does: the admin reads if they have to do it there by hand.
    in_discord = await tell_bot("user-ban", {
        "discord_id": user.discord_id,
        "discord_username": user.discord_username,
        "ban": ban,
        "reason": reason or f"{'Banned' if ban else 'Unbanned'} via web admin panel",
    }) is not None
    return {"message": _done_in_both(user.discord_username, "banned" if ban else "unbanned", in_discord), "discord": in_discord}


def _done_in_both(name: str, what: str, in_discord: bool) -> str:
    return f"{name} has been {what}, here and in Discord" if in_discord else f"{name} has been {what} here. Discord did not do it"


@router.delete("/users/{user_id}")
async def delete_user(
    user_id: UUID,
    admin: User = require_permission(MANAGE_USERS),
    db: AsyncSession = Depends(get_db),
):
    """Delete a user (admin only). Cannot delete admins or users with orders. Also kicks from Discord."""
    if str(user_id) == str(admin.id):
        raise HTTPException(status_code=400, detail="Cannot delete yourself")

    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()

    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    if has_role(user, "admin"):
        raise HTTPException(status_code=400, detail="Cannot delete an admin")

    # Check if user has orders
    order_count = await db.execute(
        select(Order).where(
            or_(Order.customer_id == user_id, Order.booster_id == user_id)
        ).limit(1)
    )
    if order_count.scalar_one_or_none():
        raise HTTPException(
            status_code=400,
            detail="Cannot delete user with order history. Ban them instead.",
        )
    if await db.scalar(select(Referral.id).where(
        or_(Referral.referrer_id == user_id, Referral.referred_id == user_id)
    ).limit(1)):
        # The other one keeps what they were promised, and it says who brought whom.
        raise HTTPException(400, "Cannot delete a user who brought a friend or used the code of one. Ban them instead.")

    # Save user info before deletion for webhook
    discord_id = user.discord_id
    discord_username = user.discord_username

    await db.delete(user)
    await db.commit()

    in_discord = await tell_bot("user-kick", {
        "discord_id": discord_id,
        "discord_username": discord_username,
        "reason": "User deleted via web admin panel",
    }) is not None
    return {"message": _done_in_both(discord_username, "removed", in_discord), "discord": in_discord}
