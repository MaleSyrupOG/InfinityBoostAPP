"""Gold is written down in the ledger of an order, with the same rules, history and notices wherever an admin does it: the form of the
web, a command of Discord, or what the addon of the game saw in their mail (services/arrived_mail.py)."""
from dataclasses import dataclass
from typing import Literal

from fastapi import BackgroundTasks, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.order import Order, OrderStatus, _utc_now_naive
from app.models.transaction import Transaction, TransactionType
from app.models.user import User
from app.permissions import GOLD_OF_YOUR_OWN, leaves_its_gold, refuse_gold_of_ones_own
from app.schemas.transaction import TransactionCreate
from app.services.audit_service import log_transaction_event
from app.services.booster_payouts import guard_manual_payout, paid_by_hand
from app.services.collected_notices import announce_customer_paid_an_admin, announce_hand_over, announce_lower_commission
from app.services.collected_orders import refuse_if_it_changed, take_from_advertiser, who_gave_it, write_hand_over
from app.services.dispute_refunds import all_went_back, balance_left, cancel_it_instead, gold_to_give, nobody_does_it
from app.services.marketing_service import marketing_service
from app.services.order_notices import announce_payment, announce_payout_by_hand
from app.services.payment_confirmation import (
    came_without_code, confirm_if_paid, nobody_looked, refuse_on_cancelled, refuse_refund_of_a_seat, refuse_refund_of_more, with_mark,
    write_down_gold, write_down_late_gold,
)
from app.services.payment_deadline import restart_period, set_price
from app.services.raid_seats import end_without_seat, refuse_without_seat
from app.services.referral_service import announce_reward, pay_reward
from app.services.team_sync import announce_status

Source = Literal["web", "discord", "addon"]
# What the Audit Log calls a new price that comes with the gold, and the history of an order that it is paid with it
_PRICE_FROM = {"web": "web_transaction", "discord": "bot_transaction", "addon": "addon_transaction"}
_CONFIRMED = {"discord": "Auto-confirmed: fully paid via bot transaction"}


@dataclass
class Written:
    """What was written down, for who hears it (announce_written)."""
    transaction: Transaction
    before: OrderStatus
    handed_over: bool  # its advertiser gave it
    changed_hands: bool  # its customer did, and its advertiser does not collect it any more
    kept: int  # what its advertiser kept of the order
    reward: int  # what the friend of its customer gets
    gave_back: bool  # no seat was left for it, so the order ended with it


async def _refuse_what_they_did_not_see(db: AsyncSession, order: Order, data: TransactionCreate) -> None:
    """Two admins who write the same gold, or one who sends it again because the answer was lost, would have it in the order twice. The gold
    of its customer does not change with a payout: that one is compared with what was paid by hand."""
    if data.arrived_before is None:
        raise nobody_looked("order")
    now = await paid_by_hand(db, order.id) if data.type == TransactionType.PAYOUT else order.gold_paid or 0
    refuse_if_it_changed(now, data.arrived_before)


async def _refuse_more_than_a_dispute_left(db: AsyncSession, order: Order, data: TransactionCreate) -> None:
    """While gold of a dispute waits to be given, what an admin gives is of it. Any other return is another line."""
    left = (await gold_to_give(db, order)).get(order.id) if data.type == TransactionType.REFUND else None
    if left and data.gold_amount > left:
        raise HTTPException(
            409, f"A dispute gave back gold of this order, and {left:,}g of it is left to give. Write that down first, and any other gold apart.",
        )


async def _refuse_to_give_all_back(db: AsyncSession, order: Order, data: TransactionCreate) -> None:
    """As when a dispute gives all of it back: the order would stay in the queue without its gold. What a dispute decided is given, while a
    balance still pays for the order."""
    if data.type != TransactionType.REFUND or data.gold_amount != order.gold_paid or not await nobody_does_it(db, order):
        return
    decided = (await gold_to_give(db, order)).get(order.id, 0)
    if data.gold_amount > decided or not sum(await balance_left(db, order)):
        raise HTTPException(409, await cancel_it_instead(db, order))


