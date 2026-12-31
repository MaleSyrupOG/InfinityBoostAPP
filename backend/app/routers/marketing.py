"""Marketing router for bundles, flash sales, affiliates, and seasonal events."""
import logging
from datetime import date, datetime
from typing import Annotated, Optional
import uuid
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile, File
from pydantic import AfterValidator, BaseModel, Field, model_validator
from sqlalchemy import select, and_, or_
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.marketing import Affiliate, Bundle, FlashSale
from app.upload_validation import validate_image_upload
from app.models.audit import AuditLog, AuditAction
from app.models.game import Game
from app.models.order import Order
from app.models.service import Service
from app.services.auth import get_current_user, get_admin_user
from app.permissions import require_permission, MANAGE_CATALOG
from app.services.marketing_service import marketing_service
from app.services.order_service import team_for
from app.services.raid_prices import refuse_raids
from app.services.referral_service import track_code
from app.models.user import User
from app.models.marketing import AFFILIATE_TIERS
from app.validation import MAX_NUMBER, SmallDict, SmallTexts, UtcDateTime

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/marketing", tags=["Marketing"])


# ==================== SCHEMAS ====================

# Bundle schemas
# 0 or none: without a limit, as the form says.
PurchaseLimit = Annotated[Optional[int], Field(ge=0, le=MAX_NUMBER), AfterValidator(lambda limit: limit or None)]


class BundleItemCreate(BaseModel):
    service_id: uuid.UUID
    quantity: int = Field(1, ge=1, le=MAX_NUMBER)
    preset_options: Optional[SmallDict] = None


def _refuse_empty(items: list[BundleItemCreate]) -> list[BundleItemCreate]:
    if not items:
        raise ValueError("A bundle needs at least one service")
    return items


# What a bundle has inside: never nothing, when it is created and when it is changed.
BundleItems = Annotated[list[BundleItemCreate], Field(max_length=100), AfterValidator(_refuse_empty)]


class BundleCreate(BaseModel):
    name: str = Field(..., max_length=100)
    description: str = Field(..., max_length=2000)
    discount_type: str = Field(..., pattern="^(percentage|flat)$")
    discount_value: int = Field(..., ge=0, le=MAX_NUMBER)
    service_items: BundleItems
    price_eu: int = Field(0, ge=0, le=MAX_NUMBER)
    price_us: int = Field(0, ge=0, le=MAX_NUMBER)
    price_kr: int = Field(0, ge=0, le=MAX_NUMBER)
    price_tw: int = Field(0, ge=0, le=MAX_NUMBER)
    image_url: Optional[str] = Field(None, max_length=500)
    starts_at: Optional[UtcDateTime] = None
    ends_at: Optional[UtcDateTime] = None
    max_purchases: PurchaseLimit = None
    game_id: Optional[uuid.UUID] = None


class BundleUpdate(BaseModel):
    """What is not sent stays as it was. A date, a limit or a game that is sent empty is taken off."""
    name: Optional[str] = Field(None, max_length=100)
    description: Optional[str] = Field(None, max_length=2000)
    discount_type: Optional[str] = Field(None, pattern="^(percentage|flat)$")
    discount_value: Optional[int] = Field(None, ge=0, le=MAX_NUMBER)
    service_items: Optional[BundleItems] = None
    price_eu: Optional[int] = Field(None, ge=0, le=MAX_NUMBER)
    price_us: Optional[int] = Field(None, ge=0, le=MAX_NUMBER)
    price_kr: Optional[int] = Field(None, ge=0, le=MAX_NUMBER)
    price_tw: Optional[int] = Field(None, ge=0, le=MAX_NUMBER)
    image_url: Optional[str] = Field(None, max_length=500)
    is_active: Optional[bool] = None
    starts_at: Optional[UtcDateTime] = None
    ends_at: Optional[UtcDateTime] = None
    max_purchases: PurchaseLimit = None
    game_id: Optional[uuid.UUID] = None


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
def _check_sale(starts_at: datetime, ends_at: datetime, discount_type: str, discount_value: int) -> None:
    if ends_at <= starts_at:
        raise ValueError("The sale must end after it starts")
    if discount_type == "percentage" and discount_value > 100:
        raise ValueError("Percentage discount cannot exceed 100")


