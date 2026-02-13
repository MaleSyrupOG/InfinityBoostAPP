"""Marketing router for bundles, flash sales, affiliates, and seasonal events."""
from datetime import datetime
from typing import Optional
import uuid
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.marketing import Affiliate
from app.services.auth import get_current_user, get_admin_user
from app.services.marketing_service import marketing_service
from app.models.user import User
from app.models.marketing import AFFILIATE_TIERS

router = APIRouter(prefix="/marketing", tags=["Marketing"])


# ==================== SCHEMAS ====================

# Bundle schemas
class BundleItemCreate(BaseModel):
    service_id: str
    quantity: int = 1
    preset_options: Optional[dict] = None


class BundleCreate(BaseModel):
    name: str = Field(..., max_length=200)
    description: str = Field(..., max_length=2000)
    discount_type: str = Field(..., pattern="^(percentage|flat)$")
    discount_value: int = Field(..., ge=0)
    service_items: list[BundleItemCreate]
    price_eu: int = Field(0, ge=0)
    price_us: int = Field(0, ge=0)
    price_kr: int = Field(0, ge=0)
    price_tw: int = Field(0, ge=0)
    image_url: Optional[str] = Field(None, max_length=500)
    starts_at: Optional[datetime] = None
    ends_at: Optional[datetime] = None
    max_purchases: Optional[int] = Field(None, ge=0)
    game_id: Optional[str] = Field(None, max_length=100)


class BundleUpdate(BaseModel):
    name: Optional[str] = Field(None, max_length=200)
    description: Optional[str] = Field(None, max_length=2000)
    discount_type: Optional[str] = Field(None, pattern="^(percentage|flat)$")
    discount_value: Optional[int] = Field(None, ge=0)
    service_items: Optional[list[BundleItemCreate]] = None
    price_eu: Optional[int] = Field(None, ge=0)
    price_us: Optional[int] = Field(None, ge=0)
    price_kr: Optional[int] = Field(None, ge=0)
    price_tw: Optional[int] = Field(None, ge=0)
    image_url: Optional[str] = Field(None, max_length=500)
    is_active: Optional[bool] = None
    starts_at: Optional[datetime] = None
    ends_at: Optional[datetime] = None
    max_purchases: Optional[int] = Field(None, ge=0)
    game_id: Optional[str] = Field(None, max_length=100)


class BundleItemResponse(BaseModel):
    id: str
    service_id: str
    service_name: str
    quantity: int
    preset_options: Optional[dict] = None


class BundleResponse(BaseModel):
    id: str
    name: str
    description: str
    image_url: Optional[str]
    discount_type: str
    discount_value: int
    price_eu: int
    price_us: int
    price_kr: int
    price_tw: int
    is_active: bool
    starts_at: Optional[datetime]
    ends_at: Optional[datetime]
    max_purchases: Optional[int]
    times_purchased: int
    items: list[BundleItemResponse]
    is_available: bool
    game_id: Optional[str]


# Flash Sale schemas
class FlashSaleCreate(BaseModel):
    name: str = Field(..., max_length=200)
    description: Optional[str] = Field(None, max_length=2000)
    banner_image_url: Optional[str] = Field(None, max_length=500)
    discount_type: str = Field(..., pattern="^(percentage|flat)$")
    discount_value: int = Field(..., ge=0)
    applies_to: str = Field(default="all", pattern="^(all|category|services)$")
    category: Optional[str] = Field(None, max_length=100)
    service_ids: Optional[list[str]] = None
    starts_at: datetime
    ends_at: datetime
    max_uses: Optional[int] = Field(None, ge=0)
    show_on_homepage: bool = True
    homepage_priority: int = Field(0, ge=0)


class FlashSaleResponse(BaseModel):
    id: str
    name: str
    description: Optional[str]
    banner_image_url: Optional[str]
    discount_type: str
    discount_value: int
    applies_to: str
    category: Optional[str]
    service_ids: Optional[list[str]]
    starts_at: datetime
    ends_at: datetime
    is_active: bool
    max_uses: Optional[int]
    times_used: int
    show_on_homepage: bool
    homepage_priority: int
    time_remaining_seconds: int
    is_available: bool


