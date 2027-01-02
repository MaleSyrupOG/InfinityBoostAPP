"""Order state machine: validates transitions, records history, updates status/step."""

import uuid
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import selectinload

from app.models.customer import Referral
from app.models.marketing import Affiliate, AffiliateReferral
from app.models.order import (
    Order,
    OrderBooster,
    OrderStatus,
    BoostStep,
    ActorType,
    TransitionType,
    OrderTransitionHistory,
    _utc_now_naive,
)
from app.models.user import User
from app.services.assembly_service import assembly_service
from app.services.booster_stats import refresh_completed_counts
from app.services.payment_deadline import UNPAID_REASON, refuse_without_price


# The reason of a change of the bot when nobody wrote one. It says where the change comes from, not why.
FROM_DISCORD = "Bot order update"

ALLOWED_STATUS_TRANSITIONS: dict[OrderStatus, list[OrderStatus]] = {
    OrderStatus.PENDING: [OrderStatus.CONFIRMED, OrderStatus.CANCELLED],
    OrderStatus.CONFIRMED: [OrderStatus.ROLLING, OrderStatus.IN_PROGRESS, OrderStatus.CANCELLED],
    OrderStatus.ROLLING: [OrderStatus.CONFIRMED, OrderStatus.IN_PROGRESS, OrderStatus.CANCELLED],
    OrderStatus.IN_PROGRESS: [OrderStatus.COMPLETED, OrderStatus.CANCELLED],
    OrderStatus.COMPLETED: [],
    OrderStatus.CANCELLED: [],
}

ALLOWED_STEP_TRANSITIONS: dict[BoostStep | None, list[BoostStep]] = {
    None: [BoostStep.WAITING],
    BoostStep.WAITING: [BoostStep.PREPARING],
    BoostStep.PREPARING: [BoostStep.IN_PROGRESS],
    BoostStep.IN_PROGRESS: [BoostStep.FINAL_STAGE],
    BoostStep.FINAL_STAGE: [BoostStep.WRAPPING_UP],
    BoostStep.WRAPPING_UP: [BoostStep.WAITING_COMPLETION],
    BoostStep.WAITING_COMPLETION: [BoostStep.COMPLETED],
    BoostStep.COMPLETED: [],
}

# Admin overrides: still restricted to safe transitions (no resurrecting cancelled orders)
ALLOWED_OVERRIDE_TRANSITIONS: dict[OrderStatus, list[OrderStatus]] = {
    OrderStatus.PENDING: [OrderStatus.CONFIRMED, OrderStatus.CANCELLED],
    OrderStatus.CONFIRMED: [OrderStatus.ROLLING, OrderStatus.IN_PROGRESS, OrderStatus.CANCELLED, OrderStatus.PENDING],
    OrderStatus.ROLLING: [OrderStatus.CONFIRMED, OrderStatus.IN_PROGRESS, OrderStatus.CANCELLED],
    OrderStatus.IN_PROGRESS: [OrderStatus.COMPLETED, OrderStatus.CANCELLED, OrderStatus.CONFIRMED],
    OrderStatus.COMPLETED: [],  # Cannot undo a completed order
    OrderStatus.CANCELLED: [],  # Cannot resurrect a cancelled order
}


def validate_status_transition(
    from_status: OrderStatus,
    to_status: OrderStatus,
    is_override: bool = False,
) -> None:
    """Raise HTTPException(400) if the status transition is invalid.

    Admin overrides use a wider but still restricted set of allowed transitions.
    COMPLETED and CANCELLED are terminal states even for admins.
    """
    if is_override:
        allowed = ALLOWED_OVERRIDE_TRANSITIONS.get(from_status, [])
        if to_status not in allowed:
            raise HTTPException(
                status_code=400,
                detail=f"Override not allowed: {from_status.value} → {to_status.value}. "
                       f"Terminal states (completed, cancelled) cannot be reversed.",
            )
        return

    allowed = ALLOWED_STATUS_TRANSITIONS.get(from_status, [])
    if to_status not in allowed:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid status transition: {from_status.value} → {to_status.value}",
        )


def validate_step_transition(
    from_step: BoostStep | None,
    to_step: BoostStep,
    is_override: bool = False,
) -> None:
    """Raise HTTPException(400) if the step transition is invalid.

    Admin overrides allow jumping to any later step (forward only).
    """
    if is_override:
        # Allow forward jumps only (or same-to-same for idempotency)
        step_order = [None, BoostStep.WAITING, BoostStep.PREPARING, BoostStep.IN_PROGRESS,
                      BoostStep.FINAL_STAGE, BoostStep.WRAPPING_UP, BoostStep.WAITING_COMPLETION,
                      BoostStep.COMPLETED]
        from_idx = step_order.index(from_step) if from_step in step_order else 0
        to_idx = step_order.index(to_step) if to_step in step_order else 0
        if to_idx < from_idx:
            raise HTTPException(
                status_code=400,
                detail=f"Override step transition must go forward: {from_step} → {to_step.value}",
            )
        return

    allowed = ALLOWED_STEP_TRANSITIONS.get(from_step, [])
    if to_step not in allowed:
        from_label = from_step.value if from_step else "None"
        raise HTTPException(
            status_code=400,
            detail=f"Invalid step transition: {from_label} → {to_step.value}",
        )