class FlashSaleCreate(BaseModel):
    name: str = Field(..., max_length=100)
    description: Optional[str] = Field(None, max_length=2000)
    banner_image_url: Optional[str] = Field(None, max_length=500)
    discount_type: str = Field(..., pattern="^(percentage|flat)$")
    discount_value: int = Field(..., ge=1, le=MAX_NUMBER)
    applies_to: str = Field(default="all", pattern="^(all|category|services)$")
    category: Optional[str] = Field(None, max_length=50)
    service_ids: Optional[SmallTexts] = None
    starts_at: UtcDateTime
    ends_at: UtcDateTime
    max_uses: Optional[int] = Field(None, ge=0, le=MAX_NUMBER)  # 0 or none: without a limit
    show_on_homepage: bool = True
    homepage_priority: int = Field(0, ge=0, le=MAX_NUMBER)

    @model_validator(mode="after")
    def validate_sale(self):
        _check_sale(self.starts_at, self.ends_at, self.discount_type, self.discount_value)
        return self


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


class FlashSaleUpdate(BaseModel):
    """What is not sent stays as it was. A description or a banner that is sent empty is taken off."""
    name: Optional[str] = Field(None, max_length=100)
    description: Optional[str] = Field(None, max_length=2000)
    banner_image_url: Optional[str] = Field(None, max_length=500)
    discount_type: Optional[str] = Field(None, pattern="^(percentage|flat)$")
    discount_value: Optional[int] = Field(None, ge=1, le=MAX_NUMBER)
    applies_to: Optional[str] = Field(None, pattern="^(all|category|services)$")
    category: Optional[str] = Field(None, max_length=50)
    service_ids: Optional[SmallTexts] = None
    starts_at: Optional[UtcDateTime] = None
    ends_at: Optional[UtcDateTime] = None
    is_active: Optional[bool] = None
    max_uses: Optional[int] = Field(None, ge=0, le=MAX_NUMBER)  # 0: without a limit. None: as it was
    show_on_homepage: Optional[bool] = None
    homepage_priority: Optional[int] = Field(None, ge=0, le=MAX_NUMBER)


# Affiliate schemas
class AffiliateCreate(BaseModel):
    website_url: Optional[str] = Field(None, max_length=500)
    social_media: Optional[SmallDict] = None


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
    name: str = Field(..., max_length=100)
    description: str = Field(..., max_length=2000)
    theme: str = Field(..., max_length=50)
    banner_image_url: Optional[str] = Field(None, max_length=500)
    theme_colors: Optional[SmallDict] = None
    starts_at: UtcDateTime
    ends_at: UtcDateTime
    global_discount_type: Optional[str] = Field(None, max_length=20)
    global_discount_value: Optional[int] = Field(None, ge=0, le=MAX_NUMBER)


class EventRewardCreate(BaseModel):
    name: str = Field(..., max_length=100)
    description: str = Field(..., max_length=2000)
    icon: Optional[str] = Field(None, max_length=10)
    trigger_type: str = Field(..., max_length=50)
    trigger_value: Optional[int] = Field(None, ge=0, le=MAX_NUMBER)
    reward_type: str = Field(..., max_length=50)
    reward_value: int = Field(..., ge=0, le=MAX_NUMBER)
    max_claims: Optional[int] = Field(None, ge=0, le=MAX_NUMBER)
    total_max_claims: Optional[int] = Field(None, ge=0, le=MAX_NUMBER)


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


# ==================== BUNDLE HELPERS ====================