# Affiliate schemas
class AffiliateCreate(BaseModel):
    website_url: Optional[str] = None
    social_media: Optional[dict] = None


class AffiliateResponse(BaseModel):
    id: str
    user_id: str
    referral_code: str
    custom_code: Optional[str]
    tier: str
    tier_info: dict
    total_referrals: int
    successful_referrals: int
    total_gold_generated: int
    total_earnings: int
    available_balance: int
    lifetime_payouts: int
    is_active: bool
    is_verified: bool
    referral_link: str


class SetCustomCodeRequest(BaseModel):
    code: str = Field(..., min_length=3, max_length=20, pattern="^[A-Za-z0-9]+$")


class TrackReferralRequest(BaseModel):
    code: str = Field(..., max_length=20)
    source: Optional[str] = Field(None, max_length=100)


# Seasonal Event schemas
class EventCreate(BaseModel):
    name: str = Field(..., max_length=200)
    description: str = Field(..., max_length=2000)
    theme: str = Field(..., max_length=100)
    banner_image_url: Optional[str] = Field(None, max_length=500)
    theme_colors: Optional[dict] = None
    starts_at: datetime
    ends_at: datetime
    global_discount_type: Optional[str] = Field(None, max_length=20)
    global_discount_value: Optional[int] = Field(None, ge=0)


class EventRewardCreate(BaseModel):
    name: str = Field(..., max_length=200)
    description: str = Field(..., max_length=2000)
    icon: Optional[str] = Field(None, max_length=100)
    trigger_type: str = Field(..., max_length=50)
    trigger_value: Optional[int] = Field(None, ge=0)
    reward_type: str = Field(..., max_length=50)
    reward_value: int = Field(..., ge=0)
    max_claims: Optional[int] = Field(None, ge=0)
    total_max_claims: Optional[int] = Field(None, ge=0)


class EventRewardResponse(BaseModel):
    id: str
    name: str
    description: str
    icon: Optional[str]
    trigger_type: str
    trigger_value: Optional[int]
    reward_type: str
    reward_value: int
    times_claimed: int


class SeasonalEventResponse(BaseModel):
    id: str
    name: str
    description: str
    theme: str
    banner_image_url: Optional[str]
    theme_colors: Optional[dict]
    starts_at: datetime
    ends_at: datetime
    global_discount_type: Optional[str]
    global_discount_value: Optional[int]
    is_active: bool
    is_running: bool
    time_remaining_seconds: int
    rewards: list[EventRewardResponse]


# ==================== BUNDLE ENDPOINTS ====================

@router.get("/bundles", response_model=dict)
async def get_bundles(
    region: str = Query(default="eu"),
    game_id: Optional[str] = Query(default=None),
    db: AsyncSession = Depends(get_db)
):
    """Get all active bundles, optionally filtered by game."""
    bundles = await marketing_service.get_active_bundles(db, region)
    if game_id:
        bundles = [b for b in bundles if str(b.game_id) == game_id]
    return {
        "bundles": [
            {
                "id": str(b.id),
                "name": b.name,
                "description": b.description,
                "image_url": b.image_url,
                "discount_type": b.discount_type,
                "discount_value": b.discount_value,
                "price": b.get_price(region),
                "price_eu": b.price_eu,
                "price_us": b.price_us,
                "is_active": b.is_active,
                "starts_at": b.starts_at,
                "ends_at": b.ends_at,
                "max_purchases": b.max_purchases,
                "times_purchased": b.times_purchased,
                "is_available": b.is_available(),
                "game_id": str(b.game_id) if b.game_id else None,
                "items": [
                    {
                        "id": str(item.id),
                        "service_id": str(item.service_id),
                        "service_name": item.service.name if item.service else "Unknown",
                        "quantity": item.quantity,
                        "preset_options": item.preset_options
                    }
                    for item in b.items
                ]
            }
            for b in bundles
        ]
    }