async def record_transition(
    db: AsyncSession,
    order_id: uuid.UUID,
    transition_type: TransitionType,
    from_value: str | None,
    to_value: str,
    actor_type: ActorType,
    actor_id: uuid.UUID | None,
    reason: str | None = None,
    is_override: bool = False,
) -> OrderTransitionHistory:
    """Create an OrderTransitionHistory record."""
    record = OrderTransitionHistory(
        order_id=order_id,
        transition_type=transition_type,
        from_value=from_value,
        to_value=to_value,
        actor_type=actor_type,
        actor_id=actor_id,
        reason=reason,
        is_override=is_override,
    )
    db.add(record)
    return record


async def _lock_accounts(db: AsyncSession, order: Order) -> None:
    """An order is about to be completed: keep the accounts that it counts for or pays, until the commit.

    Whoever plays one order can have brought, or be, the customer of another one that ends at the same time. Locked all
    together and always in the same order, the second one waits for the first, and never each for the other. The affiliate
    goes first, as when an order takes the balances of its customer. key_share: see settle_cancellation.
    """
    await db.flush()
    await db.execute(
        select(Affiliate.id).where(Affiliate.id.in_(
            select(AffiliateReferral.affiliate_id).where(AffiliateReferral.referred_user_id == order.customer_id)
        )).with_for_update(key_share=True)
    )
    await db.execute(select(Referral.id).where(Referral.referred_id == order.customer_id).with_for_update())
    await db.execute(
        select(User.id).where(or_(
            User.id.in_([one for one in (order.customer_id, order.booster_id, order.advertiser_id) if one]),
            User.id.in_(select(OrderBooster.booster_id).where(OrderBooster.order_id == order.id)),
            User.id.in_(select(Referral.referrer_id).where(Referral.referred_id == order.customer_id)),
        )).order_by(User.id).with_for_update(key_share=True)
    )


async def execute_status_transition(
    db: AsyncSession,
    order: Order,
    new_status: OrderStatus,
    actor_type: ActorType,
    actor_id: uuid.UUID | None,
    reason: str | None = None,
    is_override: bool = False,
    expected_version: int | None = None,
    by_its_run: bool = False,
) -> Order:
    """Validate status transition, record history, update order.

    Handles started_at / completed_at timestamp updates.
    Business logic (gold_paid, webhooks, etc.) stays in the endpoint handler.

    When expected_version is provided, uses atomic UPDATE with version check
    for optimistic concurrency control. Raises HTTP 409 on version mismatch.

    ``by_its_run``: the raid run starts or closes the order, which is a seat of it. Nobody else does.
    """
    old_status = order.status

    if order.raid_run_id:  # before the general rules: they allow what a seat of a run never does
        from app.services.raid_seats import allow_change  # it imports this module

        if old_status not in (OrderStatus.COMPLETED, OrderStatus.CANCELLED):
            await allow_change(db, order, new_status, by_its_run)
    validate_status_transition(old_status, new_status, is_override=is_override)
    if old_status == OrderStatus.PENDING and new_status == OrderStatus.CONFIRMED:
        refuse_without_price(order)
        if order.advertiser_collects and (order.gold_paid or 0) < order.total_gold:
            raise HTTPException(
                409, "The gold of this order is with its advertiser. It is confirmed when an admin with Manage Payments records it.",
            )

    await record_transition(
        db=db,
        order_id=order.id,
        transition_type=TransitionType.STATUS,
        from_value=old_status.value,
        to_value=new_status.value,
        actor_type=actor_type,
        actor_id=actor_id,
        reason=reason,
        is_override=is_override,
    )

    now = _utc_now_naive()

    if expected_version is not None:
        # Atomic UPDATE with version check — optimistic concurrency control
        values: dict = {
            "status": new_status,
            "version": Order.version + 1,
            "updated_at": now,
        }
        if new_status == OrderStatus.IN_PROGRESS and order.started_at is None:
            values["started_at"] = now
        elif new_status == OrderStatus.COMPLETED and order.completed_at is None:
            values["completed_at"] = now

        if is_override:
            if new_status in (OrderStatus.PENDING, OrderStatus.CONFIRMED, OrderStatus.ROLLING):
                values["completed_at"] = None
                values["started_at"] = None
                values["current_step"] = None
            elif new_status == OrderStatus.IN_PROGRESS:
                values["completed_at"] = None

        result = await db.execute(
            update(Order)
            .where(Order.id == order.id, Order.version == expected_version)
            .values(**values)
        )
        if result.rowcount == 0:
            current = await db.execute(
                select(Order.version).where(Order.id == order.id)
            )
            current_version = current.scalar_one()
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Order was modified concurrently. "
                    f"Expected version {expected_version}, current version is {current_version}. "
                    f"Please refresh and retry."
                ),
            )
        # Sync in-memory state with what the atomic UPDATE wrote
        order.status = new_status
        order.version = expected_version + 1
        order.updated_at = now
        if "started_at" in values:
            order.started_at = values["started_at"]
        if "completed_at" in values:
            order.completed_at = values["completed_at"]
        if values.get("current_step") is None and is_override:
            order.current_step = None
    else:
        # No version check — backward compatible path, still increment version
        order.status = new_status
        order.version += 1

        if new_status == OrderStatus.IN_PROGRESS and order.started_at is None:
            order.started_at = now
        elif new_status == OrderStatus.COMPLETED and order.completed_at is None:
            order.completed_at = now

        if is_override:
            if new_status in (OrderStatus.PENDING, OrderStatus.CONFIRMED, OrderStatus.ROLLING):
                order.completed_at = None
                order.started_at = None
                order.current_step = None
            elif new_status == OrderStatus.IN_PROGRESS:
                order.completed_at = None

    # COMPLETED is terminal, so entering it is the only moment the boosters' count changes.
    if new_status == OrderStatus.COMPLETED:
        await _lock_accounts(db, order)
        await refresh_completed_counts(db, order)
    await assembly_service.follow_order(db, order, old_status)

    return order