def _bundle_id(bundle_id: str) -> uuid.UUID:
    """What is no id is of no bundle: whoever has an address that was written badly reads the same as with one of a bundle that is gone."""
    try:
        return uuid.UUID(bundle_id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Bundle not found") from None


BundleId = Annotated[uuid.UUID, Depends(_bundle_id)]


async def _refuse_what_it_cannot_have(db: AsyncSession, data: BundleCreate | BundleUpdate) -> None:
    """Somebody can delete a service or the game of a bundle while its form is open. A raid is not sold in a bundle."""
    services = {item.service_id for item in data.service_items or ()}
    found = (await db.scalars(select(Service).where(Service.id.in_(services)))).all()
    if len(found) < len(services):
        raise HTTPException(400, "A service of this bundle no longer exists. Load the page again to see the ones that do")
    refuse_raids(*found)
    if data.game_id and not await db.get(Game, data.game_id):
        raise HTTPException(400, "The game of this bundle no longer exists. Load the page again to see the ones that do")


async def _check_bundle_price_vs_services(
    db: AsyncSession,
    service_items: list[dict[str, str | int]],
    bundle_prices: dict[str, int],
) -> dict | None:
    """Compare bundle prices against sum of component service prices.

    Args:
        service_items: List of dicts with 'service_id' and 'quantity' keys.
        bundle_prices: Dict with region keys ('eu','us','kr','tw') and gold values.

    Returns a warning dict if bundle price >= sum for all regions, else None.
    """
    if not service_items:
        return None

    unique_ids = list({uuid.UUID(str(item["service_id"])) for item in service_items})
    result = await db.execute(
        select(Service).where(Service.id.in_(unique_ids))
    )
    services_by_id = {str(s.id): s for s in result.scalars().all()}

    if not services_by_id:
        return None

    # Build quantity map: service_id -> total quantity
    qty_map: dict[str, int] = {}
    for item in service_items:
        sid = str(item["service_id"])
        qty_map[sid] = qty_map.get(sid, 0) + int(item.get("quantity", 1))

    regions = ["eu", "us", "kr", "tw"]
    warnings = []
    has_valid_discount = False

    for region in regions:
        bundle_price = bundle_prices.get(region, 0)
        if bundle_price <= 0:
            continue
        service_sum = sum(
            getattr(services_by_id[sid], f"price_{region}", 0) * qty
            for sid, qty in qty_map.items()
            if sid in services_by_id
        )
        if service_sum <= 0:
            continue
        if bundle_price < service_sum:
            has_valid_discount = True
        else:
            warnings.append({
                "region": region,
                "bundle_price": bundle_price,
                "service_sum": service_sum,
                "savings_pct": round((1 - bundle_price / service_sum) * 100),
            })

    if not has_valid_discount and warnings:
        return {
            "message": "Bundle price is not less than sum of individual service prices for any region with prices set",
            "regions": warnings,
        }
    return None


# ==================== BUNDLE ENDPOINTS ====================

def _team_of(bundle: Bundle) -> dict:
    """The team that its order will have: one for all the services, the largest of them."""
    team = team_for(*(item.service for item in bundle.sorted_items))
    return {"required_boosters": team.boosters, "role_template": team.roles}


def _regular_price(bundle: Bundle, region: str) -> int | None:
    """What its services cost there one by one. None if it is not known, because one of them is not sold there or comes with options, which
    have a price of their own, or if the bundle saves nothing."""
    prices = [item.service.get_price(region) * item.quantity for item in bundle.sorted_items if item.service and not item.preset_options]
    if len(prices) < len(bundle.items) or not all(prices):
        return None
    return total if (total := sum(prices)) > bundle.get_price(region) > 0 else None


@router.get("/bundles", response_model=dict)
async def get_bundles(
    region: str = Query(default="eu"),
    game_id: Optional[str] = Query(default=None),
    db: AsyncSession = Depends(get_db)
):
    """Get all active bundles, optionally filtered by game. One without a game is for sale too, so every game lists it."""
    bundles = await marketing_service.get_active_bundles(db, region)
    if game_id:
        bundles = [b for b in bundles if b.game_id is None or str(b.game_id) == game_id]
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
                "regular_price": _regular_price(b, region),
                "price_eu": b.price_eu,
                "price_us": b.price_us,
                "price_kr": b.price_kr,
                "price_tw": b.price_tw,
                "is_active": b.is_active,
                "starts_at": b.starts_at,
                "ends_at": b.ends_at,
                "max_purchases": b.max_purchases,
                "times_purchased": b.times_purchased,
                "is_available": True,  # only these are listed
                **_team_of(b),
                "game_id": str(b.game_id) if b.game_id else None,
                "items": [
                    {
                        "id": str(item.id),
                        "service_id": str(item.service_id),
                        "service_name": item.service.name if item.service else "Unknown",
                        "quantity": item.quantity,
                        "preset_options": item.preset_options
                    }
                    for item in b.sorted_items
                ]
            }
            for b in bundles
        ]
    }


