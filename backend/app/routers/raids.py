"""The runs of a raid: their public pages, the panel of the admins of the orders and what the bot shows in Discord."""
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Path
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.order import Region
from app.models.raid import RaidRun
from app.models.user import User
from app.permissions import MANAGE_ORDERS, require_permission
from app.routers.bot import verify_bot_key
from app.schemas.raid import AdminRun, AdminRuns, BotRun, PublicRun, RunEdit, RunForm, RunMessage, RunMove, RunVersion, RunWrite
from app.services import raid_runs
from app.validation import MAX_NUMBER

router = APIRouter(prefix="/raids", tags=["Raid runs"])
admin_router = APIRouter(prefix="/admin/raids", tags=["Admin - Raid runs"])
bot_router = APIRouter(prefix="/bot/raids", tags=["Bot Integration"], dependencies=[Depends(verify_bot_key)])

RunNumber = Annotated[int, Path(ge=1, le=MAX_NUMBER)]


@router.get("", response_model=list[PublicRun])
async def list_runs(service_id: UUID | None = None, region: Region | None = None, db: AsyncSession = Depends(get_db)):
    """The runs that come, the next one first. No authentication required."""
    return await raid_runs.coming_runs(db, service_id, region)


@router.get("/{number}", response_model=PublicRun)
async def get_run(number: RunNumber, db: AsyncSession = Depends(get_db)):
    """One run, also if it is over. No authentication required."""
    return await raid_runs.one_run(db, number)


# ------------------------------------------------------------------------------------------- the panel


@admin_router.get("", response_model=AdminRuns)
async def list_admin_runs(
    ended: bool = False, admin: User = require_permission(MANAGE_ORDERS), db: AsyncSession = Depends(get_db),
):
    return AdminRuns(runs=await raid_runs.listed_for_admins(db, ended=ended))


@admin_router.get("/form", response_model=RunForm)
async def get_run_form(admin: User = require_permission(MANAGE_ORDERS), db: AsyncSession = Depends(get_db)):
    """What there is to choose in the form of a run."""
    return await raid_runs.run_form(db)


async def _saved(db: AsyncSession, run: RaidRun, tasks: BackgroundTasks) -> AdminRun:
    await db.commit()
    raid_runs.announce_run(run, tasks)
    return (await raid_runs.admin_runs(db, [run]))[0]


@admin_router.post("", response_model=AdminRun)
async def schedule_run(
    data: RunWrite, tasks: BackgroundTasks, admin: User = require_permission(MANAGE_ORDERS), db: AsyncSession = Depends(get_db),
):
    """Schedule a run. Its prices are copied from the list of the raid, with the ones that the admin wrote for it."""
    return await _saved(db, await raid_runs.schedule_run(db, data, admin), tasks)


@admin_router.put("/{number}", response_model=AdminRun)
async def edit_run(
    number: RunNumber, data: RunEdit, tasks: BackgroundTasks, admin: User = require_permission(MANAGE_ORDERS),
    db: AsyncSession = Depends(get_db),
):
    """Change a run. 409 with the reason for what cannot change any more: somebody has bought a seat, or signed up."""
    return await _saved(db, await raid_runs.edit_run(db, number, data, admin), tasks)


@admin_router.post("/{number}/move", response_model=AdminRun)
async def move_run(
    number: RunNumber, data: RunMove, tasks: BackgroundTasks, admin: User = require_permission(MANAGE_ORDERS),
    db: AsyncSession = Depends(get_db),
):
    """Give a run another date. The limit to cancel and the close of the sales keep their distance from it."""
    return await _saved(db, await raid_runs.move_run(db, number, data, admin), tasks)


@admin_router.post("/{number}/cancel", response_model=AdminRun)
async def cancel_run(
    number: RunNumber, data: RunVersion, tasks: BackgroundTasks, admin: User = require_permission(MANAGE_ORDERS),
    db: AsyncSession = Depends(get_db),
):
    """Cancel a run. It is final."""
    return await _saved(db, await raid_runs.cancel_run(db, number, data, admin), tasks)


# ------------------------------------------------------------------------------------------- Discord


@bot_router.get("", response_model=list[BotRun])
async def list_bot_runs(db: AsyncSession = Depends(get_db)):
    """What the bot shows: the runs that come, and the ones that have a message which does not say yet how they ended."""
    return await raid_runs.runs_for_discord(db)


@bot_router.put("/{number}/message")
async def save_run_message(number: RunNumber, data: RunMessage, db: AsyncSession = Depends(get_db)):
    """Where the message of a run is. Null: it says that the run is over, and it needs no more changes."""
    run = await db.scalar(select(RaidRun).where(RaidRun.number == number).with_for_update())
    if not run:
        raise HTTPException(404, "This run does not exist")
    run.message_id = data.message_id
    await db.commit()
    return {"success": True}
