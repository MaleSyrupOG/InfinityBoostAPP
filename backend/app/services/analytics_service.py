"""Analytics service for revenue, service popularity, peak hours, and customer retention."""
from datetime import datetime, timedelta, timezone
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, and_, distinct, case, union_all
from sqlalchemy.orm import selectinload
from collections import defaultdict

from app.models.order import Order, OrderStatus, OrderBooster, OrderBoosterStatus
from app.models.marketing import AdvertiserTier, ADVERTISER_TIERS
from app.models.service import Service
from app.models.user import User
from app.services.assembly_service import estimated_share
from app.services.booster_stats import counts_for_acceptance, minutes_to_answer


class AnalyticsService:
    """Service for generating analytics and reports."""

    async def get_order_volume_analytics(
        self, db: AsyncSession, days: int = 30
    ) -> dict:
        """Get order volume, completion rate, and cancellation rate analytics."""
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
        completion_rate = round(completed_orders / resolved * 100, 1) if resolved > 0 else 0.0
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

        prev_resolved = prev_completed + prev_cancelled
        prev_completion_rate = round(prev_completed / prev_resolved * 100, 1) if prev_resolved > 0 else 0.0

        orders_change = round((total_orders - prev_total) / prev_total * 100, 1) if prev_total > 0 else 0.0
        completion_rate_change = round(completion_rate - prev_completion_rate, 1)

        # Daily breakdown via SQL aggregation
        day_col = func.date_trunc('day', Order.created_at)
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
        current = start_date
        while current <= now:
            day_key = current.strftime('%Y-%m-%d')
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
            'completion_rate': completion_rate,
            'cancellation_rate': cancellation_rate,
            'orders_change_percent': orders_change,
            'completion_rate_change': completion_rate_change,
            'daily': daily_data[-days:],
        }

    async def get_top_boosters(self, db: AsyncSession, limit: int) -> list[dict]:
        """Who completed most orders, alone or in a team, and what they earned in them: each one their own share."""
        done = Order.status == OrderStatus.COMPLETED
        finished = and_(OrderBooster.order_id == Order.id, OrderBooster.status == OrderBoosterStatus.COMPLETED)
        shares = union_all(
            select(OrderBooster.booster_id, func.coalesce(OrderBooster.payout_amount, estimated_share()).label("gold"))
            .join(Order, finished).where(done),
            # Discord used to name a booster without giving them a place.
            select(Order.booster_id, estimated_share()).where(
                done, Order.booster_id.isnot(None),
                ~select(OrderBooster.id).where(finished).correlate(Order).exists(),
            ),
        ).subquery()
        orders, gold = func.count().label("orders"), func.sum(shares.c.gold).label("gold")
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
                    OrderBooster.status.in_([
                        OrderBoosterStatus.ACCEPTED,
                        OrderBoosterStatus.ACTIVE,
                        OrderBoosterStatus.COMPLETED,
                    ])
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
                "specialties": [s.strip() for s in b.booster_specialties.split(",")] if b.booster_specialties else [],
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
                        (
                            and_(
                                Order.status == OrderStatus.COMPLETED,
                                Order.advertiser_commission_rate_bp.isnot(None),
                            ),
                            func.floor(Order.gold_paid * Order.advertiser_commission_rate_bp / 10000),
                        ),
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

        # Derive tier rates from ADVERTISER_TIERS (source of truth)
        tier_rate_display = {}
        for tier_enum, tier_info in ADVERTISER_TIERS.items():
            tier_rate_display[tier_enum.value] = f"{tier_info['rate'] * 100:.2f}%"

        tier_summary = [
            {
                "tier": tier,
                "count": data["count"],
                "orders": data["orders"],
                "commission": data["commission"],
                "rate_display": tier_rate_display.get(tier, "N/A"),
            }
            for tier, data in sorted(tier_groups.items())
            if data["count"] > 0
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
        self, db: AsyncSession, days: int = 30
    ) -> dict:
        """Get revenue analytics for the specified number of days."""
        start_date = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=days)

        # Get completed orders in date range
        result = await db.execute(
            select(Order)
            .where(
                and_(
                    Order.status == OrderStatus.COMPLETED,
                    Order.completed_at >= start_date
                )
            )
            .order_by(Order.completed_at)
        )
        orders = result.scalars().all()

        # Daily revenue
        daily_revenue = defaultdict(int)
        for order in orders:
            if order.completed_at:
                day_key = order.completed_at.strftime('%Y-%m-%d')
                daily_revenue[day_key] += order.gold_paid

        # Weekly revenue (last 12 weeks)
        weekly_revenue = defaultdict(int)
        for order in orders:
            if order.completed_at:
                week_key = order.completed_at.strftime('%Y-W%W')
                weekly_revenue[week_key] += order.gold_paid

        # Monthly revenue
        monthly_revenue = defaultdict(int)
        for order in orders:
            if order.completed_at:
                month_key = order.completed_at.strftime('%Y-%m')
                monthly_revenue[month_key] += order.gold_paid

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
        revenue_change = ((total_revenue - prev_revenue) / prev_revenue * 100) if prev_revenue > 0 else 0

        # Fill in missing days
        daily_data = []
        current = start_date
        while current <= datetime.now(timezone.utc).replace(tzinfo=None):
            day_key = current.strftime('%Y-%m-%d')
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
            'revenue_change_percent': round(revenue_change, 1),
            'daily': daily_data[-days:],  # Last N days
            'weekly': [{'week': k, 'revenue': v} for k, v in sorted(weekly_revenue.items())[-12:]],
            'monthly': [{'month': k, 'revenue': v} for k, v in sorted(monthly_revenue.items())[-12:]],
        }

    async def get_service_popularity(
        self, db: AsyncSession, days: int = 30
    ) -> dict:
        """Get service popularity analytics."""
        start_date = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=days)

        # Get orders with services
        result = await db.execute(
            select(Order)
            .options(selectinload(Order.service))
            .where(
                and_(
                    Order.created_at >= start_date,
                    Order.service_id.isnot(None)
                )
            )
        )
        orders = result.scalars().all()

        # Count by service
        service_stats = defaultdict(lambda: {
            'orders': 0,
            'completed': 0,
            'cancelled': 0,
            'revenue': 0,
            'name': '',
            'category': ''
        })

        for order in orders:
            if order.service:
                sid = str(order.service_id)
                service_stats[sid]['name'] = order.service.name
                service_stats[sid]['category'] = order.service.category.value if order.service.category else 'unknown'
                service_stats[sid]['orders'] += 1
                if order.status == OrderStatus.COMPLETED:
                    service_stats[sid]['completed'] += 1
                    service_stats[sid]['revenue'] += order.gold_paid
                elif order.status == OrderStatus.CANCELLED:
                    service_stats[sid]['cancelled'] += 1

        # Calculate conversion rates
        services_list = []
        for sid, stats in service_stats.items():
            conversion_rate = (stats['completed'] / stats['orders'] * 100) if stats['orders'] > 0 else 0
            services_list.append({
                'service_id': sid,
                'name': stats['name'],
                'category': stats['category'],
                'total_orders': stats['orders'],
                'completed_orders': stats['completed'],
                'cancelled_orders': stats['cancelled'],
                'conversion_rate': round(conversion_rate, 1),
                'total_revenue': stats['revenue']
            })

        # Sort by orders (most popular first)
        services_list.sort(key=lambda x: x['total_orders'], reverse=True)

        # Category breakdown
        category_stats = defaultdict(lambda: {'orders': 0, 'revenue': 0})
        for s in services_list:
            category_stats[s['category']]['orders'] += s['total_orders']
            category_stats[s['category']]['revenue'] += s['total_revenue']

        return {
            'period_days': days,
            'total_services_ordered': len(services_list),
            'services': services_list[:20],  # Top 20
            'by_category': [
                {'category': k, 'orders': v['orders'], 'revenue': v['revenue']}
                for k, v in sorted(category_stats.items(), key=lambda x: x[1]['orders'], reverse=True)
            ]
        }

    async def get_peak_hours_analysis(
        self, db: AsyncSession, days: int = 30
    ) -> dict:
        """Analyze order patterns by hour and day of week."""
        start_date = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=days)

        result = await db.execute(
            select(Order)
            .where(Order.created_at >= start_date)
        )
        orders = result.scalars().all()

        # By hour (0-23)
        hourly_orders = defaultdict(int)
        hourly_revenue = defaultdict(int)

        # By day of week (0=Monday, 6=Sunday)
        daily_orders = defaultdict(int)
        daily_revenue = defaultdict(int)

        # Heatmap data (hour x day)
        heatmap = defaultdict(lambda: defaultdict(int))

        for order in orders:
            hour = order.created_at.hour
            day = order.created_at.weekday()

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
            'peak_hour': peak_hour['hour_label'],
            'peak_day': peak_day['day_name'],
            'insights': {
                'busiest_hour': f"{peak_hour['hour_label']} with {peak_hour['orders']} orders",
                'busiest_day': f"{peak_day['day_name']} with {peak_day['orders']} orders",
            }
        }

    async def get_customer_retention(
        self, db: AsyncSession, days: int = 90
    ) -> dict:
        """Get customer retention and lifetime value metrics."""
        start_date = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=days)

        # Get all customers with their orders
        result = await db.execute(
            select(Order)
            .where(Order.created_at >= start_date)
            .order_by(Order.customer_id, Order.created_at)
        )
        orders = result.scalars().all()

        # Group by customer
        customer_orders = defaultdict(list)
        for order in orders:
            customer_orders[str(order.customer_id)].append(order)

        # Calculate metrics
        total_customers = len(customer_orders)
        new_customers = 0  # First order in period
        returning_customers = 0  # Multiple orders
        one_time_customers = 0

        customer_ltv = []  # Lifetime value per customer
        order_frequency = []  # Orders per customer

        for cid, cust_orders in customer_orders.items():
            order_count = len(cust_orders)
            total_spent = sum(o.gold_paid for o in cust_orders if o.status == OrderStatus.COMPLETED)

            order_frequency.append(order_count)
            customer_ltv.append(total_spent)

            if order_count == 1:
                one_time_customers += 1
            else:
                returning_customers += 1

        # Calculate averages
        avg_ltv = sum(customer_ltv) / len(customer_ltv) if customer_ltv else 0
        avg_orders_per_customer = sum(order_frequency) / len(order_frequency) if order_frequency else 0

        # Retention cohort analysis (simplified - by month)
        cohorts = defaultdict(lambda: {'new': 0, 'returned': set()})

        # Get first order date for each customer
        first_order_result = await db.execute(
            select(Order.customer_id, func.min(Order.created_at).label('first_order'))
            .group_by(Order.customer_id)
        )
        first_orders = {str(row[0]): row[1] for row in first_order_result.all()}

        for cid, cust_orders in customer_orders.items():
            first_order_date = first_orders.get(cid)
            if first_order_date:
                cohort_month = first_order_date.strftime('%Y-%m')
                cohorts[cohort_month]['new'] += 1

                # Check if they ordered again in subsequent months
                for order in cust_orders:
                    order_month = order.created_at.strftime('%Y-%m')
                    if order_month != cohort_month:
                        cohorts[cohort_month]['returned'].add(cid)

        # Format cohort data
        cohort_data = []
        for month, data in sorted(cohorts.items()):
            retention_rate = (len(data['returned']) / data['new'] * 100) if data['new'] > 0 else 0
            cohort_data.append({
                'cohort': month,
                'new_customers': data['new'],
                'returned': len(data['returned']),
                'retention_rate': round(retention_rate, 1)
            })

        # Customer segments by order count
        segments = {
            'one_time': one_time_customers,
            'occasional': len([f for f in order_frequency if 2 <= f <= 3]),
            'regular': len([f for f in order_frequency if 4 <= f <= 10]),
            'vip': len([f for f in order_frequency if f > 10])
        }

        # Churn estimate (customers who haven't ordered in 30 days)
        thirty_days_ago = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=30)
        active_result = await db.execute(
            select(func.count(distinct(Order.customer_id)))
            .where(Order.created_at >= thirty_days_ago)
        )
        active_customers = active_result.scalar() or 0

        churn_rate = ((total_customers - active_customers) / total_customers * 100) if total_customers > 0 else 0

        return {
            'period_days': days,
            'total_customers': total_customers,
            'returning_customers': returning_customers,
            'one_time_customers': one_time_customers,
            'return_rate': round(returning_customers / total_customers * 100, 1) if total_customers > 0 else 0,
            'average_lifetime_value': round(avg_ltv),
            'average_orders_per_customer': round(avg_orders_per_customer, 1),
            'churn_rate_30d': round(churn_rate, 1),
            'active_customers_30d': active_customers,
            'segments': segments,
            'cohorts': cohort_data[-6:],  # Last 6 months
        }

    async def get_customer_ltv_report(self, db: AsyncSession, days: int = 90) -> dict:
        """Get customer LTV report: retention curve, avg time between orders, top customers."""
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        start_date = now - timedelta(days=days)

        # Per-customer aggregation
        cust_agg = await db.execute(
            select(
                Order.customer_id,
                func.count().label("order_count"),
                func.sum(case((Order.status == OrderStatus.COMPLETED, Order.gold_paid), else_=0)).label("total_gold"),
                func.min(Order.created_at).label("first_order"),
                func.max(Order.created_at).label("last_order"),
            )
            .where(Order.created_at >= start_date)
            .group_by(Order.customer_id)
        )
        customers_raw = cust_agg.all()

        total_customers = len(customers_raw)
        if total_customers == 0:
            return {
                "period_days": days,
                "summary": {
                    "avg_ltv": 0, "avg_orders": 0.0,
                    "retention_30d": 0.0, "retention_90d": 0.0,
                    "new_customers": 0, "returning_customers": 0,
                    "avg_days_between_orders": None,
                },
                "retention_curve": [],
                "top_customers": [],
            }

        # Retention curve: % of customers reaching Nth order
        order_count_dist = defaultdict(int)
        for row in customers_raw:
            order_count_dist[row.order_count] += 1

        max_orders = max(order_count_dist.keys())
        retention_curve = []
        for n in range(1, min(max_orders + 1, 11)):  # Cap at 10 orders
            reached = sum(cnt for oc, cnt in order_count_dist.items() if oc >= n)
            retention_curve.append({
                "order_number": n,
                "customers": reached,
                "percentage": round(reached / total_customers * 100, 1),
            })

        # Avg time between consecutive orders (using window function)
        subq = (
            select(
                Order.customer_id,
                Order.created_at,
                func.lag(Order.created_at).over(
                    partition_by=Order.customer_id,
                    order_by=Order.created_at,
                ).label("prev_created_at"),
            )
            .where(Order.created_at >= start_date)
            .subquery()
        )
        gap_result = await db.execute(
            select(
                func.avg(
                    func.extract('epoch', subq.c.created_at - subq.c.prev_created_at) / 86400.0
                ).label("avg_gap_days")
            )
            .where(subq.c.prev_created_at.isnot(None))
        )
        avg_gap_days = gap_result.scalar()
        avg_days_between = round(float(avg_gap_days), 1) if avg_gap_days is not None else None

        # 30-day and 90-day retention (denominator = all-time distinct customers for fair comparison)
        all_time_result = await db.execute(
            select(func.count(distinct(Order.customer_id)))
        )
        all_time_customers = all_time_result.scalar() or total_customers

        thirty_ago = now - timedelta(days=30)
        ninety_ago = now - timedelta(days=90)
        active_30_result = await db.execute(
            select(func.count(distinct(Order.customer_id))).where(Order.created_at >= thirty_ago)
        )
        active_90_result = await db.execute(
            select(func.count(distinct(Order.customer_id))).where(Order.created_at >= ninety_ago)
        )
        active_30 = active_30_result.scalar() or 0
        active_90 = active_90_result.scalar() or 0
        retention_30 = round(active_30 / all_time_customers * 100, 1) if all_time_customers > 0 else 0.0
        retention_90 = round(active_90 / all_time_customers * 100, 1) if all_time_customers > 0 else 0.0

        # New vs returning
        returning = sum(1 for r in customers_raw if r.order_count > 1)
        new_customers = total_customers - returning

        # Avg LTV and orders
        total_gold = sum(int(r.total_gold or 0) for r in customers_raw)
        total_orders_sum = sum(r.order_count for r in customers_raw)
        avg_ltv = round(total_gold / total_customers) if total_customers > 0 else 0
        avg_orders = round(total_orders_sum / total_customers, 1) if total_customers > 0 else 0.0

        # Top customers (anonymized — no customer IDs exposed)
        # Sort in SQL-aggregate results, take top 50 only
        sorted_raw = sorted(customers_raw, key=lambda r: int(r.total_gold or 0), reverse=True)[:50]
        top_ids = [r.customer_id for r in sorted_raw]
        user_result = await db.execute(
            select(User.id, User.discord_username).where(User.id.in_(top_ids))
        )
        user_names = {row.id: row.discord_username for row in user_result.all()}

        top_list = []
        for i, row in enumerate(sorted_raw):
            gold = int(row.total_gold or 0)
            name = user_names.get(row.customer_id, "Unknown")
            anon = name[:2] + "***" if len(name) > 2 else "***"
            top_list.append({
                "id": str(i + 1),  # Opaque rank, not real UUID
                "name": anon,
                "total_gold_spent": gold,
                "order_count": row.order_count,
                "avg_order_value": round(gold / row.order_count) if row.order_count > 0 else 0,
                "first_order": row.first_order.strftime("%Y-%m-%d") if row.first_order else None,
                "last_order": row.last_order.strftime("%Y-%m-%d") if row.last_order else None,
            })

        return {
            "period_days": days,
            "summary": {
                "avg_ltv": avg_ltv,
                "avg_orders": avg_orders,
                "retention_30d": retention_30,
                "retention_90d": retention_90,
                "new_customers": new_customers,
                "returning_customers": returning,
                "avg_days_between_orders": avg_days_between,
            },
            "retention_curve": retention_curve,
            "top_customers": top_list,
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
