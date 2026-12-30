"""Booster application endpoints."""

from fastapi import APIRouter, HTTPException, Depends, Header, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from uuid import UUID
from datetime import datetime, timezone
import secrets

from app.config import get_settings
from app.middleware import rate_limit_submissions
from app.database import get_db
from app.models.advertiser_application import AdvertiserApplication
from app.models.booster_application import BoosterApplication, BoosterApplicationStatus
from app.models.user import User, UserRole
from app.owner import refuse_to_touch
from app.schemas.advertiser_application import AdvertiserApplicationResponse
from app.schemas.booster_application import (
    BoosterApplicationCreate,
    BoosterApplicationForm,
    BoosterApplicationReview,
    BoosterApplicationResponse,
    BoosterApplicationStatusCheck,
    BoosterApplicationMessageUpdate
)
from app.services.auth import TO_APPLY, get_admin_user, get_current_user, has_role, refuse_outside_the_server
from app.services.bot_webhook import tell_bot
from app.permissions import discord_admin, discord_permission, require_permission, MANAGE_RECRUITMENT


router = APIRouter(tags=["Booster Applications"])
WAITING = (BoosterApplicationStatus.PENDING, BoosterApplicationStatus.REVIEWING)  # for the answer of the staff


def verify_bot_key(x_bot_key: str = Header(...)):
    """Verify bot API key."""
    if not secrets.compare_digest(x_bot_key, get_settings().bot_api_key):
        raise HTTPException(status_code=401, detail="Invalid bot API key")
    return True


def _for_discord(application: BoosterApplication) -> dict:
    """What the staff reads there: all that was sent, as with the command, and when."""
    saved = BoosterApplicationResponse.model_validate(application)
    return {
        "application_id": str(application.id),
        **saved.model_dump(mode="json", include={*BoosterApplicationCreate.model_fields, "created_at"}),
    }


def _has_said_since(user: User | None) -> bool:
    """A booster says what they boost in Settings and in Discord. Somebody can have given them the role while their application waited."""
    return user is not None and has_role(user, "booster") and user.said_specialties is not None


# =============================================================================
# WHO APPLIES
# =============================================================================

@router.post("/booster-applications", response_model=BoosterApplicationResponse)
async def submit_application(
    data: BoosterApplicationForm,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    _rl=Depends(rate_limit_submissions),
):
    """Apply to be a booster. The application is of the account that sends it, whatever else it says: a yes gives a role."""
    if has_role(user, "booster"):
        raise HTTPException(
            status_code=400,
            detail="You are already a booster! No need to reapply."
        )
    await refuse_outside_the_server(user.discord_id, TO_APPLY)

    # Check for pending/reviewing applications (block duplicates, but allow reapply after rejection)
    existing = await db.execute(
        select(BoosterApplication).where(
            BoosterApplication.discord_id == user.discord_id,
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
        discord_id=user.discord_id,
        discord_username=user.discord_username,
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

    # If Discord is out, the bot finds it later: it has no message
    await tell_bot("new-application", _for_discord(application))

    return BoosterApplicationResponse.model_validate(application)


@router.get("/booster-applications/check/{discord_id}", response_model=BoosterApplicationStatusCheck)
async def check_application_status(
    discord_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    """Check if a user has already applied and their current status. Only for themselves."""
    if discord_id != user.discord_id:
        raise HTTPException(status_code=403, detail="You can only ask about your own application")
    return await _application_status(db, discord_id)


@router.get(
    "/bot/booster-applications/check/{discord_id}", response_model=BoosterApplicationStatusCheck, dependencies=[Depends(verify_bot_key)],
)
async def bot_check_application_status(discord_id: str, db: AsyncSession = Depends(get_db)):
    """The same for whoever applies in Discord."""
    return await _application_status(db, discord_id)


async def _application_status(db: AsyncSession, discord_id: str) -> BoosterApplicationStatusCheck:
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
    query = select(BoosterApplication).order_by(BoosterApplication.created_at.desc(), BoosterApplication.id)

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
    if data.approved:  # it gives them a role
        refuse_to_touch(application.discord_id, admin)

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


@router.get("/bot/applications", dependencies=[Depends(verify_bot_key)])
async def list_bot_applications(
    status: BoosterApplicationStatus | None = None,
    admin: User = discord_permission(MANAGE_RECRUITMENT),
    db: AsyncSession = Depends(get_db),
):
    """For /applications: how many there are of the boosters and of the advertisers, and the newest ones of each, as in the panel."""
    kinds = {
        "boosters": (BoosterApplication, BoosterApplicationResponse, status),
        "advertisers": (AdvertiserApplication, AdvertiserApplicationResponse, status and status.value),
    }
    said = {}
    for kind, (model, view, state) in kinds.items():
        wanted = [model.status == state] if state else []
        newest = await db.scalars(select(model).where(*wanted).order_by(model.created_at.desc(), model.id).limit(10))
        said[kind] = {
            "total": await db.scalar(select(func.count(model.id)).where(*wanted)), "applications": [view.model_validate(one) for one in newest],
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
    return [_for_discord(application) for application in waiting]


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
        user_result = await db.execute(
            select(User).where(User.discord_id == application.discord_id)
        )
        user = user_result.scalar_one_or_none()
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
