"""Partner API endpoints — external community integration."""
import logging
import secrets
from collections.abc import Sequence
from datetime import datetime, timezone
from uuid import UUID, uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Query
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database import get_db
from app.middleware import good_partner_keys, hash_partner_key, rate_limit_partner
from app.models.audit import AuditAction
from app.models.partner import ApiPartner
from app.models.marketing import FlashSale
from app.models.order import ActorType, Order, OrderStatus, TransitionType
from app.models.service import Service
from app.models.user import User
from app.permissions import require_permission, MANAGE_SYSTEM
from app.routers.admin._helpers import save_settings
from app.routers.orders._helpers import announce_new_order
from app.services.audit_service import log_audit_event
from app.services.marketing_service import marketing_service
from app.services.order_notices import open_payment_ticket
from app.services.order_service import (
    charge_order_total, made_before, refuse_options_to_choose, refuse_suspended, service_price, team_for,
)
from app.services.raid_prices import refuse_raids
from app.services.state_machine import record_transition
from app.validation import CharacterName, ClassName, DiscordId, OrderNotes, RealmName, SmallTexts, as_written
from app.wording import counted

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Partner auth dependency
# ---------------------------------------------------------------------------

async def get_partner(request: Request, db: AsyncSession = Depends(get_db)) -> ApiPartner:
    """Authenticate partner via X-Partner-Key header, and count the request against the number that an admin wrote in Partners,
    whatever its route answers.

    What does not get past here counts against its address, as with any other page (BoundedRateLimiter): a key that is of nobody,
    and what is refused before this, such as broken JSON. A good key is known there, so nobody with the same address leaves it out,
    and what it sends that is refused before this counts against the key too.
    """
    key = request.headers.get("X-Partner-Key")
    if not key:
        raise HTTPException(401, "Missing X-Partner-Key header")

    key_hash = hash_partner_key(key)
    result = await db.execute(
        select(ApiPartner).where(
            ApiPartner.api_key_hash == key_hash,
            ApiPartner.is_active.is_(True),
        )
    )
    partner = result.scalar_one_or_none()
    if not partner:
        good_partner_keys.discard(key_hash)
        raise HTTPException(401, "Invalid or revoked API key")

    good_partner_keys.add(key_hash)
    request.state.is_partner = True
    limit = partner.rate_limit_per_minute
    if wait := rate_limit_partner.seconds_to_wait(str(partner.id), limit):
        raise HTTPException(
            429, f"Too many requests: this key can make {limit} a minute. Try again in {counted(wait, 'second')}",
            headers={"Retry-After": str(wait)},
        )
    rate_limit_partner.count(str(partner.id))

    # Update last_used_at (fire-and-forget, don't block response)
    partner.last_used_at = datetime.now(timezone.utc).replace(tzinfo=None)
    await db.flush()

    return partner


async def know_the_keys(db: AsyncSession) -> None:
    """When the API starts: the address of a partner can be over its limit, because of somebody else, before its first request."""
    good_partner_keys.update(await db.scalars(select(ApiPartner.api_key_hash).where(ApiPartner.is_active.is_(True))))


def require_scope(scope: str):
    """Dependency factory: check partner has required permission scope."""
    async def _check(partner: ApiPartner = Depends(get_partner)):
        if scope not in (partner.permissions or []):
            raise HTTPException(403, f"Missing permission: {scope}")
        return partner
    return Depends(_check)


# ---------------------------------------------------------------------------
# Partner-facing router
# ---------------------------------------------------------------------------

router = APIRouter(prefix="/partner", tags=["Partner API"], responses={
    429: {"description": "More requests in a minute than this key can make. Retry-After says how many seconds to wait."},
})


# --- Catalog ---

_PRICE_NOW = "What an order costs now, in gold, with the flash sale that applies to the service."


