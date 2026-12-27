"""Group assembly state machine for multi-booster orders."""
import uuid
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Iterable, TypedDict

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.order import (
    AssemblyStatus, ActorType, BoostStep,
    BoosterRole, FORMER_BOOSTER_STATUSES,
    Order,
    OrderBooster,
    OrderBoosterStatus,
    OrderStatus,
    SENT,
    _utc_now_naive,
)
from app.config import get_settings
from app.models.user import User
from app.schemas.user import ROLE_LABELS
from app.services.auth import has_role
from app.services.booster_stats import refresh_completed_counts


def filled_team_slots(boosters) -> int:
    """Keep accepted places visible after completion. Invitations are not confirmations."""
    return sum(ob.status in (OrderBoosterStatus.ACCEPTED, OrderBoosterStatus.ACTIVE, OrderBoosterStatus.COMPLETED)
               for ob in boosters)


def booster_order_filter(user_id: uuid.UUID):
    """Include accepted team members and regular solo assignments."""
    assignments = select(OrderBooster.order_id).where(
        OrderBooster.booster_id == user_id,
        OrderBooster.status.in_([OrderBoosterStatus.ACCEPTED, OrderBoosterStatus.ACTIVE,
                                OrderBoosterStatus.COMPLETED]),
    )
    return (Order.booster_id == user_id) | Order.id.in_(assignments)


def free_roles(order: Order, places: Iterable[OrderBooster]) -> dict[str, int] | None:
    """How many places of each role nobody has, the leader's included. None: the team takes any combination."""
    if not order.role_template_override:
        return None
    taken = Counter(place.plays for place in places if place.holds_place)
    left = {role: order.role_template_override.get(role, 0) - taken[role] for role in ROLE_LABELS}
    return {role: number for role, number in left.items() if number > 0}


def role_names(roles: Iterable[str]) -> str:
    return ", ".join(ROLE_LABELS[role] for role in ROLE_LABELS if role in roles)


async def open_orders(db: AsyncSession, booster_ids: Iterable[uuid.UUID]) -> Counter:
    """In how many orders each of these boosters is now. To warn whoever invites them: nobody is refused for it."""
    booster_ids = list(booster_ids)
    is_open = Order.status.in_([OrderStatus.CONFIRMED, OrderStatus.IN_PROGRESS])
    places = select(OrderBooster.booster_id, Order.id).join(Order, Order.id == OrderBooster.order_id).where(
        OrderBooster.booster_id.in_(booster_ids), is_open,
        OrderBooster.status.in_([OrderBoosterStatus.ACCEPTED, OrderBoosterStatus.ACTIVE]),
    )
    # Discord used to name a booster without giving them a place.
    named = select(Order.booster_id, Order.id).where(
        Order.booster_id.in_(booster_ids), Order.status == OrderStatus.IN_PROGRESS,
    )
    return Counter(booster_id for booster_id, _ in await db.execute(places.union(named)))


class AssemblyRuleError(ValueError):
    """Fixed, user-facing validation message safe for the Discord bot."""


class RoleCapacityError(ValueError):
    """Raised when a role slot is fully filled and cannot accept more boosters."""


class InvalidStateError(ValueError):
    """Raised when an operation is attempted on an OrderBooster in an invalid state."""


class NotEligibleError(ValueError):
    """Raised when somebody who was invited cannot boost any more."""


# What whoever answers an invitation that is over reads, by how it ended.
ALREADY_OVER = {
    OrderBoosterStatus.DECLINED: "This invitation is over: it was declined or its time ran out",
    OrderBoosterStatus.REASSIGNED: "This invitation was withdrawn, or you are no longer in the team",
}


def refuse_if_over(place: OrderBooster) -> None:
    if place.status is not OrderBoosterStatus.INVITED:
        raise InvalidStateError(ALREADY_OVER.get(place.status, "You already accepted this invitation"))


