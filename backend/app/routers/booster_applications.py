"""Booster application endpoints."""

from fastapi import APIRouter, HTTPException, Depends, Header, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from uuid import UUID
from datetime import datetime, timezone
import secrets

from app.config import get_settings
from app.database import get_db
from app.models.advertiser_application import AdvertiserApplication
from app.models.booster_application import BoosterApplication, BoosterApplicationStatus
from app.models.user import User, UserRole
from app.owner import refuse_to_touch
from app.schemas.booster_application import (
    BoosterApplicationReview,
    BoosterApplicationResponse,
    BoosterApplicationMessageUpdate
)
from app.services.applications import account_of, for_discord, for_the_staff
from app.services.auth import has_role
from app.services.bot_webhook import tell_bot
from app.permissions import discord_admin, discord_permission, require_permission, MANAGE_RECRUITMENT


router = APIRouter(tags=["Booster Applications"])
WAITING = (BoosterApplicationStatus.PENDING, BoosterApplicationStatus.REVIEWING)  # for the answer of the staff


def verify_bot_key(x_bot_key: str = Header(...)):
    """Verify bot API key."""
    if not secrets.compare_digest(x_bot_key, get_settings().bot_api_key):
        raise HTTPException(status_code=401, detail="Invalid bot API key")
    return True


def _has_said_since(user: User | None) -> bool:
    """A booster says what they boost in Settings and in Discord. Somebody can have given them the role while their application waited."""
    return user is not None and has_role(user, "booster") and user.said_specialties is not None


# =============================================================================
# ADMIN ENDPOINTS
# =============================================================================

@router.get("/admin/booster-applications", response_model=list[BoosterApplicationResponse])
async def list_applications(
    status: BoosterApplicationStatus | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    admin: User = require_permission(MANAGE_RECRUITMENT),
    db: AsyncSession = Depends(get_db)
):
    """List all booster applications (admin only)."""
    query = select(BoosterApplication).order_by(BoosterApplication.created_at.desc(), BoosterApplication.id)

    if status:
        query = query.where(BoosterApplication.status == status)

    query = query.offset((page - 1) * page_size).limit(page_size)

    result = await db.execute(query)
    applications = result.scalars().all()

    return await for_the_staff(db, "booster", applications)


@router.get("/admin/booster-applications/stats")
async def get_application_stats(
    admin: User = require_permission(MANAGE_RECRUITMENT),
    db: AsyncSession = Depends(get_db)
):
    """How many are pending (admin only)."""
    return {"pending": await db.scalar(select(func.count(BoosterApplication.id)).where(BoosterApplication.status == BoosterApplicationStatus.PENDING))}


@router.get("/admin/booster-applications/{app_id}", response_model=BoosterApplicationResponse)
async def get_application(
    app_id: UUID,
    admin: User = require_permission(MANAGE_RECRUITMENT),
    db: AsyncSession = Depends(get_db)
):
    """Get a specific application (admin only)."""
    result = await db.execute(
        select(BoosterApplication).where(BoosterApplication.id == app_id)
    )
    application = result.scalar_one_or_none()

    if not application:
        raise HTTPException(status_code=404, detail="Application not found")

    return (await for_the_staff(db, "booster", [application]))[0]


@router.delete("/admin/booster-applications/{app_id}")
async def delete_application(
    app_id: UUID,
    admin: User = require_permission(MANAGE_RECRUITMENT),
    db: AsyncSession = Depends(get_db)
):
    """Delete a booster application (admin only). For cleanup purposes."""
    result = await db.execute(
        select(BoosterApplication).where(BoosterApplication.id == app_id)
    )
    application = result.scalar_one_or_none()

    if not application:
        raise HTTPException(status_code=404, detail="Application not found")

    await db.delete(application)
    await db.commit()

    return {"success": True, "message": "Application deleted"}


@router.patch("/admin/booster-applications/{app_id}/review", response_model=BoosterApplicationResponse)
async def review_application(
    app_id: UUID,
    data: BoosterApplicationReview,
    admin: User = require_permission(MANAGE_RECRUITMENT),
    db: AsyncSession = Depends(get_db)
):
    """Review (approve/reject) an application (admin only)."""
    # Another admin can be answering it at this moment, here or in Discord: only the first answer counts
    result = await db.execute(
        select(BoosterApplication).where(BoosterApplication.id == app_id).with_for_update()
    )
    application = result.scalar_one_or_none()

    if not application:
        raise HTTPException(status_code=404, detail="Application not found")

    if application.status in [BoosterApplicationStatus.APPROVED, BoosterApplicationStatus.REJECTED]:
        raise HTTPException(status_code=400, detail="Application has already been reviewed")
    if data.approved:  # it gives them a role
        refuse_to_touch(application.discord_id, admin)

    # Update application status
    application.status = BoosterApplicationStatus.APPROVED if data.approved else BoosterApplicationStatus.REJECTED
    application.reviewed_by = admin.id
    application.reviewed_at = datetime.now(timezone.utc).replace(tzinfo=None)
    application.admin_notes = data.admin_notes

    # If approved, create or update user as booster
    if data.approved:
        user = await account_of(db, application.discord_id)
        keeps_theirs = _has_said_since(user)

        if user:
            from app.models.user import compute_primary_role
            user.roles = list(dict.fromkeys((user.roles or ["customer"]) + ["booster"]))
            user.role = compute_primary_role(user.roles)
        else:
            user = User(
                discord_id=application.discord_id,
                discord_username=application.discord_username,
                role=UserRole.BOOSTER,
                roles=["customer", "booster"],
            )
            db.add(user)
        if not keeps_theirs:
            user.specialties = application.specialties  # the recommendation of a booster looks there

    await db.commit()
    await db.refresh(application)

    # Notify bot to assign role, send DM, and delete Discord message
    await tell_bot("application-result", {
        "application_id": str(application.id),
        "discord_id": application.discord_id,
        "discord_username": application.discord_username,
        "approved": data.approved,
        "admin_notes": application.admin_notes,
        "discord_message_id": application.discord_message_id
    })

    return BoosterApplicationResponse.model_validate(application)


