"""The gold of a customer is written down, and an order becomes paid: the same rules, history, ledger and audit whoever does it.

Whoever writes it down says the code that came with it: several customers can send the same amount at once, and only the code
says whose it is.
"""
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit import AuditAction, AuditLog
from app.models.order import ActorType, Order, OrderStatus, _utc_now_naive
from app.models.transaction import Transaction, TransactionType
from app.models.user import User
from app.permissions import (
    GOLD_OF_WHAT_YOU_DO, MANAGE_ORDERS, has_permission, leaves_its_gold, pays_themselves, refuse_gold_of_ones_own,
)
from app.schemas.transaction import CameWith, ConfirmPayment
from app.services.state_machine import execute_status_transition, first_started_at

# Saved in the history of the order.
PAID_WITH_BALANCE = "Paid in full with balance"
WITHOUT_CODE = "The gold came without the payment code"  # also in the notes of its transaction


def came_without_code(order: Order, said: CameWith) -> bool:
    """Did this gold come without a code? Refused if it came with the one of another order, or if nobody says it. Neither spaces
    nor capitals matter: it is written in a hurry, or pasted."""
    written = "".join((said.payment_code or "").split()).upper()
    if written:
        if written != order.verification_code.upper():
            raise HTTPException(400, f"This is not the code of order {order.order_number}: the gold is of another one.")
        return False
    if not said.without_code:
        raise HTTPException(400, "Write the code that came with the gold, or say that it came without one.")
    return True


def nobody_looked(at: str) -> HTTPException:
    """A page from before it had to say what whoever writes gold down saw of it."""
    return HTTPException(409, f"Nothing says how much was written down when you looked at this {at}. Load the page again.")


def with_mark(notes: str | None, without_code: bool) -> str | None:
    """The notes of a transaction, which say that its gold came without a code. Only the admins of the payments read them."""
    return " · ".join(filter(None, [notes, WITHOUT_CODE])) if without_code else notes


async def _reason(db: AsyncSession, order: Order, reason: str | None) -> str | None:
    """Why it is confirmed, for its history. Gold without a code comes first: the first part of the payment can be the one that
    had none. Not the gold of before everything was given back: it does not pay the order."""
    await db.flush()
    gold, without = 0, False
    for kind, amount, notes in await db.execute(
        select(Transaction.type, Transaction.gold_amount, Transaction.notes)
        .where(Transaction.order_id == order.id, Transaction.type != TransactionType.PAYOUT).order_by(Transaction.created_at)
    ):
        if kind == TransactionType.PAYMENT:
            gold, without = gold + amount, without or WITHOUT_CODE in (notes or "")
        else:
            gold = max(0, gold - amount)
            without = without and gold > 0
    return WITHOUT_CODE if without else reason


def write_down_gold(order: Order, gold: int) -> None:
    """Gold that arrived for an order. If it is only a part, its customer can say again that they sent the rest: what they said
    before was about this one."""
    order.gold_paid = (order.gold_paid or 0) + gold
    if order.status == OrderStatus.PENDING and order.gold_paid < order.total_gold:
        order.payment_submitted_at = None


def write_down_late_gold(order: Order, gold: int) -> None:
    """Gold that arrived for an order that was cancelled. It is not paid again: its admin gives it back (orders/refunds.py)."""
    if order.refund_confirmed_at:
        # Another return begins. The one of before is in the ledger and in the Audit Log.
        order.refund_amount = order.refund_sent_at = order.refund_expires_at = None
        order.refund_confirmed_at = order.refund_code_digest = None
    order.gold_paid = (order.gold_paid or 0) + gold


def refuse_on_cancelled(order: Order, kind: TransactionType, total_gold: int | None) -> None:
    """A cancelled order only takes the gold that arrives for it."""
    if order.status != OrderStatus.CANCELLED:
        return
    if kind != TransactionType.PAYMENT:
        raise HTTPException(409, "Use the customer refund flow for cancelled orders.")
    if total_gold is not None:
        raise HTTPException(409, "This order is cancelled, so its price does not change. Write down only the gold that arrived.")
    if order.refund_sent_at and not order.refund_confirmed_at:
        # The return is of an amount: with more gold in the order, its code would confirm another one.
        raise HTTPException(
            409, "The gold of this order was given back, and it waits for its customer to confirm it. Write this gold down after that.",
        )


def refuse_refund_of_a_seat(order: Order, kind: TransactionType, gold: int) -> None:
    """A seat of a raid run that is reserved is paid in full: what its boosters earn is worked out with its price. A part of it goes back when
    the run is closed, and later if a dispute decides it, with a receipt. Only gold that came twice goes back like this."""
    if not order.raid_run_id or kind != TransactionType.REFUND or order.status == OrderStatus.PENDING:
        return
    if order.status == OrderStatus.COMPLETED or gold > (order.gold_paid or 0) - order.total_gold:
        raise HTTPException(409, f"This order is a seat of {order.raid_run.name}. {SEAT_GOES_BACK}")


SEAT_GOES_BACK = (
    "Its gold goes back if the order is cancelled before the run starts, or a part of it when an admin closes the run. After that, a dispute "
    "decides it, and it goes back in Refund, on the page of the order."
)