class CatalogServiceResponse(BaseModel):
    id: UUID
    name: str
    category: str
    description: str | None
    plain_description: str | None
    price_eu: int = Field(..., description=_PRICE_NOW)
    price_us: int = Field(..., description=_PRICE_NOW)
    image_url: str | None
    estimated_minutes: int | None
    game_id: UUID | None
    required_boosters: int = Field(..., description="How many boosters do it. The price is for the whole team.")
    is_raid: bool = Field(..., description=(
        "A raid is only sold in its runs, on its page: POST /partner/orders refuses it. Its prices are the ones of its cheapest "
        "seat, so say \"from\"."
    ))


def _catalog_entry(service: Service, sale: FlashSale | None) -> CatalogServiceResponse:
    return CatalogServiceResponse(
        id=service.id, name=service.name, category=service.category.value,
        description=service.description, plain_description=service.plain_description,
        price_eu=service_price(service, "eu", sale), price_us=service_price(service, "us", sale),
        image_url=service.image_url, estimated_minutes=service.estimated_minutes,
        game_id=service.game_id, required_boosters=team_for(service).boosters, is_raid=service.raid_max_players is not None,
    )


@router.get("/catalog", response_model=list[CatalogServiceResponse])
async def partner_catalog(
    game_id: UUID | None = Query(None),
    partner: ApiPartner = require_scope("catalog:read"),
    db: AsyncSession = Depends(get_db),
):
    """List active services at the price of an order made now, with the flash sales applied.

    A service with options that the customer must choose is listed at its base price, and it is only sold on
    its page: POST /partner/orders refuses it. So is a raid (is_raid), whose price is the one of its cheapest seat.
    """
    query = select(Service).where(Service.is_active.is_(True))
    if game_id:
        query = query.where(Service.game_id == game_id)
    query = query.order_by(Service.sort_order, Service.name)

    result = await db.execute(query)
    services = result.scalars().all()
    sales = await marketing_service.get_flash_sales_of(db, services)
    return [_catalog_entry(service, sales[service.id]) for service in services]


@router.get("/catalog/{service_id}", response_model=CatalogServiceResponse)
async def partner_catalog_detail(
    service_id: UUID,
    partner: ApiPartner = require_scope("catalog:read"),
    db: AsyncSession = Depends(get_db),
):
    """Get single service detail, at the price of an order made now.

    If the customer must choose options, it is the base price, and the service is only sold on its page:
    POST /partner/orders refuses it.
    """
    result = await db.execute(
        select(Service).where(Service.id == service_id, Service.is_active.is_(True))
    )
    service = result.scalar_one_or_none()
    if not service:
        raise HTTPException(404, "Service not found")

    sales = await marketing_service.get_flash_sales_of(db, [service])
    return _catalog_entry(service, sales[service.id])


# --- Orders ---

# On Order: it waits for its payment, with a ticket in Discord. Also one of 0g, which an admin reviews there.
WAITING_FOR_PAYMENT = and_(
    Order.status == OrderStatus.PENDING, or_(Order.gold_paid < Order.total_gold, Order.total_gold == 0),
)


async def refuse_more_orders(db: AsyncSession, partner: ApiPartner) -> None:
    """A partner has as many orders waiting for their payment as Partners says, and no more: together they would fill the category
    of Discord where the others pay.

    Call it before creating one. The partner is locked until the commit: of two requests at once, the second counts the first.
    """
    # key_share: see settle_cancellation.
    most = await db.scalar(
        select(ApiPartner.max_unpaid_orders).where(ApiPartner.id == partner.id).with_for_update(key_share=True)
    )
    waiting = await db.scalar(select(func.count(Order.id)).where(Order.partner_id == partner.id, WAITING_FOR_PAYMENT))
    if waiting >= most:
        raise HTTPException(
            409, f"You already have {counted(waiting, 'order')} waiting for payment, and you can have {most} at "
                 "once. You can make another one when one of them is paid or cancelled",
        )


