"""Advertiser application endpoints."""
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
from app.models.advertiser_application import AdvertiserApplication, AdvertiserApplicationStatus
from app.models.user import User, UserRole
from app.schemas.advertiser_application import (
    AdvertiserApplicationCreate,
    AdvertiserApplicationReview,
    AdvertiserApplicationResponse,
    AdvertiserApplicationStatusCheck,
    AdvertiserApplicationMessageUpdate
)
from app.services.auth import get_admin_user, has_role
from app.permissions import require_permission, MANAGE_RECRUITMENT


router = APIRouter(tags=["Advertiser Applications"])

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

@router.post("/advertiser-applications", response_model=AdvertiserApplicationResponse)
async def submit_application(
    data: AdvertiserApplicationCreate,
    db: AsyncSession = Depends(get_db),
    _rl=Depends(rate_limit_submissions),
):
    """Submit an advertiser application (public endpoint)."""
    # Check if user already has advertiser role
    user_result = await db.execute(
        select(User).where(User.discord_id == data.discord_id)
    )
    user = user_result.scalar_one_or_none()
    if user and has_role(user, "advertiser"):
        raise HTTPException(
            status_code=400,
            detail="You are already an advertiser! No need to reapply."
        )

    # Check for pending/reviewing applications (block duplicates, but allow reapply after rejection)
    existing = await db.execute(
        select(AdvertiserApplication).where(
            AdvertiserApplication.discord_id == data.discord_id,
            AdvertiserApplication.status.in_([
                AdvertiserApplicationStatus.PENDING.value,
                AdvertiserApplicationStatus.REVIEWING.value
            ])
        )
    )
    if existing.scalar_one_or_none():
        raise HTTPException(
            status_code=400,
            detail="You already have a pending application. Please wait for review."
        )

    # Create application
    application = AdvertiserApplication(
        discord_id=data.discord_id,
        discord_username=data.discord_username,
        character_name=data.character_name,
        character_realm=data.character_realm,
        region=data.region,
        experience_level=data.experience_level,
        previous_communities=data.previous_communities,
        languages=data.languages,
        availability=data.availability,
        why_join=data.why_join,
        status=AdvertiserApplicationStatus.PENDING.value
    )

    db.add(application)
    await db.commit()
    await db.refresh(application)

    # Notify bot to post in applications channel
    try:
        async with httpx.AsyncClient() as client:
            await client.post(
                f"{BOT_WEBHOOK_URL}/webhook/new-advertiser-application",
                json={
                    "application_id": str(application.id),
                    "discord_id": application.discord_id,
                    "discord_username": application.discord_username,
                    "character_name": application.character_name,
                    "character_realm": application.character_realm,
                    "region": application.region,
                    "experience_level": application.experience_level,
                    "languages": application.languages,
                    "availability": application.availability,
                },
                headers={"X-Bot-Key": get_settings().bot_api_key},
                timeout=10.0
            )
    except httpx.HTTPError as e:
        logger.warning("Failed to notify bot of advertiser application event: %s", e)

    return AdvertiserApplicationResponse.model_validate(application)


@router.get("/advertiser-applications/check/{discord_id}", response_model=AdvertiserApplicationStatusCheck)
async def check_application_status(
    discord_id: str,
    db: AsyncSession = Depends(get_db)
):
    """Check if a user has already applied as advertiser."""
    # Check if user already has advertiser role
    user_result = await db.execute(
        select(User).where(User.discord_id == discord_id)
    )
    user = user_result.scalar_one_or_none()
    is_advertiser = user and has_role(user, "advertiser")

    # Get the most recent application
    result = await db.execute(
        select(AdvertiserApplication)
        .where(AdvertiserApplication.discord_id == discord_id)
        .order_by(AdvertiserApplication.created_at.desc())
    )
    application = result.scalars().first()

    if not application:
        return AdvertiserApplicationStatusCheck(
            has_applied=False,
            can_reapply=not is_advertiser
        )

    # Check if there's a pending/reviewing application
    has_pending = application.status in [
        AdvertiserApplicationStatus.PENDING.value,
        AdvertiserApplicationStatus.REVIEWING.value
    ]

    # Can reapply only if: not an advertiser AND no pending application
    can_reapply = not is_advertiser and not has_pending

    return AdvertiserApplicationStatusCheck(
        has_applied=True,
        status=application.status,
        applied_at=application.created_at,
        can_reapply=can_reapply
    )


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
    query = select(AdvertiserApplication).order_by(AdvertiserApplication.created_at.desc())

    if status:
        query = query.where(AdvertiserApplication.status == status.value)

    query = query.offset((page - 1) * page_size).limit(page_size)

    result = await db.execute(query)
    applications = result.scalars().all()

    return [AdvertiserApplicationResponse.model_validate(app) for app in applications]


