"""Group assembly state machine for multi-booster orders."""
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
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

ASSEMBLY_TIMEOUT_MINUTES: int = 60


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


assembly_service = AssemblyService()
