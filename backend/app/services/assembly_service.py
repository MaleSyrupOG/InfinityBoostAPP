"""Group assembly state machine for multi-booster orders."""
import math
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.order import (
    AssemblyStatus,
    BoosterRole,
    Order,
    OrderBooster,
    OrderBoosterStatus,
    OrderStatus,
    _utc_now_naive,
)
from app.models.user import User

ASSEMBLY_TIMEOUT_MINUTES: int = 60
INVITATION_TIMEOUT_MINUTES: int = 30
BOOSTER_EARNINGS_RATE: float = 0.65


def calculate_payout_per_booster(total_gold: int, num_boosters: int) -> int:
    """Calculate equal payout per booster.  Remainder stays with platform."""
    return math.floor((total_gold * BOOSTER_EARNINGS_RATE) / num_boosters)


class AssemblyService:
    """Manages group assembly state machine for multi-booster orders.

    Centralizes all assembly state transitions so routers and bot endpoints
    do not contain ad-hoc state machine logic.  Every status change goes
    through ``transition_assembly`` which enforces the valid-transition map.
    """

    VALID_TRANSITIONS: dict[AssemblyStatus, list[AssemblyStatus]] = {
        AssemblyStatus.ASSEMBLING: [AssemblyStatus.READY],
        AssemblyStatus.READY: [AssemblyStatus.ASSEMBLING, AssemblyStatus.IN_PROGRESS],
        AssemblyStatus.IN_PROGRESS: [AssemblyStatus.COMPLETED],
    }

    async def transition_assembly(
        self, db: AsyncSession, order: Order, new_status: AssemblyStatus
    ) -> Order:
        """Validate and apply an assembly status transition.

        Raises ``ValueError`` if the order does not use group assembly or
        if the requested transition is not in ``VALID_TRANSITIONS``.
        """
        if order.assembly_status is None:
            raise ValueError("Order does not use group assembly")

        valid_targets = self.VALID_TRANSITIONS.get(order.assembly_status, [])
        if new_status not in valid_targets:
            raise ValueError(
                f"Cannot transition from {order.assembly_status.value} "
                f"to {new_status.value}"
            )

        order.assembly_status = new_status

        if new_status is AssemblyStatus.IN_PROGRESS:
            order.status = OrderStatus.IN_PROGRESS
            order.started_at = _utc_now_naive()

        if new_status is AssemblyStatus.COMPLETED:
            order.status = OrderStatus.COMPLETED
            order.completed_at = _utc_now_naive()

        return order

    async def check_group_ready(self, db: AsyncSession, order: Order) -> bool:
        """Return True when filled slots meet or exceed ``required_boosters``."""
        filled = await self.get_filled_slots(db, order)
        return filled >= order.required_boosters

    async def get_filled_slots(self, db: AsyncSession, order: Order) -> int:
        """Count boosters in ACCEPTED or ACTIVE status for *order*."""
        result = await db.execute(
            select(func.count(OrderBooster.id)).where(
                OrderBooster.order_id == order.id,
                OrderBooster.status.in_([
                    OrderBoosterStatus.ACCEPTED,
                    OrderBoosterStatus.ACTIVE,
                ]),
            )
        )
        return result.scalar() or 0

    async def auto_transition_to_ready(
        self, db: AsyncSession, order: Order
    ) -> Order | None:
        """Transition to READY if the group is full.

        This method is part of the assembly state-machine contract.  It is
        called from Phase 9's booster acceptance flow when a booster accepts
        an invitation and the group may now be complete.

        Returns the order if a transition occurred, ``None`` otherwise.
        """
        if order.assembly_status is not AssemblyStatus.ASSEMBLING:
            return None

        if await self.check_group_ready(db, order):
            await self.transition_assembly(db, order, AssemblyStatus.READY)
            return order

        return None

    async def begin_assembly(self, db: AsyncSession, order: Order) -> Order:
        """Start group assembly for a multi-booster order.

        Sets the assembly status to ASSEMBLING and computes the timeout
        deadline from ``ASSEMBLY_TIMEOUT_MINUTES``.

        Called from bot end-roll and admin assign when
        ``required_boosters > 1``.
        """
        order.assembly_status = AssemblyStatus.ASSEMBLING
        order.assembly_timeout_at = _utc_now_naive() + timedelta(
            minutes=ASSEMBLY_TIMEOUT_MINUTES
        )
        return order

    async def remove_booster(
        self, db: AsyncSession, order: Order, booster_id: uuid.UUID
    ) -> Order:
        """Remove a booster from the order and revert assembly state if needed.

        Raises ``ValueError`` if the booster is not in the order or if the
        booster holds the LEAD role (lead removal is not permitted).
        """
        result = await db.execute(
            select(OrderBooster).where(
                OrderBooster.order_id == order.id,
                OrderBooster.booster_id == booster_id,
            )
        )
        order_booster = result.scalar_one_or_none()

        if order_booster is None:
            raise ValueError("Booster not in this order")

        if order_booster.role is BoosterRole.LEAD:
            raise ValueError("Cannot remove lead booster")

        await db.delete(order_booster)

        # If the order was READY but now falls below the required count,
        # revert back to ASSEMBLING so additional boosters can be recruited.
        if order.assembly_status is AssemblyStatus.READY:
            if not await self.check_group_ready(db, order):
                await self.transition_assembly(
                    db, order, AssemblyStatus.ASSEMBLING
                )

        return order

    # ------------------------------------------------------------------
    # Recruitment flow methods (Phase 9)
    # ------------------------------------------------------------------

    async def get_pending_and_filled_count(
        self, db: AsyncSession, order: Order
    ) -> int:
        """Count OrderBoosters NOT in DECLINED or COMPLETED status.

        Used by ``invite_booster`` to prevent over-inviting: INVITED,
        ACCEPTED, and ACTIVE boosters all occupy a slot (or a pending slot).
        """
        result = await db.execute(
            select(func.count(OrderBooster.id)).where(
                OrderBooster.order_id == order.id,
                OrderBooster.status.notin_([
                    OrderBoosterStatus.DECLINED,
                    OrderBoosterStatus.COMPLETED,
                ]),
            )
        )
        return result.scalar() or 0

    async def invite_booster(
        self,
        db: AsyncSession,
        order: Order,
        booster: User,
        role: BoosterRole = BoosterRole.MDPS,
        timeout_minutes: int | None = None,
    ) -> OrderBooster:
        """Invite a booster to a multi-booster order.

        Creates an OrderBooster with INVITED status and a computed expiry
        deadline.  Validates that:
        - The order is in ASSEMBLING state
        - The booster is not already in the order
        - There is capacity (pending + filled < required_boosters)

        Args:
            db: Database session.
            order: The order to invite the booster to.
            booster: The User being invited.
            role: The WoW role the booster will fill (defaults to MDPS).
                Must NOT be LEAD (leads are assigned during begin_assembly).
            timeout_minutes: Override for invitation expiry.  Falls back to
                ``INVITATION_TIMEOUT_MINUTES`` (30 min) if not provided.

        Returns:
            The created OrderBooster record.

        Raises:
            ValueError: If any validation fails.
        """
        if order.assembly_status is not AssemblyStatus.ASSEMBLING:
            raise ValueError(
                f"Order must be in ASSEMBLING state, currently {order.assembly_status}"
            )

        if role is BoosterRole.LEAD:
            raise ValueError("Cannot invite as LEAD; leads are assigned during assembly start")

        # Check if booster already in this order (any status)
        existing = await db.execute(
            select(OrderBooster).where(
                OrderBooster.order_id == order.id,
                OrderBooster.booster_id == booster.id,
            )
        )
        if existing.scalar_one_or_none() is not None:
            raise ValueError("Booster already in this order")

        # Capacity check: count all non-declined, non-completed slots
        pending_and_filled = await self.get_pending_and_filled_count(db, order)
        if pending_and_filled >= order.required_boosters:
            raise ValueError("All slots are filled or pending")

        timeout = timeout_minutes or INVITATION_TIMEOUT_MINUTES
        expires_at = _utc_now_naive() + timedelta(minutes=timeout)

        order_booster = OrderBooster(
            order_id=order.id,
            booster_id=booster.id,
            role=role,
            status=OrderBoosterStatus.INVITED,
            invitation_expires_at=expires_at,
        )
        db.add(order_booster)
        return order_booster

    async def accept_invitation(
        self, db: AsyncSession, order_booster: OrderBooster
    ) -> OrderBooster:
        """Accept an outstanding invitation.

        Validates the invitation is still INVITED and not expired, then
        transitions to ACCEPTED.  Also triggers ``auto_transition_to_ready``
        on the parent order.

        Raises:
            ValueError: If the invitation is not in INVITED status or has
                expired.
        """
        if order_booster.status is not OrderBoosterStatus.INVITED:
            raise ValueError(
                f"Cannot accept: current status is {order_booster.status.value}"
            )

        if (
            order_booster.invitation_expires_at is not None
            and order_booster.invitation_expires_at < _utc_now_naive()
        ):
            raise ValueError("Invitation has expired")

        order_booster.status = OrderBoosterStatus.ACCEPTED
        order_booster.accepted_at = _utc_now_naive()

        # Load the order for auto-transition check
        order_result = await db.execute(
            select(Order).where(Order.id == order_booster.order_id)
        )
        order = order_result.scalar_one()
        await self.auto_transition_to_ready(db, order)

        return order_booster

    async def decline_invitation(
        self, db: AsyncSession, order_booster: OrderBooster
    ) -> OrderBooster:
        """Decline an outstanding invitation.

        Sets the OrderBooster status to DECLINED.

        Raises:
            ValueError: If the invitation is not in INVITED status.
        """
        if order_booster.status is not OrderBoosterStatus.INVITED:
            raise ValueError(
                f"Cannot decline: current status is {order_booster.status.value}"
            )

        order_booster.status = OrderBoosterStatus.DECLINED
        return order_booster

    async def leave_group(
        self, db: AsyncSession, order: Order, booster_id: uuid.UUID
    ) -> Order:
        """Allow a booster to leave a group during assembly.

        Delegates to ``remove_booster`` after validating the order is in
        ASSEMBLING or READY state (not IN_PROGRESS or COMPLETED).

        Raises:
            ValueError: If the order has already started or the booster
                is the lead.
        """
        if order.assembly_status not in (
            AssemblyStatus.ASSEMBLING,
            AssemblyStatus.READY,
        ):
            raise ValueError("Cannot leave after order started")

        await self.remove_booster(db, order, booster_id)
        return order

    async def start_order(
        self, db: AsyncSession, order: Order, lead_booster_id: uuid.UUID
    ) -> Order:
        """Start a multi-booster order.

        Only the lead booster may start the order, and only when the order
        is in READY state.  Transitions all ACCEPTED OrderBoosters to ACTIVE
        and moves the order to IN_PROGRESS.

        Raises:
            ValueError: If the order is not READY or the caller is not
                the lead booster.
        """
        if order.assembly_status is not AssemblyStatus.READY:
            raise ValueError(
                f"Order must be in READY state, currently {order.assembly_status}"
            )

        # Verify caller is the lead booster
        lead_result = await db.execute(
            select(OrderBooster).where(
                OrderBooster.order_id == order.id,
                OrderBooster.booster_id == lead_booster_id,
                OrderBooster.role == BoosterRole.LEAD,
            )
        )
        if lead_result.scalar_one_or_none() is None:
            raise ValueError("Only the lead booster can start the order")

        # Defense-in-depth: verify group readiness
        if not await self.check_group_ready(db, order):
            raise ValueError("Group is not ready: insufficient accepted boosters")

        # Transition all ACCEPTED boosters to ACTIVE
        await db.execute(
            update(OrderBooster)
            .where(
                OrderBooster.order_id == order.id,
                OrderBooster.status == OrderBoosterStatus.ACCEPTED,
            )
            .values(status=OrderBoosterStatus.ACTIVE)
        )

        # Also set the lead to ACTIVE if still ACCEPTED
        await db.execute(
            update(OrderBooster)
            .where(
                OrderBooster.order_id == order.id,
                OrderBooster.role == BoosterRole.LEAD,
                OrderBooster.status == OrderBoosterStatus.ACCEPTED,
            )
            .values(status=OrderBoosterStatus.ACTIVE)
        )

        # Lock payout amounts for all ACTIVE boosters at order start time
        payout_per_booster = calculate_payout_per_booster(
            order.total_gold, order.required_boosters
        )
        await db.execute(
            update(OrderBooster)
            .where(
                OrderBooster.order_id == order.id,
                OrderBooster.status == OrderBoosterStatus.ACTIVE,
            )
            .values(payout_amount=payout_per_booster)
        )

        await self.transition_assembly(db, order, AssemblyStatus.IN_PROGRESS)
        return order

    async def get_expired_invitations(
        self, db: AsyncSession
    ) -> list[OrderBooster]:
        """Query all OrderBoosters with expired invitations.

        Returns invitations that are still INVITED but whose
        ``invitation_expires_at`` has passed.  Used by the background
        expiry task to clean up stale invitations.
        """
        now = _utc_now_naive()
        result = await db.execute(
            select(OrderBooster).where(
                OrderBooster.status == OrderBoosterStatus.INVITED,
                OrderBooster.invitation_expires_at < now,
            )
        )
        return list(result.scalars().all())

    async def expire_invitation(
        self, db: AsyncSession, order_booster: OrderBooster
    ) -> OrderBooster:
        """Mark an expired invitation as DECLINED.

        Expired invitations are treated as declines so the slot is freed
        for new invitations.

        Raises:
            ValueError: If the invitation is not in INVITED status.
        """
        if order_booster.status is not OrderBoosterStatus.INVITED:
            raise ValueError(
                f"Cannot expire: current status is {order_booster.status.value}"
            )

        order_booster.status = OrderBoosterStatus.DECLINED
        return order_booster


assembly_service = AssemblyService()
