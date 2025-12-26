"""Marketing service for bundles, flash sales, affiliates, gift cards, and seasonal events."""
import uuid
import secrets
from datetime import datetime, timedelta
from sqlalchemy import select, and_, or_, func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.marketing import (
    Bundle, BundleItem, FlashSale,
    Affiliate, AffiliateReferral, AffiliateEarning, AffiliatePayout,
    AffiliateTier, AFFILIATE_TIERS,
    GiftCard, GiftCardTransaction, GIFT_CARD_DENOMINATIONS,
    SeasonalEvent, EventSpecialService, EventReward, EventRewardClaim
)
from app.models.gamification import UserLoginStreak, UserDiscounts
from app.models.service import Service
from app.models.user import User


class MarketingService:
    """Service for all marketing features."""

    # ==================== BUNDLE DEALS ====================

    async def get_active_bundles(self, db: AsyncSession, region: str = "eu") -> list[Bundle]:
        """Get all currently active bundles."""
        now = datetime.utcnow()
        result = await db.execute(
            select(Bundle)
            .options(selectinload(Bundle.items).selectinload(BundleItem.service))
            .where(
                and_(
                    Bundle.is_active == True,
                    or_(Bundle.starts_at == None, Bundle.starts_at <= now),
                    or_(Bundle.ends_at == None, Bundle.ends_at > now),
                    or_(Bundle.max_purchases == None, Bundle.times_purchased < Bundle.max_purchases)
                )
            )
            .order_by(Bundle.sort_order)
        )
        return list(result.scalars().all())

    async def get_bundle_by_id(self, db: AsyncSession, bundle_id: uuid.UUID) -> Bundle | None:
        """Get a specific bundle with its items."""
        result = await db.execute(
            select(Bundle)
            .options(selectinload(Bundle.items).selectinload(BundleItem.service))
            .where(Bundle.id == bundle_id)
        )
        return result.scalar_one_or_none()

    async def create_bundle(
        self, db: AsyncSession, name: str, description: str,
        discount_type: str, discount_value: int,
        service_items: list[dict], region_prices: dict,
        image_url: str | None = None,
        starts_at: datetime | None = None, ends_at: datetime | None = None,
        max_purchases: int | None = None
    ) -> Bundle:
        """Create a new bundle deal."""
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
            max_purchases=max_purchases
        )
        db.add(bundle)
        await db.flush()

        # Add bundle items
        for idx, item in enumerate(service_items):
            bundle_item = BundleItem(
                bundle_id=bundle.id,
                service_id=uuid.UUID(item["service_id"]),
                quantity=item.get("quantity", 1),
                preset_options=item.get("preset_options"),
                sort_order=idx
            )
            db.add(bundle_item)

        await db.commit()
        await db.refresh(bundle)
        return bundle

    async def purchase_bundle(self, db: AsyncSession, bundle_id: uuid.UUID) -> bool:
        """Record a bundle purchase (increment counter)."""
        bundle = await self.get_bundle_by_id(db, bundle_id)
        if bundle and bundle.is_available():
            bundle.times_purchased += 1
            await db.commit()
            return True
        return False

    async def update_bundle(
        self, db: AsyncSession, bundle_id: uuid.UUID,
        name: str | None = None, description: str | None = None,
        discount_type: str | None = None, discount_value: int | None = None,
        service_items: list[dict] | None = None, region_prices: dict | None = None,
        image_url: str | None = None, is_active: bool | None = None,
        starts_at: datetime | None = None, ends_at: datetime | None = None,
        max_purchases: int | None = None
    ) -> Bundle | None:
        """Update an existing bundle."""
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
        if starts_at is not None:
            bundle.starts_at = starts_at
        if ends_at is not None:
            bundle.ends_at = ends_at
        if max_purchases is not None:
            bundle.max_purchases = max_purchases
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
                    service_id=uuid.UUID(item["service_id"]),
                    quantity=item.get("quantity", 1),
                    preset_options=item.get("preset_options"),
                    sort_order=idx
                )
                db.add(bundle_item)

        await db.commit()
        await db.refresh(bundle)
        return bundle

    async def delete_bundle(self, db: AsyncSession, bundle_id: uuid.UUID) -> bool:
        """Delete a bundle (cascade deletes items)."""
        bundle = await self.get_bundle_by_id(db, bundle_id)
        if not bundle:
            return False
        await db.delete(bundle)
        await db.commit()
        return True

    async def get_all_bundles(self, db: AsyncSession) -> list[Bundle]:
        """Get all bundles (including inactive) for admin."""
        result = await db.execute(
            select(Bundle)
            .options(selectinload(Bundle.items).selectinload(BundleItem.service))
            .order_by(Bundle.sort_order, Bundle.created_at.desc())
        )
        return list(result.scalars().all())

    # ==================== FLASH SALES ====================

    async def get_active_flash_sales(self, db: AsyncSession) -> list[FlashSale]:
        """Get currently active flash sales."""
        now = datetime.utcnow()
        result = await db.execute(
            select(FlashSale)
            .where(
                and_(
                    FlashSale.is_active == True,
                    FlashSale.starts_at <= now,
                    FlashSale.ends_at > now,
                    or_(FlashSale.max_uses == None, FlashSale.times_used < FlashSale.max_uses)
                )
            )
            .order_by(FlashSale.homepage_priority.desc(), FlashSale.ends_at)
        )
        return list(result.scalars().all())

    async def get_homepage_flash_sales(self, db: AsyncSession) -> list[FlashSale]:
        """Get flash sales to show on homepage."""
        sales = await self.get_active_flash_sales(db)
        return [s for s in sales if s.show_on_homepage]

    async def get_flash_sale_for_service(
        self, db: AsyncSession, service_id: uuid.UUID, category: str | None = None
    ) -> FlashSale | None:
        """Check if a service has an active flash sale."""
        sales = await self.get_active_flash_sales(db)
        for sale in sales:
            if sale.applies_to == "all":
                return sale
            elif sale.applies_to == "category" and sale.category == category:
                return sale
            elif sale.applies_to == "services" and sale.service_ids:
                if str(service_id) in sale.service_ids:
                    return sale
        return None

    async def create_flash_sale(
        self, db: AsyncSession, name: str, discount_type: str, discount_value: int,
        starts_at: datetime, ends_at: datetime,
        applies_to: str = "all", category: str | None = None,
        service_ids: list[str] | None = None,
        description: str | None = None, banner_image_url: str | None = None,
        max_uses: int | None = None, show_on_homepage: bool = True,
        homepage_priority: int = 0, created_by: uuid.UUID | None = None
    ) -> FlashSale:
        """Create a new flash sale."""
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
            max_uses=max_uses,
            show_on_homepage=show_on_homepage,
            homepage_priority=homepage_priority,
            created_by=created_by
        )
        db.add(sale)
        await db.commit()
        await db.refresh(sale)
        return sale

    async def use_flash_sale(self, db: AsyncSession, sale_id: uuid.UUID) -> bool:
        """Record usage of a flash sale."""
        result = await db.execute(select(FlashSale).where(FlashSale.id == sale_id))
        sale = result.scalar_one_or_none()
        if sale and sale.is_available():
            sale.times_used += 1
            await db.commit()
            return True
        return False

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
            referral.first_purchase_at = datetime.utcnow()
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
                    affiliate.tier_updated_at = datetime.utcnow()
                break

    async def get_affiliate_dashboard(self, db: AsyncSession, user_id: uuid.UUID) -> dict:
        """Get affiliate dashboard data."""
        affiliate = await self.get_affiliate(db, user_id)
        if not affiliate:
            return None

        # Get recent earnings
        result = await db.execute(
            select(AffiliateEarning)
            .where(AffiliateEarning.affiliate_id == affiliate.id)
            .order_by(AffiliateEarning.created_at.desc())
            .limit(20)
        )
        recent_earnings = list(result.scalars().all())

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

        # Check if affiliate is active
        if not affiliate.is_active:
            return None

        # Check if commission already exists for this order
        existing = await db.execute(
            select(AffiliateEarning).where(AffiliateEarning.order_id == order_id)
        )
        if existing.scalar_one_or_none():
            return None  # Already processed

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
            referral.first_purchase_at = datetime.utcnow()
            affiliate.successful_referrals += 1

        referral.total_purchases += 1
        referral.total_gold_spent += order_gold

        # Check for tier upgrade
        await self._check_affiliate_tier_upgrade(db, affiliate)

        await db.commit()
        await db.refresh(earning)

        return earning

    # ==================== GIFT CARDS ====================

    async def get_gift_card_denominations(self) -> list[dict]:
        """Get available gift card denominations."""
        return GIFT_CARD_DENOMINATIONS

    async def purchase_gift_card(
        self, db: AsyncSession, purchaser_id: uuid.UUID,
        value: int, recipient_email: str | None = None,
        recipient_name: str | None = None, gift_message: str | None = None
    ) -> GiftCard:
        """Purchase a new gift card."""
        # Find matching denomination for bonus
        bonus = 0
        for denom in GIFT_CARD_DENOMINATIONS:
            if denom["value"] == value:
                bonus = denom["bonus"]
                break

        total_value = value + bonus

        gift_card = GiftCard(
            initial_value=total_value,
            current_balance=total_value,
            purchased_by_id=purchaser_id,
            purchase_price=value,
            recipient_email=recipient_email,
            recipient_name=recipient_name,
            gift_message=gift_message,
            expires_at=datetime.utcnow() + timedelta(days=365)  # 1 year expiry
        )
        db.add(gift_card)
        await db.commit()
        await db.refresh(gift_card)
        return gift_card

    async def get_gift_card_by_code(self, db: AsyncSession, code: str) -> GiftCard | None:
        """Get a gift card by its code."""
        result = await db.execute(
            select(GiftCard).where(GiftCard.code == code.upper())
        )
        return result.scalar_one_or_none()

    async def redeem_gift_card(
        self, db: AsyncSession, code: str, user_id: uuid.UUID
    ) -> tuple[GiftCard | None, str | None]:
        """Redeem a gift card to add to user's store credit."""
        gift_card = await self.get_gift_card_by_code(db, code)
        if not gift_card:
            return None, "Gift card not found"

        if not gift_card.is_active:
            return None, "This gift card has been deactivated"

        if gift_card.redeemed_by_id:
            return None, "This gift card has already been redeemed"

        if gift_card.expires_at and datetime.utcnow() > gift_card.expires_at:
            return None, "This gift card has expired"

        # Mark as redeemed
        gift_card.redeemed_by_id = user_id
        gift_card.redeemed_at = datetime.utcnow()

        # Add to user's store credit
        result = await db.execute(
            select(UserLoginStreak).where(UserLoginStreak.user_id == user_id)
        )
        streak = result.scalar_one_or_none()
        if not streak:
            streak = UserLoginStreak(user_id=user_id)
            db.add(streak)
            await db.flush()

        streak.gold_credit += gift_card.current_balance

        # Record transaction
        transaction = GiftCardTransaction(
            gift_card_id=gift_card.id,
            transaction_type="redeem",
            amount=gift_card.current_balance,
            balance_after=0,
            user_id=user_id,
            description=f"Redeemed to store credit"
        )
        db.add(transaction)
        gift_card.current_balance = 0

        await db.commit()
        await db.refresh(gift_card)
        return gift_card, None

    async def use_gift_card_for_order(
        self, db: AsyncSession, gift_card_id: uuid.UUID,
        user_id: uuid.UUID, order_id: uuid.UUID, amount: int
    ) -> tuple[int, str | None]:
        """Use gift card balance towards an order. Returns amount used."""
        result = await db.execute(
            select(GiftCard).where(GiftCard.id == gift_card_id)
        )
        gift_card = result.scalar_one_or_none()
        if not gift_card:
            return 0, "Gift card not found"

        if not gift_card.is_active:
            return 0, "This gift card is not active"

        if gift_card.current_balance <= 0:
            return 0, "This gift card has no remaining balance"

        # Calculate how much to use
        amount_to_use = min(amount, gift_card.current_balance)
        gift_card.current_balance -= amount_to_use

        # Record transaction
        transaction = GiftCardTransaction(
            gift_card_id=gift_card.id,
            transaction_type="use",
            amount=-amount_to_use,
            balance_after=gift_card.current_balance,
            user_id=user_id,
            order_id=order_id,
            description=f"Used for order"
        )
        db.add(transaction)

        await db.commit()
        return amount_to_use, None

    async def get_user_gift_cards(self, db: AsyncSession, user_id: uuid.UUID) -> list[GiftCard]:
        """Get gift cards owned or redeemed by a user."""
        result = await db.execute(
            select(GiftCard)
            .where(
                or_(
                    GiftCard.purchased_by_id == user_id,
                    GiftCard.redeemed_by_id == user_id
                )
            )
            .order_by(GiftCard.created_at.desc())
        )
        return list(result.scalars().all())

    async def get_all_gift_cards(
        self, db: AsyncSession, status_filter: str | None = None
    ) -> list[GiftCard]:
        """Get all gift cards with optional status filter (admin only)."""
        from datetime import datetime

        query = select(GiftCard).options(
            selectinload(GiftCard.purchased_by),
            selectinload(GiftCard.redeemed_by)
        )

        now = datetime.utcnow()

        if status_filter == "active":
            query = query.where(
                and_(
                    GiftCard.is_active == True,
                    GiftCard.redeemed_by_id == None,
                    or_(GiftCard.expires_at == None, GiftCard.expires_at > now)
                )
            )
        elif status_filter == "redeemed":
            query = query.where(GiftCard.redeemed_by_id != None)
        elif status_filter == "expired":
            query = query.where(
                and_(
                    GiftCard.expires_at != None,
                    GiftCard.expires_at <= now,
                    GiftCard.redeemed_by_id == None
                )
            )
        # "all" or None returns everything

        query = query.order_by(GiftCard.created_at.desc())
        result = await db.execute(query)
        return list(result.scalars().all())

    async def admin_create_gift_cards(
        self, db: AsyncSession, value: int, quantity: int = 1,
        recipient_email: str | None = None, recipient_name: str | None = None,
        gift_message: str | None = None, admin_id: uuid.UUID | None = None,
        reason: str | None = None
    ) -> list[GiftCard]:
        """Admin creates gift cards for promotions/giveaways."""
        cards = []
        for _ in range(quantity):
            gift_card = GiftCard(
                initial_value=value,
                current_balance=value,
                purchased_by_id=None,  # Admin-created, no purchaser
                purchase_price=0,  # No cost for admin-created cards
                recipient_email=recipient_email,
                recipient_name=recipient_name,
                gift_message=gift_message or f"Gift from admin: {reason or 'Promotion'}",
                expires_at=datetime.utcnow() + timedelta(days=365),
                admin_created=True,
                admin_id=admin_id,
                admin_reason=reason
            )
            db.add(gift_card)
            cards.append(gift_card)

        await db.commit()
        for card in cards:
            await db.refresh(card)
        return cards

    async def fulfill_gift_card_order(
        self, db: AsyncSession, order_id: uuid.UUID
    ) -> tuple[GiftCard | None, str | None]:
        """
        Create a gift card when a gift card order is confirmed/paid.
        Returns the created gift card or an error message.
        """
        from app.models.order import Order, OrderStatus
        from app.models.service import Service, ServiceCategory

        # Get the order
        result = await db.execute(
            select(Order)
            .options(selectinload(Order.service))
            .where(Order.id == order_id)
        )
        order = result.scalar_one_or_none()

        if not order:
            return None, "Order not found"

        # Verify it's a gift card order
        if not order.service or order.service.category != ServiceCategory.GIFT_CARD:
            return None, "Order is not for a gift card service"

        # Check if already fulfilled (gift card already created)
        existing = await db.execute(
            select(GiftCard).where(GiftCard.order_id == order_id)
        )
        if existing.scalar_one_or_none():
            return None, "Gift card already created for this order"

        # Get gift card value from order options or service price
        value = order.total_gold
        if order.selected_options and "value" in order.selected_options:
            value = order.selected_options["value"]

        # Find bonus for this denomination
        bonus = 0
        for denom in GIFT_CARD_DENOMINATIONS:
            if denom["value"] == value:
                bonus = denom["bonus"]
                break

        total_value = value + bonus

        # Get recipient info from order options
        recipient_email = None
        recipient_name = None
        gift_message = None
        if order.selected_options:
            recipient_email = order.selected_options.get("recipient_email")
            recipient_name = order.selected_options.get("recipient_name")
            gift_message = order.selected_options.get("gift_message")

        # Create the gift card
        gift_card = GiftCard(
            initial_value=total_value,
            current_balance=total_value,
            purchased_by_id=order.customer_id,
            purchase_price=value,
            order_id=order_id,
            recipient_email=recipient_email,
            recipient_name=recipient_name,
            gift_message=gift_message,
            expires_at=datetime.utcnow() + timedelta(days=365)
        )
        db.add(gift_card)

        # Auto-complete the order
        order.status = OrderStatus.COMPLETED
        order.completed_at = datetime.utcnow()

        await db.commit()
        await db.refresh(gift_card)
        return gift_card, None

    # ==================== SEASONAL EVENTS ====================

    async def get_active_events(self, db: AsyncSession) -> list[SeasonalEvent]:
        """Get currently active seasonal events."""
        now = datetime.utcnow()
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
        """Apply the reward to the user."""
        # Get or create user streak for credits
        result = await db.execute(
            select(UserLoginStreak).where(UserLoginStreak.user_id == user_id)
        )
        streak = result.scalar_one_or_none()
        if not streak:
            streak = UserLoginStreak(user_id=user_id)
            db.add(streak)
            await db.flush()

        if reward.reward_type == "gold_credit":
            streak.gold_credit += reward.reward_value
        elif reward.reward_type == "spin_token":
            streak.spin_tokens += reward.reward_value
        elif reward.reward_type == "discount":
            # Create a discount
            discount = UserDiscounts(
                user_id=user_id,
                discount_type="percentage",
                discount_value=reward.reward_value,
                source=f"event:{reward.event.name}",
                expires_at=reward.event.ends_at
            )
            db.add(discount)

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