class PartnerCreateOrder(BaseModel):
    order_id: UUID | None = Field(None, description=(
        "An id of yours for this order, a UUID that you have not used before. If the answer is lost, ask for the order again with the "
        "same id: it is the same order, as it is now, and not a second one."
    ))
    service_id: UUID
    customer_discord_id: DiscordId = Field(..., description="Discord ID of the customer placing the order")
    character_name: CharacterName
    character_realm: RealmName
    character_class: ClassName | None = None
    faction: str = Field(..., pattern=r"^(horde|alliance)$")
    region: str = Field("eu", pattern=r"^(eu|us|kr|tw)$")
    notes: OrderNotes | None = Field(None, max_length=1000)


class PartnerOrderResponse(BaseModel):
    id: UUID
    order_number: str
    status: str
    service_name: str
    total_gold: int = Field(..., description="The price the customer pays, in gold, with the flash sale of that moment.")
    verification_code: str
    created_at: datetime


def _as_it_is(order: Order, service: Service | None) -> PartnerOrderResponse:
    return PartnerOrderResponse(
        id=order.id, order_number=order.order_number, status=order.status.value,
        service_name=order.sold_as(service), total_gold=order.total_gold,
        verification_code=order.verification_code, created_at=order.created_at,
    )


async def _asked_before(db: AsyncSession, partner: ApiPartner, data: PartnerCreateOrder) -> Order | None:
    """The order that this partner made with this id, if its answer was lost."""
    order = await made_before(db, data.order_id, data.customer_discord_id)
    if not order:
        return None
    if order.partner_id != partner.id:
        raise HTTPException(409, "This id is the one of another order. Send another one")
    same = ("service_id", "character_name", "character_realm", "character_class", "faction", "region")
    if any(getattr(data, field) != getattr(order, field) for field in same) or as_written(data.notes or "") != (order.notes or ""):
        raise HTTPException(
            409, f"The order {order.order_number} was already made with this id, and it is not the same. To make another one, send "
                 "another id",
        )
    return order


@router.post("/orders", response_model=PartnerOrderResponse, status_code=201, responses={
    409: {"description": "You have as many orders waiting for payment as you can, or this order_id is the one of another order."},
})
async def partner_create_order(
    data: PartnerCreateOrder,
    background_tasks: BackgroundTasks,
    partner: ApiPartner = require_scope("orders:create"),
    db: AsyncSession = Depends(get_db),
):
    """Create an order on behalf of a customer (partner-sourced), at the price of this moment.

    The answer says the price: a flash sale can start or end after reading the catalog. 400 if the service has
    options that the customer must choose, if it is a raid, or if they have an unpaid order of the same limited sale.

    You can have a number of orders waiting for payment at once: 20, unless the platform gave you another one. Over it the answer is
    409, and it says how many wait and how many you can have. You can go on when one of them is paid or cancelled.
    """
    if data.order_id and (made := await _asked_before(db, partner, data)):
        return _as_it_is(made, await db.get(Service, made.service_id))
    await refuse_more_orders(db, partner)

    # Resolve customer by discord_id
    cust_result = await db.execute(
        select(User).where(User.discord_id == data.customer_discord_id)
    )
    customer = cust_result.scalar_one_or_none()
    if not customer:
        raise HTTPException(400, f"Customer with discord_id {data.customer_discord_id} not found on platform")
    refuse_suspended(customer, booked=True)

    # Validate service
    svc_result = await db.execute(
        select(Service).options(selectinload(Service.options))
        .where(Service.id == data.service_id, Service.is_active.is_(True))
    )
    service = svc_result.scalar_one_or_none()
    if not service:
        raise HTTPException(400, "Service not found or inactive")
    refuse_raids(service)

    refuse_options_to_choose(service)
    try:
        price = await charge_order_total(db, service, data.region, None, customer_id=customer.id)
    except ValueError as e:
        raise HTTPException(400, str(e))

    team = team_for(service)
    # Generate order number + verification code
    order_number = f"PTR-{secrets.token_hex(5).upper()}"
    verification_code = f"PAY-{secrets.token_hex(3).upper()}"

    order = Order(
        id=data.order_id or uuid4(),
        order_number=order_number,
        verification_code=verification_code,
        customer_id=customer.id,
        service_id=service.id,
        game_id=service.game_id,
        partner_id=partner.id,
        total_gold=price.total,
        flash_sale_id=price.sale.id if price.sale else None,
        character_name=data.character_name,
        character_realm=data.character_realm,
        character_class=data.character_class,
        faction=data.faction,
        region=data.region,
        notes=data.notes,
        required_boosters=team.boosters,
        role_template_override=team.roles,
    )
    db.add(order)
    await db.flush()
    # The same beginning as any other order, with the ticket where its customer pays
    await record_transition(
        db=db, order_id=order.id, transition_type=TransitionType.STATUS, from_value=None, to_value=OrderStatus.PENDING.value,
        actor_type=ActorType.PARTNER, actor_id=None,
    )
    await log_audit_event(
        db, AuditAction.ORDER_CREATED, user_name=partner.name, resource_type="order", resource_id=order_number,
        resource_name=f"{order_number} - {service.name}",
        details={
            "source": "partner", "partner_id": str(partner.id), "service_id": str(service.id),
            "character_name": data.character_name, "region": data.region, "total_gold": order.total_gold,
            **({"flash_sale": price.sale.name} if price.sale else {}),
        },
    )
    await db.commit()
    await db.refresh(order)
    await announce_new_order(order)
    background_tasks.add_task(open_payment_ticket, db, order, service.name)

    return _as_it_is(order, service)


