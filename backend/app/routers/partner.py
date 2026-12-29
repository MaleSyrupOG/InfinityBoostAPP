"""Partner API endpoints — external community integration."""
import hashlib
import logging
import secrets
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Query
from pydantic import BaseModel, Field
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database import get_db
from app.middleware import rate_limit_partner
from app.models.audit import AuditAction
from app.models.partner import ApiPartner
from app.models.marketing import FlashSale
from app.models.order import ActorType, Order, OrderStatus, TransitionType
from app.models.service import Service
from app.models.user import User
from app.permissions import require_permission, MANAGE_SYSTEM
from app.routers.orders._helpers import announce_new_order
from app.services.audit_service import log_audit_event
from app.services.marketing_service import marketing_service
from app.services.order_notices import open_payment_ticket
from app.services.order_service import (
    charge_order_total, refuse_options_to_choose, refuse_suspended, service_price, team_for,
)
from app.services.state_machine import record_transition
from app.validation import CharacterName, ClassName, DiscordId, OrderNotes, RealmName

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Partner auth dependency
# ---------------------------------------------------------------------------

async def get_partner(request: Request, db: AsyncSession = Depends(get_db)) -> ApiPartner:
    """Authenticate partner via X-Partner-Key header, and count the request against the number that an admin wrote in Partners,
    whatever its route answers.

    What does not get past here counts against its address, as with any other page (BoundedRateLimiter): a key that is of nobody,
    and what is refused before this, such as broken JSON.
    """
    key = request.headers.get("X-Partner-Key")
    if not key:
        raise HTTPException(401, "Missing X-Partner-Key header")

    key_hash = hashlib.sha256(key.encode()).hexdigest()
    result = await db.execute(
        select(ApiPartner).where(
            ApiPartner.api_key_hash == key_hash,
            ApiPartner.is_active.is_(True),
        )
    )
    partner = result.scalar_one_or_none()
    if not partner:
        raise HTTPException(401, "Invalid or revoked API key")

    request.state.is_partner = True
    limit = partner.rate_limit_per_minute
    if wait := rate_limit_partner.seconds_to_wait(str(partner.id), limit):
        raise HTTPException(
            429, f"Too many requests: this key can make {limit} a minute. Try again in {wait} second{'' if wait == 1 else 's'}",
            headers={"Retry-After": str(wait)},
        )
    rate_limit_partner.count(str(partner.id))

    # Update last_used_at (fire-and-forget, don't block response)
    partner.last_used_at = datetime.now(timezone.utc).replace(tzinfo=None)
    await db.flush()

    return partner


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


def _catalog_entry(service: Service, sale: FlashSale | None) -> CatalogServiceResponse:
    return CatalogServiceResponse(
        id=service.id, name=service.name, category=service.category.value,
        description=service.description, plain_description=service.plain_description,
        price_eu=service_price(service, "eu", sale), price_us=service_price(service, "us", sale),
        image_url=service.image_url, estimated_minutes=service.estimated_minutes,
        game_id=service.game_id, required_boosters=team_for(service).boosters,
    )


