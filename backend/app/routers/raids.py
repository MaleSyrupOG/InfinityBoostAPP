"""The runs of a raid: their public pages, who has a seat in them, the panel of the admins of the orders, who boosts in them and what the bot
shows in Discord."""
from collections.abc import Callable
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Path
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.middleware import rate_limit_orders
from app.models.order import Order, OrderStatus, Region
from app.models.raid import RaidRun
from app.models.service import Service
from app.models.user import User
from app.permissions import MANAGE_ORDERS, refuse_unless_can, require_permission
from app.routers.bot import BotPerson, customer_account, verify_bot_key
from app.routers.orders._helpers import announce_balance, announce_new_order
from app.routers.orders.crud import cancel_own_order
from app.schemas.raid import (
    AcceptBooster, AdminRun, AdminRuns, BotRun, ChannelIds, LeaderChoice, Objection, PublicRun, RunClose, RunClosing, RunCrew, RunEdit,
    RunForBooster, RunForm, RunMessage, RunMove, RunReport, RunSeats, RunStart, RunVersion, RunWrite, SeatBuy, SeatBuyInDiscord, SeatChoice,
    SeatPage, SeatPrice, SeatReturns, SignupWrite, SpecChange,
)
from app.schemas.order import CheckoutOrderResponse, OrderOwnerResponse
from app.services import raid_crew, raid_night, raid_notices, raid_runs, raid_seats
from app.services.auth import discord_account, get_current_user
from app.services.marketing_service import marketing_service
from app.services.order_notices import open_payment_ticket
from app.services.referral_service import read_code
from app.services.team_sync import announce_status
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


async def _save_and_follow(db: AsyncSession, run: RaidRun, by: User, tasks: BackgroundTasks) -> None:
    """The commit of what changes the seats of a run. They follow it after that."""
    await _save(db, run, by, tasks)
    await raid_seats.follow_run(db, run.id, tasks)


async def _saved(db: AsyncSession, run: RaidRun, admin: User, tasks: BackgroundTasks) -> AdminRun:
    number = run.number
    await _save_and_follow(db, run, admin, tasks)
    answer, = await raid_runs.admin_runs(db, [await raid_runs.run_of_number(db, number)])  # again: its seats were read without its raid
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
    """Cancel a run. It is final, and everybody who has a seat gets everything back."""
    return await _saved(db, await raid_runs.cancel_run(db, number, data, admin), admin, tasks)


@admin_router.post("/{number}/boosters/{booster_id}/pay", response_model=RunCrew)
async def pay_too(
    number: RunNumber, booster_id: UUID, tasks: BackgroundTasks, admin: User = require_permission(MANAGE_ORDERS),
    db: AsyncSession = Depends(get_db),
):
    """A run was closed without somebody who finished it: Booster Payouts pays them the same as the others, and the platform puts it."""
    run, who, gold = await raid_night.pay_too(db, number, booster_id, admin)
    await db.commit()
    await raid_notices.tell_paid_too(db, run, who, gold, tasks)
    return await _as_they_read(db, number, admin)


# ---------------------------------------------------------------------------------- who has a seat in one


async def _announce_seat(db: AsyncSession, order: Order, tasks: BackgroundTasks) -> None:
    """After the commit of a purchase. With balance for all of it, the seat is reserved already."""
    await announce_new_order(order)
    await announce_balance(order)
    if order.status == OrderStatus.CONFIRMED:
        await announce_status(db, order, OrderStatus.PENDING, tasks)


async def _seat_order(db: AsyncSession, number: int, data: SeatBuy, who: User, source: str, tasks: BackgroundTasks) -> tuple[Order, bool]:
    """The order of a seat, and if it is new: the page can ask for it again."""
    if made := await raid_seats.asked_before(db, number, data, who):
        return made, False
    # Refused before anything is taken: ignored, the customer would think that it counts
    code = await read_code(db, who, data.referral_code) if data.referral_code else None
    order = await raid_seats.buy_seat(db, number, data, who, source, code.text if code and not code.affiliate else None)
    await db.commit()
    if code and code.affiliate:
        await marketing_service.track_referral(db, affiliate_code=code.text, referred_user_id=who.id, source="raid_seat")
    await db.refresh(order)
    await _announce_seat(db, order, tasks)
    return order, True


