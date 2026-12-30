"""Analytics service for revenue, service popularity, peak hours, and customers."""
from datetime import datetime, timedelta, timezone
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, and_, distinct, case, union_all
from collections import defaultdict

from app.models.order import Order, OrderStatus, OrderBooster, OrderBoosterStatus
from app.models.marketing import CUSTOMER_TIER_ORDER, TIER_ORDER
from app.models.service import Service
from app.models.user import User
from app.own_days import days_of
from app.services.assembly_service import estimated_share
from app.services.booster_stats import counts_for_acceptance, job, minutes_to_answer, was_accepted
from app.services.commission_service import format_rate_display, order_rate_column, tier_rates
from app.services.customer_tier_service import get_active_loyalty_configs, tier_shown

ENOUGH = 10  # of fewer customers a percentage says nothing: each one of them would be more than ten points
MONTHS = 6  # how many of them say who came back


def completion_rate(completed: int, cancelled: int) -> float | None:
    """Of the orders that ended, how many were completed: one that goes on has not failed. None: none has ended. It is the one of
    Revenue & Trends and the one of /admin summary."""
    ended = completed + cancelled
    return round(completed / ended * 100, 1) if ended else None


def change_percent(now: int, before: int) -> float | None:
    """How much something went up or down. None: there was nothing before to compare it with."""
    return round((now - before) / before * 100, 1) if before else None