@router.get("/bundles/all", response_model=dict)
async def get_all_bundles(
    game_id: Optional[str] = Query(default=None),
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_CATALOG)
):
    """Get all bundles including inactive (admin only), optionally filtered by game."""
    bundles = await marketing_service.get_all_bundles(db)
    if game_id:
        bundles = [b for b in bundles if str(b.game_id) == game_id]
    for_sale = await marketing_service.bundles_for_sale(db, bundles)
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
                    for item in b.sorted_items
                ],
                "is_available": b.id in for_sale,
                **_team_of(b),
                "game_id": str(b.game_id) if b.game_id else None,
                "created_at": b.created_at.isoformat() if b.created_at else None
            }
            for b in bundles
        ]
    }


@router.get("/bundles/{bundle_id}")
async def get_bundle(
    bundle_id: BundleId,
    region: str = Query(default="eu"),
    db: AsyncSession = Depends(get_db)
):
    """Get a specific bundle. Hidden if any component service is disabled."""
    bundle = await marketing_service.get_bundle_by_id(db, bundle_id, public=True)
    if not bundle:
        raise HTTPException(status_code=404, detail="Bundle not found")
    for_sale = await marketing_service.bundles_for_sale(db, [bundle])

    return {
        "id": str(bundle.id),
        "name": bundle.name,
        "description": bundle.description,
        "image_url": bundle.image_url,
        "discount_type": bundle.discount_type,
        "discount_value": bundle.discount_value,
        "price": bundle.get_price(region),
        "regular_price": _regular_price(bundle, region),
        "starts_at": bundle.starts_at,
        "ends_at": bundle.ends_at,
        "max_purchases": bundle.max_purchases,
        "times_purchased": bundle.times_purchased,
        "is_available": bundle.id in for_sale,
        **_team_of(bundle),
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
            for item in bundle.sorted_items
        ]
    }


@router.post("/bundles", response_model=dict)
async def create_bundle(
    data: BundleCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_CATALOG)
):
    """Create a new bundle (admin only)."""
    await _refuse_what_it_cannot_have(db, data)
    # Check price validation (warning, not blocking)
    service_items_for_check = [{"service_id": item.service_id, "quantity": item.quantity} for item in data.service_items]
    bundle_prices = {"eu": data.price_eu, "us": data.price_us, "kr": data.price_kr, "tw": data.price_tw}
    price_warning = await _check_bundle_price_vs_services(db, service_items_for_check, bundle_prices)

    bundle = await marketing_service.create_bundle(
        db=db,
        name=data.name,
        description=data.description,
        discount_type=data.discount_type,
        discount_value=data.discount_value,
        service_items=[item.model_dump() for item in data.service_items],
        region_prices=bundle_prices,
        image_url=data.image_url,
        starts_at=data.starts_at,
        ends_at=data.ends_at,
        max_purchases=data.max_purchases,
        game_id=data.game_id,
        commit=False,
    )

    # Audit log: bundle created (same transaction)
    db.add(AuditLog(
        user_id=current_user.id,
        user_name=current_user.discord_username,
        user_role=current_user.role.value,
        action=AuditAction.BUNDLE_CREATED,
        resource_type="bundle",
        resource_id=str(bundle.id),
        resource_name=bundle.name,
        details={"services": len(data.service_items), "price_eu": data.price_eu},
    ))
    await db.commit()
    await db.refresh(bundle)

    response: dict = {"id": str(bundle.id), "message": "Bundle created successfully"}
    if price_warning:
        response["price_warning"] = price_warning
    return response