class RoleBreakdownBooster(TypedDict):
    """Typed dict for a single booster entry in the role breakdown."""
    booster_id: uuid.UUID
    status: OrderBoosterStatus
    discord_username: str | None
    discord_avatar: str | None
    payout_amount: int | None


class RoleBreakdownEntry(TypedDict):
    """Typed dict for a single role's breakdown (required/filled/boosters)."""
    required: int
    filled: int
    boosters: list[RoleBreakdownBooster]

ASSEMBLY_TIMEOUT_MINUTES: int = 60
INVITATION_TIMEOUT_MINUTES: int = 30


def calculate_payout_per_booster(total_gold: int, num_boosters: int, rate_bp: int) -> int:
    """Calculate equal payout per booster using integer arithmetic.

    Formula: total_gold * rate_bp // 10000 // num_boosters
    Remainder stays with the platform.

    Args:
        total_gold: Total gold amount for the order (must be > 0).
        num_boosters: Number of boosters splitting the payout (must be > 0).
        rate_bp: Earnings rate in basis points (6500 = 65.00%, must be > 0).

    Returns:
        Integer gold payout per booster.

    Raises:
        ValueError: If any input is <= 0 or if the computed payout is zero.
    """
    if total_gold <= 0:
        raise ValueError(f"total_gold must be positive, got {total_gold}")
    if num_boosters <= 0:
        raise ValueError(f"num_boosters must be positive, got {num_boosters}")
    if rate_bp <= 0:
        raise ValueError(f"rate_bp must be positive, got {rate_bp}")
    payout = total_gold * rate_bp // 10000 // num_boosters
    if payout <= 0:
        raise ValueError(
            f"Computed payout is zero (total_gold={total_gold}, rate_bp={rate_bp}, "
            f"num_boosters={num_boosters}) — order gold too small for this rate"
        )
    return payout


def estimate_payout_per_booster(total_gold: int, num_boosters: int, rate_bp: int) -> int:
    """Non-raising payout estimate for display and preview use.

    Same formula as calculate_payout_per_booster but returns 0 instead of
    raising ValueError for invalid inputs or zero results.
    """
    if total_gold <= 0 or num_boosters <= 0 or rate_bp <= 0:
        return 0
    return total_gold * rate_bp // 10000 // num_boosters


def booster_share(order: Order, locked: int | None = None) -> int:
    """What each booster of an order earns, for every screen, message and export.

    A locked share never changes. A finished order without one is older than the locked shares:
    it keeps the figure it always had, like the totals that add up finished orders in SQL.
    """
    if locked is not None:
        return locked
    base = order.total_gold if order.status == OrderStatus.COMPLETED else order.booster_pay_base
    return estimate_payout_per_booster(
        base, max(order.required_boosters, 1), get_settings().booster_earnings_rate_bp
    )


def share_to_lock(order: Order) -> int:
    """The same amount when an order starts or is settled. Raises ValueError if it pays nothing."""
    return calculate_payout_per_booster(
        order.booster_pay_base, order.required_boosters, get_settings().booster_earnings_rate_bp
    )


