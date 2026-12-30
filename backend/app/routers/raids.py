"""The runs of a raid: their public pages, the panel of the admins of the orders, who boosts in them and what the bot shows in Discord."""
from collections.abc import Callable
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
from app.schemas.raid import (
    AcceptBooster, AdminRun, AdminRuns, BotRun, ChannelIds, LeaderChoice, PublicRun, RunCrew, RunEdit, RunForBooster, RunForm, RunMessage,
    RunMove, RunVersion, RunWrite, SignupWrite, SpecChange,
)
from app.services import raid_crew, raid_notices, raid_runs
from app.services.auth import discord_account, get_current_user
from app.validation import MAX_NUMBER, DiscordId

router = APIRouter(prefix="/raids", tags=["Raid runs"])
admin_router = APIRouter(prefix="/admin/raids", tags=["Admin - Raid runs"])
booster_router = APIRouter(prefix="/booster/raids", tags=["Raid runs"])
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


async def _save(db: AsyncSession, run: RaidRun, by: User, tasks: BackgroundTasks) -> None:
    """The commit of every change of a run. After it, its message and its channel follow in Discord, and whoever has to know it hears it."""
    await db.flush()
    now = await raid_runs.as_it_is(db, run)  # while it is locked: the next change is told by whoever makes it
    await db.commit()
    raid_runs.announce_run(run, tasks)
    await raid_notices.tell_change(db, run, now, by, tasks)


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


async def _saved(db: AsyncSession, run: RaidRun, admin: User, tasks: BackgroundTasks) -> AdminRun:
    await _save(db, run, admin, tasks)
    answer, = await raid_runs.admin_runs(db, [run])
    await db.commit()  # it only read: Discord is told after the answer, which can take seconds, and needs no connection
    return answer


@admin_router.post("", response_model=AdminRun)
async def schedule_run(
    data: RunWrite, tasks: BackgroundTasks, admin: User = require_permission(MANAGE_ORDERS), db: AsyncSession = Depends(get_db),
):
    """Schedule a run. Its prices are copied from the list of the raid, with the ones that the admin wrote for it."""
    return await _saved(db, await raid_runs.schedule_run(db, data, admin), admin, tasks)


@admin_router.put("/{number}", response_model=AdminRun)
async def edit_run(
    number: RunNumber, data: RunEdit, tasks: BackgroundTasks, admin: User = require_permission(MANAGE_ORDERS),
    db: AsyncSession = Depends(get_db),
):
    """Change a run. 409 with the reason for what cannot change any more: somebody has bought a seat, or signed up."""
    return await _saved(db, await raid_runs.edit_run(db, number, data, admin), admin, tasks)


@admin_router.post("/{number}/move", response_model=AdminRun)
async def move_run(
    number: RunNumber, data: RunMove, tasks: BackgroundTasks, admin: User = require_permission(MANAGE_ORDERS),
    db: AsyncSession = Depends(get_db),
):
    """Give a run another date. The limit to cancel and the close of the sales keep their distance from it."""
    return await _saved(db, await raid_runs.move_run(db, number, data, admin), admin, tasks)


@admin_router.post("/{number}/cancel", response_model=AdminRun)
async def cancel_run(
    number: RunNumber, data: RunVersion, tasks: BackgroundTasks, admin: User = require_permission(MANAGE_ORDERS),
    db: AsyncSession = Depends(get_db),
):
    """Cancel a run. It is final."""
    return await _saved(db, await raid_runs.cancel_run(db, number, data, admin), admin, tasks)


# ------------------------------------------------------------------------------------- who boosts in one