@router.put("/bundles/{bundle_id}", response_model=dict)
async def update_bundle(
    bundle_id: BundleId,
    data: BundleUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_CATALOG)
):
    """Update an existing bundle (admin only)."""
    # Capture before-state for audit
    existing = await marketing_service.get_bundle_by_id(db, bundle_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Bundle not found")
    await _refuse_what_it_cannot_have(db, data)

    update_data = data.model_dump(exclude_unset=True)
    changes: dict[str, dict] = {}

    def _json_safe(v: object) -> object:
        if isinstance(v, (uuid.UUID, datetime)):
            return str(v)
        return v

    for field, new_value in update_data.items():
        if field == "service_items":
            continue  # Complex nested — log as replacement
        old_value = getattr(existing, field, None)
        if field in ("price_eu", "price_us", "price_kr", "price_tw"):
            old_value = getattr(existing, field, 0)
        if old_value != new_value:
            changes[field] = {"old": _json_safe(old_value), "new": _json_safe(new_value)}

    region_prices = {}
    if data.price_eu is not None:
        region_prices["eu"] = data.price_eu
    if data.price_us is not None:
        region_prices["us"] = data.price_us
    if data.price_kr is not None:
        region_prices["kr"] = data.price_kr
    if data.price_tw is not None:
        region_prices["tw"] = data.price_tw

    # Price validation (warning, not blocking)
    price_warning = None
    if data.service_items is not None or region_prices:
        items_for_check = (
            [{"service_id": item.service_id, "quantity": item.quantity} for item in data.service_items]
            if data.service_items
            else [{"service_id": str(item.service_id), "quantity": item.quantity} for item in existing.items]
        )
        check_prices = {
            "eu": data.price_eu if data.price_eu is not None else existing.price_eu,
            "us": data.price_us if data.price_us is not None else existing.price_us,
            "kr": data.price_kr if data.price_kr is not None else existing.price_kr,
            "tw": data.price_tw if data.price_tw is not None else existing.price_tw,
        }
        price_warning = await _check_bundle_price_vs_services(db, items_for_check, check_prices)

    bundle = await marketing_service.update_bundle(
        db=db,
        bundle_id=bundle_id,
        name=data.name,
        description=data.description,
        discount_type=data.discount_type,
        discount_value=data.discount_value,
        service_items=[item.model_dump() for item in data.service_items] if data.service_items else None,
        region_prices=region_prices if region_prices else None,
        image_url=data.image_url,
        is_active=data.is_active,
        **{
            field: update_data[field]
            for field in ("starts_at", "ends_at", "max_purchases", "game_id") if field in update_data
        },
        commit=False,
    )
    if not bundle:
        raise HTTPException(status_code=404, detail="Bundle not found")

    # Audit log: bundle updated (same transaction)
    if changes or data.service_items is not None:
        audit_details: dict = {}
        if changes:
            audit_details["changes"] = changes
        if data.service_items is not None:
            audit_details["services_replaced"] = len(data.service_items)
        db.add(AuditLog(
            user_id=current_user.id,
            user_name=current_user.discord_username,
            user_role=current_user.role.value,
            action=AuditAction.BUNDLE_UPDATED,
            resource_type="bundle",
            resource_id=str(bundle_id),
            resource_name=bundle.name,
            details=audit_details,
        ))
    await db.commit()

    response: dict = {"message": "Bundle updated successfully"}
    if price_warning:
        response["price_warning"] = price_warning
    return response


@router.delete("/bundles/{bundle_id}", response_model=dict)
async def delete_bundle(
    bundle_id: BundleId,
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_CATALOG)
):
    """Delete a bundle (admin only)."""
    # Locked: an order that is being created takes the bundle first, so it is either seen here or refused there.
    await db.execute(select(Bundle.id).where(Bundle.id == bundle_id).with_for_update())
    # Fetch bundle name before deletion for audit log
    bundle = await marketing_service.get_bundle_by_id(db, bundle_id)
    if not bundle:
        raise HTTPException(status_code=404, detail="Bundle not found")

    # Without it they would have the name of their first service: in the history of who bought it too.
    if await db.scalar(select(Order.id).where(Order.bundle_id == bundle.id).limit(1)):
        raise HTTPException(
            status_code=409,
            detail="This bundle was sold, and its orders take their name from it. Disable the bundle instead",
        )

    bundle_name = bundle.name
    service_count = len(bundle.items)

    # Audit log: bundle deleted (add before deletion)
    db.add(AuditLog(
        user_id=current_user.id,
        user_name=current_user.discord_username,
        user_role=current_user.role.value,
        action=AuditAction.BUNDLE_DELETED,
        resource_type="bundle",
        resource_id=str(bundle_id),
        resource_name=bundle_name,
        details={"services": service_count},
    ))

    await db.delete(bundle)
    await db.commit()
    return {"message": "Bundle deleted successfully"}


