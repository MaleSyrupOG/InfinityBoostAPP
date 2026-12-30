"""Operations service for scheduling, auto-assign, disputes, capacity, and SLA monitoring."""
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional


def _utc_now_naive() -> datetime:
    """Return current UTC time as a naive datetime.

    asyncpg 0.31+ rejects timezone-aware datetimes for TIMESTAMP WITHOUT
    TIME ZONE columns.  All runtime comparisons and query parameters must
    use naive UTC values to match the database schema.
    """
    return datetime.now(timezone.utc).replace(tzinfo=None)
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, and_, or_, update, text
from sqlalchemy.orm import selectinload

from app.models.operations import (
    BoosterShift, ShiftStatus, ShiftTemplate,
    AutoAssignConfig,
    Dispute, DisputeStatus, DisputeCategory, DisputeResolution, DisputeEvidence, DisputeMessage,
    ServiceCapacity, BoosterCapacity,
    SLAConfig, SLABreach, SLABreachStatus
)
from app.models.order import (
    BoosterRole, Order, OrderBooster, OrderBoosterStatus, OrderStatus, OrderTransitionHistory, TransitionType,
)
from app.models.user import User
from app.services.assembly_service import IN_TEAM, booster_order_filter
from app.services.assignment_service import why_unfit


def when_paid():
    """Column for a query on Order: since when its customer waits for a booster.

    The step to confirmed that followed its last pending, or the first one of an order that an
    admin created already paid. A roll, a decline or a change of booster also ends in confirmed,
    but from another status: the customer has been waiting since before.
    An order older than the history (March 2026) counts from its creation. It is late anyway,
    and without a date nobody would hear about it.
    """
    paid = (
        select(func.max(OrderTransitionHistory.created_at))
        .where(
            OrderTransitionHistory.order_id == Order.id,
            OrderTransitionHistory.transition_type == TransitionType.STATUS,
            OrderTransitionHistory.to_value == OrderStatus.CONFIRMED.value,
            or_(
                OrderTransitionHistory.from_value.is_(None),
                OrderTransitionHistory.from_value == OrderStatus.PENDING.value,
            ),
        )
        .correlate(Order)
        .scalar_subquery()
    )
    return func.coalesce(paid, Order.created_at)


async def current_orders_of(db: AsyncSession, booster_id: uuid.UUID) -> int:
    """How busy a booster is: their own orders and the teams they are in."""
    return await db.scalar(select(func.count(Order.id)).where(
        booster_order_filter(booster_id), Order.status.in_([OrderStatus.CONFIRMED, OrderStatus.IN_PROGRESS]), Order.takes_a_booster,
    ))


def takes_part(user_id: uuid.UUID):
    """Filter for a query on Dispute: who reads it and answers it, besides the admins.

    Whoever opened it, the booster it was opened about, and everybody in the team that has the order, or who finished the raid run
    that it is a seat of. Whoever left that team does not, unless they led it when the dispute was opened: it is about them.
    """
    teams = select(Order.id).where(Order.required_boosters > 1, booster_order_filter(user_id))
    runs = select(OrderBooster.order_id).join(Order, Order.id == OrderBooster.order_id).where(
        OrderBooster.booster_id == user_id, Order.raid_run_id.is_not(None),
    )
    return or_(Dispute.customer_id == user_id, Dispute.booster_id == user_id, Dispute.order_id.in_(teams), Dispute.order_id.in_(runs))


def open_dispute():
    """Condition on Order: somebody is still talking about it."""
    return (
        select(Dispute.id)
        .where(Dispute.order_id == Order.id, Dispute.status.not_in((DisputeStatus.RESOLVED, DisputeStatus.CLOSED)))
        .correlate(Order)
        .exists()
    )


def team_of(order: Order) -> list[tuple[str, OrderBooster]]:
    """Who took part in the order of a team, the leader first and whoever left it last: "leader", "member" or "former".

    Not who was only invited. Whoever left and was invited again left all the same, until they accept. The order comes
    with its places, and they with their boosters. Empty: one booster does it.
    """
    if order.required_boosters == 1:
        return []
    team = []
    for place in order.order_boosters:
        if place.status in (*IN_TEAM, OrderBoosterStatus.COMPLETED):
            team.append(("leader" if place.role is BoosterRole.LEAD else "member", place))
        elif place.had_left or place.status is OrderBoosterStatus.REASSIGNED and place.accepted_at:
            team.append(("former", place))
    states = ("leader", "member", "former")
    return sorted(team, key=lambda one: (states.index(one[0]), one[1].booster.discord_username))


# What team_of reads of an order.
WITH_TEAM = selectinload(Order.order_boosters).selectinload(OrderBooster.booster)