@router.get("/admin/advertiser-applications/stats")
async def get_application_stats(
    admin: User = require_permission(MANAGE_RECRUITMENT),
    db: AsyncSession = Depends(get_db)
):
    """Get advertiser application statistics (admin only)."""
    pending_result = await db.execute(
        select(func.count()).select_from(AdvertiserApplication).where(
            AdvertiserApplication.status == AdvertiserApplicationStatus.PENDING.value
        )
    )
    pending = pending_result.scalar() or 0

    reviewing_result = await db.execute(
        select(func.count()).select_from(AdvertiserApplication).where(
            AdvertiserApplication.status == AdvertiserApplicationStatus.REVIEWING.value
        )
    )
    reviewing = reviewing_result.scalar() or 0

    approved_result = await db.execute(
        select(func.count()).select_from(AdvertiserApplication).where(
            AdvertiserApplication.status == AdvertiserApplicationStatus.APPROVED.value
        )
    )
    approved = approved_result.scalar() or 0

    rejected_result = await db.execute(
        select(func.count()).select_from(AdvertiserApplication).where(
            AdvertiserApplication.status == AdvertiserApplicationStatus.REJECTED.value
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

    return AdvertiserApplicationResponse.model_validate(application)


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

    # Update application status
    application.status = AdvertiserApplicationStatus.APPROVED.value if data.approved else AdvertiserApplicationStatus.REJECTED.value
    application.reviewed_by = admin.id
    application.reviewed_at = datetime.now(timezone.utc).replace(tzinfo=None)
    application.admin_notes = data.admin_notes

    # If approved, create or update user as advertiser
    if data.approved:
        user_result = await db.execute(
            select(User).where(User.discord_id == application.discord_id)
        )
        user = user_result.scalar_one_or_none()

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
    try:
        async with httpx.AsyncClient() as client:
            await client.post(
                f"{BOT_WEBHOOK_URL}/webhook/advertiser-application-result",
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
        logger.warning("Failed to notify bot of advertiser application event: %s", e)

    return AdvertiserApplicationResponse.model_validate(application)


# =============================================================================
# BOT ENDPOINTS
# =============================================================================

@router.post("/bot/advertiser-applications", response_model=AdvertiserApplicationResponse)
async def submit_bot_application(
    data: AdvertiserApplicationCreate,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key)
):
    """Submit an advertiser application from Discord bot."""
    # Check if user already has advertiser role
    user_result = await db.execute(
        select(User).where(User.discord_id == data.discord_id)
    )
    user = user_result.scalar_one_or_none()
    if user and has_role(user, "advertiser"):
        raise HTTPException(
            status_code=400,
            detail="You are already an advertiser! No need to reapply."
        )

    # Check for pending/reviewing applications
    existing = await db.execute(
        select(AdvertiserApplication).where(
            AdvertiserApplication.discord_id == data.discord_id,
            AdvertiserApplication.status.in_([
                AdvertiserApplicationStatus.PENDING.value,
                AdvertiserApplicationStatus.REVIEWING.value
            ])
        )
    )
    if existing.scalar_one_or_none():
        raise HTTPException(
            status_code=400,
            detail="You already have a pending application. Please wait for review."
        )

    # Create application
    application = AdvertiserApplication(
        discord_id=data.discord_id,
        discord_username=data.discord_username,
        character_name=data.character_name,
        character_realm=data.character_realm,
        region=data.region,
        experience_level=data.experience_level,
        previous_communities=data.previous_communities,
        languages=data.languages,
        availability=data.availability,
        why_join=data.why_join,
        status=AdvertiserApplicationStatus.PENDING.value
    )

    db.add(application)
    await db.commit()
    await db.refresh(application)

    return AdvertiserApplicationResponse.model_validate(application)


@router.patch("/bot/advertiser-applications/{app_id}/review")
async def review_bot_application(
    app_id: UUID,
    data: AdvertiserApplicationReview,
    admin_discord_id: str,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key)
):
    """Review an advertiser application from Discord bot."""
    # Another admin can be answering it at this moment, here or on the web: only the first answer counts
    result = await db.execute(
        select(AdvertiserApplication).where(AdvertiserApplication.id == app_id).with_for_update()
    )
    application = result.scalar_one_or_none()

    if not application:
        raise HTTPException(status_code=404, detail="Application not found")

    if application.status in [AdvertiserApplicationStatus.APPROVED.value, AdvertiserApplicationStatus.REJECTED.value]:
        raise HTTPException(status_code=400, detail="Application has already been reviewed")

    # Find admin user
    admin_result = await db.execute(
        select(User).where(User.discord_id == admin_discord_id)
    )
    admin = admin_result.scalar_one_or_none()

    # Update application status
    application.status = AdvertiserApplicationStatus.APPROVED.value if data.approved else AdvertiserApplicationStatus.REJECTED.value
    application.reviewed_by = admin.id if admin else None
    application.reviewed_at = datetime.now(timezone.utc).replace(tzinfo=None)
    application.admin_notes = data.admin_notes

    # If approved, create or update user as advertiser
    if data.approved:
        user_result = await db.execute(
            select(User).where(User.discord_id == application.discord_id)
        )
        user = user_result.scalar_one_or_none()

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
        select(AdvertiserApplication).where(AdvertiserApplication.id == app_id)
    )
    application = result.scalar_one_or_none()

    if not application:
        raise HTTPException(status_code=404, detail="Application not found")

    application.discord_message_id = data.discord_message_id
    await db.commit()

    return {"success": True, "message_id": data.discord_message_id}