@booster_router.get("", response_model=list[RunForBooster])
async def list_runs_of_booster(who: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """The runs that come, and the ones where whoever asks is in, waits or leads."""
    return await raid_crew.runs_of_booster(db, who)


async def _who_presses(discord_id: DiscordId, db: AsyncSession = Depends(get_db)) -> User:
    """Whoever uses a button of the bot. What they can do is of their account, as on the web."""
    who = await discord_account(db, discord_id)
    if who.is_banned:
        raise HTTPException(403, raid_crew.SUSPENDED)
    return who


async def _as_they_read(db: AsyncSession, number: int, who: User) -> RunCrew:
    page = await raid_crew.crew_of(db, number, who)
    await db.commit()  # as in _saved
    return page


def _add_crew_routes(to: APIRouter, asks: Callable) -> None:
    """The same routes for the web and for Discord: only how each one says who asks is different. All of them answer with the run as
    whoever asks can read it."""

    @to.get("/{number}/crew", response_model=RunCrew)
    async def get_crew(number: RunNumber, who: User = Depends(asks), db: AsyncSession = Depends(get_db)):
        """What a run needs and what it pays. Who goes, for the ones who are in it, and who waits, for who answers them."""
        return await raid_crew.crew_of(db, number, who)

    @to.put("/{number}/signup", response_model=RunCrew)
    async def sign_up(
        number: RunNumber, data: SignupWrite, tasks: BackgroundTasks, who: User = Depends(asks), db: AsyncSession = Depends(get_db),
    ):
        """Sign up, or correct it while nobody has answered. 409 with the reason why they cannot."""
        await _save(db, await raid_crew.sign_up(db, number, data, who), who, tasks)
        return await _as_they_read(db, number, who)

    @to.post("/{number}/withdraw", response_model=RunCrew)
    async def withdraw(number: RunNumber, tasks: BackgroundTasks, who: User = Depends(asks), db: AsyncSession = Depends(get_db)):
        """Stop waiting, or say that they cannot come."""
        await _save(db, await raid_crew.withdraw(db, number, who), who, tasks)
        return await _as_they_read(db, number, who)

    @to.post("/{number}/boosters/{booster_id}/accept", response_model=RunCrew)
    async def accept(
        number: RunNumber, booster_id: UUID, data: AcceptBooster, tasks: BackgroundTasks, who: User = Depends(asks),
        db: AsyncSession = Depends(get_db),
    ):
        """The leader or an admin gives somebody a spot, or the one of somebody else."""
        await _save(db, await raid_crew.accept(db, number, booster_id, data, who), who, tasks)
        return await _as_they_read(db, number, who)

    @to.post("/{number}/boosters/{booster_id}/decline", response_model=RunCrew)
    async def decline(
        number: RunNumber, booster_id: UUID, tasks: BackgroundTasks, who: User = Depends(asks), db: AsyncSession = Depends(get_db),
    ):
        """The leader or an admin does not take somebody, or takes them out."""
        await _save(db, await raid_crew.decline(db, number, booster_id, who), who, tasks)
        return await _as_they_read(db, number, who)

    @to.put("/{number}/boosters/{booster_id}/spec", response_model=RunCrew)
    async def change_spec(
        number: RunNumber, booster_id: UUID, data: SpecChange, tasks: BackgroundTasks, who: User = Depends(asks),
        db: AsyncSession = Depends(get_db),
    ):
        """Somebody who is in plays another specialization of their class."""
        await _save(db, await raid_crew.change_spec(db, number, booster_id, data, who), who, tasks)
        return await _as_they_read(db, number, who)

    @to.post("/{number}/leader", response_model=RunCrew)
    async def choose_leader(
        number: RunNumber, data: LeaderChoice, tasks: BackgroundTasks, who: User = Depends(asks), db: AsyncSession = Depends(get_db),
    ):
        """An admin chooses who leads the run from now on."""
        await _save(db, await raid_crew.choose_leader(db, number, data, who), who, tasks)
        return await _as_they_read(db, number, who)


_add_crew_routes(booster_router, get_current_user)
_add_crew_routes(bot_router, _who_presses)


# ------------------------------------------------------------------------------------------- Discord


@bot_router.get("", response_model=list[BotRun])
async def list_bot_runs(db: AsyncSession = Depends(get_db)):
    """What the bot shows: the runs that come, and the ones that have a message which does not say yet how they ended, or a channel."""
    return await raid_crew.runs_for_discord(db)


@bot_router.put("/{number}/message")
async def save_run_message(number: RunNumber, data: RunMessage, db: AsyncSession = Depends(get_db)):
    """Where the message of a run is. Null: it says that the run is over, and it needs no more changes."""
    run = await _of_the_bot(db, number)
    run.message_id = data.message_id
    await db.commit()
    return {"success": True}


async def _of_the_bot(db: AsyncSession, number: int) -> RaidRun:
    run = await db.scalar(select(RaidRun).where(RaidRun.number == number).with_for_update())
    if not run:
        raise HTTPException(404, "This run does not exist")
    return run


@bot_router.put("/{number}/channel")
async def save_run_channel(number: RunNumber, data: ChannelIds, db: AsyncSession = Depends(get_db)):
    """Where the private channel of a run is, and the message that is pinned there. Null: it was deleted."""
    run = await _of_the_bot(db, number)
    run.channel_id, run.pinned_id = data.channel_id, data.pinned_id
    if data.channel_id:
        run.told = [name for name in run.told if name != raid_runs.NO_CHANNEL]
    await db.commit()
    return {"success": True}


@bot_router.post("/{number}/no-channel")
async def run_has_no_channel(number: RunNumber, tasks: BackgroundTasks, db: AsyncSession = Depends(get_db)):
    """Discord did not let the bot open the channel of a run: the admins hear it once. The bot forgets it when it restarts."""
    run = await _of_the_bot(db, number)
    is_new = raid_runs.NO_CHANNEL not in run.told
    if is_new:
        run.told = [*run.told, raid_runs.NO_CHANNEL]
    await db.commit()
    if is_new:
        await raid_notices.tell_no_channel(db, await raid_runs.run_of_number(db, number), tasks)
    return {"success": True}