@router.get("/bundles/all", response_model=dict)
async def get_all_bundles(
    game_id: Optional[str] = Query(default=None),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_admin_user)
):
    """Get all bundles including inactive (admin only), optionally filtered by game."""
    bundles = await marketing_service.get_all_bundles(db)
    if game_id:
        bundles = [b for b in bundles if str(b.game_id) == game_id]
    return {
        "bundles": [
            {
                "id": str(b.id),
                "name": b.name,
                "description": b.description,
                "image_url": b.image_url,
                "discount_type": b.discount_type,
                "discount_value": b.discount_value,
                "price_eu": b.price_eu,
                "price_us": b.price_us,
                "price_kr": b.price_kr,
                "price_tw": b.price_tw,
                "is_active": b.is_active,
                "starts_at": b.starts_at,
                "ends_at": b.ends_at,
                "max_purchases": b.max_purchases,
                "times_purchased": b.times_purchased,
                "items": [
                    {
                        "id": str(item.id),
                        "service_id": str(item.service_id),
                        "service_name": item.service.name if item.service else "Unknown",
                        "quantity": item.quantity,
                        "preset_options": item.preset_options
                    }
                    for item in b.items
                ],
                "is_available": b.is_available(),
                "game_id": str(b.game_id) if b.game_id else None,
                "created_at": b.created_at.isoformat() if b.created_at else None
            }
            for b in bundles
        ]
    }


@router.get("/bundles/{bundle_id}")
async def get_bundle(
    bundle_id: str,
    region: str = Query(default="eu"),
    db: AsyncSession = Depends(get_db)
):
    """Get a specific bundle."""
    bundle = await marketing_service.get_bundle_by_id(db, uuid.UUID(bundle_id))
    if not bundle:
        raise HTTPException(status_code=404, detail="Bundle not found")

    return {
        "id": str(bundle.id),
        "name": bundle.name,
        "description": bundle.description,
        "image_url": bundle.image_url,
        "discount_type": bundle.discount_type,
        "discount_value": bundle.discount_value,
        "price": bundle.get_price(region),
        "is_available": bundle.is_available(),
        "game_id": str(bundle.game_id) if bundle.game_id else None,
        "items": [
            {
                "id": str(item.id),
                "service_id": str(item.service_id),
                "service_name": item.service.name if item.service else "Unknown",
                "service_description": item.service.description if item.service else "",
                "quantity": item.quantity,
                "preset_options": item.preset_options
            }
            for item in bundle.items
        ]
    }


@router.post("/bundles", response_model=dict)
async def create_bundle(
    data: BundleCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_admin_user)
):
    """Create a new bundle (admin only)."""
    bundle = await marketing_service.create_bundle(
        db=db,
        name=data.name,
        description=data.description,
        discount_type=data.discount_type,
        discount_value=data.discount_value,
        service_items=[item.model_dump() for item in data.service_items],
        region_prices={
            "eu": data.price_eu,
            "us": data.price_us,
            "kr": data.price_kr,
            "tw": data.price_tw
        },
        image_url=data.image_url,
        starts_at=data.starts_at,
        ends_at=data.ends_at,
        max_purchases=data.max_purchases,
        game_id=uuid.UUID(data.game_id) if data.game_id else None
    )
    return {"id": str(bundle.id), "message": "Bundle created successfully"}