class OperationsService:
    """Service for operations management."""

    # ==================== SHIFT SCHEDULING ====================

    async def get_shifts(
        self,
        db: AsyncSession,
        booster_id: Optional[uuid.UUID] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        status: Optional[ShiftStatus] = None
    ) -> list[BoosterShift]:
        """Get shifts with optional filters."""
        query = select(BoosterShift).options(selectinload(BoosterShift.booster))

        if booster_id:
            query = query.where(BoosterShift.booster_id == booster_id)
        if start_date:
            query = query.where(BoosterShift.start_time >= start_date)
        if end_date:
            query = query.where(BoosterShift.end_time <= end_date)
        if status:
            query = query.where(BoosterShift.status == status)

        query = query.order_by(BoosterShift.start_time)
        result = await db.execute(query)
        return list(result.scalars().all())

    async def create_shift(
        self,
        db: AsyncSession,
        booster_id: uuid.UUID,
        start_time: datetime,
        end_time: datetime,
        specialties: list[str] = None,
        max_orders: int = 3,
        notes: str = None
    ) -> BoosterShift:
        """Create a new shift for a booster."""
        shift = BoosterShift(
            booster_id=booster_id,
            start_time=start_time,
            end_time=end_time,
            specialties=specialties or [],
            max_orders=max_orders,
            notes=notes
        )
        db.add(shift)
        await db.flush()
        await db.refresh(shift)
        return shift

    async def update_shift(
        self,
        db: AsyncSession,
        shift_id: uuid.UUID,
        **kwargs
    ) -> Optional[BoosterShift]:
        """Update a shift."""
        result = await db.execute(
            select(BoosterShift).where(BoosterShift.id == shift_id)
        )
        shift = result.scalar_one_or_none()
        if not shift:
            return None

        for key, value in kwargs.items():
            if hasattr(shift, key) and value is not None:
                setattr(shift, key, value)

        await db.flush()
        await db.refresh(shift)
        return shift

    async def delete_shift(self, db: AsyncSession, shift_id: uuid.UUID) -> bool:
        """Delete a shift."""
        result = await db.execute(
            select(BoosterShift).where(BoosterShift.id == shift_id)
        )
        shift = result.scalar_one_or_none()
        if not shift:
            return False

        await db.delete(shift)
        await db.flush()
        return True

    async def get_available_boosters_for_shift(
        self,
        db: AsyncSession,
        start_time: datetime,
        specialty: str = None
    ) -> list[dict]:
        """Get boosters available during a time slot."""
        query = select(BoosterShift).options(
            selectinload(BoosterShift.booster)
        ).where(
            and_(
                BoosterShift.start_time <= start_time,
                BoosterShift.end_time > start_time,
                BoosterShift.status == ShiftStatus.AVAILABLE,
                BoosterShift.orders_taken < BoosterShift.max_orders
            )
        )

        if specialty:
            # Filter by specialty (JSON contains)
            query = query.where(BoosterShift.specialties.contains([specialty]))

        result = await db.execute(query)
        shifts = result.scalars().all()

        return [
            {
                "shift_id": str(shift.id),
                "booster_id": str(shift.booster_id),
                "booster_name": shift.booster.discord_username if shift.booster else "Unknown",
                "specialties": shift.specialties,
                "orders_taken": shift.orders_taken,
                "max_orders": shift.max_orders,
                "available_slots": shift.max_orders - shift.orders_taken
            }
            for shift in shifts
        ]

    # ==================== AUTO-ASSIGN ALGORITHM ====================

    async def get_auto_assign_config(self, db: AsyncSession) -> AutoAssignConfig:
        """Get auto-assign configuration, creating default if not exists."""
        result = await db.execute(select(AutoAssignConfig).limit(1))
        config = result.scalar_one_or_none()

        if not config:
            config = AutoAssignConfig()
            db.add(config)
            await db.flush()
            await db.refresh(config)

        return config

    async def update_auto_assign_config(
        self,
        db: AsyncSession,
        admin_id: uuid.UUID,
        **kwargs
    ) -> AutoAssignConfig:
        """Update auto-assign configuration."""
        config = await self.get_auto_assign_config(db)

        for key, value in kwargs.items():
            if hasattr(config, key) and value is not None:
                setattr(config, key, value)

        config.updated_by = admin_id
        await db.flush()
        await db.refresh(config)
        return config

    async def calculate_booster_score(
        self,
        db: AsyncSession,
        booster_id: uuid.UUID,
        service_category: str,
        config: AutoAssignConfig,
        booster_rating: float | None = None
    ) -> float:
        """Calculate a booster's score for auto-assignment."""
        score = 0.0

        current_orders = await current_orders_of(db, booster_id)

        # Get booster's shift (if on shift)
        now = _utc_now_naive()
        shift_result = await db.execute(
            select(BoosterShift).where(
                and_(
                    BoosterShift.booster_id == booster_id,
                    BoosterShift.start_time <= now,
                    BoosterShift.end_time > now,
                    BoosterShift.status == ShiftStatus.AVAILABLE
                )
            )
        )
        current_shift = shift_result.scalar_one_or_none()

        # 1. Specialty score (0-100)
        specialty_score = 0
        if current_shift and service_category in current_shift.specialties:
            specialty_score = 100
        else:
            # Default score for boosters without specialty match
            specialty_score = 50

        # 2. Rating score (0-100) - use the rating from User model
        rating_score = 0
        if booster_rating:
            rating_score = (booster_rating / 5.0) * 100

        # 3. Workload score (0-100, less is better)
        workload_score = max(0, 100 - (current_orders * 20))

        # 4. Availability score (0-100)
        availability_score = 100 if current_shift else 50

        # 5. Response time score (placeholder, would need historical data)
        response_score = 70  # Default middle score

        # Calculate weighted total
        score = (
            (specialty_score * config.weight_specialty / 100) +
            (rating_score * config.weight_rating / 100) +
            (workload_score * config.weight_workload / 100) +
            (availability_score * config.weight_availability / 100) +
            (response_score * config.weight_response_time / 100)
        )

        return score

    async def get_booster_recommendations(
        self,
        db: AsyncSession,
        order: Order,
        limit: int = 10
    ) -> list[dict]:
        """Get ranked booster recommendations for an order (for admin to choose from)."""
        config = await self.get_auto_assign_config(db)

        # Get all eligible boosters
        boosters_result = await db.execute(
            select(User).where(
                and_(
                    or_(User.roles.contains(["booster"]), User.roles.contains(["admin"])),
                    User.is_available == True
                )
            )
        )
        # Whom the API would refuse is not offered
        boosters = [booster for booster in boosters_result.scalars() if not why_unfit(order, booster)]

        if not boosters:
            return []

        # Get service category
        category = order.service.category.value if order.service and order.service.category else "unknown"

        # Score each booster
        recommendations = []
        for booster in boosters:
            current_orders = await current_orders_of(db, booster.id)

            # Check if booster is on shift
            now = _utc_now_naive()
            shift_result = await db.execute(
                select(BoosterShift).where(
                    and_(
                        BoosterShift.booster_id == booster.id,
                        BoosterShift.start_time <= now,
                        BoosterShift.end_time > now,
                        BoosterShift.status == ShiftStatus.AVAILABLE
                    )
                )
            )
            current_shift = shift_result.scalar_one_or_none()

            # Calculate score (pass booster's average_rating from User model)
            score = await self.calculate_booster_score(db, booster.id, category, config, booster.average_rating)

            # Determine if at capacity
            at_capacity = current_orders >= config.max_concurrent_orders

            # Determine if below minimum rating (use booster.average_rating from User model)
            below_min_rating = booster.average_rating and booster.average_rating < config.min_rating

            # Check specialty match
            has_specialty = current_shift and category in current_shift.specialties

            recommendations.append({
                "booster_id": str(booster.id),
                "booster_name": booster.discord_username,
                "booster_avatar": booster.discord_avatar,
                "score": round(score, 1),
                "rating": round(booster.average_rating, 2) if booster.average_rating else None,
                "total_orders": booster.total_completed or 0,
                "current_orders": current_orders,
                "max_concurrent": config.max_concurrent_orders,
                "is_on_shift": current_shift is not None,
                "has_specialty": has_specialty,
                "specialties": current_shift.specialties if current_shift else [],
                "at_capacity": at_capacity,
                "below_min_rating": below_min_rating,
                "is_eligible": not at_capacity and not below_min_rating,
                "flags": {
                    "recommended": score >= 70 and not at_capacity and not below_min_rating,
                    "top_choice": False,  # Will be set for #1
                    "capacity_warning": current_orders >= config.max_concurrent_orders - 1,
                }
            })

        # Sort by score descending
        recommendations.sort(key=lambda x: x["score"], reverse=True)

        # Mark top choice
        if recommendations and recommendations[0]["is_eligible"]:
            recommendations[0]["flags"]["top_choice"] = True

        return recommendations[:limit]

    # ==================== DISPUTE RESOLUTION ====================

    async def create_dispute(
        self,
        db: AsyncSession,
        order_id: uuid.UUID,
        customer_id: uuid.UUID,
        category: DisputeCategory,
        subject: str,
        description: str,
        booster_id: Optional[uuid.UUID] = None,
        priority: int = 1
    ) -> Dispute:
        """Create a new dispute.

        Raises ValueError if a non-closed dispute already exists for the
        same order, preventing duplicate disputes.
        """
        existing = await db.execute(
            select(Dispute).where(
                Dispute.order_id == order_id,
                Dispute.status.notin_([DisputeStatus.CLOSED, DisputeStatus.RESOLVED]),
            )
        )
        existing_dispute = existing.scalars().first()
        if existing_dispute is not None:
            raise ValueError(
                f"An open dispute already exists for this order (ID: {existing_dispute.id}). "
                "Please update the existing dispute instead of creating a new one."
            )

        dispute = Dispute(
            order_id=order_id,
            customer_id=customer_id,
            booster_id=booster_id,
            category=category,
            subject=subject,
            description=description,
            priority=priority
        )
        db.add(dispute)
        await db.flush()

        # Capture context snapshot — frozen copy of order state at dispute time
        dispute.context_snapshot = await self._build_context_snapshot(db, order_id)
        await db.flush()

        return dispute

    async def _build_context_snapshot(
        self, db: AsyncSession, order_id: uuid.UUID
    ) -> dict:
        """Build a context snapshot dict for a dispute.

        Captures: order timeline, SLA breaches, reassignment history,
        payment status, and multi-booster status at the current moment.
        """
        from app.services.state_machine import get_transition_history
        from app.models.audit import AuditLog, AuditAction

        # 1. Order timeline (state transitions)
        transitions = await get_transition_history(db, order_id)
        timeline = [
            {
                "type": t.transition_type.value if hasattr(t.transition_type, "value") else str(t.transition_type),
                "from_value": t.from_value,
                "to_value": t.to_value,
                "actor_type": t.actor_type.value if hasattr(t.actor_type, "value") else str(t.actor_type),
                "actor_name": t.actor.discord_username if t.actor else None,
                "reason": t.reason,
                "created_at": t.created_at.isoformat() if t.created_at else None,
            }
            for t in transitions
        ]

        # 2. Reassignment history (from AuditLog)
        reassign_result = await db.execute(
            select(AuditLog).where(
                AuditLog.resource_id == str(order_id),
                AuditLog.action == AuditAction.ORDER_REASSIGNED,
            ).order_by(AuditLog.created_at.asc())
        )
        # A team keeps who led it before and who leads it now (roll_service.change_leader)
        reassignments = [
            {
                "old_booster_id": (r.details or {}).get("old_booster_id"),
                "old_booster_name": (r.details or {}).get("old_booster_name") or (r.details or {}).get("old_leader"),
                "new_booster_id": (r.details or {}).get("new_booster_id"),
                "new_booster_name": (r.details or {}).get("new_booster_name") or (r.details or {}).get("new_leader"),
                "reason": (r.details or {}).get("reason"),
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in reassign_result.scalars().all()
        ]

        # 3. SLA breach records
        sla_result = await db.execute(
            select(SLABreach).where(
                SLABreach.order_id == order_id
            ).order_by(SLABreach.created_at.asc())
        )
        sla_breaches = [
            {
                "breach_type": b.breach_type,
                "status": b.status.value if hasattr(b.status, "value") else str(b.status),
                "expected_by": b.expected_by.isoformat() if b.expected_by else None,
                "time_over_minutes": b.time_over_minutes,
                "created_at": b.created_at.isoformat() if b.created_at else None,
            }
            for b in sla_result.scalars().all()
        ]

        # 4. Payment status from order
        order_result = await db.execute(
            select(Order).options(
                selectinload(Order.booster)
            ).where(Order.id == order_id)
        )
        order = order_result.scalar_one_or_none()
        payment_status = {}
        booster_info = None
        if order:
            payment_status = {
                "total_gold": order.total_gold,
                "gold_paid": order.gold_paid,
                "is_paid": order.is_paid,
                "payment_submitted_at": order.payment_submitted_at.isoformat() if order.payment_submitted_at else None,
            }
            if order.booster:
                booster_info = {
                    "booster_id": str(order.booster.id),
                    "booster_name": order.booster.discord_username,
                }

        # 5. Multi-booster status (if applicable)
        mb_result = await db.execute(
            select(OrderBooster).where(
                OrderBooster.order_id == order_id
            ).options(selectinload(OrderBooster.booster)).order_by(OrderBooster.invited_at.asc())
        )
        multi_boosters = [
            {
                "booster_id": str(ob.booster_id),
                "booster_name": ob.booster_discord_username,
                "plays": ob.plays,
                "status": ob.status.value if hasattr(ob.status, "value") else str(ob.status),
                "payment_status": ob.payment_status.value if hasattr(ob.payment_status, "value") else str(ob.payment_status),
                "payout_amount": ob.payout_amount,
            }
            for ob in mb_result.scalars().all()
        ]

        return {
            "timeline": timeline,
            "reassignment_history": reassignments,
            "sla_breaches": sla_breaches,
            "payment_status": payment_status,
            "current_booster": booster_info,
            "multi_booster_status": multi_boosters if multi_boosters else None,
            "captured_at": _utc_now_naive().isoformat(),
        }

    async def get_disputes(
        self,
        db: AsyncSession,
        status: Optional[DisputeStatus] = None,
        category: Optional[DisputeCategory] = None,
        customer_id: Optional[uuid.UUID] = None,
        assigned_to: Optional[uuid.UUID] = None,
        limit: int = 50
    ) -> list[Dispute]:
        """Get disputes with filters."""
        query = select(Dispute).options(
            selectinload(Dispute.order).options(WITH_TEAM),
            selectinload(Dispute.customer),
            selectinload(Dispute.booster),
            selectinload(Dispute.assigned_admin),
            selectinload(Dispute.evidence),
            selectinload(Dispute.messages)
        )

        if status:
            query = query.where(Dispute.status == status)
        if category:
            query = query.where(Dispute.category == category)
        if customer_id:
            query = query.where(Dispute.customer_id == customer_id)
        if assigned_to:
            query = query.where(Dispute.assigned_to == assigned_to)

        query = query.order_by(Dispute.priority.desc(), Dispute.created_at.desc()).limit(limit)
        result = await db.execute(query)
        return list(result.scalars().all())

    async def get_dispute(self, db: AsyncSession, dispute_id: uuid.UUID) -> Optional[Dispute]:
        """Get a single dispute with all relations."""
        result = await db.execute(
            select(Dispute).options(
                selectinload(Dispute.order).options(WITH_TEAM),
                selectinload(Dispute.customer),
                selectinload(Dispute.booster),
                selectinload(Dispute.assigned_admin),
                selectinload(Dispute.evidence),
                selectinload(Dispute.messages).selectinload(DisputeMessage.author)
            ).where(Dispute.id == dispute_id)
        )
        return result.scalar_one_or_none()

    async def update_dispute_status(
        self,
        db: AsyncSession,
        dispute_id: uuid.UUID,
        status: DisputeStatus,
        assigned_to: Optional[uuid.UUID] = None
    ) -> Optional[Dispute]:
        """Update dispute status. One that was solved is not opened again: what it decided is done, also gold that went back.

        The order is locked, as in resolve_dispute. Raises ValueError if it was solved.
        """
        dispute = await self.get_dispute(db, dispute_id)
        if not dispute:
            return None
        await db.execute(select(Order.id).where(Order.id == dispute.order_id).with_for_update())
        await db.refresh(dispute, ["status", "resolution_type"])
        if dispute.resolution_type and (status != DisputeStatus.CLOSED or dispute.status != DisputeStatus.RESOLVED):
            raise ValueError(f"This dispute is {dispute.status.value}, so it does not open again")

        dispute.status = status
        if assigned_to:
            dispute.assigned_to = assigned_to

        await db.flush()
        return dispute

    async def resolve_dispute(
        self,
        db: AsyncSession,
        dispute_id: uuid.UUID,
        resolution_type: DisputeResolution,
        resolution_notes: str,
        refund_amount: Optional[int] = None
    ) -> Optional[Dispute]:
        """Resolve a dispute.

        For FULL_REFUND: auto-sets refund_amount to order.total_gold if
        not explicitly provided.  For PARTIAL_REFUND: refund_amount is
        required, > 0, and <= order.total_gold. A seat of a raid run costs its
        balance too: the caller gives it back (raid_seats.decide_return).
        The order is locked, so two admins at once solve it once.

        Raises ValueError if the dispute is already resolved/closed,
        if refund validation fails, or if the order cannot be found
        for auto-refund calculation.
        """
        dispute = await self.get_dispute(db, dispute_id)
        if not dispute:
            return None
        order = await db.scalar(
            select(Order).where(Order.id == dispute.order_id).with_for_update().execution_options(populate_existing=True)
        )
        await db.refresh(dispute, ["status"])
        price = order.booster_pay_base if order and order.raid_run_id else order.total_gold if order else 0

        # Guard: prevent double resolution
        if dispute.status in (DisputeStatus.RESOLVED, DisputeStatus.CLOSED):
            raise ValueError("Dispute is already resolved or closed")

        # Reject negative refund_amount regardless of resolution type
        if refund_amount is not None and refund_amount < 0:
            raise ValueError("Refund amount cannot be negative")

        # Auto-calculate refund for full refunds
        if resolution_type == DisputeResolution.FULL_REFUND and refund_amount is None:
            if not order:
                raise ValueError("Cannot auto-calculate refund: order not found")
            if price <= 0:
                raise ValueError("Cannot issue full refund: order has zero total gold")
            refund_amount = price

        # Validate partial refund
        if resolution_type == DisputeResolution.PARTIAL_REFUND:
            if refund_amount is None or refund_amount <= 0:
                raise ValueError("Partial refund requires a refund_amount > 0")
        # Prevent over-refund. Of a seat it is given back, whatever the dispute is called
        if order and refund_amount and refund_amount > price and (resolution_type == DisputeResolution.PARTIAL_REFUND or order.raid_run_id):
            raise ValueError(
                f"Refund amount ({refund_amount}) exceeds order total ({price})"
            )

        # Save order_number before flush (prevents MissingGreenlet on lazy-load)
        order_number = dispute.order.order_number if dispute.order else None

        dispute.status = DisputeStatus.RESOLVED
        dispute.resolution_type = resolution_type
        dispute.resolution_notes = resolution_notes
        dispute.refund_amount = refund_amount
        dispute.resolved_at = _utc_now_naive()

        await db.flush()
        # Attach order_number for router audit log (avoids lazy-load after flush)
        dispute._cached_order_number = order_number
        return dispute

    async def add_dispute_message(
        self,
        db: AsyncSession,
        dispute_id: uuid.UUID,
        author_id: uuid.UUID,
        message: str,
        is_internal: bool = False
    ) -> DisputeMessage:
        """Add a message to a dispute."""
        msg = DisputeMessage(
            dispute_id=dispute_id,
            author_id=author_id,
            message=message,
            is_internal=is_internal
        )
        db.add(msg)
        await db.flush()
        return msg

    async def add_dispute_evidence(
        self,
        db: AsyncSession,
        dispute_id: uuid.UUID,
        uploaded_by: uuid.UUID,
        file_url: str,
        file_type: str,
        description: Optional[str] = None
    ) -> DisputeEvidence:
        """Add evidence to a dispute."""
        evidence = DisputeEvidence(
            dispute_id=dispute_id,
            uploaded_by=uploaded_by,
            file_url=file_url,
            file_type=file_type,
            description=description
        )
        db.add(evidence)
        await db.flush()
        return evidence

    async def get_dispute_stats(self, db: AsyncSession) -> dict:
        """Get dispute statistics.

        Uses text casts for enum columns to avoid case mismatch between
        SQLAlchemy enum values (lowercase) and production DB (UPPERCASE).
        """
        total_result = await db.execute(select(func.count(Dispute.id)))
        total = total_result.scalar() or 0

        # Count by status using text cast to avoid enum case mismatch
        status_counts: dict[str, int] = {}
        status_result = await db.execute(
            text("SELECT status::text, COUNT(*) FROM disputes GROUP BY status")
        )
        for row in status_result:
            key = row[0].lower() if row[0] else "unknown"
            status_counts[key] = row[1]

        open_count = sum(
            status_counts.get(s, 0) for s in ["open", "under_review", "awaiting_response"]
        )
        resolved = status_counts.get("resolved", 0)

        # By category — use text cast to avoid enum case mismatch (production stores UPPERCASE)
        by_category = {}
        cat_result = await db.execute(
            text("SELECT category::text, COUNT(*) FROM disputes GROUP BY category")
        )
        for row in cat_result:
            key = row[0].lower() if row[0] else "unknown"
            by_category[key] = row[1]
        # Ensure all expected categories exist
        for cat in DisputeCategory:
            if cat.value not in by_category:
                by_category[cat.value] = 0

        return {
            "total": total,
            "open": open_count,
            "resolved": resolved,
            "resolution_rate": round(resolved / total * 100, 1) if total > 0 else 0,
            "by_category": by_category
        }

    # ==================== CAPACITY LIMITS ====================

    async def get_service_capacity(
        self,
        db: AsyncSession,
        service_id: uuid.UUID
    ) -> Optional[ServiceCapacity]:
        """Get capacity for a service."""
        result = await db.execute(
            select(ServiceCapacity).where(ServiceCapacity.service_id == service_id)
        )
        return result.scalar_one_or_none()

    async def set_service_capacity(
        self,
        db: AsyncSession,
        service_id: uuid.UUID,
        max_daily: Optional[int] = None,
        max_weekly: Optional[int] = None,
        max_concurrent: Optional[int] = None
    ) -> ServiceCapacity:
        """Set or update capacity for a service."""
        capacity = await self.get_service_capacity(db, service_id)

        if not capacity:
            capacity = ServiceCapacity(
                service_id=service_id,
                max_daily_orders=max_daily,
                max_weekly_orders=max_weekly,
                max_concurrent_orders=max_concurrent
            )
            db.add(capacity)
        else:
            if max_daily is not None:
                capacity.max_daily_orders = max_daily
            if max_weekly is not None:
                capacity.max_weekly_orders = max_weekly
            if max_concurrent is not None:
                capacity.max_concurrent_orders = max_concurrent

        await db.flush()
        await db.refresh(capacity)
        return capacity

    async def check_service_capacity(
        self,
        db: AsyncSession,
        service_id: uuid.UUID
    ) -> dict:
        """Check if a service has capacity available."""
        capacity = await self.get_service_capacity(db, service_id)

        if not capacity:
            return {"available": True, "reason": None}

        now = _utc_now_naive()
        today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        week_start = today_start - timedelta(days=today_start.weekday())

        # Reset daily counter if needed
        if capacity.daily_reset_at is None or capacity.daily_reset_at < today_start:
            capacity.current_daily = 0
            capacity.daily_reset_at = today_start

        # Reset weekly counter if needed
        if capacity.weekly_reset_at is None or capacity.weekly_reset_at < week_start:
            capacity.current_weekly = 0
            capacity.weekly_reset_at = week_start

        # Count current concurrent
        concurrent_result = await db.execute(
            select(func.count(Order.id)).where(
                and_(
                    Order.service_id == service_id,
                    Order.status.in_([OrderStatus.PENDING, OrderStatus.CONFIRMED, OrderStatus.IN_PROGRESS])
                )
            )
        )
        capacity.current_concurrent = concurrent_result.scalar() or 0

        await db.flush()

        # Check limits
        if capacity.max_daily_orders and capacity.current_daily >= capacity.max_daily_orders:
            return {"available": False, "reason": "Daily limit reached"}
        if capacity.max_weekly_orders and capacity.current_weekly >= capacity.max_weekly_orders:
            return {"available": False, "reason": "Weekly limit reached"}
        if capacity.max_concurrent_orders and capacity.current_concurrent >= capacity.max_concurrent_orders:
            return {"available": False, "reason": "Maximum concurrent orders reached"}

        return {
            "available": True,
            "reason": None,
            "daily": {"current": capacity.current_daily, "max": capacity.max_daily_orders},
            "weekly": {"current": capacity.current_weekly, "max": capacity.max_weekly_orders},
            "concurrent": {"current": capacity.current_concurrent, "max": capacity.max_concurrent_orders}
        }

    async def increment_service_capacity(
        self,
        db: AsyncSession,
        service_id: uuid.UUID
    ) -> None:
        """Increment capacity counters when order is created."""
        capacity = await self.get_service_capacity(db, service_id)
        if capacity:
            capacity.current_daily += 1
            capacity.current_weekly += 1
            await db.flush()

    async def get_booster_capacity(
        self,
        db: AsyncSession,
        booster_id: uuid.UUID
    ) -> Optional[BoosterCapacity]:
        """Get capacity for a booster."""
        result = await db.execute(
            select(BoosterCapacity).where(BoosterCapacity.booster_id == booster_id)
        )
        return result.scalar_one_or_none()

    async def check_booster_capacity(
        self,
        db: AsyncSession,
        booster_id: uuid.UUID
    ) -> dict:
        """Check if a booster has capacity available."""
        capacity = await self.get_booster_capacity(db, booster_id)

        current = await current_orders_of(db, booster_id)
        max_orders = capacity.max_concurrent_orders if capacity else 5  # Default 5

        return {
            "available": current < max_orders,
            "current": current,
            "max": max_orders,
            "reason": "Maximum concurrent orders reached" if current >= max_orders else None
        }

    # ==================== SLA MONITORING ====================

    async def get_sla_config(
        self,
        db: AsyncSession,
        service_id: Optional[uuid.UUID] = None,
        category: Optional[str] = None
    ) -> Optional[SLAConfig]:
        """Get SLA config for a service or category, falling back to global."""
        # Try service-specific
        if service_id:
            result = await db.execute(
                select(SLAConfig).where(
                    and_(SLAConfig.service_id == service_id, SLAConfig.is_active == True)
                )
            )
            config = result.scalar_one_or_none()
            if config:
                return config

        # Try category-specific
        if category:
            result = await db.execute(
                select(SLAConfig).where(
                    and_(SLAConfig.category == category, SLAConfig.is_active == True)
                )
            )
            config = result.scalar_one_or_none()
            if config:
                return config

        # Fall back to global
        result = await db.execute(
            select(SLAConfig).where(
                and_(
                    SLAConfig.service_id.is_(None),
                    SLAConfig.category.is_(None),
                    SLAConfig.is_active == True
                )
            )
        )
        return result.scalar_one_or_none()

    async def create_or_update_sla_config(
        self,
        db: AsyncSession,
        service_id: Optional[uuid.UUID] = None,
        category: Optional[str] = None,
        **kwargs
    ) -> SLAConfig:
        """Create or update SLA configuration."""
        config = await self.get_sla_config(db, service_id, category)

        if not config:
            config = SLAConfig(
                service_id=service_id,
                category=category,
                **kwargs
            )
            db.add(config)
        else:
            for key, value in kwargs.items():
                if hasattr(config, key) and value is not None:
                    setattr(config, key, value)

        await db.flush()
        await db.refresh(config)
        return config

    async def get_sla_orders(
        self, db: AsyncSession, order_id: Optional[uuid.UUID] = None
    ) -> list[tuple[Order, datetime]]:
        """Every order that can be late, or only `order_id` if it can, with its when_paid().

        The monitor and the panel use the same list. Not the pending ones: until
        they are paid nobody has to do anything.
        """
        query = (
            select(Order, when_paid())
            .options(selectinload(Order.service), selectinload(Order.booster))
            .where(
                Order.status.in_([OrderStatus.CONFIRMED, OrderStatus.ROLLING, OrderStatus.IN_PROGRESS]), Order.takes_a_booster,
            )
        )
        if order_id:
            query = query.where(Order.id == order_id)
        result = await db.execute(query)
        return [(order, paid_at) for order, paid_at in result.all()]

    async def check_order_sla(
        self,
        db: AsyncSession,
        order: Order,
        paid_at: Optional[datetime] = None
    ) -> dict:
        """Check SLA status for an order.

        `paid_at` is the when_paid() of the order. Whoever checks many reads it with
        them: without it, each order that waits for a booster takes one more query.

        Completion SLA uses a two-level fallback:
        1. SLAConfig.max_completion_time (if config exists and field is set)
        2. Service.estimated_minutes (if the order's service has it)
        If neither is available, the completion check is skipped.
        """
        category = order.service.category.value if order.service and order.service.category else None
        config = await self.get_sla_config(db, order.service_id, category)

        # Determine completion time source (Task 1.1 / 1.2)
        completion_time = None
        completion_source = None
        if config and config.max_completion_time:
            completion_time = config.max_completion_time
            completion_source = "sla_config"
        elif order.service and order.service.estimated_minutes:
            completion_time = order.service.estimated_minutes
            completion_source = "service_estimate"

        if not config and not completion_time:
            return {"status": "no_sla", "breaches": [], "completion_source": None}

        now = _utc_now_naive()
        breaches = []

        # Thresholds — fall back to defaults when no config
        warning_threshold = config.warning_threshold if config else 75
        critical_threshold = config.critical_threshold if config else 90

        # Check assignment SLA (requires config): it is paid and nobody has it
        if config and order.status in (OrderStatus.CONFIRMED, OrderStatus.ROLLING) and not order.booster_id:
            if paid_at is None:
                paid_at = await db.scalar(select(when_paid()).where(Order.id == order.id))
            allowed = timedelta(minutes=config.max_assignment_time)
            expected_by = paid_at + allowed
            if order.scheduled_for:
                # Nobody is late before the time the customer asked for.
                expected_by = max(expected_by, order.scheduled_for)
            elapsed = (now - (expected_by - allowed)).total_seconds() / 60
            percentage = (elapsed / config.max_assignment_time) * 100

            if percentage >= 100:
                breaches.append({
                    "type": "assignment",
                    "status": "breached",
                    "expected_by": expected_by.isoformat(),
                    "minutes_over": int(elapsed - config.max_assignment_time),
                    "elapsed_minutes": int(elapsed),
                    "expected_minutes": config.max_assignment_time,
                })
            elif percentage >= critical_threshold:
                breaches.append({
                    "type": "assignment",
                    "status": "critical",
                    "expected_by": expected_by.isoformat(),
                    "percentage": round(percentage, 1),
                    "elapsed_minutes": int(elapsed),
                    "expected_minutes": config.max_assignment_time,
                })
            elif percentage >= warning_threshold:
                breaches.append({
                    "type": "assignment",
                    "status": "warning",
                    "expected_by": expected_by.isoformat(),
                    "percentage": round(percentage, 1),
                    "elapsed_minutes": int(elapsed),
                    "expected_minutes": config.max_assignment_time,
                })

        # Check start SLA (requires config)
        if config and order.status == OrderStatus.CONFIRMED and order.booster_id and not order.started_at:
            assigned_at = order.updated_at
            expected_by = assigned_at + timedelta(minutes=config.max_start_time)
            elapsed = (now - assigned_at).total_seconds() / 60
            percentage = (elapsed / config.max_start_time) * 100

            if percentage >= 100:
                breaches.append({
                    "type": "start",
                    "status": "breached",
                    "expected_by": expected_by.isoformat(),
                    "minutes_over": int(elapsed - config.max_start_time),
                    "elapsed_minutes": int(elapsed),
                    "expected_minutes": config.max_start_time,
                })
            elif percentage >= warning_threshold:
                breaches.append({
                    "type": "start",
                    "status": "warning",
                    "expected_by": expected_by.isoformat(),
                    "percentage": round(percentage, 1),
                    "elapsed_minutes": int(elapsed),
                    "expected_minutes": config.max_start_time,
                })

        # Check completion SLA (config or service estimated_minutes)
        if order.status == OrderStatus.IN_PROGRESS and order.started_at and completion_time:
            expected_by = order.started_at + timedelta(minutes=completion_time)
            elapsed = (now - order.started_at).total_seconds() / 60
            percentage = (elapsed / completion_time) * 100

            if percentage >= 100:
                breaches.append({
                    "type": "completion",
                    "status": "breached",
                    "expected_by": expected_by.isoformat(),
                    "minutes_over": int(elapsed - completion_time),
                    "elapsed_minutes": int(elapsed),
                    "expected_minutes": completion_time,
                })
            elif percentage >= critical_threshold:
                breaches.append({
                    "type": "completion",
                    "status": "critical",
                    "expected_by": expected_by.isoformat(),
                    "percentage": round(percentage, 1),
                    "elapsed_minutes": int(elapsed),
                    "expected_minutes": completion_time,
                })
            elif percentage >= warning_threshold:
                breaches.append({
                    "type": "completion",
                    "status": "warning",
                    "expected_by": expected_by.isoformat(),
                    "percentage": round(percentage, 1),
                    "elapsed_minutes": int(elapsed),
                    "expected_minutes": completion_time,
                })

        return {
            "status": "breached" if any(b["status"] == "breached" for b in breaches) else
                     "critical" if any(b["status"] == "critical" for b in breaches) else
                     "warning" if breaches else "ok",
            "breaches": breaches,
            "completion_source": completion_source,
            "config": {
                "max_assignment_time": config.max_assignment_time if config else None,
                "max_start_time": config.max_start_time if config else None,
                "max_completion_time": completion_time
            }
        }

    async def record_sla_breach(
        self,
        db: AsyncSession,
        order_id: uuid.UUID,
        breach_type: str,
        expected_by: datetime,
        status: SLABreachStatus = SLABreachStatus.BREACHED
    ) -> SLABreach:
        """Record an SLA breach."""
        # Check if already recorded
        existing = await db.execute(
            select(SLABreach).where(
                and_(
                    SLABreach.order_id == order_id,
                    SLABreach.breach_type == breach_type,
                    SLABreach.status != SLABreachStatus.RESOLVED
                )
            )
        )
        existing_breach = existing.scalar_one_or_none()
        if existing_breach:
            return existing_breach

        breach = SLABreach(
            order_id=order_id,
            breach_type=breach_type,
            expected_by=expected_by,
            status=status,
            actual_time=_utc_now_naive(),
            time_over_minutes=int((_utc_now_naive() - expected_by).total_seconds() / 60)
        )
        db.add(breach)
        await db.flush()
        return breach

    async def get_sla_breaches(
        self,
        db: AsyncSession,
        status: Optional[SLABreachStatus] = None,
        limit: int = 50
    ) -> list[SLABreach]:
        """Get SLA breaches."""
        query = select(SLABreach).options(selectinload(SLABreach.order))

        if status:
            query = query.where(SLABreach.status == status)

        query = query.order_by(SLABreach.created_at.desc()).limit(limit)
        result = await db.execute(query)
        return list(result.scalars().all())

    async def get_sla_stats(self, db: AsyncSession, days: int = 30) -> dict:
        """Get SLA statistics."""
        start_date = _utc_now_naive() - timedelta(days=days)

        # Total orders in period
        total_result = await db.execute(
            select(func.count(Order.id)).where(Order.created_at >= start_date)
        )
        total_orders = total_result.scalar() or 0

        # Total breaches
        breach_result = await db.execute(
            select(func.count(SLABreach.id)).where(
                and_(
                    SLABreach.created_at >= start_date,
                    SLABreach.status == SLABreachStatus.BREACHED
                )
            )
        )
        total_breaches = breach_result.scalar() or 0

        # By type
        by_type = {}
        for breach_type in ["assignment", "start", "completion"]:
            type_result = await db.execute(
                select(func.count(SLABreach.id)).where(
                    and_(
                        SLABreach.created_at >= start_date,
                        SLABreach.breach_type == breach_type
                    )
                )
            )
            by_type[breach_type] = type_result.scalar() or 0

        return {
            "period_days": days,
            "total_orders": total_orders,
            "total_breaches": total_breaches,
            "breach_rate": round(total_breaches / total_orders * 100, 1) if total_orders > 0 else 0,
            "by_type": by_type
        }


# Singleton instance
operations_service = OperationsService()