def locked_share():
    """Column for a query on Order: the share its boosters have locked, or null. All have the same one."""
    return (
        select(func.max(OrderBooster.payout_amount))
        .where(
            OrderBooster.order_id == Order.id,
            OrderBooster.status.in_([OrderBoosterStatus.ACTIVE, OrderBoosterStatus.COMPLETED]),
        )
        .correlate(Order)
        .scalar_subquery()
        .label("locked_share")
    )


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
            await refresh_completed_counts(db, order)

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

        Called from web and bot end-roll when
        ``required_boosters > 1``.
        """
        order.assembly_status = AssemblyStatus.ASSEMBLING
        order.assembly_timeout_at = _utc_now_naive() + timedelta(
            minutes=ASSEMBLY_TIMEOUT_MINUTES
        )
        order.timeout_notified_at = None  # a warning of an earlier clock would hide the one of this
        return order

    async def remove_booster(
        self, db: AsyncSession, order: Order, booster_id: uuid.UUID
    ) -> Order:
        """Take a booster, or their invitation, out of the team and revert assembly state if needed.

        Their place stays as REASSIGNED, free for somebody else: with it, Discord knows who
        loses the ticket even if it hears of it later.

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

        if order_booster is None or order_booster.status in FORMER_BOOSTER_STATUSES:
            raise AssemblyRuleError("Booster not in this order")

        if order_booster.role is BoosterRole.LEAD:
            raise AssemblyRuleError("Cannot remove lead booster")

        order_booster.status = OrderBoosterStatus.REASSIGNED

        # If the order was READY but now falls below the required count,
        # revert back to ASSEMBLING so additional boosters can be recruited.
        if order.assembly_status is AssemblyStatus.READY:
            if not await self.check_group_ready(db, order):
                await self.transition_assembly(
                    db, order, AssemblyStatus.ASSEMBLING
                )

        return order

    # ------------------------------------------------------------------
    # Assembly state query methods
    # ------------------------------------------------------------------

    async def get_role_breakdown(
        self,
        order: Order,
        order_boosters: list[OrderBooster],
    ) -> dict[str, RoleBreakdownEntry] | None:
        """Compute role breakdown from role_template_override and OrderBooster records.

        Returns a dict keyed by role name (e.g. "tank", "healer") with
        required/filled counts and booster info for each role.  Returns
        ``None`` if the order has no ``role_template_override`` (flat list
        mode, no role grouping).

        Args:
            order: The order with ``role_template_override``.
            order_boosters: Pre-loaded OrderBooster records for the order.
                **Must** have the ``booster`` relationship eager-loaded
                (e.g. via ``selectinload(OrderBooster.booster)``) since the
                method accesses ``ob.booster_discord_username`` and
                ``ob.booster_discord_avatar`` which proxy through it.
        """
        if not order.role_template_override:
            return None

        breakdown: dict[str, RoleBreakdownEntry] = {}
        for role_name, required_count in order.role_template_override.items():
            breakdown[role_name] = RoleBreakdownEntry(
                required=required_count,
                filled=0,
                boosters=[],
            )

        for ob in order_boosters:
            role_key = ob.plays or ob.role.value
            if role_key not in breakdown:
                # Boosters with roles not in the template (e.g. a leader
                # from before the roll asked for a role) get their own
                # entry with required=0
                breakdown[role_key] = RoleBreakdownEntry(
                    required=0,
                    filled=0,
                    boosters=[],
                )
            if ob.status in (
                OrderBoosterStatus.ACCEPTED,
                OrderBoosterStatus.ACTIVE,
                OrderBoosterStatus.COMPLETED,
            ):
                breakdown[role_key]["filled"] += 1
            breakdown[role_key]["boosters"].append(RoleBreakdownBooster(
                booster_id=ob.booster_id,
                status=ob.status,
                discord_username=ob.booster_discord_username,
                discord_avatar=ob.booster_discord_avatar,
                payout_amount=ob.payout_amount,
            ))

        return breakdown

    # ------------------------------------------------------------------
    # Recruitment flow methods (Phase 9)
    # ------------------------------------------------------------------

    async def _places(self, db: AsyncSession, order: Order) -> list[OrderBooster]:
        """Every place of the order as it is now. The caller holds the order row lock."""
        return list(await db.scalars(
            select(OrderBooster).where(OrderBooster.order_id == order.id)
            .execution_options(populate_existing=True)
        ))

    async def invite_booster(
        self,
        db: AsyncSession,
        order: Order,
        booster: User,
        role: BoosterRole | None = None,
        timeout_minutes: int | None = None,
        invited_by: User | None = None,
    ) -> OrderBooster:
        """Invite a booster to a multi-booster order.

        Creates an OrderBooster with INVITED status and a computed expiry
        deadline.  Validates that:
        - The order is in ASSEMBLING state
        - The booster is not already in the order
        - There is capacity: a place for the role and for one more booster.
          An invitation past its time does not hold any.

        Args:
            db: Database session.
            order: The order to invite the booster to.
            booster: The User being invited.
            role: The WoW role the booster will fill. Without one, the first
                role that is free, or MDPS if the team takes any combination.
                Must NOT be LEAD (leads are assigned during begin_assembly).
            timeout_minutes: Override for invitation expiry.  Falls back to
                ``INVITATION_TIMEOUT_MINUTES`` (30 min) if not provided.
            invited_by: Who sends it, the leader or an admin.

        Returns:
            The created OrderBooster record.

        Raises:
            ValueError: If any validation fails.
        """
        if order.assembly_status is not AssemblyStatus.ASSEMBLING:
            raise ValueError(
                f"Order must be in ASSEMBLING state, currently {order.assembly_status}"
            )

        if booster.is_banned:
            raise AssemblyRuleError("This booster is unavailable")
        if role is BoosterRole.LEAD:
            raise ValueError("Cannot invite as LEAD; leads are assigned during assembly start")

        # Self-referral prevention: advertiser cannot be a booster on their own order
        if order.advertiser_id and order.advertiser_id == booster.id:
            raise AssemblyRuleError("The advertiser of this order cannot boost it")

        # Prevent customer from boosting their own order
        if order.customer_id and order.customer_id == booster.id:
            raise AssemblyRuleError("The customer cannot boost their own order")

        places = await self._places(db, order)
        prior = next((place for place in places if place.booster_id == booster.id), None)
        if prior is not None and prior.holds_place:
            raise AssemblyRuleError("Booster already in this order")

        free = free_roles(order, places)
        if free is not None:
            if role is None:
                if not free:
                    raise AssemblyRuleError("No unfilled roles available")
                role = BoosterRole(next(iter(free)))
            elif role.value not in free:
                raise AssemblyRuleError(
                    f"No place is left for a {ROLE_LABELS[role.value]}"
                    + (f". Free roles: {role_names(free)}" if free else "")
                )

        if sum(place.holds_place for place in places) >= order.required_boosters:
            raise AssemblyRuleError("All slots are filled or pending")

        if prior is not None:
            # A fresh invitation ID makes old Discord buttons harmless. Only now: whoever is refused stays as they were.
            await db.delete(prior)
            await db.flush()

        timeout = timeout_minutes or INVITATION_TIMEOUT_MINUTES
        expires_at = _utc_now_naive() + timedelta(minutes=timeout)

        order_booster = OrderBooster(
            order_id=order.id,
            booster_id=booster.id,
            role=role or BoosterRole.MDPS,
            status=OrderBoosterStatus.INVITED,
            invitation_expires_at=expires_at,
            invited_by_id=invited_by.id if invited_by else None,
        )
        db.add(order_booster)
        return order_booster

    async def accept_invitation(
        self,
        db: AsyncSession,
        order_booster: OrderBooster,
        *,
        order: Order | None = None,
    ) -> OrderBooster:
        """Accept an outstanding invitation.

        Validates the invitation is still INVITED and not expired, then
        transitions to ACCEPTED.  Also triggers ``auto_transition_to_ready``
        on the parent order.

        Args:
            db: Database session.
            order_booster: The OrderBooster to accept.
            order: Pre-loaded Order (avoids redundant query when caller
                already holds the row, e.g. under FOR UPDATE).

        Raises:
            InvalidStateError: If the invitation is not in INVITED status.
            NotEligibleError: If they were banned or lost the booster role since.
            ValueError: If the invitation has expired.
            RoleCapacityError: If the booster's role slot is already full.
        """
        refuse_if_over(order_booster)

        if (
            order_booster.invitation_expires_at is not None
            and order_booster.invitation_expires_at < _utc_now_naive()
        ):
            raise ValueError("This invitation has expired. Ask for a new one")

        # The button in Discord works without a session of the web, which stops them there.
        booster = await db.get(User, order_booster.booster_id)
        if booster.is_banned:
            raise NotEligibleError("Your account has been suspended")
        if not has_role(booster, "booster"):
            raise NotEligibleError("You need the Booster role to join a team")

        # Use pre-loaded order or fetch it
        if order is None:
            order_result = await db.execute(
                select(Order).where(Order.id == order_booster.order_id)
            )
            order = order_result.scalar_one()

        if order.assembly_status != AssemblyStatus.ASSEMBLING or order.status != OrderStatus.CONFIRMED:
            raise AssemblyRuleError("This group is not accepting invitations")
        # Role capacity check: prevent over-filling a specific role
        if order.role_template_override:
            role = order_booster.plays
            required_for_role = order.role_template_override.get(role, 0)
            others = [place for place in await self._places(db, order) if place.id != order_booster.id]
            filled_for_role = sum(
                place.plays == role and place.status in (OrderBoosterStatus.ACCEPTED, OrderBoosterStatus.ACTIVE)
                for place in others
            )

            if filled_for_role >= required_for_role:
                free = free_roles(order, others)
                raise RoleCapacityError(
                    f"The role {ROLE_LABELS[role]} is fully filled ({filled_for_role}/{required_for_role})"
                    + (f". Free roles: {role_names(free)}. Ask for another invitation" if free else "")
                )

        order_booster.status = OrderBoosterStatus.ACCEPTED
        order_booster.accepted_at = _utc_now_naive()
        order_booster.delivery = SENT

        await self.auto_transition_to_ready(db, order)

        return order_booster

    async def decline_invitation(
        self, db: AsyncSession, order_booster: OrderBooster
    ) -> OrderBooster:
        """Decline an outstanding invitation.

        Sets the OrderBooster status to DECLINED. If the order was cancelled nobody
        waited for them any more, so they refused nothing: REASSIGNED, as when its time runs out.

        Raises:
            InvalidStateError: If the invitation is not in INVITED status.
        """
        refuse_if_over(order_booster)
        order = await db.get(Order, order_booster.order_id)
        order_booster.status = OrderBoosterStatus.REASSIGNED if order.status == OrderStatus.CANCELLED \
            else OrderBoosterStatus.DECLINED
        order_booster.delivery = SENT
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
            raise AssemblyRuleError("Cannot leave after order started")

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
            raise AssemblyRuleError("Order must be in READY state")

        # Verify caller is the lead booster
        lead_result = await db.execute(
            select(OrderBooster).where(
                OrderBooster.order_id == order.id,
                OrderBooster.booster_id == lead_booster_id,
                OrderBooster.role == BoosterRole.LEAD,
            )
        )
        if lead_result.scalar_one_or_none() is None:
            raise AssemblyRuleError("Only the lead booster can start the order")

        # Defense-in-depth: verify group readiness
        if not await self.check_group_ready(db, order):
            raise AssemblyRuleError("Group is not ready: insufficient accepted boosters")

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
        payout_per_booster = share_to_lock(order)
        await db.execute(
            update(OrderBooster)
            .where(
                OrderBooster.order_id == order.id,
                OrderBooster.status == OrderBoosterStatus.ACTIVE,
            )
            .values(payout_amount=payout_per_booster)
        )

        from app.services.state_machine import execute_status_transition, execute_step_transition
        await execute_status_transition(
            db=db, order=order, new_status=OrderStatus.IN_PROGRESS,
            actor_type=ActorType.BOOSTER, actor_id=lead_booster_id,
        )
        order.assembly_status = AssemblyStatus.IN_PROGRESS
        order.assembly_timeout_at = None
        order.started_at = _utc_now_naive()
        if order.current_step is None:
            await execute_step_transition(
                db=db, order=order, new_step=BoostStep.WAITING,
                actor_type=ActorType.SYSTEM, actor_id=None,
            )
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