async def write_down(
    db: AsyncSession, order: Order, data: TransactionCreate, admin: User, source: Source, **mail,
) -> Written:
    """A payment, a refund or a payout by hand. The caller has locked the order, commits, and tells it (announce_written). `mail`: who
    sent it and when it arrived, if the addon saw it."""
    before = order.status
    if data.type != TransactionType.PAYOUT:
        await refuse_gold_of_ones_own(db, admin, order)
    elif leaves_its_gold(admin, order):  # what somebody is paid for doing it has its own rule: guard_manual_payout
        raise HTTPException(403, GOLD_OF_YOUR_OWN)
    if data.give_back and (data.type != TransactionType.PAYMENT or data.total_gold is not None):
        raise HTTPException(400, "Only gold that arrived for a seat goes back like this, and its price does not change")
    if data.type == TransactionType.PAYMENT and not data.give_back:
        await refuse_without_seat(db, order)
    await _refuse_what_they_did_not_see(db, order, data)
    refuse_on_cancelled(order, data.type, data.total_gold)
    refuse_refund_of_more(order, data.type, data.gold_amount)
    refuse_refund_of_a_seat(order, data.type, data.gold_amount)
    await _refuse_to_give_all_back(db, order, data)
    await _refuse_more_than_a_dispute_left(db, order, data)
    giver = await who_gave_it(db, order, data.type, data.gold_amount, data, data.total_gold)
    handed_over = giver is not None and giver.id == order.advertiser_id
    without_code = data.type == TransactionType.PAYMENT and came_without_code(order, data)
    if data.give_back:
        await end_without_seat(db, order, admin)
    booster = None  # of a payout, if the order names none
    if data.type == TransactionType.PAYOUT:
        booster = await guard_manual_payout(
            db, order, admin, data.gold_amount, data.character_received, data.realm_received, data.booster_discord_id)

    transaction = Transaction(
        order_id=order.id,
        type=data.type,
        gold_amount=data.gold_amount,
        paid_by_discord_id=giver.discord_id if giver else data.paid_by_discord_id,
        paid_by_character=data.paid_by_character,
        paid_by_realm=data.paid_by_realm,
        character_received=data.character_received,
        realm_received=data.realm_received,
        payment_method=data.payment_method,
        screenshot_url=data.screenshot_url,
        booster_id=booster and booster.id,
        confirmed_by=admin.id,
        confirmed_by_discord_id=admin.discord_id,
        confirmed_at=_utc_now_naive(),
        notes=with_mark(data.notes, without_code),
        **mail,
    )
    db.add(transaction)

    if data.total_gold is not None:  # another price was agreed
        await set_price(
            db, order, data.total_gold, admin, _PRICE_FROM[source], transaction_type=data.type.value,
            given_back=data.gold_amount if data.type == TransactionType.REFUND else 0,
            **({"confirmed_by_discord_id": admin.discord_id} if source == "discord" else {}),
        )

    reward = kept = 0
    changed_hands = giver is not None and not handed_over and await take_from_advertiser(db, order, admin)
    if handed_over:
        kept = await write_hand_over(db, order, data.gold_amount, admin)
    elif order.status == OrderStatus.CANCELLED:
        write_down_late_gold(order, data.gold_amount)
    elif data.type == TransactionType.PAYMENT:
        write_down_gold(order, data.gold_amount)
        if order.status == OrderStatus.COMPLETED and not await all_went_back(db, order):  # its gold can be back in it: an affiliate goes first
            await marketing_service.give_commission_again(db, order)
        reward = await pay_reward(db, order)  # the order can be completed already
    elif data.type == TransactionType.REFUND:
        order.gold_paid -= data.gold_amount  # there is as much: refuse_refund_of_more
        restart_period(order)  # what was given back has to be paid again
        if await all_went_back(db, order):  # as when a dispute gives it back
            await marketing_service.reverse_affiliate_commission(db, order.id)
    # A payout does not change what the customer paid
    if data.type == TransactionType.PAYMENT or data.total_gold is not None:
        await confirm_if_paid(db, order, admin, _CONFIRMED.get(source))

    await log_transaction_event(db, transaction, order, admin, source, without_code=without_code, kept=kept, booster=booster)
    return Written(transaction, before, handed_over, changed_hands, kept, reward, data.give_back)


async def announce_written(db: AsyncSession, order: Order, written: Written, tasks: BackgroundTasks) -> None:
    """After the commit: each one hears what is theirs of it."""
    kind, gold = written.transaction.type, written.transaction.gold_amount
    if written.gave_back:
        from app.routers.orders._settlement import announce_end  # it imports what imports this module

        await announce_end(db, order, tasks)
        return
    if written.handed_over:
        await announce_hand_over(db, order, written.before, gold, tasks)
    elif kind == TransactionType.PAYMENT:
        await announce_payment(db, order, written.before, gold, tasks, not_to=written.changed_hands)
        if written.changed_hands:
            await announce_customer_paid_an_admin(db, order, tasks)
    elif kind == TransactionType.PAYOUT:
        await announce_payout_by_hand(db, order, written.transaction, tasks)
    if kind != TransactionType.PAYMENT:
        await announce_status(db, order, written.before, tasks)  # its new price can be what was paid already
    if kind == TransactionType.REFUND:
        await announce_lower_commission(db, order, tasks, gold)
    await announce_reward(db, order, tasks, written.reward)
