"""The characters that receive the gold of the customers, for the admins of the payments: the ones of the platform, and the ones of the
advertisers who may collect."""
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.database import get_db
from app.models.audit import AuditAction
from app.models.gold_receiver import GoldReceiver
from app.models.order import Faction, Region
from app.models.user import User
from app.permissions import MANAGE_PAYMENTS, require_permission
from app.services import collected_orders
from app.services.audit_service import log_audit_event
from app.services.collected_notices import announce_moved, announce_permission
from app.services.collected_orders import collecting_character, move_unpaid, why_they_cannot_collect
from app.services.gold_receivers import announce_change, announce_filled, fill_waiting, missing, place
from app.validation import CharacterName, RealmName

router = APIRouter()


class ReceiverCreate(BaseModel):
    region: Region
    faction: Faction
    character_name: CharacterName
    character_realm: RealmName
    advertiser_id: UUID | None = None  # it is theirs, and they collect with it. Null: of the platform


class ReceiverUpdate(BaseModel):
    is_active: bool


class Advertiser(BaseModel):
    id: UUID
    name: str


class ReceiverResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    region: Region
    faction: Faction
    character_name: str
    character_realm: str
    is_active: bool
    is_shown: bool = False  # the first one of its owner that is on for its region and faction: what a new order says
    advertiser: Advertiser | None = None  # null: of the platform


class MissingReceiver(BaseModel):
    region: Region
    faction: Faction
    waiting: int  # orders whose customer does not know whom to pay


class ReceiverList(BaseModel):
    receivers: list[ReceiverResponse]
    missing: list[MissingReceiver]
    advertisers: list[Advertiser] | None  # who can be let to collect. Null: nobody can be yet


@router.get("/gold-receivers", response_model=ReceiverList)
async def list_receivers(admin: User = require_permission(MANAGE_PAYMENTS), db: AsyncSession = Depends(get_db)):
    """The whole list, and what is missing in it."""
    listed, shown = [], set()
    for receiver in await db.scalars(select(GoldReceiver).options(selectinload(GoldReceiver.owner)).order_by(
        GoldReceiver.region, GoldReceiver.faction, GoldReceiver.created_at, GoldReceiver.id,
    )):
        row = _as_listed(receiver, receiver.owner)
        where = (receiver.advertiser_id, receiver.region, receiver.faction)
        row.is_shown = receiver.is_active and where not in shown
        if row.is_shown:
            shown.add(where)
        listed.append(row)
    advertisers = None
    if collected_orders.ADVERTISERS_CAN_COLLECT:
        named = await db.scalars(select(User).where(User.roles.contains(["advertiser"])).order_by(func.lower(User.discord_username)))
        advertisers = [Advertiser(id=one.id, name=one.discord_username) for one in named if not why_they_cannot_collect(one)]
    return ReceiverList(receivers=listed, missing=await missing(db), advertisers=advertisers)


def _as_listed(receiver: GoldReceiver, owner: User | None) -> ReceiverResponse:
    row = ReceiverResponse.model_validate(receiver)
    row.advertiser = owner and Advertiser(id=owner.id, name=owner.discord_username)
    return row


async def _save_change(
    db: AsyncSession, receiver: GoldReceiver, change: str, admin: User, request: Request, tasks: BackgroundTasks,
    owner: User | None = None,
) -> ReceiverResponse:
    """Write down who changed the list, give the orders that waited what there is now, and tell it. The orders that nobody has paid
    leave an advertiser who may not collect there any more. Returns what the page reads of the character."""
    await db.flush()
    await log_audit_event(
        db, AuditAction.ADMIN_SETTING_CHANGED, admin, resource_type="gold_receiver", resource_id=str(receiver.id),
        resource_name=receiver.full_name,
        details={
            "change": change, "region": receiver.region.value, "faction": receiver.faction.value,
            **({"advertiser": owner.discord_username} if owner else {}),
        },
        ip_address=request.client.host if request.client else None,
    )
    filled = await fill_waiting(db)
    await db.commit()
    await announce_change(db, receiver, change, tasks, owner)
    await announce_filled(filled, tasks)
    listed = _as_listed(receiver, owner)
    if owner:
        await announce_moved(db, await move_unpaid(db, owner.id), tasks)
        # An order that somebody else was changing rolls back, and that expires every object: the route goes on with these two
        await db.refresh(owner)
    return listed


async def _locked(db: AsyncSession, receiver_id: UUID) -> GoldReceiver:
    receiver = await db.scalar(select(GoldReceiver).where(GoldReceiver.id == receiver_id).with_for_update())
    if not receiver:
        raise HTTPException(404, "That character is not in the list any more")
    return receiver


@router.post("/gold-receivers", response_model=ReceiverResponse)
async def add_receiver(
    data: ReceiverCreate, request: Request, tasks: BackgroundTasks,
    admin: User = require_permission(MANAGE_PAYMENTS), db: AsyncSession = Depends(get_db),
):
    """Add a character. To change its name, remove it and add another: the orders that show it keep it."""
    owner = None
    if data.advertiser_id:
        if not collected_orders.ADVERTISERS_CAN_COLLECT:
            raise HTTPException(409, "Advertisers cannot collect gold yet: this is not ready in Discord.")
        owner = await db.get(User, data.advertiser_id)
        if not owner:
            raise HTTPException(404, "That advertiser is not here any more")
        if why := why_they_cannot_collect(owner):
            raise HTTPException(400, why)
    receiver, before = GoldReceiver(**data.model_dump()), await collecting_character(db, owner, data.region, data.faction)
    try:
        async with db.begin_nested():
            db.add(receiver)
    except IntegrityError:
        raise HTTPException(409, f"That character is already in the list for {place(data.region, data.faction)}")
    listed = await _save_change(db, receiver, "added", admin, request, tasks, owner)
    await announce_permission(db, owner, data.region, data.faction, before, tasks)
    return listed


@router.patch("/gold-receivers/{receiver_id}", response_model=ReceiverResponse)
async def turn_receiver(
    receiver_id: UUID, data: ReceiverUpdate, request: Request, tasks: BackgroundTasks,
    admin: User = require_permission(MANAGE_PAYMENTS), db: AsyncSession = Depends(get_db),
):
    """Turn a character on or off."""
    receiver = await _locked(db, receiver_id)
    owner = await db.get(User, receiver.advertiser_id) if receiver.advertiser_id else None
    if receiver.is_active != data.is_active:
        before = await collecting_character(db, owner, receiver.region, receiver.faction)
        receiver.is_active = data.is_active
        listed = await _save_change(db, receiver, f"turned {'on' if data.is_active else 'off'}", admin, request, tasks, owner)
        await announce_permission(db, owner, listed.region, listed.faction, before, tasks)
        return listed
    return _as_listed(receiver, owner)


@router.delete("/gold-receivers/{receiver_id}")
async def remove_receiver(
    receiver_id: UUID, request: Request, tasks: BackgroundTasks,
    admin: User = require_permission(MANAGE_PAYMENTS), db: AsyncSession = Depends(get_db),
):
    """Take a character off the list. The orders that show it keep it."""
    receiver = await _locked(db, receiver_id)
    owner = await db.get(User, receiver.advertiser_id) if receiver.advertiser_id else None
    region, faction, before = receiver.region, receiver.faction, await collecting_character(db, owner, receiver.region, receiver.faction)
    await db.delete(receiver)
    await _save_change(db, receiver, "removed", admin, request, tasks, owner)
    await announce_permission(db, owner, region, faction, before, tasks)
    return {"success": True}
