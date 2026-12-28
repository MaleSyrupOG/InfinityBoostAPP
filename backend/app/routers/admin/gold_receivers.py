"""The characters that receive the gold of the customers, for the admins of the payments."""
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.audit import AuditAction
from app.models.gold_receiver import GoldReceiver
from app.models.order import Faction, Region
from app.models.user import User
from app.permissions import MANAGE_PAYMENTS, require_permission
from app.services.audit_service import log_audit_event
from app.services.gold_receivers import announce_change, announce_filled, fill_waiting, missing, place
from app.validation import CharacterName, RealmName

router = APIRouter()


class ReceiverCreate(BaseModel):
    region: Region
    faction: Faction
    character_name: CharacterName
    character_realm: RealmName


class ReceiverUpdate(BaseModel):
    is_active: bool


class ReceiverResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    region: Region
    faction: Faction
    character_name: str
    character_realm: str
    is_active: bool
    is_shown: bool = False  # the first one that is on for its region and faction: what a new order says


class MissingReceiver(BaseModel):
    region: Region
    faction: Faction
    waiting: int  # orders whose customer does not know whom to pay


class ReceiverList(BaseModel):
    receivers: list[ReceiverResponse]
    missing: list[MissingReceiver]


@router.get("/gold-receivers", response_model=ReceiverList)
async def list_receivers(admin: User = require_permission(MANAGE_PAYMENTS), db: AsyncSession = Depends(get_db)):
    """The whole list, and what is missing in it."""
    listed, shown = [], set()
    for receiver in await db.scalars(select(GoldReceiver).order_by(
        GoldReceiver.region, GoldReceiver.faction, GoldReceiver.created_at, GoldReceiver.id,
    )):
        row = ReceiverResponse.model_validate(receiver)
        where = (receiver.region, receiver.faction)
        row.is_shown = receiver.is_active and where not in shown
        if row.is_shown:
            shown.add(where)
        listed.append(row)
    return ReceiverList(receivers=listed, missing=await missing(db))


async def _save_change(
    db: AsyncSession, receiver: GoldReceiver, change: str, admin: User, request: Request, tasks: BackgroundTasks,
) -> None:
    """Write down who changed the list, give the orders that waited what there is now, and tell it."""
    await db.flush()
    await log_audit_event(
        db, AuditAction.ADMIN_SETTING_CHANGED, admin, resource_type="gold_receiver", resource_id=str(receiver.id),
        resource_name=receiver.full_name,
        details={"change": change, "region": receiver.region.value, "faction": receiver.faction.value},
        ip_address=request.client.host if request.client else None,
    )
    filled = await fill_waiting(db)
    await db.commit()
    await announce_change(db, receiver, change, tasks)
    await announce_filled(filled, tasks)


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
    receiver = GoldReceiver(**data.model_dump())
    try:
        async with db.begin_nested():
            db.add(receiver)
    except IntegrityError:
        raise HTTPException(409, f"That character is already in the list for {place(data.region, data.faction)}")
    await _save_change(db, receiver, "added", admin, request, tasks)
    return receiver


@router.patch("/gold-receivers/{receiver_id}", response_model=ReceiverResponse)
async def turn_receiver(
    receiver_id: UUID, data: ReceiverUpdate, request: Request, tasks: BackgroundTasks,
    admin: User = require_permission(MANAGE_PAYMENTS), db: AsyncSession = Depends(get_db),
):
    """Turn a character on or off."""
    receiver = await _locked(db, receiver_id)
    if receiver.is_active != data.is_active:
        receiver.is_active = data.is_active
        await _save_change(db, receiver, f"turned {'on' if data.is_active else 'off'}", admin, request, tasks)
    return receiver


@router.delete("/gold-receivers/{receiver_id}")
async def remove_receiver(
    receiver_id: UUID, request: Request, tasks: BackgroundTasks,
    admin: User = require_permission(MANAGE_PAYMENTS), db: AsyncSession = Depends(get_db),
):
    """Take a character off the list. The orders that show it keep it."""
    receiver = await _locked(db, receiver_id)
    await db.delete(receiver)
    await _save_change(db, receiver, "removed", admin, request, tasks)
    return {"success": True}