@router.post("/{number}/seat", response_model=CheckoutOrderResponse, dependencies=[Depends(rate_limit_orders)])
async def buy_seat(
    number: RunNumber, data: SeatBuy, tasks: BackgroundTasks, who: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
):
    """Order a seat of a run. It is theirs when its payment is confirmed. 409 with the reason why they cannot have it."""
    order, is_new = await _seat_order(db, number, data, who, "web", tasks)
    if is_new and order.status == OrderStatus.PENDING and who.discord_id:
        tasks.add_task(open_payment_ticket, db, order, order.sold_as(await db.get(Service, order.service_id)))
    answer = CheckoutOrderResponse.model_validate(order)
    await raid_seats.say_which_seat(db, (order, answer))
    return answer


@bot_router.post("/{number}/seat", response_model=OrderOwnerResponse)
async def buy_seat_in_discord(
    number: RunNumber, data: SeatBuyInDiscord, discord_id: DiscordId, tasks: BackgroundTasks, db: AsyncSession = Depends(get_db),
):
    """The same with the button of Discord. Their first seat makes their account, as their first order does. The bot opens its ticket."""
    if data.discord_username:
        who = await customer_account(db, discord_id, BotPerson(discord_username=data.discord_username, discord_avatar=data.discord_avatar))
    else:
        who = await discord_account(db, discord_id)
    order, _ = await _seat_order(db, number, data, who, "discord", tasks)
    answer = OrderOwnerResponse.model_validate(order)
    answer.service_name = order.sold_as(await db.get(Service, order.service_id))
    await raid_seats.say_which_seat(db, (order, answer))
    return answer


async def _who_asks_in_discord(discord_id: DiscordId, db: AsyncSession = Depends(get_db)) -> User | None:
    """None: they have no account yet, and can read what a seat is before they have one."""
    return await db.scalar(select(User).where(User.discord_id == discord_id))


def _add_seat_routes(to: APIRouter, asks: Callable, source: str) -> None:
    """The same routes for the web and for Discord: only how each one says who asks is different."""

    @to.get("/{number}/seat", response_model=SeatPage)
    async def get_seat(number: RunNumber, who: User | None = Depends(asks), db: AsyncSession = Depends(get_db)):
        """A run for whoever wants a seat in it, or has one: what is left, why they cannot buy, and theirs."""
        return await raid_seats.seat_page(db, number, who)

    @to.post("/{number}/seat/price", response_model=SeatPrice)
    async def get_seat_price(number: RunNumber, data: SeatChoice, who: User | None = Depends(asks), db: AsyncSession = Depends(get_db)):
        """What a type of seat costs them now, with an item and with their balance. It takes nothing."""
        return await raid_seats.seat_price(db, number, data, who)

    def refuse_nobody(who: User | None) -> User:
        if who is None:
            raise HTTPException(403, "You have no account, so you have no seat")
        raid_seats.refuse_suspended(who)
        return who

    @to.post("/{number}/seat/cancel", response_model=SeatPage)
    async def cancel_seat(number: RunNumber, tasks: BackgroundTasks, who: User | None = Depends(asks), db: AsyncSession = Depends(get_db)):
        """Cancel it and get everything back: before it is paid, and after that until the limit of the run."""
        await cancel_own_order(db, (await raid_seats.order_in(db, number, refuse_nobody(who))).id, who, tasks)
        return await _seat_as_they_read(db, number, who)

    @to.post("/{number}/seat/absent", response_model=SeatPage)
    async def cannot_come(number: RunNumber, tasks: BackgroundTasks, who: User | None = Depends(asks), db: AsyncSession = Depends(get_db)):
        """After the limit: they say that they cannot come, and nothing is given back."""
        await raid_seats.say_absent(db, number, refuse_nobody(who), source, tasks)
        return await _seat_as_they_read(db, number, who)

    @to.post("/{number}/seat/wrong", response_model=SeatPage)
    async def report_is_wrong(
        number: RunNumber, data: Objection, tasks: BackgroundTasks, who: User | None = Depends(asks), db: AsyncSession = Depends(get_db),
    ):
        """What the report of the run says of them is not right: whoever leads it and the admins hear it before it is closed."""
        run, character = await raid_night.object_as_customer(db, number, data.objection, refuse_nobody(who))
        await _save(db, run, who, tasks)
        await raid_notices.tell_objection(db, run, who, data.objection, tasks, character=character)
        return await _seat_as_they_read(db, number, who)


