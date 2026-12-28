"""Booster application endpoints."""
import logging

from fastapi import APIRouter, HTTPException, Depends, Header, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from uuid import UUID
from datetime import datetime, timezone
import secrets
import httpx

logger = logging.getLogger(__name__)

from app.config import get_settings
from app.middleware import rate_limit_submissions
from app.database import get_db
from app.models.booster_application import BoosterApplication, BoosterApplicationStatus
from app.models.user import User, UserRole
from app.schemas.booster_application import (
    BoosterApplicationCreate,
    BoosterApplicationReview,
    BoosterApplicationResponse,
    BoosterApplicationStatusCheck,
    BoosterApplicationMessageUpdate
)
from app.services.auth import get_admin_user, has_role
from app.permissions import discord_admin, discord_permission, require_permission, MANAGE_RECRUITMENT


router = APIRouter(tags=["Booster Applications"])

_settings = get_settings()
BOT_WEBHOOK_URL = _settings.bot_webhook_url


def verify_bot_key(x_bot_key: str = Header(...)):
    """Verify bot API key."""
    if not secrets.compare_digest(x_bot_key, get_settings().bot_api_key):
        raise HTTPException(status_code=401, detail="Invalid bot API key")
    return True


# =============================================================================
# PUBLIC ENDPOINTS
# =============================================================================

@router.post("/booster-applications", response_model=BoosterApplicationResponse)
async def submit_application(
    data: BoosterApplicationCreate,
    db: AsyncSession = Depends(get_db),
    _rl=Depends(rate_limit_submissions),
):
    """Submit a booster application (public endpoint)."""
    # Check if user already has booster role
    user_result = await db.execute(
        select(User).where(User.discord_id == data.discord_id)
    )
    user = user_result.scalar_one_or_none()
    if user and has_role(user, "booster"):
        raise HTTPException(
            status_code=400,
            detail="You are already a booster! No need to reapply."
        )

    # Check for pending/reviewing applications (block duplicates, but allow reapply after rejection)
    existing = await db.execute(
        select(BoosterApplication).where(
            BoosterApplication.discord_id == data.discord_id,
            BoosterApplication.status.in_([
                BoosterApplicationStatus.PENDING,
                BoosterApplicationStatus.REVIEWING
            ])
        )
    )
    if existing.scalar_one_or_none():
        raise HTTPException(
            status_code=400,
            detail="You already have a pending application. Please wait for review."
        )

    # Create application
    application = BoosterApplication(
        discord_id=data.discord_id,
        discord_username=data.discord_username,
        character_name=data.character_name,
        character_realm=data.character_realm,
        region=data.region,
        experience_description=data.experience_description,
        specialties=data.specialties,
        hours_per_week=data.hours_per_week,
        raiderio_url=data.raiderio_url,
        warcraftlogs_url=data.warcraftlogs_url,
        payment_preference=data.payment_preference,
        status=BoosterApplicationStatus.PENDING
    )

    db.add(application)
    await db.commit()
    await db.refresh(application)

    # Notify bot to post in applications channel
    try:
        async with httpx.AsyncClient() as client:
            await client.post(
                f"{BOT_WEBHOOK_URL}/webhook/new-application",
                json={
                    "application_id": str(application.id),
                    "discord_id": application.discord_id,
                    "discord_username": application.discord_username,
                    "character_name": application.character_name,
                    "character_realm": application.character_realm,
                    "region": application.region,
                    "specialties": application.specialties,
                    "hours_per_week": application.hours_per_week,
                    "raiderio_url": application.raiderio_url,
                    "warcraftlogs_url": application.warcraftlogs_url,
                },
                headers={"X-Bot-Key": get_settings().bot_api_key},
                timeout=10.0
            )
    except httpx.HTTPError as e:
        logger.warning("Failed to notify bot of application event: %s", e)

    return BoosterApplicationResponse.model_validate(application)


@router.get("/booster-applications/check/{discord_id}", response_model=BoosterApplicationStatusCheck)
async def check_application_status(
    discord_id: str,
    db: AsyncSession = Depends(get_db)
):
    """Check if a user has already applied and their current status."""
    # Check if user already has booster role
    user_result = await db.execute(
        select(User).where(User.discord_id == discord_id)
    )
    user = user_result.scalar_one_or_none()
    is_booster = user and has_role(user, "booster")

    # Get the most recent application
    result = await db.execute(
        select(BoosterApplication)
        .where(BoosterApplication.discord_id == discord_id)
        .order_by(BoosterApplication.created_at.desc())
    )
    application = result.scalars().first()

    if not application:
        return BoosterApplicationStatusCheck(
            has_applied=False,
            can_reapply=not is_booster
        )

    # Check if there's a pending/reviewing application
    has_pending = application.status in [
        BoosterApplicationStatus.PENDING,
        BoosterApplicationStatus.REVIEWING
    ]

    # Can reapply only if: not a booster AND no pending application
    can_reapply = not is_booster and not has_pending

    return BoosterApplicationStatusCheck(
        has_applied=True,
        status=application.status,
        applied_at=application.created_at,
        can_reapply=can_reapply
    )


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
    query = select(BoosterApplication).order_by(BoosterApplication.created_at.desc())

    if status:
        query = query.where(BoosterApplication.status == status)

    query = query.offset((page - 1) * page_size).limit(page_size)

    result = await db.execute(query)
    applications = result.scalars().all()

    return [BoosterApplicationResponse.model_validate(app) for app in applications]


