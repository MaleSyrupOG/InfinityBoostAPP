"""An order becomes paid: the same history, ledger and audit whoever confirms it."""
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit import AuditAction, AuditLog
from app.models.order import ActorType, Order, OrderStatus, _utc_now_naive
from app.models.transaction import Transaction, TransactionType
from app.models.user import User
from app.services.state_machine import execute_status_transition

# Saved in the history of the order.
PAID_WITH_BALANCE = "Paid in full with balance"


async def confirm_if_paid(db: AsyncSession, order: Order, admin: User, reason: str | None = None) -> bool:
    """After a payment, or another price: if what arrived is the whole price now, the order is paid.

    The caller has locked it, and tells it after the commit (announce_status). Without any gold nothing was completed, and gold
    for a request without a price is refused by the transition.
    """
    if order.status != OrderStatus.PENDING or not order.gold_paid or order.gold_paid < order.total_gold:
        return False
    await execute_status_transition(
        db=db, order=order, new_status=OrderStatus.CONFIRMED, actor_type=ActorType.ADMIN, actor_id=admin.id, reason=reason,
    )
    return True


async def confirm_payment(db: AsyncSession, order: Order, admin: User | None, client_ip: str | None) -> None:
    """PENDING to CONFIRMED. No admin: the balance covers the order, so nobody has to check a payment.

    Only gold that the customer sent counts as received: the balance is never in gold_paid nor in
    the ledger, and cancelling the order gives it back on its own.
    """
    await execute_status_transition(
        db=db,
        order=order,
        new_status=OrderStatus.CONFIRMED,
        actor_type=ActorType.ADMIN if admin else ActorType.SYSTEM,
        actor_id=admin.id if admin else None,
        reason=PAID_WITH_BALANCE if order.paid_with_balance else None,
    )
    outstanding = order.total_gold - (order.gold_paid or 0)
    if outstanding > 0:
        db.add(Transaction(
            order_id=order.id, type=TransactionType.PAYMENT, gold_amount=outstanding,
            character_received="Admin confirmation", realm_received="N/A",
            confirmed_by=admin.id if admin else None, confirmed_at=_utc_now_naive(),
            notes="Customer payment verified by administrator",
        ))
        order.gold_paid = order.total_gold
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
            **({"balance_used": order.balance_used} if order.balance_used else {}),
            **({"admin_username": admin.discord_username} if admin else {}),
        },
        ip_address=client_ip,
    ))