async def _seat_as_they_read(db: AsyncSession, number: int, who: User) -> SeatPage:
    page = await raid_seats.seat_page(db, number, who)
    await db.commit()  # as in _saved
    return page


_add_seat_routes(router, get_current_user, "web")
_add_seat_routes(bot_router, _who_asks_in_discord, "discord")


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

    @to.post("/{number}/seats", response_model=RunCrew)
    async def set_seats(
        number: RunNumber, data: RunSeats, tasks: BackgroundTasks, who: User = Depends(asks), db: AsyncSession = Depends(get_db),
    ):
        """An admin makes room for more customers: for a payment that came without a seat, for example."""
        refuse_unless_can(who, MANAGE_ORDERS)
        await _save_and_follow(db, await raid_runs.set_seats(db, number, data, who), who, tasks)
        return await _as_they_read(db, number, who)

    @to.post("/{number}/move", response_model=RunCrew)
    async def move_from_here(
        number: RunNumber, data: RunMove, tasks: BackgroundTasks, who: User = Depends(asks), db: AsyncSession = Depends(get_db),
    ):
        """An admin gives the run another date, as in the panel."""
        refuse_unless_can(who, MANAGE_ORDERS)
        await _save_and_follow(db, await raid_runs.move_run(db, number, data, who), who, tasks)
        return await _as_they_read(db, number, who)

    @to.post("/{number}/cancel", response_model=RunCrew)
    async def cancel_from_here(
        number: RunNumber, data: RunVersion, tasks: BackgroundTasks, who: User = Depends(asks), db: AsyncSession = Depends(get_db),
    ):
        """An admin cancels the run, as in the panel. Everybody who has a seat gets everything back."""
        refuse_unless_can(who, MANAGE_ORDERS)
        await _save_and_follow(db, await raid_runs.cancel_run(db, number, data, who), who, tasks)
        return await _as_they_read(db, number, who)

    @to.post("/{number}/start", response_model=RunCrew)
    async def start(number: RunNumber, data: RunStart, tasks: BackgroundTasks, who: User = Depends(asks), db: AsyncSession = Depends(get_db)):
        """The leader or an admin starts the run, from an hour before, and says who has not come. 409 with what is missing, and once if
        a payment waits for somebody to check it."""
        await _save_and_follow(db, await raid_night.start_run(db, number, data, who), who, tasks)
        return await _as_they_read(db, number, who)

    @to.put("/{number}/report", response_model=RunCrew)
    async def report(number: RunNumber, data: RunReport, tasks: BackgroundTasks, who: User = Depends(asks), db: AsyncSession = Depends(get_db)):
        """The leader or an admin says how it went. It can be corrected until the run is closed."""
        await _save(db, await raid_night.report_run(db, number, data, who), who, tasks)
        return await _as_they_read(db, number, who)

    @to.post("/{number}/wrong", response_model=RunCrew)
    async def report_is_wrong(
        number: RunNumber, data: Objection, tasks: BackgroundTasks, who: User = Depends(asks), db: AsyncSession = Depends(get_db),
    ):
        """What the report says of a booster is not right."""
        run = await raid_night.object_as_booster(db, number, data.objection, who)
        await _save(db, run, who, tasks)
        await raid_notices.tell_objection(db, run, who, data.objection, tasks)
        return await _as_they_read(db, number, who)

    @to.post("/{number}/closing", response_model=RunClosing)
    async def read_closing(number: RunNumber, data: SeatReturns, who: User = Depends(asks), db: AsyncSession = Depends(get_db)):
        """What closing the run would do with these amounts: what goes back and what each one earns. It saves nothing."""
        return await raid_night.preview(db, await raid_runs.run_of_number(db, number), data, who)

    @to.post("/{number}/close", response_model=RunCrew)
    async def close(number: RunNumber, data: RunClose, tasks: BackgroundTasks, who: User = Depends(asks), db: AsyncSession = Depends(get_db)):
        """An admin closes the run. It is final: what goes back goes back, and the share of each booster is saved."""
        await _save_and_follow(db, await raid_night.close_run(db, number, data, who), who, tasks)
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