@router.get("/orders/{order_id}", response_model=PartnerOrderResponse)
async def partner_order_status(
    order_id: UUID,
    partner: ApiPartner = require_scope("orders:read"),
    db: AsyncSession = Depends(get_db),
):
    """Check order status (partner can only see their own orders)."""
    result = await db.execute(
        select(Order).options(selectinload(Order.service)).where(
            Order.id == order_id,
            Order.partner_id == partner.id,
        )
    )
    order = result.scalar_one_or_none()
    if not order:
        raise HTTPException(404, "Order not found")

    return _as_it_is(order, order.service)


# ---------------------------------------------------------------------------
# Admin partner management
# ---------------------------------------------------------------------------

admin_router = APIRouter(prefix="/admin/partners", tags=["Admin - Partners"])


MOST_UNPAID_ORDERS = 500  # the channels that a Discord server takes


class CreatePartnerRequest(BaseModel):
    name: str = Field(..., max_length=100)
    permissions: SmallTexts = Field(default=["catalog:read"])
    rate_limit_per_minute: int = Field(60, ge=1, le=10000)
    max_unpaid_orders: int = Field(20, ge=1, le=MOST_UNPAID_ORDERS)


class PartnerResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    permissions: list[str]
    rate_limit_per_minute: int
    max_unpaid_orders: int
    is_active: bool
    created_at: datetime
    revoked_at: datetime | None
    last_used_at: datetime | None
    order_count: int = 0
    unpaid_orders: int = 0  # the ones that count for max_unpaid_orders

    @field_validator("permissions", mode="before")
    @classmethod
    def none_of_them(cls, value):
        return value or []  # the column can be empty


class CreatePartnerResponse(PartnerResponse):
    api_key: str  # Plaintext — shown ONCE on creation


class UpdatePartnerRequest(BaseModel):
    name: str | None = Field(None, max_length=100)
    permissions: SmallTexts | None = None
    rate_limit_per_minute: int | None = Field(None, ge=1, le=10000)
    max_unpaid_orders: int | None = Field(None, ge=1, le=MOST_UNPAID_ORDERS)


VALID_SCOPES = {"catalog:read", "orders:create", "orders:read"}