@router.put("/bundles/{bundle_id}", response_model=dict)
async def update_bundle(
    bundle_id: str,
    data: BundleUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_admin_user)
):
    """Update an existing bundle (admin only)."""
    region_prices = {}
    if data.price_eu is not None:
        region_prices["eu"] = data.price_eu
    if data.price_us is not None:
        region_prices["us"] = data.price_us
    if data.price_kr is not None:
        region_prices["kr"] = data.price_kr
    if data.price_tw is not None:
        region_prices["tw"] = data.price_tw

    game_id_value = data.game_id if data.game_id is not None else "UNSET"
    bundle = await marketing_service.update_bundle(
        db=db,
        bundle_id=uuid.UUID(bundle_id),
        name=data.name,
        description=data.description,
        discount_type=data.discount_type,
        discount_value=data.discount_value,
        service_items=[item.model_dump() for item in data.service_items] if data.service_items else None,
        region_prices=region_prices if region_prices else None,
        image_url=data.image_url,
        is_active=data.is_active,
        starts_at=data.starts_at,
        ends_at=data.ends_at,
        max_purchases=data.max_purchases,
        game_id=game_id_value
    )
    if not bundle:
        raise HTTPException(status_code=404, detail="Bundle not found")
    return {"message": "Bundle updated successfully"}


@router.delete("/bundles/{bundle_id}", response_model=dict)
async def delete_bundle(
    bundle_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_admin_user)
):
    """Delete a bundle (admin only)."""
    success = await marketing_service.delete_bundle(db, uuid.UUID(bundle_id))
    if not success:
        raise HTTPException(status_code=404, detail="Bundle not found")
    return {"message": "Bundle deleted successfully"}


# ==================== FLASH SALE ENDPOINTS ====================

@router.get("/flash-sales", response_model=dict)
async def get_flash_sales(
    homepage_only: bool = Query(default=False),
    db: AsyncSession = Depends(get_db)
):
    """Get active flash sales."""
    if homepage_only:
        sales = await marketing_service.get_homepage_flash_sales(db)
    else:
        sales = await marketing_service.get_active_flash_sales(db)

    return {
        "flash_sales": [
            {
                "id": str(s.id),
                "name": s.name,
                "description": s.description,
                "banner_image_url": s.banner_image_url,
                "discount_type": s.discount_type,
                "discount_value": s.discount_value,
                "applies_to": s.applies_to,
                "category": s.category,
                "service_ids": s.service_ids,
                "starts_at": s.starts_at,
                "ends_at": s.ends_at,
                "is_active": s.is_active,
                "times_used": s.times_used,
                "time_remaining_seconds": s.time_remaining_seconds(),
                "is_available": s.is_available()
            }
            for s in sales
        ]
    }


@router.get("/flash-sales/for-service/{service_id}")
async def get_flash_sale_for_service(
    service_id: str,
    category: Optional[str] = None,
    db: AsyncSession = Depends(get_db)
):
    """Check if a service has an active flash sale discount."""
    sale = await marketing_service.get_flash_sale_for_service(
        db, uuid.UUID(service_id), category
    )
    if not sale:
        return {"has_sale": False, "sale": None}

    return {
        "has_sale": True,
        "sale": {
            "id": str(sale.id),
            "name": sale.name,
            "discount_type": sale.discount_type,
            "discount_value": sale.discount_value,
            "ends_at": sale.ends_at,
            "time_remaining_seconds": sale.time_remaining_seconds()
        }
    }


@router.post("/flash-sales", response_model=dict)
async def create_flash_sale(
    data: FlashSaleCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_admin_user)
):
    """Create a new flash sale (admin only)."""
    sale = await marketing_service.create_flash_sale(
        db=db,
        name=data.name,
        description=data.description,
        banner_image_url=data.banner_image_url,
        discount_type=data.discount_type,
        discount_value=data.discount_value,
        applies_to=data.applies_to,
        category=data.category,
        service_ids=data.service_ids,
        starts_at=data.starts_at,
        ends_at=data.ends_at,
        max_uses=data.max_uses,
        show_on_homepage=data.show_on_homepage,
        homepage_priority=data.homepage_priority,
        created_by=current_user.id
    )
    return {"id": str(sale.id), "message": "Flash sale created successfully"}


# ==================== AFFILIATE ENDPOINTS ====================

@router.get("/affiliate/tiers")
async def get_affiliate_tiers():
    """Get all affiliate tier information."""
    return {
        "tiers": [
            {
                "tier": tier.value,
                **info
            }
            for tier, info in AFFILIATE_TIERS.items()
        ]
    }


