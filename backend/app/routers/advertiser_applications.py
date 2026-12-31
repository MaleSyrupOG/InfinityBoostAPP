"""Advertiser application endpoints."""

from fastapi import APIRouter, HTTPException, Depends, Header, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from uuid import UUID
from datetime import datetime, timezone
import secrets

from app.config import get_settings
from app.database import get_db
from app.models.advertiser_application import AdvertiserApplication, AdvertiserApplicationStatus
from app.models.user import User, UserRole
from app.owner import refuse_to_touch
from app.schemas.advertiser_application import (
    AdvertiserApplicationReview,
    AdvertiserApplicationResponse,
    AdvertiserApplicationMessageUpdate
)
from app.services.applications import account_of, for_discord, for_the_staff
from app.services.bot_webhook import tell_bot
from app.permissions import discord_admin, require_permission, MANAGE_RECRUITMENT


router = APIRouter(tags=["Advertiser Applications"])
WAITING = (AdvertiserApplicationStatus.PENDING, AdvertiserApplicationStatus.REVIEWING)  # for the answer of the staff


def verify_bot_key(x_bot_key: str = Header(...)):
    """Verify bot API key."""
    if not secrets.compare_digest(x_bot_key, get_settings().bot_api_key):
        raise HTTPException(status_code=401, detail="Invalid bot API key")
    return True


# =============================================================================
# ADMIN ENDPOINTS
# =============================================================================

@router.get("/admin/advertiser-applications", response_model=list[AdvertiserApplicationResponse])
async def list_applications(
    status: AdvertiserApplicationStatus | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    admin: User = require_permission(MANAGE_RECRUITMENT),
    db: AsyncSession = Depends(get_db)
):
    """List all advertiser applications (admin only)."""
    query = select(AdvertiserApplication).order_by(AdvertiserApplication.created_at.desc(), AdvertiserApplication.id)

    if status:
        query = query.where(AdvertiserApplication.status == status.value)

    query = query.offset((page - 1) * page_size).limit(page_size)

    result = await db.execute(query)
    applications = result.scalars().all()

    return await for_the_staff(db, "advertiser", applications)


@router.get("/admin/advertiser-applications/stats")
async def get_application_stats(
    admin: User = require_permission(MANAGE_RECRUITMENT),
    db: AsyncSession = Depends(get_db)
):
    """How many are pending (admin only)."""
    return {"pending": await db.scalar(select(func.count(AdvertiserApplication.id)).where(AdvertiserApplication.status == AdvertiserApplicationStatus.PENDING.value))}


@router.get("/admin/advertiser-applications/{app_id}", response_model=AdvertiserApplicationResponse)
async def get_application(
    app_id: UUID,
    admin: User = require_permission(MANAGE_RECRUITMENT),
    db: AsyncSession = Depends(get_db)
):
    """Get a specific advertiser application (admin only)."""
    result = await db.execute(
        select(AdvertiserApplication).where(AdvertiserApplication.id == app_id)
    )
    application = result.scalar_one_or_none()

    if not application:
        raise HTTPException(status_code=404, detail="Application not found")

    return (await for_the_staff(db, "advertiser", [application]))[0]


@router.delete("/admin/advertiser-applications/{app_id}")
async def delete_application(
    app_id: UUID,
    admin: User = require_permission(MANAGE_RECRUITMENT),
    db: AsyncSession = Depends(get_db)
):
    """Delete an advertiser application (admin only)."""
    result = await db.execute(
        select(AdvertiserApplication).where(AdvertiserApplication.id == app_id)
    )
    application = result.scalar_one_or_none()

    if not application:
        raise HTTPException(status_code=404, detail="Application not found")

    await db.delete(application)
    await db.commit()

    return {"success": True, "message": "Application deleted"}