# =============================================================================
# BOT ENDPOINTS
# =============================================================================

@router.get("/bot/applications", dependencies=[Depends(verify_bot_key)])
async def list_bot_applications(
    status: BoosterApplicationStatus | None = None,
    admin: User = discord_permission(MANAGE_RECRUITMENT),
    db: AsyncSession = Depends(get_db),
):
    """For /applications: how many there are of the boosters and of the advertisers, and the newest ones of each, as in the panel."""
    kinds = {
        "booster": (BoosterApplication, status), "advertiser": (AdvertiserApplication, status and status.value),
    }
    said = {}
    for kind, (model, state) in kinds.items():
        wanted = [model.status == state] if state else []
        newest = await db.scalars(select(model).where(*wanted).order_by(model.created_at.desc(), model.id).limit(10))
        said[f"{kind}s"] = {
            "total": await db.scalar(select(func.count(model.id)).where(*wanted)), "applications": await for_the_staff(db, kind, newest.all()),
        }
    return said


@router.get("/bot/booster-applications/waiting", dependencies=[Depends(verify_bot_key)])
async def list_applications_without_message(db: AsyncSession = Depends(get_db)):
    """The ones that the staff has not seen in Discord, which was out when they came, and that nobody has answered."""
    waiting = await db.scalars(
        select(BoosterApplication)
        .where(BoosterApplication.discord_message_id.is_(None), BoosterApplication.status.in_(WAITING))
        .order_by(BoosterApplication.created_at)
    )
    return [for_discord("booster", application) for application in waiting]


@router.patch("/bot/booster-applications/{app_id}/review")
async def review_bot_application(
    app_id: UUID,
    data: BoosterApplicationReview,
    admin_discord_id: str,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key)
):
    """Review an application from Discord bot, by an admin who could do it on the web."""
    admin = await discord_admin(db, admin_discord_id, MANAGE_RECRUITMENT)

    # Another admin can be answering it at this moment, here or on the web: only the first answer counts
    result = await db.execute(
        select(BoosterApplication).where(BoosterApplication.id == app_id).with_for_update()
    )
    application = result.scalar_one_or_none()

    if not application:
        raise HTTPException(status_code=404, detail="Application not found")

    if application.status in [BoosterApplicationStatus.APPROVED, BoosterApplicationStatus.REJECTED]:
        raise HTTPException(status_code=400, detail="Application has already been reviewed")
    if data.approved:  # it gives them a role
        refuse_to_touch(application.discord_id, admin)

    # Update application status
    application.status = BoosterApplicationStatus.APPROVED if data.approved else BoosterApplicationStatus.REJECTED
    application.reviewed_by = admin.id
    application.reviewed_at = datetime.now(timezone.utc).replace(tzinfo=None)
    application.admin_notes = data.admin_notes

    # If approved, create or update user as booster
    if data.approved:
        user = await account_of(db, application.discord_id)
        keeps_theirs = _has_said_since(user)

        if user:
            from app.models.user import compute_primary_role
            user.roles = list(dict.fromkeys((user.roles or ["customer"]) + ["booster"]))
            user.role = compute_primary_role(user.roles)
        else:
            user = User(
                discord_id=application.discord_id,
                discord_username=application.discord_username,
                role=UserRole.BOOSTER,
                roles=["customer", "booster"],
            )
            db.add(user)
        if not keeps_theirs:
            user.specialties = application.specialties  # the recommendation of a booster looks there

    await db.commit()
    await db.refresh(application)

    return {
        "success": True,
        "application_id": str(application.id),
        "status": application.status.value
    }


@router.patch("/bot/booster-applications/{app_id}/message")
async def update_application_message_id(
    app_id: UUID,
    data: BoosterApplicationMessageUpdate,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key)
):
    """Update the Discord message ID for an application."""
    result = await db.execute(
        select(BoosterApplication).where(BoosterApplication.id == app_id).with_for_update()
    )
    application = result.scalar_one_or_none()

    if not application:
        raise HTTPException(status_code=404, detail="Application not found")

    if application.status not in WAITING:  # the bot was writing it meanwhile, and takes it back
        raise HTTPException(status_code=409, detail="Application has already been reviewed")

    application.discord_message_id = data.discord_message_id
    await db.commit()

    return {"success": True, "message_id": data.discord_message_id}