@admin_router.post("", response_model=CreatePartnerResponse, status_code=201)
async def create_partner(
    data: CreatePartnerRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_SYSTEM),
):
    """Create a new API partner. Returns plaintext API key ONCE."""
    # Validate scopes
    invalid = set(data.permissions) - VALID_SCOPES
    if invalid:
        raise HTTPException(400, f"Invalid scopes: {invalid}")

    api_key = secrets.token_urlsafe(32)
    key_hash = hash_partner_key(api_key)

    partner = ApiPartner(api_key_hash=key_hash, **data.model_dump())
    db.add(partner)
    await db.flush()
    await log_audit_event(
        db, AuditAction.ADMIN_SETTING_CHANGED, current_user, resource_type="api_partner", resource_id=str(partner.id),
        resource_name=partner.name, details={"change": "created", **data.model_dump(exclude={"name"})},
        ip_address=request.client.host if request.client else None,
    )
    await db.commit()
    await db.refresh(partner)
    good_partner_keys.add(key_hash)

    return CreatePartnerResponse(**PartnerResponse.model_validate(partner).model_dump(), api_key=api_key)


async def _with_their_orders(db: AsyncSession, partners: Sequence[ApiPartner]) -> list[PartnerResponse]:
    """The partners, with how many orders each one made and how many of them wait for their payment."""
    count_result = await db.execute(
        select(Order.partner_id, func.count(), func.count().filter(WAITING_FOR_PAYMENT)).where(
            Order.partner_id.in_([partner.id for partner in partners])
        ).group_by(Order.partner_id)
    )
    counts = {partner_id: {"order_count": made, "unpaid_orders": waiting} for partner_id, made, waiting in count_result}
    return [PartnerResponse.model_validate(p).model_copy(update=counts.get(p.id, {})) for p in partners]


@admin_router.get("", response_model=list[PartnerResponse])
async def list_partners(
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_SYSTEM),
):
    """List all API partners with order counts."""
    result = await db.execute(select(ApiPartner).order_by(ApiPartner.created_at.desc()))
    return await _with_their_orders(db, result.scalars().all())


@admin_router.put("/{partner_id}", response_model=PartnerResponse)
async def update_partner(
    partner_id: UUID,
    data: UpdatePartnerRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_SYSTEM),
):
    """Update partner permissions, rate limit and the orders that it can have waiting for their payment."""
    # Locked: the Audit Log says what there was before, also if somebody else saves at the same time. key_share: see settle_cancellation.
    result = await db.execute(select(ApiPartner).where(ApiPartner.id == partner_id).with_for_update(key_share=True))
    partner = result.scalar_one_or_none()
    if not partner:
        raise HTTPException(404, "Partner not found")

    invalid = set(data.permissions or []) - VALID_SCOPES
    if invalid:
        raise HTTPException(400, f"Invalid scopes: {invalid}")
    await save_settings(
        db, partner, data.model_dump(exclude_none=True), admin=current_user, request=request, resource_type="api_partner",
        name=partner.name, about={},
    )

    await db.commit()
    await db.refresh(partner)

    return (await _with_their_orders(db, [partner]))[0]


@admin_router.delete("/{partner_id}")
async def revoke_partner(
    partner_id: UUID,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_SYSTEM),
):
    """Revoke partner API access. In-flight orders continue. One that is revoked already stays as it is."""
    # Locked: two admins at once are one entry in the Audit Log. key_share: see settle_cancellation.
    result = await db.execute(select(ApiPartner).where(ApiPartner.id == partner_id).with_for_update(key_share=True))
    partner = result.scalar_one_or_none()
    if not partner:
        raise HTTPException(404, "Partner not found")

    if partner.is_active:
        partner.is_active = False
        partner.revoked_at = datetime.now(timezone.utc).replace(tzinfo=None)
        await log_audit_event(
            db, AuditAction.ADMIN_SETTING_CHANGED, current_user, resource_type="api_partner", resource_id=str(partner.id),
            resource_name=partner.name, details={"change": "revoked"}, ip_address=request.client.host if request.client else None,
        )
    await db.commit()
    good_partner_keys.discard(partner.api_key_hash)

    return {"detail": f"Partner '{partner.name}' revoked. In-flight orders are unaffected."}