async def execute_step_transition(
    db: AsyncSession,
    order: Order,
    new_step: BoostStep,
    actor_type: ActorType,
    actor_id: uuid.UUID | None,
    is_override: bool = False,
) -> Order:
    """Validate step transition, record history, update order.

    Sets step_updated_at. Also sets started_at if transitioning to IN_PROGRESS
    and started_at is not yet set (preserves existing logic).

    When is_override is True, step validation is bypassed (admin force-completion).
    """
    old_step = order.current_step

    validate_step_transition(old_step, new_step, is_override=is_override)

    from_value = old_step.value if old_step else None
    await record_transition(
        db=db,
        order_id=order.id,
        transition_type=TransitionType.STEP,
        from_value=from_value,
        to_value=new_step.value,
        actor_type=actor_type,
        actor_id=actor_id,
    )

    order.current_step = new_step
    now = _utc_now_naive()
    order.step_updated_at = now
    order.version += 1

    if new_step == BoostStep.IN_PROGRESS and order.started_at is None:
        order.started_at = now

    return order


def why_cancelled(change: OrderTransitionHistory) -> str | None:
    """The reason that is for everybody in the order. An admin writes the others for the admins: one can name who
    left a team, and say why."""
    if change.transition_type != TransitionType.STATUS or change.to_value != OrderStatus.CANCELLED.value:
        return None
    return None if change.reason == FROM_DISCORD else change.reason


def cancel_reason():
    """The same for the bot, which tells everybody that an order was cancelled. Column for a query on Order.

    None after the deadline of the payment, which the bot says in its own words (payment_expired).
    """
    return (
        select(OrderTransitionHistory.reason)
        .where(
            OrderTransitionHistory.order_id == Order.id,
            OrderTransitionHistory.transition_type == TransitionType.STATUS,
            OrderTransitionHistory.to_value == OrderStatus.CANCELLED.value,
            OrderTransitionHistory.reason.notin_((FROM_DISCORD, UNPAID_REASON)),
        )
        .order_by(OrderTransitionHistory.created_at.desc()).limit(1)
        .correlate(Order)
        .scalar_subquery()
    )


def sent_back():
    """Column for a query on Order that is confirmed: an admin took it back from in progress.

    It waits for its booster to start it again. The bot starts by itself what has just been paid, and not this.
    """
    return func.coalesce(
        select(OrderTransitionHistory.from_value == OrderStatus.IN_PROGRESS.value)
        .where(
            OrderTransitionHistory.order_id == Order.id,
            OrderTransitionHistory.transition_type == TransitionType.STATUS,
        )
        .order_by(OrderTransitionHistory.created_at.desc()).limit(1)
        .correlate(Order)
        .scalar_subquery(),
        False,
    ).label("sent_back")


def first_started_at():
    """Column for a query on Order: when it started the first time, which is when its ticket opened.

    `started_at` begins again each time that an admin takes it back or gives it to somebody else, and its ticket is the same.
    An order without its history has only that.
    """
    return func.coalesce(
        select(func.min(OrderTransitionHistory.created_at))
        .where(
            OrderTransitionHistory.order_id == Order.id,
            OrderTransitionHistory.transition_type == TransitionType.STATUS,
            OrderTransitionHistory.to_value == OrderStatus.IN_PROGRESS.value,
        )
        .correlate(Order)
        .scalar_subquery(),
        Order.started_at,
    ).label("first_started_at")


async def get_transition_history(
    db: AsyncSession,
    order_id: uuid.UUID,
) -> list[OrderTransitionHistory]:
    """Return ordered transition history for an order."""
    result = await db.execute(
        select(OrderTransitionHistory)
        .options(selectinload(OrderTransitionHistory.actor))
        .where(OrderTransitionHistory.order_id == order_id)
        .order_by(OrderTransitionHistory.created_at.asc())
    )
    return list(result.scalars().all())