# ==================== BUNDLE IMAGE UPLOAD ====================

BUNDLE_UPLOAD_DIR = Path("/app/uploads/bundles")
BUNDLE_UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


@router.post("/bundles/{bundle_id}/image")
async def upload_bundle_image(
    bundle_id: BundleId,
    file: UploadFile = File(...),
    admin: User = require_permission(MANAGE_CATALOG),
    db: AsyncSession = Depends(get_db),
):
    """Upload an image for a bundle (admin only)."""
    result = await db.execute(select(Bundle).where(Bundle.id == bundle_id))
    bundle = result.scalar_one_or_none()
    if not bundle:
        raise HTTPException(status_code=404, detail="Bundle not found")

    max_size = 5 * 1024 * 1024
    chunk_size = 1024 * 1024
    chunks: list[bytes] = []
    total_read = 0
    while True:
        chunk = await file.read(chunk_size)
        if not chunk:
            break
        total_read += len(chunk)
        if total_read > max_size:
            raise HTTPException(
                status_code=413,
                detail=f"Image exceeds maximum allowed size of {max_size // (1024 * 1024)} MB",
            )
        chunks.append(chunk)
    content = b"".join(chunks)

    try:
        content, ext = validate_image_upload(content)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid image format")

    filename = f"{uuid.uuid4()}.{ext}"
    filepath = BUNDLE_UPLOAD_DIR / filename

    with open(filepath, "wb") as f:
        f.write(content)

    bundle.image_url = f"/uploads/bundles/{filename}"
    await db.commit()

    return {"image_url": bundle.image_url}


@router.delete("/bundles/{bundle_id}/image")
async def delete_bundle_image(
    bundle_id: BundleId,
    admin: User = require_permission(MANAGE_CATALOG),
    db: AsyncSession = Depends(get_db),
):
    """Delete the image for a bundle (admin only)."""
    result = await db.execute(select(Bundle).where(Bundle.id == bundle_id))
    bundle = result.scalar_one_or_none()
    if not bundle:
        raise HTTPException(status_code=404, detail="Bundle not found")

    if bundle.image_url and bundle.image_url.startswith("/uploads/"):
        filename = bundle.image_url.split("/")[-1]
        filepath = BUNDLE_UPLOAD_DIR / filename
        if filepath.resolve().is_relative_to(BUNDLE_UPLOAD_DIR.resolve()) and filepath.exists():
            filepath.unlink()

    bundle.image_url = None
    await db.commit()

    return {"message": "Image deleted"}


# ==================== FLASH SALE HELPERS ====================


async def _check_flash_sale_overlap(
    db: AsyncSession,
    starts_at: datetime,
    ends_at: datetime,
    applies_to: str,
    category: str | None,
    service_ids: list[str] | None,
    exclude_sale_id: uuid.UUID | None = None,
) -> FlashSale | None:
    """Check for overlapping flash sales. Returns conflicting sale or None."""
    # Base: time overlap + active
    conditions = [
        FlashSale.starts_at < ends_at,
        FlashSale.ends_at > starts_at,
        FlashSale.is_active == True,
    ]
    if exclude_sale_id:
        conditions.append(FlashSale.id != exclude_sale_id)

    # Scope overlap based on applies_to
    if applies_to == "all":
        # "all" conflicts with any other sale in the time window
        pass
    elif applies_to == "category":
        # Conflicts with: "all" sales, or same-category sales
        conditions.append(
            or_(
                FlashSale.applies_to == "all",
                and_(FlashSale.applies_to == "category", FlashSale.category == category),
            )
        )
    elif applies_to == "services":
        # Conflicts with: "all" sales, or sales with overlapping service_ids
        # JSONB array overlap handled in Python post-filter
        conditions.append(
            or_(
                FlashSale.applies_to == "all",
                FlashSale.applies_to == "services",
            )
        )

    result = await db.execute(
        select(FlashSale).where(and_(*conditions)).limit(10)
    )
    candidates = list(result.scalars().all())

    # For "services" type: post-filter for JSONB array intersection
    if applies_to == "services" and service_ids:
        new_set = set(service_ids)
        for c in candidates:
            if c.applies_to == "all":
                return c
            if c.applies_to == "services" and c.service_ids:
                if new_set & set(c.service_ids):
                    return c
        return None

    return candidates[0] if candidates else None