@router.get("/catalog", response_model=list[CatalogServiceResponse])
async def partner_catalog(
    game_id: UUID | None = Query(None),
    partner: ApiPartner = require_scope("catalog:read"),
    db: AsyncSession = Depends(get_db),
):
    """List active services at the price of an order made now, with the flash sales applied.

    A service with options that the customer must choose is listed at its base price, and it is only sold on
    its page: POST /partner/orders refuses it.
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

class PartnerCreateOrder(BaseModel):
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


@router.post("/orders", response_model=PartnerOrderResponse, status_code=201)
async def partner_create_order(
    data: PartnerCreateOrder,
    background_tasks: BackgroundTasks,
    partner: ApiPartner = require_scope("orders:create"),
    db: AsyncSession = Depends(get_db),
):
    """Create an order on behalf of a customer (partner-sourced), at the price of this moment.

    The answer says the price: a flash sale can start or end after reading the catalog. 400 if the service has
    options that the customer must choose, or if they have an unpaid order of the same limited sale.
    """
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

    return PartnerOrderResponse(
        id=order.id,
        order_number=order.order_number,
        status=order.status.value,
        service_name=service.name,
        total_gold=order.total_gold,
        verification_code=order.verification_code,
        created_at=order.created_at,
    )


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

    return PartnerOrderResponse(
        id=order.id,
        order_number=order.order_number,
        status=order.status.value,
        service_name=order.sold_as(order.service) or "Unknown",
        total_gold=order.total_gold,
        verification_code=order.verification_code,
        created_at=order.created_at,
    )


# ---------------------------------------------------------------------------
# Admin partner management
# ---------------------------------------------------------------------------

admin_router = APIRouter(prefix="/admin/partners", tags=["Admin - Partners"])


class CreatePartnerRequest(BaseModel):
    name: str = Field(..., max_length=100)
    permissions: list[str] = Field(default=["catalog:read"])
    rate_limit_per_minute: int = Field(60, ge=1, le=10000)


class PartnerResponse(BaseModel):
    id: UUID
    name: str
    permissions: list[str]
    rate_limit_per_minute: int
    is_active: bool
    created_at: datetime
    revoked_at: datetime | None
    last_used_at: datetime | None
    order_count: int = 0


class CreatePartnerResponse(PartnerResponse):
    api_key: str  # Plaintext — shown ONCE on creation


class UpdatePartnerRequest(BaseModel):
    name: str | None = Field(None, max_length=100)
    permissions: list[str] | None = None
    rate_limit_per_minute: int | None = Field(None, ge=1, le=10000)


VALID_SCOPES = {"catalog:read", "orders:create", "orders:read"}


@admin_router.post("", response_model=CreatePartnerResponse, status_code=201)
async def create_partner(
    data: CreatePartnerRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_SYSTEM),
):
    """Create a new API partner. Returns plaintext API key ONCE."""
    # Validate scopes
    invalid = set(data.permissions) - VALID_SCOPES
    if invalid:
        raise HTTPException(400, f"Invalid scopes: {invalid}")

    api_key = secrets.token_urlsafe(32)
    key_hash = hashlib.sha256(api_key.encode()).hexdigest()

    partner = ApiPartner(
        name=data.name,
        api_key_hash=key_hash,
        permissions=data.permissions,
        rate_limit_per_minute=data.rate_limit_per_minute,
    )
    db.add(partner)
    await db.commit()
    await db.refresh(partner)

    return CreatePartnerResponse(
        id=partner.id,
        name=partner.name,
        permissions=partner.permissions,
        rate_limit_per_minute=partner.rate_limit_per_minute,
        is_active=partner.is_active,
        created_at=partner.created_at,
        revoked_at=None,
        last_used_at=None,
        order_count=0,
        api_key=api_key,
    )


@admin_router.get("", response_model=list[PartnerResponse])
async def list_partners(
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_SYSTEM),
):
    """List all API partners with order counts."""
    result = await db.execute(select(ApiPartner).order_by(ApiPartner.created_at.desc()))
    partners = result.scalars().all()

    # Get order counts per partner
    count_result = await db.execute(
        select(Order.partner_id, func.count()).where(
            Order.partner_id.isnot(None)
        ).group_by(Order.partner_id)
    )
    counts = dict(count_result.all())

    return [
        PartnerResponse(
            id=p.id, name=p.name, permissions=p.permissions or [],
            rate_limit_per_minute=p.rate_limit_per_minute,
            is_active=p.is_active, created_at=p.created_at,
            revoked_at=p.revoked_at, last_used_at=p.last_used_at,
            order_count=counts.get(p.id, 0),
        )
        for p in partners
    ]


@admin_router.put("/{partner_id}", response_model=PartnerResponse)
async def update_partner(
    partner_id: UUID,
    data: UpdatePartnerRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_SYSTEM),
):
    """Update partner permissions and rate limit."""
    result = await db.execute(select(ApiPartner).where(ApiPartner.id == partner_id))
    partner = result.scalar_one_or_none()
    if not partner:
        raise HTTPException(404, "Partner not found")

    if data.name is not None:
        partner.name = data.name
    if data.permissions is not None:
        invalid = set(data.permissions) - VALID_SCOPES
        if invalid:
            raise HTTPException(400, f"Invalid scopes: {invalid}")
        partner.permissions = data.permissions
    if data.rate_limit_per_minute is not None:
        partner.rate_limit_per_minute = data.rate_limit_per_minute

    await db.commit()
    await db.refresh(partner)

    return PartnerResponse(
        id=partner.id, name=partner.name, permissions=partner.permissions or [],
        rate_limit_per_minute=partner.rate_limit_per_minute,
        is_active=partner.is_active, created_at=partner.created_at,
        revoked_at=partner.revoked_at, last_used_at=partner.last_used_at,
    )


@admin_router.delete("/{partner_id}")
async def revoke_partner(
    partner_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = require_permission(MANAGE_SYSTEM),
):
    """Revoke partner API access. In-flight orders continue."""
    result = await db.execute(select(ApiPartner).where(ApiPartner.id == partner_id))
    partner = result.scalar_one_or_none()
    if not partner:
        raise HTTPException(404, "Partner not found")

    partner.is_active = False
    partner.revoked_at = datetime.now(timezone.utc).replace(tzinfo=None)
    await db.commit()

    return {"detail": f"Partner '{partner.name}' revoked. In-flight orders are unaffected."}