@router.patch("/admin/advertiser-applications/{app_id}/review", response_model=AdvertiserApplicationResponse)
async def review_application(
    app_id: UUID,
    data: AdvertiserApplicationReview,
    admin: User = require_permission(MANAGE_RECRUITMENT),
    db: AsyncSession = Depends(get_db)
):
    """Review (approve/reject) an advertiser application (admin only)."""
    # Another admin can be answering it at this moment, here or in Discord: only the first answer counts
    result = await db.execute(
        select(AdvertiserApplication).where(AdvertiserApplication.id == app_id).with_for_update()
    )
    application = result.scalar_one_or_none()

    if not application:
        raise HTTPException(status_code=404, detail="Application not found")

    if application.status in [AdvertiserApplicationStatus.APPROVED.value, AdvertiserApplicationStatus.REJECTED.value]:
        raise HTTPException(status_code=400, detail="Application has already been reviewed")
    if data.approved:  # it gives them a role
        refuse_to_touch(application.discord_id, admin)

    # Update application status
    application.status = AdvertiserApplicationStatus.APPROVED.value if data.approved else AdvertiserApplicationStatus.REJECTED.value
    application.reviewed_by = admin.id
    application.reviewed_at = datetime.now(timezone.utc).replace(tzinfo=None)
    application.admin_notes = data.admin_notes

    # If approved, create or update user as advertiser
    if data.approved:
        user = await account_of(db, application.discord_id)

        if user:
            from app.models.user import compute_primary_role
            user.roles = list(dict.fromkeys((user.roles or ["customer"]) + ["advertiser"]))
            user.role = compute_primary_role(user.roles)
        else:
            user = User(
                discord_id=application.discord_id,
                discord_username=application.discord_username,
                role=UserRole.ADVERTISER.value,
                roles=["customer", "advertiser"],
            )
            db.add(user)

    await db.commit()
    await db.refresh(application)

    # Notify bot to assign role, send DM, and delete Discord message
    await tell_bot("advertiser-application-result", {
        "application_id": str(application.id),
        "discord_id": application.discord_id,
        "discord_username": application.discord_username,
        "approved": data.approved,
        "admin_notes": application.admin_notes,
        "discord_message_id": application.discord_message_id
    })

    return AdvertiserApplicationResponse.model_validate(application)


# =============================================================================
# BOT ENDPOINTS
# =============================================================================

@router.get("/bot/advertiser-applications/waiting", dependencies=[Depends(verify_bot_key)])
async def list_applications_without_message(db: AsyncSession = Depends(get_db)):
    """The ones that the staff has not seen in Discord, which was out when they came, and that nobody has answered."""
    waiting = await db.scalars(
        select(AdvertiserApplication)
        .where(AdvertiserApplication.discord_message_id.is_(None), AdvertiserApplication.status.in_(WAITING))
        .order_by(AdvertiserApplication.created_at)
    )
    return [for_discord("advertiser", application) for application in waiting]


@router.patch("/bot/advertiser-applications/{app_id}/review")
async def review_bot_application(
    app_id: UUID,
    data: AdvertiserApplicationReview,
    admin_discord_id: str,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key)
):
    """Review an advertiser application from Discord bot, by an admin who could do it on the web."""
    admin = await discord_admin(db, admin_discord_id, MANAGE_RECRUITMENT)

    # Another admin can be answering it at this moment, here or on the web: only the first answer counts
    result = await db.execute(
        select(AdvertiserApplication).where(AdvertiserApplication.id == app_id).with_for_update()
    )
    application = result.scalar_one_or_none()

    if not application:
        raise HTTPException(status_code=404, detail="Application not found")

    if application.status in [AdvertiserApplicationStatus.APPROVED.value, AdvertiserApplicationStatus.REJECTED.value]:
        raise HTTPException(status_code=400, detail="Application has already been reviewed")
    if data.approved:  # it gives them a role
        refuse_to_touch(application.discord_id, admin)

    # Update application status
    application.status = AdvertiserApplicationStatus.APPROVED.value if data.approved else AdvertiserApplicationStatus.REJECTED.value
    application.reviewed_by = admin.id
    application.reviewed_at = datetime.now(timezone.utc).replace(tzinfo=None)
    application.admin_notes = data.admin_notes

    # If approved, create or update user as advertiser
    if data.approved:
        user = await account_of(db, application.discord_id)

        if user:
            from app.models.user import compute_primary_role
            user.roles = list(dict.fromkeys((user.roles or ["customer"]) + ["advertiser"]))
            user.role = compute_primary_role(user.roles)
        else:
            user = User(
                discord_id=application.discord_id,
                discord_username=application.discord_username,
                role=UserRole.ADVERTISER.value,
                roles=["customer", "advertiser"],
            )
            db.add(user)

    await db.commit()
    await db.refresh(application)

    return {
        "success": True,
        "application_id": str(application.id),
        "status": application.status.value
    }


@router.patch("/bot/advertiser-applications/{app_id}/message")
async def update_application_message_id(
    app_id: UUID,
    data: AdvertiserApplicationMessageUpdate,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key)
):
    """Update the Discord message ID for an advertiser application."""
    result = await db.execute(
        select(AdvertiserApplication).where(AdvertiserApplication.id == app_id).with_for_update()
    )
    application = result.scalar_one_or_none()

    if not application:
        raise HTTPException(status_code=404, detail="Application not found")

    if application.status not in WAITING:  # the bot was writing it meanwhile, and takes it back
        raise HTTPException(status_code=409, detail="Application has already been reviewed")

    application.discord_message_id = data.discord_message_id
    await db.commit()

    return {"success": True, "message_id": data.discord_message_id}