def _flash_sale_dict(s: FlashSale) -> dict:
    """Serialize a FlashSale to a response dict."""
    return {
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
        "max_uses": s.max_uses,
        "times_used": s.times_used,
        "show_on_homepage": s.show_on_homepage,
        "homepage_priority": s.homepage_priority,
        "time_remaining_seconds": s.time_remaining_seconds(),
        "is_available": s.is_available(),
        "created_at": s.created_at.isoformat() if s.created_at else None,
    }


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
        "flash_sales": [_flash_sale_dict(s) for s in sales]
    }


@router.get("/flash-sales/all", response_model=dict)
async def get_all_flash_sales(
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_CATALOG)
):
    """Get all flash sales including inactive/expired (admin only)."""
    sales = await marketing_service.get_all_flash_sales(db)
    return {
        "flash_sales": [_flash_sale_dict(s) for s in sales]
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
    current_user: User = require_permission(MANAGE_CATALOG)
):
    """Create a new flash sale (admin only)."""
    # Overlap check (AC #4)
    conflict = await _check_flash_sale_overlap(
        db, data.starts_at, data.ends_at,
        data.applies_to, data.category, data.service_ids,
    )
    if conflict:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "Overlapping flash sale exists",
                "conflicting_sale": {
                    "id": str(conflict.id),
                    "name": conflict.name,
                    "starts_at": conflict.starts_at.isoformat(),
                    "ends_at": conflict.ends_at.isoformat(),
                },
            },
        )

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
        created_by=current_user.id,
        commit=False,
    )

    # Audit log (same transaction)
    db.add(AuditLog(
        user_id=current_user.id,
        user_name=current_user.discord_username,
        user_role=current_user.role.value,
        action=AuditAction.FLASH_SALE_CREATED,
        resource_type="flash_sale",
        resource_id=str(sale.id),
        resource_name=sale.name,
        details={
            "discount": f"{sale.discount_value}{'%' if sale.discount_type == 'percentage' else 'g'}",
            "applies_to": sale.applies_to,
            "starts_at": str(sale.starts_at),
            "ends_at": str(sale.ends_at),
        },
    ))
    await db.commit()
    await db.refresh(sale)

    return {"flash_sale": _flash_sale_dict(sale), "message": "Flash sale created successfully"}