class AnalyticsService:
    """Service for generating analytics and reports."""

    async def get_order_volume_analytics(
        self, db: AsyncSession, days: int = 30, zone: str | None = None
    ) -> dict:
        """Get order volume, completion rate, and cancellation rate analytics. The days of the chart are the ones of `zone`."""
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        start_date = now - timedelta(days=days)
        prev_start = start_date - timedelta(days=days)

        # Current period counts
        total_result = await db.execute(
            select(func.count(Order.id)).where(Order.created_at >= start_date)
        )
        total_orders = total_result.scalar() or 0

        # Count by created_at (consistent with daily breakdown which groups by creation date)
        completed_result = await db.execute(
            select(func.count(Order.id)).where(
                and_(Order.status == OrderStatus.COMPLETED, Order.created_at >= start_date)
            )
        )
        completed_orders = completed_result.scalar() or 0

        cancelled_result = await db.execute(
            select(func.count(Order.id)).where(
                and_(Order.status == OrderStatus.CANCELLED, Order.created_at >= start_date)
            )
        )
        cancelled_orders = cancelled_result.scalar() or 0

        resolved = completed_orders + cancelled_orders
        rate = completion_rate(completed_orders, cancelled_orders)
        cancellation_rate = round(cancelled_orders / total_orders * 100, 1) if total_orders > 0 else 0.0

        # Previous period counts (for comparison)
        prev_total_result = await db.execute(
            select(func.count(Order.id)).where(
                and_(Order.created_at >= prev_start, Order.created_at < start_date)
            )
        )
        prev_total = prev_total_result.scalar() or 0

        prev_completed_result = await db.execute(
            select(func.count(Order.id)).where(
                and_(
                    Order.status == OrderStatus.COMPLETED,
                    Order.created_at >= prev_start,
                    Order.created_at < start_date,
                )
            )
        )
        prev_completed = prev_completed_result.scalar() or 0

        prev_cancelled_result = await db.execute(
            select(func.count(Order.id)).where(
                and_(
                    Order.status == OrderStatus.CANCELLED,
                    Order.created_at >= prev_start,
                    Order.created_at < start_date,
                )
            )
        )
        prev_cancelled = prev_cancelled_result.scalar() or 0

        prev_rate = completion_rate(prev_completed, prev_cancelled)

        # Daily breakdown via SQL aggregation
        theirs = await days_of(db, start_date, now, zone)
        day_col = func.date_trunc('day', theirs.at_theirs(Order.created_at))
        daily_result = await db.execute(
            select(
                day_col.label('day'),
                func.count().label('total'),
                func.count().filter(Order.status == OrderStatus.COMPLETED).label('completed'),
                func.count().filter(Order.status == OrderStatus.CANCELLED).label('cancelled'),
            )
            .where(Order.created_at >= start_date)
            .group_by(day_col)
            .order_by(day_col)
        )
        daily_rows = {row.day.strftime('%Y-%m-%d'): row for row in daily_result.all()}

        # Fill missing days
        daily_data = []
        current = theirs.first
        while current <= theirs.last:
            day_key = current.isoformat()
            row = daily_rows.get(day_key)
            daily_data.append({
                'date': day_key,
                'total': row.total if row else 0,
                'completed': row.completed if row else 0,
                'cancelled': row.cancelled if row else 0,
            })
            current += timedelta(days=1)

        return {
            'period_days': days,
            'total_orders': total_orders,
            'completed_orders': completed_orders,
            'cancelled_orders': cancelled_orders,
            'in_progress_orders': max(0, total_orders - resolved),
            'completion_rate': rate,
            'cancellation_rate': cancellation_rate,
            'orders_change_percent': change_percent(total_orders, prev_total),
            'completion_rate_change': None if rate is None or prev_rate is None else round(rate - prev_rate, 1),
            'daily': daily_data[-days:],
        }

    async def get_top_boosters(self, db: AsyncSession, limit: int) -> list[dict]:
        """Who completed most orders, alone or in a team, and what they earned in them: each one their own share. A raid run is one."""
        done = Order.status == OrderStatus.COMPLETED
        finished = and_(OrderBooster.order_id == Order.id, OrderBooster.status == OrderBoosterStatus.COMPLETED)
        shares = union_all(
            select(OrderBooster.booster_id, func.coalesce(OrderBooster.payout_amount, estimated_share()).label("gold"), job().label("job"))
            .join(Order, finished).where(done),
            # Discord used to name a booster without giving them a place.
            select(Order.booster_id, estimated_share(), job()).where(
                done, Order.booster_id.isnot(None),
                ~select(OrderBooster.id).where(finished).correlate(Order).exists(),
            ),
        ).subquery()
        orders, gold = func.count(distinct(shares.c.job)).label("orders"), func.sum(shares.c.gold).label("gold")
        rows = await db.execute(
            select(User.discord_id, User.discord_username, orders, gold)
            .join(shares, shares.c.booster_id == User.id)
            .group_by(User.id).order_by(orders.desc(), gold.desc(), User.id).limit(limit)
        )
        return [
            {"discord_id": row.discord_id, "discord_username": row.discord_username, "orders": row.orders, "gold": int(row.gold)}
            for row in rows
        ]

    async def get_all_booster_performance(self, db: AsyncSession) -> list[dict]:
        """Get performance metrics for all boosters (admin report)."""
        # Get all boosters
        boosters_result = await db.execute(
            select(User).where(User.roles.contains(["booster"]))
        )
        boosters = boosters_result.scalars().all()
        if not boosters:
            return []

        booster_ids = [b.id for b in boosters]

        # Batch: acceptance rate + response time per booster
        ob_agg = await db.execute(
            select(
                OrderBooster.booster_id,
                func.count().filter(
                    was_accepted()
                ).label("accepted_count"),
                func.count().filter(
                    counts_for_acceptance()
                ).label("total_invitations"),
                minutes_to_answer().label("avg_response_minutes"),
            )
            .where(OrderBooster.booster_id.in_(booster_ids))
            .group_by(OrderBooster.booster_id)
        )
        ob_stats = {}
        for row in ob_agg.all():
            total_inv = int(row.total_invitations)
            accepted = int(row.accepted_count)
            ob_stats[row.booster_id] = {
                "acceptance_rate": round(accepted / total_inv, 4) if total_inv > 0 else None,
                "avg_response_minutes": round(float(row.avg_response_minutes), 1) if row.avg_response_minutes is not None else None,
            }

        # Batch: active orders per booster
        active_statuses = [OrderStatus.PENDING, OrderStatus.CONFIRMED, OrderStatus.IN_PROGRESS]
        active_agg = await db.execute(
            select(
                OrderBooster.booster_id,
                func.count().label("active_count"),
            )
            .join(Order, OrderBooster.order_id == Order.id)
            .where(
                OrderBooster.booster_id.in_(booster_ids),
                OrderBooster.status.in_([OrderBoosterStatus.ACCEPTED, OrderBoosterStatus.ACTIVE]),
                Order.status.in_(active_statuses),
            )
            .group_by(OrderBooster.booster_id)
        )
        active_counts = {row.booster_id: int(row.active_count) for row in active_agg.all()}

        # Build response
        result = []
        for b in boosters:
            stats = ob_stats.get(b.id, {})
            result.append({
                "id": str(b.id),
                "name": b.discord_username,
                "avatar": b.discord_avatar,
                "total_completed": b.total_completed,
                "average_rating": round(b.average_rating, 1) if b.average_rating is not None else None,
                "avg_response_minutes": stats.get("avg_response_minutes"),
                "acceptance_rate": stats.get("acceptance_rate"),
                "active_orders": active_counts.get(b.id, 0),
                "specialties": b.specialties,
                "is_available": b.is_available,
            })

        # Sort by total_completed descending
        result.sort(key=lambda x: x["total_completed"], reverse=True)
        return result

    async def get_advertiser_analytics(self, db: AsyncSession, days: int = 30) -> dict:
        """Get advertiser conversion analytics with tier-grouped summaries."""
        start_date = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=days)

        # Per-advertiser aggregation from orders
        agg_result = await db.execute(
            select(
                Order.advertiser_id,
                func.count().label("orders_sourced"),
                func.count().filter(Order.status == OrderStatus.COMPLETED).label("completed"),
                func.count().filter(Order.status == OrderStatus.CANCELLED).label("cancelled"),
                func.sum(case((Order.status == OrderStatus.COMPLETED, Order.gold_paid), else_=0)).label("total_gold"),
                func.sum(
                    case(
                        (Order.status == OrderStatus.COMPLETED, func.floor(Order.gold_paid * order_rate_column() / 10000)),
                        else_=0,
                    )
                ).label("total_commission"),
            )
            .where(
                Order.advertiser_id.isnot(None),
                Order.created_at >= start_date,
            )
            .group_by(Order.advertiser_id)
        )
        order_stats = {row.advertiser_id: row for row in agg_result.all()}

        # Get advertiser users
        advertiser_ids = list(order_stats.keys())
        if not advertiser_ids:
            # Also check for advertisers with zero orders in period
            adv_result = await db.execute(
                select(User).where(User.roles.contains(["advertiser"]))
            )
            advertisers = adv_result.scalars().all()
        else:
            adv_result = await db.execute(
                select(User).where(User.id.in_(advertiser_ids))
            )
            advertisers = adv_result.scalars().all()
            # Also add advertisers with no orders in period
            extra_result = await db.execute(
                select(User).where(
                    User.roles.contains(["advertiser"]),
                    User.id.notin_(advertiser_ids),
                )
            )
            advertisers.extend(extra_result.scalars().all())

        # Build per-advertiser list
        per_advertiser = []
        total_sourced = 0
        total_completed = 0
        total_commission = 0

        for adv in advertisers:
            stats = order_stats.get(adv.id)
            sourced = int(stats.orders_sourced) if stats else 0
            completed = int(stats.completed) if stats else 0
            gold = int(stats.total_gold) if stats else 0
            commission = int(stats.total_commission) if stats else 0
            conv_rate = round(completed / sourced * 100, 1) if sourced > 0 else 0.0
            avg_order = round(gold / completed) if completed > 0 else 0

            total_sourced += sourced
            total_completed += completed
            total_commission += commission

            per_advertiser.append({
                "id": str(adv.id),
                "name": adv.discord_username,
                "tier": adv.advertiser_tier.value if adv.advertiser_tier else "bronze",
                "orders_sourced": sourced,
                "completed": completed,
                "conversion_rate": conv_rate,
                "total_commission": commission,
                "avg_order_value": avg_order,
            })

        per_advertiser.sort(key=lambda x: x["orders_sourced"], reverse=True)

        # Summary KPIs
        overall_conv = round(total_completed / total_sourced * 100, 1) if total_sourced > 0 else 0.0
        avg_commission = round(total_commission / total_completed) if total_completed > 0 else 0

        # Tier-grouped summary
        tier_groups: dict[str, dict] = defaultdict(lambda: {"count": 0, "orders": 0, "commission": 0})
        for adv in per_advertiser:
            t = adv["tier"]
            tier_groups[t]["count"] += 1
            tier_groups[t]["orders"] += adv["orders_sourced"]
            tier_groups[t]["commission"] += adv["total_commission"]

        rates = await tier_rates(db)
        tier_summary = [
            {"tier": tier.value, **tier_groups[tier.value], "rate_display": format_rate_display(rates[tier])}
            for tier in TIER_ORDER if tier.value in tier_groups
        ]

        return {
            "period_days": days,
            "summary": {
                "total_sourced_orders": total_sourced,
                "completed_orders": total_completed,
                "conversion_rate": overall_conv,
                "total_commission_gold": total_commission,
                "avg_commission_per_order": avg_commission,
            },
            "advertisers": per_advertiser,
            "tier_summary": tier_summary,
        }

    async def get_revenue_analytics(
        self, db: AsyncSession, days: int = 30, zone: str | None = None
    ) -> dict:
        """Get revenue analytics for the specified number of days, by the days, the weeks and the months of `zone`."""
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        start_date = now - timedelta(days=days)
        theirs = await days_of(db, start_date, now, zone)

        # Get completed orders in date range
        orders = (await db.execute(
            select(theirs.at_theirs(Order.completed_at).label('at'), Order.gold_paid)
            .where(Order.status == OrderStatus.COMPLETED, Order.completed_at >= start_date)
        )).all()

        daily_revenue, weekly_revenue, monthly_revenue = defaultdict(int), defaultdict(int), defaultdict(int)
        for order in orders:
            daily_revenue[order.at.strftime('%Y-%m-%d')] += order.gold_paid
            weekly_revenue[order.at.strftime('%Y-W%W')] += order.gold_paid
            monthly_revenue[order.at.strftime('%Y-%m')] += order.gold_paid

        # Calculate totals and averages
        total_revenue = sum(daily_revenue.values())
        total_orders = len(orders)
        avg_order_value = total_revenue / total_orders if total_orders > 0 else 0

        # Compare to previous period
        prev_start = start_date - timedelta(days=days)
        prev_result = await db.execute(
            select(func.sum(Order.gold_paid))
            .where(
                and_(
                    Order.status == OrderStatus.COMPLETED,
                    Order.completed_at >= prev_start,
                    Order.completed_at < start_date
                )
            )
        )
        prev_revenue = prev_result.scalar() or 0

        # Fill in missing days
        daily_data = []
        current = theirs.first
        while current <= theirs.last:
            day_key = current.isoformat()
            daily_data.append({
                'date': day_key,
                'revenue': daily_revenue.get(day_key, 0)
            })
            current += timedelta(days=1)

        return {
            'period_days': days,
            'total_revenue': total_revenue,
            'total_orders': total_orders,
            'average_order_value': round(avg_order_value),
            'revenue_change_percent': change_percent(total_revenue, prev_revenue),
            'daily': daily_data[-days:],  # Last N days
            'weekly': [{'week': k, 'revenue': v} for k, v in sorted(weekly_revenue.items())[-12:]],
            'monthly': [{'month': k, 'revenue': v} for k, v in sorted(monthly_revenue.items())[-12:]],
        }

    async def get_service_popularity(
        self, db: AsyncSession, days: int = 30
    ) -> dict:
        """What each service and each category brought: the orders of the revenue, which are the ones that ended in these days."""
        start_date = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=days)
        gold = func.sum(Order.gold_paid)
        rows = (await db.execute(
            select(Service.id, Service.name, Service.category, func.count(Order.id).label('orders'), gold.label('revenue'))
            .join(Order, Order.service_id == Service.id)
            .where(Order.status == OrderStatus.COMPLETED, Order.completed_at >= start_date)
            .group_by(Service.id).order_by(gold.desc(), Service.name)
        )).all()

        by_category = defaultdict(lambda: {'orders': 0, 'revenue': 0})
        for row in rows:
            category = by_category[row.category.value]
            category['orders'] += row.orders
            category['revenue'] += int(row.revenue)

        return {
            'period_days': days,
            'services': [
                {'service_id': str(row.id), 'name': row.name, 'category': row.category.value, 'completed_orders': row.orders,
                 'total_revenue': int(row.revenue)}
                for row in rows
            ],
            'by_category': [
                {'category': name, **sums} for name, sums in sorted(by_category.items(), key=lambda one: one[1]['revenue'], reverse=True)
            ],
        }

    async def get_peak_hours_analysis(
        self, db: AsyncSession, days: int = 30, zone: str | None = None
    ) -> dict:
        """Analyze order patterns by hour and day of week, on the clock of `zone`."""
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        start_date = now - timedelta(days=days)
        theirs = await days_of(db, start_date, now, zone)

        orders = (await db.execute(
            select(theirs.at_theirs(Order.created_at).label('at'), Order.status, Order.gold_paid).where(Order.created_at >= start_date)
        )).all()

        # By hour (0-23)
        hourly_orders = defaultdict(int)
        hourly_revenue = defaultdict(int)

        # By day of week (0=Monday, 6=Sunday)
        daily_orders = defaultdict(int)
        daily_revenue = defaultdict(int)

        # Heatmap data (hour x day)
        heatmap = defaultdict(lambda: defaultdict(int))

        for order in orders:
            hour = order.at.hour
            day = order.at.weekday()

            hourly_orders[hour] += 1
            daily_orders[day] += 1
            heatmap[day][hour] += 1

            if order.status == OrderStatus.COMPLETED:
                hourly_revenue[hour] += order.gold_paid
                daily_revenue[day] += order.gold_paid

        # Format hourly data
        hourly_data = []
        for h in range(24):
            hourly_data.append({
                'hour': h,
                'hour_label': f'{h:02d}:00',
                'orders': hourly_orders[h],
                'revenue': hourly_revenue[h]
            })

        # Format daily data
        day_names = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
        daily_data = []
        for d in range(7):
            daily_data.append({
                'day': d,
                'day_name': day_names[d],
                'orders': daily_orders[d],
                'revenue': daily_revenue[d]
            })

        # Format heatmap
        heatmap_data = []
        for d in range(7):
            for h in range(24):
                heatmap_data.append({
                    'day': d,
                    'day_name': day_names[d],
                    'hour': h,
                    'orders': heatmap[d][h]
                })

        # Find peak times
        peak_hour = max(hourly_data, key=lambda x: x['orders'])
        peak_day = max(daily_data, key=lambda x: x['orders'])

        return {
            'period_days': days,
            'total_orders': len(orders),
            'by_hour': hourly_data,
            'by_day': daily_data,
            'heatmap': heatmap_data,
            # Without orders none is the busiest
            'peak_hour': peak_hour['hour_label'] if orders else None,
            'peak_day': peak_day['day_name'] if orders else None,
        }

    async def get_customers(self, db: AsyncSession, zone: str | None = None) -> dict:
        """Who completed an order, since the first one: what they spent, their tier, and whether they come back. An order that was
        cancelled is not there for anything. The months and the days are the ones of `zone`."""
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        theirs = await days_of(db, now, now, zone)
        first, last = [theirs.at_theirs(moment(Order.created_at)) for moment in (func.min, func.max)]
        gold = func.sum(Order.gold_paid)
        rows = (await db.execute(
            select(
                User.discord_username.label('name'), User.customer_loyalty_tier.label('given'), func.count(Order.id).label('orders'),
                gold.label('gold'), first.label('first'), last.label('last'),
            )
            .join(Order, Order.customer_id == User.id).where(Order.status == OrderStatus.COMPLETED)
            .group_by(User.id).order_by(gold.desc(), User.id)
        )).all()

        configs = await get_active_loyalty_configs(db)
        names = {config.tier_level: config.display_name for config in configs}
        tiers = [tier_shown(row.given, row.orders, configs) for row in rows]

        # Between one order and the next: what goes from the first to the last, in as many parts as orders came after
        gaps = sum(row.orders - 1 for row in rows)
        between = sum((row.last - row.first).total_seconds() for row in rows) / 86400

        # By the month of the first order. Who came back is who has another one
        months = defaultdict(lambda: {'customers': 0, 'came_back': 0})
        this_month = theirs.last.year * 12 + theirs.last.month
        for row in rows:
            if this_month - (row.first.year * 12 + row.first.month) < MONTHS:
                month = months[row.first.strftime('%Y-%m')]
                month['customers'] += 1
                month['came_back'] += row.orders > 1

        return {
            'customers': len(rows),
            'average_gold': round(sum(int(row.gold) for row in rows) / len(rows)) if rows else 0,
            'average_orders': round(sum(row.orders for row in rows) / len(rows), 1) if rows else 0,
            'average_days_between': round(between / gaps, 1) if gaps else None,
            'tiers': [
                {'tier': tier.value, 'name': names.get(tier, tier.value.capitalize()), 'customers': tiers.count(tier)} for tier in CUSTOMER_TIER_ORDER
            ],
            'months': [
                {'month': name, **of, 'percent': round(of['came_back'] / of['customers'] * 100, 1) if of['customers'] >= ENOUGH else None}
                for name, of in sorted(months.items(), reverse=True)
            ],
            # Anonymized: no IDs of the customers, and only the beginning of their names
            'top_customers': [
                {
                    'id': str(place), 'name': row.name[:2] + '***' if len(row.name) > 2 else '***',
                    'tier': tier.value, 'tier_name': names.get(tier, tier.value.capitalize()), 'total_gold_spent': int(row.gold), 'order_count': row.orders,
                    'avg_order_value': round(int(row.gold) / row.orders), 'first_order': row.first.date().isoformat(), 'last_order': row.last.date().isoformat(),
                }
                for place, (row, tier) in enumerate(zip(rows[:50], tiers), 1)
            ],
        }

    async def get_dashboard_summary(
        self, db: AsyncSession
    ) -> dict:
        """Get a quick summary for the analytics dashboard."""
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        week_start = today_start - timedelta(days=today_start.weekday())
        month_start = today_start.replace(day=1)

        # Today's stats
        today_result = await db.execute(
            select(
                func.count(Order.id).label('orders'),
                func.sum(case((Order.status == OrderStatus.COMPLETED, Order.gold_paid), else_=0)).label('revenue')
            )
            .where(Order.created_at >= today_start)
        )
        today = today_result.one()

        # This week
        week_result = await db.execute(
            select(
                func.count(Order.id).label('orders'),
                func.sum(case((Order.status == OrderStatus.COMPLETED, Order.gold_paid), else_=0)).label('revenue')
            )
            .where(Order.created_at >= week_start)
        )
        week = week_result.one()

        # This month
        month_result = await db.execute(
            select(
                func.count(Order.id).label('orders'),
                func.sum(case((Order.status == OrderStatus.COMPLETED, Order.gold_paid), else_=0)).label('revenue')
            )
            .where(Order.created_at >= month_start)
        )
        month = month_result.one()

        # Active orders
        active_result = await db.execute(
            select(func.count(Order.id))
            .where(Order.status.in_([OrderStatus.PENDING, OrderStatus.CONFIRMED, OrderStatus.IN_PROGRESS]))
        )
        active_orders = active_result.scalar() or 0

        return {
            'today': {
                'orders': today.orders or 0,
                'revenue': today.revenue or 0
            },
            'this_week': {
                'orders': week.orders or 0,
                'revenue': week.revenue or 0
            },
            'this_month': {
                'orders': month.orders or 0,
                'revenue': month.revenue or 0
            },
            'active_orders': active_orders
        }


analytics_service = AnalyticsService()