def refuse_refund_of_more(order: Order, kind: TransactionType, gold: int) -> None:
    """Only the gold of the customer can be given back: the order has no less than 0, and the ledger would keep the whole amount."""
    if kind == TransactionType.REFUND and gold > order.gold_paid:
        raise HTTPException(400, f"A refund cannot be of more gold than the customer has paid: {order.gold_paid:,}g")


async def refuse_to_confirm_ones_own(
    db: AsyncSession, order: Order, new_status: OrderStatus, admin: User | None, booster: User | None = None,
) -> None:
    """For the ways of changing a status: "confirmed" says that the order is paid, also when its gold is not written down. `booster`: who gets
    the order in the same step."""
    if admin and (order.status, new_status) == (OrderStatus.PENDING, OrderStatus.CONFIRMED) and (order.gold_paid or 0) < order.total_gold:
        await refuse_gold_of_ones_own(db, admin, order)
        if booster and pays_themselves(admin, booster.id):
            raise HTTPException(403, GOLD_OF_WHAT_YOU_DO)


async def refuse_to_cancel_ones_own(db: AsyncSession, order: Order, new_status: OrderStatus, admin: User | None) -> None:
    """For every way of cancelling: an admin does with their own order what its customer could. Once it has been played, also if it was taken
    back since then, or the limit of a seat has passed, another admin says it: its gold and its balance go back with that."""
    if new_status != OrderStatus.CANCELLED or not admin or not leaves_its_gold(admin, order) or not has_permission(admin, MANAGE_ORDERS):
        return
    if order.status == OrderStatus.IN_PROGRESS or await db.scalar(select(first_started_at()).where(Order.id == order.id)):
        raise HTTPException(403, "It is your own order: once somebody has begun it, another admin, or the owner, cancels it.")
    if order.raid_run and order.status != OrderStatus.PENDING and order.raid_run.cancel_until <= _utc_now_naive():
        raise HTTPException(403, "It is your own seat, and its limit to cancel has passed: another admin, or the owner, cancels it.")


async def confirm_if_paid(db: AsyncSession, order: Order, admin: User, reason: str | None = None) -> bool:
    """After a payment, or another price: if what arrived is the whole price now, the order is paid.

    The caller has locked it, and tells it after the commit (announce_status). Without any gold nothing was completed, and gold
    for a request without a price is refused by the transition.
    """
    if order.status != OrderStatus.PENDING or not order.gold_paid or order.gold_paid < order.total_gold:
        return False
    await execute_status_transition(
        db=db, order=order, new_status=OrderStatus.CONFIRMED, actor_type=ActorType.ADMIN, actor_id=admin.id,
        reason=await _reason(db, order, reason),
    )
    return True


async def confirm_payment(
    db: AsyncSession, order: Order, admin: User | None, client_ip: str | None, said: ConfirmPayment = ConfirmPayment(),
) -> None:
    """PENDING to CONFIRMED. No admin: the balance covers the order, so nobody has to check a payment.

    Only gold that the customer sent counts as received: the balance is never in gold_paid nor in
    the ledger, and cancelling the order gives it back on its own. With `give_back` the gold is for a seat that somebody else has:
    the order ends, and its gold goes back.
    """
    outstanding = order.total_gold - (order.gold_paid or 0)
    if admin and (outstanding > 0 or said.give_back):  # without gold there is nothing to write down
        await refuse_gold_of_ones_own(db, admin, order)
    if admin and outstanding > 0:  # what they looked for in the game: its price can be another one since then
        if said.left is None:
            raise nobody_looked("order")
        if said.left != outstanding:
            raise HTTPException(
                409, f"{outstanding:,}g is left to pay of this order now, and not {said.left:,}g. Look at it again before you confirm it.",
            )
    without_code = outstanding > 0 and came_without_code(order, said)
    if order.raid_run_id or said.give_back:  # before anything is written: the change of its status looks at it again
        from app.services.raid_seats import end_without_seat, refuse_without_seat  # it imports this module

        await (end_without_seat(db, order, admin) if said.give_back else refuse_without_seat(db, order))
    if outstanding > 0:
        db.add(Transaction(
            order_id=order.id, type=TransactionType.PAYMENT, gold_amount=outstanding,
            character_received="Admin confirmation", realm_received="N/A",
            confirmed_by=admin.id if admin else None, confirmed_at=_utc_now_naive(),
            notes=with_mark("The payment of the customer was checked by an admin", without_code),
        ))
        order.gold_paid = order.total_gold
    if said.give_back:
        return  # it waits for the receipt of every refund
    await execute_status_transition(
        db=db,
        order=order,
        new_status=OrderStatus.CONFIRMED,
        actor_type=ActorType.ADMIN if admin else ActorType.SYSTEM,
        actor_id=admin.id if admin else None,
        reason=await _reason(db, order, PAID_WITH_BALANCE if order.paid_with_balance else None),
    )
    order.payment_rejection_reason = None

    db.add(AuditLog(
        user_id=admin.id if admin else None,
        user_name=admin.discord_username if admin else "System",
        user_role=admin.role.value if admin else "system",
        action=AuditAction.PAYMENT_CONFIRMED,
        resource_type="order",
        resource_id=order.order_number,
        resource_name=order.order_number,
        details={
            "verification_code": order.verification_code,
            "gold_amount": order.total_gold,
            **({"without_code": True} if without_code else {}),
            **({"balance_used": order.balance_used} if order.balance_used else {}),
            **({"admin_username": admin.discord_username} if admin else {}),
        },
        ip_address=client_ip,
    ))
