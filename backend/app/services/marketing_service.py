"""Marketing service for bundles, flash sales, affiliates, and seasonal events."""
import logging
import uuid
import secrets
from collections.abc import Sequence

logger = logging.getLogger(__name__)
from datetime import datetime, timedelta, timezone
from sqlalchemy import select, and_, or_, func, exists, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.marketing import (
    Bundle, BundleItem, FlashSale,
    Affiliate, AffiliateReferral, AffiliateEarning, AffiliatePayout,
    AffiliateTier, AFFILIATE_TIERS,
    SeasonalEvent, EventSpecialService, EventReward, EventRewardClaim
)
from app.models.service import Service
from app.models.user import User


class MarketingService:
    """Service for all marketing features."""

    # ==================== BUNDLE DEALS ====================

    @classmethod
    def _bundle_sale_rules(cls) -> dict:
        """What a bundle needs to be for sale. The key is what a customer reads when it is not so.

        The catalogue, the page of a bundle and its order use these same ones.
        """
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        return {
            "This bundle is not available": Bundle.is_active == True,
            "This bundle is not on sale yet": or_(Bundle.starts_at == None, Bundle.starts_at <= now),
            "This bundle has ended": or_(Bundle.ends_at == None, Bundle.ends_at > now),
            "This bundle is sold out": or_(
                Bundle.max_purchases == None, Bundle.times_purchased < Bundle.max_purchases
            ),
            "This bundle includes a service that is not available": cls._all_services_active_subquery(),
        }

    @staticmethod
    def _all_services_active_subquery():
        """Subquery: True when NO component service in the bundle is inactive.

        Uses NOT EXISTS for O(1) per-bundle cost with proper indexing.
        """
        return ~exists(
            select(BundleItem.id)
            .join(Service, BundleItem.service_id == Service.id)
            .where(
                BundleItem.bundle_id == Bundle.id,
                Service.is_active == False,
            )
        )

    async def get_active_bundles(self, db: AsyncSession, region: str = "eu") -> list[Bundle]:
        """Get all the bundles that are for sale."""
        result = await db.execute(
            select(Bundle)
            .options(selectinload(Bundle.items).selectinload(BundleItem.service))
            .where(*self._bundle_sale_rules().values())
            .order_by(Bundle.sort_order)
            .limit(100)
        )
        return list(result.scalars().all())

    async def bundles_for_sale(self, db: AsyncSession, bundles: Sequence[Bundle]) -> set[uuid.UUID]:
        """Which of these bundles a customer can buy now."""
        return set(await db.scalars(
            select(Bundle.id).where(
                Bundle.id.in_([bundle.id for bundle in bundles]), *self._bundle_sale_rules().values()
            )
        ))

    async def get_bundle_by_id(
        self, db: AsyncSession, bundle_id: uuid.UUID, *, public: bool = False
    ) -> Bundle | None:
        """Get a specific bundle with its items.

        Args:
            public: When True, returns None if any component service is disabled.
                    Admin views should pass public=False to see all bundles.
        """
        query = (
            select(Bundle)
            .options(selectinload(Bundle.items).selectinload(BundleItem.service))
            .where(Bundle.id == bundle_id)
        )
        if public:
            query = query.where(self._all_services_active_subquery())
        result = await db.execute(query)
        return result.scalar_one_or_none()

    async def create_bundle(
        self, db: AsyncSession, name: str, description: str,
        discount_type: str, discount_value: int,
        service_items: list[dict], region_prices: dict,
        image_url: str | None = None,
        starts_at: datetime | None = None, ends_at: datetime | None = None,
        max_purchases: int | None = None,
        game_id: uuid.UUID | None = None,
        commit: bool = True,
    ) -> Bundle:
        """Create a new bundle deal.

        Args:
            commit: When False, flushes but does not commit — caller is
                    responsible for committing (e.g. to include audit logs
                    in the same transaction).
        """
        bundle = Bundle(
            name=name,
            description=description,
            image_url=image_url,
            discount_type=discount_type,
            discount_value=discount_value,
            price_eu=region_prices.get("eu", 0),
            price_us=region_prices.get("us", 0),
            price_kr=region_prices.get("kr", 0),
            price_tw=region_prices.get("tw", 0),
            starts_at=starts_at,
            ends_at=ends_at,
            max_purchases=max_purchases,
            game_id=game_id
        )
        db.add(bundle)
        await db.flush()

        # Add bundle items
        for idx, item in enumerate(service_items):
            bundle_item = BundleItem(
                bundle_id=bundle.id,
                service_id=item["service_id"],
                quantity=item.get("quantity", 1),
                preset_options=item.get("preset_options"),
                sort_order=idx
            )
            db.add(bundle_item)

        if commit:
            await db.commit()
            await db.refresh(bundle)
        else:
            await db.flush()
        return bundle

    async def purchase_bundle(self, db: AsyncSession, bundle_id: uuid.UUID) -> None:
        """Count one purchase of a bundle. Raises ValueError with the reason if it is not for sale.

        The caller commits: the purchase and its order are saved together or not at all. A second
        customer waits for the first one here, and the limit is checked on what that one left.
        """
        rules = self._bundle_sale_rules()
        result = await db.execute(
            update(Bundle)
            .where(Bundle.id == bundle_id, *rules.values())
            .values(times_purchased=Bundle.times_purchased + 1)
            .execution_options(synchronize_session=False)
        )
        if result.rowcount == 1:
            return
        met = (await db.execute(select(*rules.values()).where(Bundle.id == bundle_id))).one_or_none() or ()
        # The last one is for a bundle that was deleted just now, or is for sale again.
        raise ValueError(next(
            (reason for reason, is_met in zip(rules, met) if not is_met),
            "This bundle is not available right now. Please try again",
        ))

    async def give_back_bundle(self, db: AsyncSession, bundle_id: uuid.UUID) -> None:
        """Uncount the purchase of an order that is cancelled. The caller commits."""
        await db.execute(
            update(Bundle)
            .where(Bundle.id == bundle_id, Bundle.times_purchased > 0)
            .values(times_purchased=Bundle.times_purchased - 1)
            .execution_options(synchronize_session=False)
        )

    async def update_bundle(
        self, db: AsyncSession, bundle_id: uuid.UUID,
        name: str | None = None, description: str | None = None,
        discount_type: str | None = None, discount_value: int | None = None,
        service_items: list[dict] | None = None, region_prices: dict | None = None,
        image_url: str | None = None, is_active: bool | None = None,
        starts_at: datetime | str | None = "UNSET", ends_at: datetime | str | None = "UNSET",
        max_purchases: int | str | None = "UNSET",
        game_id: uuid.UUID | str | None = "UNSET",
        commit: bool = True,
    ) -> Bundle | None:
        """Update an existing bundle.

        Args:
            starts_at, ends_at, max_purchases, game_id: None takes them off the bundle.
            commit: When False, flushes but does not commit — caller is
                    responsible for committing (e.g. to include audit logs
                    in the same transaction).
        """
        bundle = await self.get_bundle_by_id(db, bundle_id)
        if not bundle:
            return None

        if name is not None:
            bundle.name = name
        if description is not None:
            bundle.description = description
        if discount_type is not None:
            bundle.discount_type = discount_type
        if discount_value is not None:
            bundle.discount_value = discount_value
        if image_url is not None:
            bundle.image_url = image_url
        if is_active is not None:
            bundle.is_active = is_active
        if starts_at != "UNSET":
            bundle.starts_at = starts_at
        if ends_at != "UNSET":
            bundle.ends_at = ends_at
        if max_purchases != "UNSET":
            bundle.max_purchases = max_purchases
        if game_id != "UNSET":
            bundle.game_id = game_id
        if region_prices:
            if "eu" in region_prices:
                bundle.price_eu = region_prices["eu"]
            if "us" in region_prices:
                bundle.price_us = region_prices["us"]
            if "kr" in region_prices:
                bundle.price_kr = region_prices["kr"]
            if "tw" in region_prices:
                bundle.price_tw = region_prices["tw"]

        # Update bundle items if provided
        if service_items is not None:
            # Delete existing items
            await db.execute(
                BundleItem.__table__.delete().where(BundleItem.bundle_id == bundle_id)
            )
            # Add new items
            for idx, item in enumerate(service_items):
                bundle_item = BundleItem(
                    bundle_id=bundle.id,
                    service_id=item["service_id"],
                    quantity=item.get("quantity", 1),
                    preset_options=item.get("preset_options"),
                    sort_order=idx
                )
                db.add(bundle_item)

        if commit:
            await db.commit()
            await db.refresh(bundle)
        else:
            await db.flush()
        return bundle

    async def delete_bundle(self, db: AsyncSession, bundle_id: uuid.UUID) -> bool:
        """Delete a bundle (cascade deletes items)."""
        bundle = await self.get_bundle_by_id(db, bundle_id)
        if not bundle:
            return False
        await db.delete(bundle)
        await db.commit()
        return True

    async def get_bundles_affected_by_service(
        self, db: AsyncSession, service_id: uuid.UUID
    ) -> list[tuple[uuid.UUID, str]]:
        """Return (id, name) of active bundles containing a given service."""
        result = await db.execute(
            select(Bundle.id, Bundle.name)
            .join(BundleItem, Bundle.id == BundleItem.bundle_id)
            .where(
                BundleItem.service_id == service_id,
                Bundle.is_active == True,
            )
        )
        return list(result.all())

    async def get_all_bundles(self, db: AsyncSession) -> list[Bundle]:
        """Get all bundles (including inactive) for admin."""
        result = await db.execute(
            select(Bundle)
            .options(selectinload(Bundle.items).selectinload(BundleItem.service))
            .order_by(Bundle.sort_order, Bundle.created_at.desc())
            .limit(100)
        )
        return list(result.scalars().all())

    # ==================== FLASH SALES ====================

    @staticmethod
    def _flash_sale_applies_now():
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        return and_(
            FlashSale.is_active == True,
            FlashSale.starts_at <= now,
            FlashSale.ends_at > now,
            or_(FlashSale.max_uses == None, FlashSale.times_used < FlashSale.max_uses)
        )

    async def get_active_flash_sales(self, db: AsyncSession) -> list[FlashSale]:
        """Get currently active flash sales."""
        result = await db.execute(
            select(FlashSale)
            .where(self._flash_sale_applies_now())
            .order_by(FlashSale.homepage_priority.desc(), FlashSale.ends_at)
            .limit(100)
        )
        return list(result.scalars().all())

    async def get_homepage_flash_sales(self, db: AsyncSession) -> list[FlashSale]:
        """Get flash sales to show on homepage."""
        sales = await self.get_active_flash_sales(db)
        return [s for s in sales if s.show_on_homepage]

    @staticmethod
    def _sale_of(sales: list[FlashSale], service_id: uuid.UUID, category: str | None) -> FlashSale | None:
        for sale in sales:
            if sale.applies_to == "all":
                return sale
            elif sale.applies_to == "category" and sale.category == category:
                return sale
            elif sale.applies_to == "services" and sale.service_ids:
                if str(service_id) in sale.service_ids:
                    return sale
        return None

    async def get_flash_sale_for_service(
        self, db: AsyncSession, service_id: uuid.UUID, category: str | None = None
    ) -> FlashSale | None:
        """Check if a service has an active flash sale."""
        return self._sale_of(await self.get_active_flash_sales(db), service_id, category)

    async def get_flash_sales_of(self, db: AsyncSession, services: Sequence[Service]) -> dict[uuid.UUID, FlashSale | None]:
        """The sale of each service, with one query for the whole catalogue."""
        sales = await self.get_active_flash_sales(db)
        return {service.id: self._sale_of(sales, service.id, service.category.value) for service in services}

    async def get_all_flash_sales(self, db: AsyncSession) -> list[FlashSale]:
        """Get all flash sales (including inactive/expired) for admin."""
        result = await db.execute(
            select(FlashSale)
            .order_by(FlashSale.created_at.desc())
            .limit(200)
        )
        return list(result.scalars().all())

    async def create_flash_sale(
        self, db: AsyncSession, name: str, discount_type: str, discount_value: int,
        starts_at: datetime, ends_at: datetime,
        applies_to: str = "all", category: str | None = None,
        service_ids: list[str] | None = None,
        description: str | None = None, banner_image_url: str | None = None,
        max_uses: int | None = None, show_on_homepage: bool = True,
        homepage_priority: int = 0, created_by: uuid.UUID | None = None,
        commit: bool = True,
    ) -> FlashSale:
        """Create a new flash sale.

        Args:
            commit: When False, flushes but does not commit — caller is
                    responsible for committing (e.g. to include audit logs
                    in the same transaction).
        """
        sale = FlashSale(
            name=name,
            description=description,
            banner_image_url=banner_image_url,
            discount_type=discount_type,
            discount_value=discount_value,
            applies_to=applies_to,
            category=category,
            service_ids=service_ids,
            starts_at=starts_at,
            ends_at=ends_at,
            max_uses=max_uses or None,  # 0: without a limit, as the form says
            show_on_homepage=show_on_homepage,
            homepage_priority=homepage_priority,
            created_by=created_by
        )
        db.add(sale)
        if commit:
            await db.commit()
            await db.refresh(sale)
        else:
            await db.flush()
        return sale

    async def update_flash_sale(
        self, db: AsyncSession, sale_id: uuid.UUID,
        name: str | None = None, description: str | None = "UNSET",
        banner_image_url: str | None = "UNSET",
        discount_type: str | None = None, discount_value: int | None = None,
        applies_to: str | None = None, category: str | None = None,
        service_ids: list[str] | None = "UNSET",
        starts_at: datetime | None = None, ends_at: datetime | None = None,
        is_active: bool | None = None,
        max_uses: int | None = None,
        show_on_homepage: bool | None = None,
        homepage_priority: int | None = None,
        commit: bool = True,
    ) -> FlashSale | None:
        """Update an existing flash sale.

        Args:
            description, banner_image_url: None or an empty text takes them off the sale.
            commit: When False, flushes but does not commit — caller is
                    responsible for committing (e.g. to include audit logs
                    in the same transaction).
        """
        result = await db.execute(select(FlashSale).where(FlashSale.id == sale_id))
        sale = result.scalar_one_or_none()
        if not sale:
            return None

        if name is not None:
            sale.name = name
        if description != "UNSET":
            sale.description = description or None
        if banner_image_url != "UNSET":
            sale.banner_image_url = banner_image_url or None
        if discount_type is not None:
            sale.discount_type = discount_type
        if discount_value is not None:
            sale.discount_value = discount_value
        if applies_to is not None:
            sale.applies_to = applies_to
        if category is not None:
            sale.category = category
        if service_ids != "UNSET":
            sale.service_ids = service_ids
        if starts_at is not None:
            sale.starts_at = starts_at
        if ends_at is not None:
            sale.ends_at = ends_at
        if is_active is not None:
            sale.is_active = is_active
        if max_uses is not None:
            sale.max_uses = max_uses or None
        if show_on_homepage is not None:
            sale.show_on_homepage = show_on_homepage
        if homepage_priority is not None:
            sale.homepage_priority = homepage_priority

        if commit:
            await db.commit()
            await db.refresh(sale)
        else:
            await db.flush()
        return sale

    async def delete_flash_sale(self, db: AsyncSession, sale_id: uuid.UUID) -> FlashSale | None:
        """Delete a flash sale. Returns the sale before deletion for audit, or None if not found."""
        result = await db.execute(select(FlashSale).where(FlashSale.id == sale_id))
        sale = result.scalar_one_or_none()
        if not sale:
            return None
        sale_name = sale.name
        sale_id_str = str(sale.id)
        await db.delete(sale)
        return sale

    async def use_flash_sale(self, db: AsyncSession, sale_id: uuid.UUID) -> bool:
        """Count one use of a sale, or return False if it no longer applies.

        The caller commits: the use and its order are saved together or not at all. A second
        purchase waits for the first one here, and the limit is checked on what that one left.
        """
        result = await db.execute(
            update(FlashSale)
            .where(FlashSale.id == sale_id, self._flash_sale_applies_now())
            .values(times_used=FlashSale.times_used + 1)
            .execution_options(synchronize_session=False)
        )
        return result.rowcount == 1

    async def give_back_flash_sale(self, db: AsyncSession, sale_id: uuid.UUID) -> None:
        """Uncount the use of an order that is cancelled. The caller commits."""
        await db.execute(
            update(FlashSale)
            .where(FlashSale.id == sale_id, FlashSale.times_used > 0)
            .values(times_used=FlashSale.times_used - 1)
            .execution_options(synchronize_session=False)
        )

    # ==================== AFFILIATE PROGRAM ====================

    async def get_affiliate(self, db: AsyncSession, user_id: uuid.UUID) -> Affiliate | None:
        """Get affiliate profile for a user."""
        result = await db.execute(
            select(Affiliate)
            .options(selectinload(Affiliate.referrals))
            .where(Affiliate.user_id == user_id)
        )
        return result.scalar_one_or_none()

    async def get_affiliate_by_code(self, db: AsyncSession, code: str) -> Affiliate | None:
        """Get affiliate by referral code."""
        code_upper = code.upper()
        result = await db.execute(
            select(Affiliate).where(
                or_(
                    Affiliate.referral_code == code_upper,
                    Affiliate.custom_code == code_upper
                )
            )
        )
        return result.scalar_one_or_none()

    async def create_affiliate(
        self, db: AsyncSession, user_id: uuid.UUID,
        website_url: str | None = None, social_media: dict | None = None
    ) -> Affiliate:
        """Register a new affiliate."""
        affiliate = Affiliate(
            user_id=user_id,
            website_url=website_url,
            social_media=social_media
        )
        db.add(affiliate)
        await db.commit()
        await db.refresh(affiliate)
        return affiliate

    async def track_referral(
        self, db: AsyncSession, affiliate_code: str, referred_user_id: uuid.UUID,
        source: str | None = None
    ) -> AffiliateReferral | None:
        """Track a new referral."""
        affiliate = await self.get_affiliate_by_code(db, affiliate_code)
        if not affiliate or not affiliate.is_active:
            return None

        # Prevent self-referral exploit
        if affiliate.user_id == referred_user_id:
            return None

        # Check if user already has a referral
        existing = await db.execute(
            select(AffiliateReferral).where(AffiliateReferral.referred_user_id == referred_user_id)
        )
        if existing.scalar_one_or_none():
            return None

        referral = AffiliateReferral(
            affiliate_id=affiliate.id,
            referred_user_id=referred_user_id,
            referral_code_used=affiliate.get_active_code(),
            referral_source=source
        )
        db.add(referral)
        affiliate.total_referrals += 1
        await db.commit()
        await db.refresh(referral)
        return referral

    async def record_referral_purchase(
        self, db: AsyncSession, referred_user_id: uuid.UUID,
        order_id: uuid.UUID, order_gold: int
    ) -> AffiliateEarning | None:
        """Record a purchase by a referred user and calculate commission."""
        # Find the referral
        result = await db.execute(
            select(AffiliateReferral)
            .options(selectinload(AffiliateReferral.affiliate))
            .where(AffiliateReferral.referred_user_id == referred_user_id)
        )
        referral = result.scalar_one_or_none()
        if not referral:
            return None

        affiliate = referral.affiliate
        if not affiliate.is_active:
            return None

        # Update referral stats
        if not referral.has_purchased:
            referral.has_purchased = True
            referral.first_purchase_at = datetime.now(timezone.utc).replace(tzinfo=None)
            affiliate.successful_referrals += 1

        referral.total_purchases += 1
        referral.total_gold_spent += order_gold

        # Calculate commission
        commission_rate = affiliate.get_commission_rate()
        commission_gold = int(order_gold * commission_rate / 100)

        # Create earning record
        earning = AffiliateEarning(
            affiliate_id=affiliate.id,
            referral_id=referral.id,
            order_id=order_id,
            order_gold=order_gold,
            commission_rate=commission_rate,
            commission_gold=commission_gold
        )
        db.add(earning)

        # Update affiliate totals
        affiliate.total_gold_generated += order_gold
        affiliate.total_earnings += commission_gold
        affiliate.available_balance += commission_gold

        # Check for tier upgrade
        await self._check_affiliate_tier_upgrade(db, affiliate)

        await db.commit()
        await db.refresh(earning)
        return earning

    async def _check_affiliate_tier_upgrade(self, db: AsyncSession, affiliate: Affiliate):
        """Check if affiliate qualifies for tier upgrade."""
        current_tier = affiliate.tier
        for tier in reversed(list(AffiliateTier)):  # Check from highest to lowest
            tier_def = AFFILIATE_TIERS[tier]
            if (affiliate.successful_referrals >= tier_def["min_referrals"] and
                affiliate.total_gold_generated >= tier_def["min_total_gold"]):
                if tier.value > current_tier.value:
                    affiliate.tier = tier
                    affiliate.tier_updated_at = datetime.now(timezone.utc).replace(tzinfo=None)
                break

    async def get_affiliate_dashboard(
        self, db: AsyncSession, user_id: uuid.UUID,
        date_from: datetime | None = None, date_to: datetime | None = None,
    ) -> dict | None:
        """Get affiliate dashboard data with optional date filtering."""
        affiliate = await self.get_affiliate(db, user_id)
        if not affiliate:
            return None

        # Build date filter
        date_filters = []
        if date_from:
            date_filters.append(AffiliateEarning.created_at >= date_from)
        if date_to:
            date_filters.append(AffiliateEarning.created_at < date_to + timedelta(days=1))

        # Get recent earnings (with date filter)
        earnings_query = (
            select(AffiliateEarning)
            .where(AffiliateEarning.affiliate_id == affiliate.id, *date_filters)
            .order_by(AffiliateEarning.created_at.desc())
            .limit(50)
        )
        result = await db.execute(earnings_query)
        recent_earnings = list(result.scalars().all())

        # Earnings breakdown by status
        pending_result = await db.execute(
            select(func.coalesce(func.sum(AffiliateEarning.commission_gold), 0))
            .where(AffiliateEarning.affiliate_id == affiliate.id, AffiliateEarning.status == "pending", *date_filters)
        )
        pending_earnings = int(pending_result.scalar() or 0)

        confirmed_result = await db.execute(
            select(func.coalesce(func.sum(AffiliateEarning.commission_gold), 0))
            .where(
                AffiliateEarning.affiliate_id == affiliate.id,
                AffiliateEarning.status.in_(["approved", "paid"]),
                *date_filters,
            )
        )
        confirmed_earnings = int(confirmed_result.scalar() or 0)

        # Get referrals list with anonymized customer names (date-filtered consistently)
        from app.models.user import User
        ref_date_filters = []
        if date_from:
            ref_date_filters.append(AffiliateReferral.created_at >= date_from)
        if date_to:
            ref_date_filters.append(AffiliateReferral.created_at < date_to + timedelta(days=1))
        referral_query = (
            select(AffiliateReferral, User.discord_username)
            .join(User, User.id == AffiliateReferral.referred_user_id, isouter=True)
            .where(AffiliateReferral.affiliate_id == affiliate.id, *ref_date_filters)
            .order_by(AffiliateReferral.created_at.desc())
            .limit(50)
        )
        ref_result = await db.execute(referral_query)
        referrals = []
        for referral, username in ref_result.all():
            anon_name = f"{username[:4]}***" if username else "User***"
            referrals.append({
                "id": str(referral.id),
                "customer_name": anon_name,
                "created_at": referral.created_at.isoformat() if referral.created_at else None,
                "has_purchased": referral.has_purchased,
                "total_purchases": referral.total_purchases,
                "total_gold_spent": referral.total_gold_spent,
            })

        # Conversion rate
        conversion_rate = 0.0
        if affiliate.total_referrals > 0:
            conversion_rate = round(affiliate.successful_referrals / affiliate.total_referrals * 100, 1)

        tier_info = AFFILIATE_TIERS[affiliate.tier]
        next_tier = None
        if affiliate.tier != AffiliateTier.DIAMOND:
            tiers = list(AffiliateTier)
            current_idx = tiers.index(affiliate.tier)
            if current_idx < len(tiers) - 1:
                next_tier = AFFILIATE_TIERS[tiers[current_idx + 1]]

        return {
            "affiliate": affiliate,
            "tier_info": tier_info,
            "next_tier": next_tier,
            "recent_earnings": recent_earnings,
            "referrals": referrals,
            "pending_earnings": pending_earnings,
            "confirmed_earnings": confirmed_earnings,
            "conversion_rate": conversion_rate,
            "referral_link": f"?ref={affiliate.get_active_code()}"
        }

    async def set_custom_code(
        self, db: AsyncSession, user_id: uuid.UUID, custom_code: str
    ) -> bool:
        """Set a custom referral code for an affiliate."""
        affiliate = await self.get_affiliate(db, user_id)
        if not affiliate:
            return False

        # Check if code is available
        code_upper = custom_code.upper()
        existing = await db.execute(
            select(Affiliate).where(
                and_(
                    or_(Affiliate.referral_code == code_upper, Affiliate.custom_code == code_upper),
                    Affiliate.id != affiliate.id
                )
            )
        )
        if existing.scalar_one_or_none():
            return False

        affiliate.custom_code = code_upper
        await db.commit()
        return True

    @staticmethod
    async def _keep_affiliate(db: AsyncSession, affiliate_id: uuid.UUID) -> Affiliate:
        """The affiliate as they are now, and only for this transaction until it ends.

        Their orders take gold from the same row, and the session can hold it from before one of them. key_share: see
        settle_cancellation.
        """
        return (await db.scalars(
            select(Affiliate).where(Affiliate.id == affiliate_id).with_for_update(key_share=True)
            .execution_options(populate_existing=True)
        )).one()

    async def process_affiliate_commission(
        self, db: AsyncSession, order_id: uuid.UUID, customer_id: uuid.UUID, order_gold: int
    ) -> AffiliateEarning | None:
        """
        Process affiliate commission when an order is completed.
        Returns the earning record if commission was awarded, None otherwise.
        """
        # Check if customer was referred
        result = await db.execute(
            select(AffiliateReferral)
            .options(selectinload(AffiliateReferral.affiliate))
            .where(AffiliateReferral.referred_user_id == customer_id)
        )
        referral = result.scalar_one_or_none()

        if not referral or not referral.affiliate:
            return None

        affiliate = referral.affiliate

        # Prevent self-referral commission (extra safety check)
        if affiliate.user_id == customer_id:
            return None

        # Check if affiliate is active
        if not affiliate.is_active:
            return None

        # Check if commission already exists for this order
        existing = await db.execute(
            select(AffiliateEarning).where(AffiliateEarning.order_id == order_id)
        )
        if existing.scalar_one_or_none():
            return None  # Already processed

        affiliate = await self._keep_affiliate(db, affiliate.id)

        # Calculate commission
        commission_rate = affiliate.get_commission_rate()
        commission_gold = int(order_gold * commission_rate / 100)

        if commission_gold <= 0:
            return None

        # Create earning record
        earning = AffiliateEarning(
            affiliate_id=affiliate.id,
            referral_id=referral.id,
            order_id=order_id,
            order_gold=order_gold,
            commission_rate=commission_rate,
            commission_gold=commission_gold,
            status="pending"
        )
        db.add(earning)

        # Update affiliate stats
        affiliate.total_gold_generated += order_gold
        affiliate.total_earnings += commission_gold
        affiliate.available_balance += commission_gold

        # Update referral stats
        if not referral.has_purchased:
            referral.has_purchased = True
            referral.first_purchase_at = datetime.now(timezone.utc).replace(tzinfo=None)
            affiliate.successful_referrals += 1

        referral.total_purchases += 1
        referral.total_gold_spent += order_gold

        # Check for tier upgrade
        await self._check_affiliate_tier_upgrade(db, affiliate)

        await db.flush()

        return earning

    async def reverse_affiliate_commission(
        self, db: AsyncSession, order_id: uuid.UUID
    ) -> bool:
        """Reverse affiliate commission when an order is cancelled or refunded.

        Sets AffiliateEarning status to 'cancelled', decrements affiliate stats,
        and decrements referral purchase count. Returns True if a reversal was made.
        """
        result = await db.execute(
            select(AffiliateEarning)
            .where(
                AffiliateEarning.order_id == order_id,
                AffiliateEarning.status != "cancelled",
            )
        )
        earning = result.scalar_one_or_none()

        if not earning:
            return False

        affiliate = await self._keep_affiliate(db, earning.affiliate_id)

        # Load referral separately (no ORM relationship on AffiliateEarning)
        referral = None
        if earning.referral_id:
            ref_result = await db.execute(
                select(AffiliateReferral).where(AffiliateReferral.id == earning.referral_id)
            )
            referral = ref_result.scalar_one_or_none()

        # Reverse the earning
        earning.status = "cancelled"

        # Decrement affiliate stats
        if affiliate:
            affiliate.total_gold_generated = max(0, affiliate.total_gold_generated - earning.order_gold)
            affiliate.total_earnings = max(0, affiliate.total_earnings - earning.commission_gold)
            affiliate.available_balance = max(0, affiliate.available_balance - earning.commission_gold)

        # Decrement referral purchase count
        if referral:
            referral.total_purchases = max(0, referral.total_purchases - 1)
            referral.total_gold_spent = max(0, referral.total_gold_spent - earning.order_gold)

            # If this was the only purchase, undo the successful_referral credit
            if referral.total_purchases == 0 and referral.has_purchased:
                referral.has_purchased = False
                referral.first_purchase_at = None
                if affiliate:
                    affiliate.successful_referrals = max(0, affiliate.successful_referrals - 1)

        await db.flush()

        logger.info(
            "[Affiliate] Reversed commission for order %s: %dg from affiliate %s",
            order_id, earning.commission_gold, affiliate.id if affiliate else "unknown",
        )
        return True

    # ==================== SEASONAL EVENTS ====================

    async def get_active_events(self, db: AsyncSession) -> list[SeasonalEvent]:
        """Get currently active seasonal events."""
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        result = await db.execute(
            select(SeasonalEvent)
            .options(
                selectinload(SeasonalEvent.special_services).selectinload(EventSpecialService.service),
                selectinload(SeasonalEvent.rewards)
            )
            .where(
                and_(
                    SeasonalEvent.is_active == True,
                    SeasonalEvent.starts_at <= now,
                    SeasonalEvent.ends_at > now
                )
            )
            .limit(100)
        )
        return list(result.scalars().all())

    async def get_event_by_id(self, db: AsyncSession, event_id: uuid.UUID) -> SeasonalEvent | None:
        """Get a specific event with all related data."""
        result = await db.execute(
            select(SeasonalEvent)
            .options(
                selectinload(SeasonalEvent.special_services).selectinload(EventSpecialService.service),
                selectinload(SeasonalEvent.rewards)
            )
            .where(SeasonalEvent.id == event_id)
        )
        return result.scalar_one_or_none()

    async def create_seasonal_event(
        self, db: AsyncSession, name: str, description: str, theme: str,
        starts_at: datetime, ends_at: datetime,
        banner_image_url: str | None = None, theme_colors: dict | None = None,
        global_discount_type: str | None = None, global_discount_value: int | None = None,
        created_by: uuid.UUID | None = None
    ) -> SeasonalEvent:
        """Create a new seasonal event."""
        event = SeasonalEvent(
            name=name,
            description=description,
            theme=theme,
            banner_image_url=banner_image_url,
            theme_colors=theme_colors,
            starts_at=starts_at,
            ends_at=ends_at,
            global_discount_type=global_discount_type,
            global_discount_value=global_discount_value,
            created_by=created_by
        )
        db.add(event)
        await db.commit()
        await db.refresh(event)
        return event

    async def add_event_special_service(
        self, db: AsyncSession, event_id: uuid.UUID,
        service_id: uuid.UUID, special_discount: int | None = None
    ) -> EventSpecialService:
        """Add a special service to an event."""
        special = EventSpecialService(
            event_id=event_id,
            service_id=service_id,
            special_discount=special_discount
        )
        db.add(special)
        await db.commit()
        await db.refresh(special)
        return special

    async def add_event_reward(
        self, db: AsyncSession, event_id: uuid.UUID,
        name: str, description: str, trigger_type: str,
        reward_type: str, reward_value: int,
        trigger_value: int | None = None, icon: str | None = None,
        max_claims: int | None = None, total_max_claims: int | None = None
    ) -> EventReward:
        """Add a reward to an event."""
        reward = EventReward(
            event_id=event_id,
            name=name,
            description=description,
            icon=icon,
            trigger_type=trigger_type,
            trigger_value=trigger_value,
            reward_type=reward_type,
            reward_value=reward_value,
            max_claims=max_claims,
            total_max_claims=total_max_claims
        )
        db.add(reward)
        await db.commit()
        await db.refresh(reward)
        return reward

    async def claim_event_reward(
        self, db: AsyncSession, reward_id: uuid.UUID, user_id: uuid.UUID,
        order_id: uuid.UUID | None = None
    ) -> tuple[EventRewardClaim | None, str | None]:
        """Claim an event reward."""
        result = await db.execute(
            select(EventReward)
            .options(selectinload(EventReward.event))
            .where(EventReward.id == reward_id)
        )
        reward = result.scalar_one_or_none()
        if not reward:
            return None, "Reward not found"

        if not reward.event.is_running():
            return None, "Event is not currently active"

        # Check total claims limit
        if reward.total_max_claims and reward.times_claimed >= reward.total_max_claims:
            return None, "This reward has reached its maximum claims"

        # Check per-user claims limit
        if reward.max_claims:
            result = await db.execute(
                select(func.count(EventRewardClaim.id))
                .where(
                    and_(
                        EventRewardClaim.event_reward_id == reward_id,
                        EventRewardClaim.user_id == user_id
                    )
                )
            )
            user_claims = result.scalar()
            if user_claims >= reward.max_claims:
                return None, "You have already claimed this reward the maximum number of times"

        # Create claim
        claim = EventRewardClaim(
            event_reward_id=reward_id,
            user_id=user_id,
            order_id=order_id
        )
        db.add(claim)
        reward.times_claimed += 1

        # Apply reward
        await self._apply_event_reward(db, user_id, reward)

        await db.commit()
        await db.refresh(claim)
        return claim, None

    async def _apply_event_reward(
        self, db: AsyncSession, user_id: uuid.UUID, reward: EventReward
    ):
        """Apply the reward to the user (gamification removed - no-op)."""
        # Gamification system removed - event rewards are no longer applied
        pass

    async def check_event_rewards_for_order(
        self, db: AsyncSession, user_id: uuid.UUID, order_id: uuid.UUID, order_gold: int
    ):
        """Check and claim any event rewards triggered by an order."""
        events = await self.get_active_events(db)
        for event in events:
            for reward in event.rewards:
                if reward.trigger_type == "order_complete":
                    await self.claim_event_reward(db, reward.id, user_id, order_id)
                elif reward.trigger_type == "spend_threshold":
                    if order_gold >= (reward.trigger_value or 0):
                        await self.claim_event_reward(db, reward.id, user_id, order_id)


# Global service instance
marketing_service = MarketingService()