@router.get("/admin/booster-applications/stats")
async def get_application_stats(
    admin: User = require_permission(MANAGE_RECRUITMENT),
    db: AsyncSession = Depends(get_db)
):
    """Get application statistics (admin only)."""
    # Count by status
    pending_result = await db.execute(
        select(func.count()).select_from(BoosterApplication).where(
            BoosterApplication.status == BoosterApplicationStatus.PENDING
        )
    )
    pending = pending_result.scalar() or 0

    reviewing_result = await db.execute(
        select(func.count()).select_from(BoosterApplication).where(
            BoosterApplication.status == BoosterApplicationStatus.REVIEWING
        )
    )
    reviewing = reviewing_result.scalar() or 0

    approved_result = await db.execute(
        select(func.count()).select_from(BoosterApplication).where(
            BoosterApplication.status == BoosterApplicationStatus.APPROVED
        )
    )
    approved = approved_result.scalar() or 0

    rejected_result = await db.execute(
        select(func.count()).select_from(BoosterApplication).where(
            BoosterApplication.status == BoosterApplicationStatus.REJECTED
        )
    )
    rejected = rejected_result.scalar() or 0

    return {
        "pending": pending,
        "reviewing": reviewing,
        "approved": approved,
        "rejected": rejected,
        "total": pending + reviewing + approved + rejected
    }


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

    return BoosterApplicationResponse.model_validate(application)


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

    # Update application status
    application.status = BoosterApplicationStatus.APPROVED if data.approved else BoosterApplicationStatus.REJECTED
    application.reviewed_by = admin.id
    application.reviewed_at = datetime.now(timezone.utc).replace(tzinfo=None)
    application.admin_notes = data.admin_notes

    # If approved, create or update user as booster
    if data.approved:
        user_result = await db.execute(
            select(User).where(User.discord_id == application.discord_id)
        )
        user = user_result.scalar_one_or_none()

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

    await db.commit()
    await db.refresh(application)

    # Notify bot to assign role, send DM, and delete Discord message
    try:
        async with httpx.AsyncClient() as client:
            await client.post(
                f"{BOT_WEBHOOK_URL}/webhook/application-result",
                json={
                    "application_id": str(application.id),
                    "discord_id": application.discord_id,
                    "discord_username": application.discord_username,
                    "approved": data.approved,
                    "admin_notes": data.admin_notes,
                    "discord_message_id": application.discord_message_id
                },
                headers={"X-Bot-Key": get_settings().bot_api_key},
                timeout=10.0
            )
    except httpx.HTTPError as e:
        logger.warning("Failed to notify bot of application event: %s", e)

    return BoosterApplicationResponse.model_validate(application)


# =============================================================================
# BOT ENDPOINTS
# =============================================================================

@router.post("/bot/booster-applications", response_model=BoosterApplicationResponse)
async def submit_bot_application(
    data: BoosterApplicationCreate,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key)
):
    """Submit a booster application from Discord bot."""
    # Check if user already has booster role
    user_result = await db.execute(
        select(User).where(User.discord_id == data.discord_id)
    )
    user = user_result.scalar_one_or_none()
    if user and has_role(user, "booster"):
        raise HTTPException(
            status_code=400,
            detail="You are already a booster! No need to reapply."
        )

    # Check for pending/reviewing applications (block duplicates, but allow reapply after rejection)
    existing = await db.execute(
        select(BoosterApplication).where(
            BoosterApplication.discord_id == data.discord_id,
            BoosterApplication.status.in_([
                BoosterApplicationStatus.PENDING,
                BoosterApplicationStatus.REVIEWING
            ])
        )
    )
    if existing.scalar_one_or_none():
        raise HTTPException(
            status_code=400,
            detail="You already have a pending application. Please wait for review."
        )

    # Create application
    application = BoosterApplication(
        discord_id=data.discord_id,
        discord_username=data.discord_username,
        character_name=data.character_name,
        character_realm=data.character_realm,
        region=data.region,
        experience_description=data.experience_description,
        specialties=data.specialties,
        hours_per_week=data.hours_per_week,
        raiderio_url=data.raiderio_url,
        warcraftlogs_url=data.warcraftlogs_url,
        payment_preference=data.payment_preference,
        status=BoosterApplicationStatus.PENDING
    )

    db.add(application)
    await db.commit()
    await db.refresh(application)

    return BoosterApplicationResponse.model_validate(application)


@router.get(
    "/bot/booster-applications", response_model=list[BoosterApplicationResponse], dependencies=[Depends(verify_bot_key)],
)
async def list_bot_applications(
    status: BoosterApplicationStatus | None = None,
    admin: User = discord_permission(MANAGE_RECRUITMENT),
    db: AsyncSession = Depends(get_db),
):
    """The list of the panel, for /applications."""
    return await list_applications(status, 1, 50, admin, db)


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

    # Update application status
    application.status = BoosterApplicationStatus.APPROVED if data.approved else BoosterApplicationStatus.REJECTED
    application.reviewed_by = admin.id
    application.reviewed_at = datetime.now(timezone.utc).replace(tzinfo=None)
    application.admin_notes = data.admin_notes

    # If approved, create or update user as booster
    if data.approved:
        user_result = await db.execute(
            select(User).where(User.discord_id == application.discord_id)
        )
        user = user_result.scalar_one_or_none()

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
        select(BoosterApplication).where(BoosterApplication.id == app_id)
    )
    application = result.scalar_one_or_none()

    if not application:
        raise HTTPException(status_code=404, detail="Application not found")

    application.discord_message_id = data.discord_message_id
    await db.commit()

    return {"success": True, "message_id": data.discord_message_id}