@router.get("/affiliate/me")
async def get_my_affiliate(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Get current user's affiliate profile."""
    dashboard = await marketing_service.get_affiliate_dashboard(db, current_user.id)
    if not dashboard:
        return {"enrolled": False}

    affiliate = dashboard["affiliate"]
    return {
        "enrolled": True,
        "affiliate": {
            "id": str(affiliate.id),
            "referral_code": affiliate.referral_code,
            "custom_code": affiliate.custom_code,
            "active_code": affiliate.get_active_code(),
            "tier": affiliate.tier.value,
            "tier_info": dashboard["tier_info"],
            "next_tier": dashboard["next_tier"],
            "total_referrals": affiliate.total_referrals,
            "successful_referrals": affiliate.successful_referrals,
            "total_gold_generated": affiliate.total_gold_generated,
            "total_earnings": affiliate.total_earnings,
            "available_balance": affiliate.available_balance,
            "lifetime_payouts": affiliate.lifetime_payouts,
            "is_active": affiliate.is_active,
            "is_verified": affiliate.is_verified,
            "referral_link": dashboard["referral_link"]
        },
        "recent_earnings": [
            {
                "id": str(e.id),
                "order_gold": e.order_gold,
                "commission_rate": e.commission_rate,
                "commission_gold": e.commission_gold,
                "status": e.status,
                "created_at": e.created_at
            }
            for e in dashboard["recent_earnings"]
        ]
    }


@router.get("/affiliate/balance")
async def get_affiliate_balance(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Quick endpoint to get current user's affiliate balance for checkout."""
    result = await db.execute(
        select(Affiliate).where(Affiliate.user_id == current_user.id)
    )
    affiliate = result.scalar_one_or_none()

    if not affiliate:
        return {"has_balance": False, "balance": 0}

    return {
        "has_balance": affiliate.available_balance > 0,
        "balance": affiliate.available_balance
    }


@router.post("/affiliate/enroll")
async def enroll_as_affiliate(
    data: AffiliateCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Enroll as an affiliate."""
    existing = await marketing_service.get_affiliate(db, current_user.id)
    if existing:
        raise HTTPException(status_code=400, detail="Already enrolled as affiliate")

    affiliate = await marketing_service.create_affiliate(
        db=db,
        user_id=current_user.id,
        website_url=data.website_url,
        social_media=data.social_media
    )
    return {
        "id": str(affiliate.id),
        "referral_code": affiliate.referral_code,
        "message": "Successfully enrolled as affiliate"
    }


@router.post("/affiliate/custom-code")
async def set_affiliate_custom_code(
    data: SetCustomCodeRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Set a custom referral code."""
    success = await marketing_service.set_custom_code(db, current_user.id, data.code)
    if not success:
        raise HTTPException(
            status_code=400,
            detail="Code is already taken or you are not enrolled as an affiliate"
        )
    return {"message": "Custom code set successfully", "code": data.code.upper()}


@router.post("/affiliate/track-referral")
async def track_referral(
    data: TrackReferralRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Track a referral when a user signs up with a code."""
    referral = await marketing_service.track_referral(
        db=db,
        affiliate_code=data.code,
        referred_user_id=current_user.id,
        source=data.source
    )
    if not referral:
        raise HTTPException(status_code=400, detail="Invalid referral code or already referred")
    return {"message": "Referral tracked successfully"}


# ==================== SEASONAL EVENT ENDPOINTS ====================

@router.get("/events", response_model=dict)
async def get_active_events(
    db: AsyncSession = Depends(get_db)
):
    """Get currently active seasonal events."""
    events = await marketing_service.get_active_events(db)
    return {
        "events": [
            {
                "id": str(e.id),
                "name": e.name,
                "description": e.description,
                "theme": e.theme,
                "banner_image_url": e.banner_image_url,
                "theme_colors": e.theme_colors,
                "starts_at": e.starts_at,
                "ends_at": e.ends_at,
                "global_discount_type": e.global_discount_type,
                "global_discount_value": e.global_discount_value,
                "is_running": e.is_running(),
                "time_remaining_seconds": e.time_remaining_seconds(),
                "special_services": [
                    {
                        "id": str(ss.id),
                        "service_id": str(ss.service_id),
                        "service_name": ss.service.name if ss.service else "Unknown",
                        "special_discount": ss.special_discount
                    }
                    for ss in e.special_services
                ],
                "rewards": [
                    {
                        "id": str(r.id),
                        "name": r.name,
                        "description": r.description,
                        "icon": r.icon,
                        "trigger_type": r.trigger_type,
                        "trigger_value": r.trigger_value,
                        "reward_type": r.reward_type,
                        "reward_value": r.reward_value,
                        "times_claimed": r.times_claimed
                    }
                    for r in e.rewards
                ]
            }
            for e in events
        ]
    }


@router.get("/events/{event_id}")
async def get_event(
    event_id: str,
    db: AsyncSession = Depends(get_db)
):
    """Get a specific seasonal event."""
    event = await marketing_service.get_event_by_id(db, uuid.UUID(event_id))
    if not event:
        raise HTTPException(status_code=404, detail="Event not found")

    return {
        "id": str(event.id),
        "name": event.name,
        "description": event.description,
        "theme": event.theme,
        "banner_image_url": event.banner_image_url,
        "theme_colors": event.theme_colors,
        "starts_at": event.starts_at,
        "ends_at": event.ends_at,
        "global_discount_type": event.global_discount_type,
        "global_discount_value": event.global_discount_value,
        "is_running": event.is_running(),
        "time_remaining_seconds": event.time_remaining_seconds(),
        "special_services": [
            {
                "id": str(ss.id),
                "service_id": str(ss.service_id),
                "service_name": ss.service.name if ss.service else "Unknown",
                "special_discount": ss.special_discount
            }
            for ss in event.special_services
        ],
        "rewards": [
            {
                "id": str(r.id),
                "name": r.name,
                "description": r.description,
                "icon": r.icon,
                "trigger_type": r.trigger_type,
                "trigger_value": r.trigger_value,
                "reward_type": r.reward_type,
                "reward_value": r.reward_value,
                "times_claimed": r.times_claimed
            }
            for r in event.rewards
        ]
    }


@router.post("/events")
async def create_event(
    data: EventCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_admin_user)
):
    """Create a new seasonal event (admin only)."""
    event = await marketing_service.create_seasonal_event(
        db=db,
        name=data.name,
        description=data.description,
        theme=data.theme,
        starts_at=data.starts_at,
        ends_at=data.ends_at,
        banner_image_url=data.banner_image_url,
        theme_colors=data.theme_colors,
        global_discount_type=data.global_discount_type,
        global_discount_value=data.global_discount_value,
        created_by=current_user.id
    )
    return {"id": str(event.id), "message": "Event created successfully"}


@router.post("/events/{event_id}/rewards")
async def add_event_reward(
    event_id: str,
    data: EventRewardCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_admin_user)
):
    """Add a reward to an event (admin only)."""
    reward = await marketing_service.add_event_reward(
        db=db,
        event_id=uuid.UUID(event_id),
        name=data.name,
        description=data.description,
        icon=data.icon,
        trigger_type=data.trigger_type,
        trigger_value=data.trigger_value,
        reward_type=data.reward_type,
        reward_value=data.reward_value,
        max_claims=data.max_claims,
        total_max_claims=data.total_max_claims
    )
    return {"id": str(reward.id), "message": "Reward added successfully"}


@router.post("/events/rewards/{reward_id}/claim")
async def claim_event_reward(
    reward_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Claim an event reward."""
    claim, error = await marketing_service.claim_event_reward(
        db=db,
        reward_id=uuid.UUID(reward_id),
        user_id=current_user.id
    )
    if error:
        raise HTTPException(status_code=400, detail=error)

    return {"message": "Reward claimed successfully"}