@router.put("/flash-sales/{sale_id}", response_model=dict)
async def update_flash_sale(
    sale_id: str,
    data: FlashSaleUpdate,
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_CATALOG)
):
    """Update an existing flash sale (admin only)."""
    # Load existing sale for before-state
    existing_result = await db.execute(select(FlashSale).where(FlashSale.id == uuid.UUID(sale_id)))
    existing = existing_result.scalar_one_or_none()
    if not existing:
        raise HTTPException(status_code=404, detail="Flash sale not found")

    # Determine effective values for overlap check
    effective_starts = data.starts_at if data.starts_at is not None else existing.starts_at
    effective_ends = data.ends_at if data.ends_at is not None else existing.ends_at
    effective_applies_to = data.applies_to if data.applies_to is not None else existing.applies_to
    effective_category = data.category if data.category is not None else existing.category
    effective_service_ids = data.service_ids if data.service_ids is not None else existing.service_ids

    # On the whole sale: an edit can bring only one of its dates. Not if none of this changes, so that a wrong
    # sale from before this rule can still be disabled. The panel sends all of it every time.
    terms = (
        effective_starts, effective_ends,
        data.discount_type or existing.discount_type, data.discount_value or existing.discount_value,
    )
    if terms != (existing.starts_at, existing.ends_at, existing.discount_type, existing.discount_value):
        try:
            _check_sale(*terms)
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e))

    # Overlap check (exclude self)
    conflict = await _check_flash_sale_overlap(
        db, effective_starts, effective_ends,
        effective_applies_to, effective_category, effective_service_ids,
        exclude_sale_id=uuid.UUID(sale_id),
    )
    if conflict:
        raise HTTPException(
            status_code=409,
            detail={
                "message": "Overlapping flash sale exists",
                "conflicting_sale": {
                    "id": str(conflict.id),
                    "name": conflict.name,
                    "starts_at": conflict.starts_at.isoformat(),
                    "ends_at": conflict.ends_at.isoformat(),
                },
            },
        )

    # Capture changes for audit
    update_data = data.model_dump(exclude_unset=True)
    changes: dict[str, dict] = {}
    for field, new_value in update_data.items():
        if field in ("max_uses", "description", "banner_image_url"):
            new_value = new_value or None
        old_value = getattr(existing, field, None)
        if old_value != new_value:
            changes[field] = {"old": old_value, "new": new_value}

    sale = await marketing_service.update_flash_sale(
        db=db,
        sale_id=uuid.UUID(sale_id),
        name=data.name,
        **{field: update_data[field] for field in ("description", "banner_image_url") if field in update_data},
        discount_type=data.discount_type,
        discount_value=data.discount_value,
        applies_to=data.applies_to,
        category=data.category,
        service_ids=data.service_ids if data.service_ids is not None else "UNSET",
        starts_at=data.starts_at,
        ends_at=data.ends_at,
        is_active=data.is_active,
        max_uses=data.max_uses,
        show_on_homepage=data.show_on_homepage,
        homepage_priority=data.homepage_priority,
        commit=False,
    )
    if not sale:
        raise HTTPException(status_code=404, detail="Flash sale not found")

    # Audit log (same transaction)
    if changes:
        db.add(AuditLog(
            user_id=current_user.id,
            user_name=current_user.discord_username,
            user_role=current_user.role.value,
            action=AuditAction.FLASH_SALE_UPDATED,
            resource_type="flash_sale",
            resource_id=sale_id,
            resource_name=sale.name,
            details={"changes": {k: {ck: str(cv) if isinstance(cv, datetime) else cv for ck, cv in v.items()} for k, v in changes.items()}},
        ))
    await db.commit()
    await db.refresh(sale)

    return {"flash_sale": _flash_sale_dict(sale), "message": "Flash sale updated successfully"}


@router.delete("/flash-sales/{sale_id}", response_model=dict)
async def delete_flash_sale(
    sale_id: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_CATALOG)
):
    """Delete a flash sale (admin only)."""
    sale = await marketing_service.delete_flash_sale(db, uuid.UUID(sale_id))
    if not sale:
        raise HTTPException(status_code=404, detail="Flash sale not found")

    sale_name = sale.name
    # Audit log (before commit, same transaction)
    db.add(AuditLog(
        user_id=current_user.id,
        user_name=current_user.discord_username,
        user_role=current_user.role.value,
        action=AuditAction.FLASH_SALE_DELETED,
        resource_type="flash_sale",
        resource_id=sale_id,
        resource_name=sale_name,
        details={},
    ))
    await db.commit()

    return {"message": "Flash sale deleted successfully"}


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
    date_from: date | None = Query(None),
    date_to: date | None = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Get current user's affiliate profile with dashboard stats."""
    df = datetime.combine(date_from, datetime.min.time()) if date_from else None
    dt_to = datetime.combine(date_to, datetime.min.time()) if date_to else None

    dashboard = await marketing_service.get_affiliate_dashboard(db, current_user.id, df, dt_to)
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
            "referral_link": dashboard["referral_link"],
        },
        "recent_earnings": [
            {
                "id": str(e.id),
                "order_gold": e.order_gold,
                "commission_rate": e.commission_rate,
                "commission_gold": e.commission_gold,
                "status": e.status,
                "created_at": e.created_at,
            }
            for e in dashboard["recent_earnings"]
        ],
        "referrals": dashboard["referrals"],
        "conversion_rate": dashboard["conversion_rate"],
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
    """Keep who brought somebody that opened a link with a code: an affiliate or a friend."""
    await track_code(db, current_user, data.code, data.source)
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
    current_user: User = require_permission(MANAGE_CATALOG)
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
    current_user: User = require_permission(MANAGE_CATALOG)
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
