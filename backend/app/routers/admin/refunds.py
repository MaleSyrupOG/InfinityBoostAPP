"""The gold that goes back to the customers, for the admins of the payments: they are the ones who give it, and the page of an order is not
for whoever only does that."""
from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.order import Faction, OrderStatus, Region
from app.models.user import User
from app.permissions import MANAGE_PAYMENTS, require_permission, who_else_writes
from app.schemas.order import RefundSummary
from app.schemas.raid import SeatOfOrder
from app.services.raid_seats import say_which_seat
from app.services.refunds_to_give import How, to_give_back

router = APIRouter()


class ToWrite(BaseModel):
    """What whoever writes down the gold of an order needs of it, where nobody has done it."""
    total_gold: int
    verification_code: str


class RefundRow(BaseModel):
    """What whoever gives it needs: to whom, where in the game, how much and why."""
    id: UUID
    order_number: str
    status: OrderStatus
    service_name: str
    character_name: str
    character_realm: str
    region: Region
    faction: Faction
    customer: str
    customer_id: UUID
    advertiser_id: UUID | None
    advertiser: str | None  # only if they collected the order
    gold: int
    since: datetime
    how: How
    refund: RefundSummary | None  # with its code. None: it is written down by hand, or it cannot be given yet
    gold_to_give: int  # what is written down by hand, as in the page of the order
    gold_paid: int  # and what is written down of it already: whoever writes more says that they saw it (services/ledger.py)
    to_write: ToWrite | None  # the gold of its order goes first
    another_writes: str | None  # why another admin gives it, for whoever asks
    seat: SeatOfOrder | None = None


class RefundList(BaseModel):
    refunds: list[RefundRow]


@router.get("/refunds", response_model=RefundList)
async def list_refunds(admin: User = require_permission(MANAGE_PAYMENTS), db: AsyncSession = Depends(get_db)):
    """Every refund that waits: the ones that nobody has given, and the ones whose customer has not confirmed that they have it."""
    waiting = await to_give_back(db)
    others = await who_else_writes(db, admin, *(one.order for one in waiting))
    rows = [RefundRow(
        id=order.id, order_number=order.order_number, status=order.status, service_name=order.sold_as(order.service),
        character_name=order.character_name, character_realm=order.character_realm, region=order.region, faction=order.faction,
        customer=order.customer.discord_username, customer_id=order.customer_id, advertiser_id=order.advertiser_id,
        advertiser=order.advertiser.discord_username if order.was_collected else None,
        gold=one.gold, since=one.since, how=one.how, refund=order.refund, gold_to_give=one.gold if one.how == "by_hand" else 0,
        gold_paid=order.gold_paid or 0, another_writes=others.get(order.id),
        to_write=ToWrite(total_gold=order.total_gold, verification_code=order.verification_code) if one.how == "unwritten" else None,
    ) for one in waiting for order in [one.order]]
    await say_which_seat(db, *zip((one.order for one in waiting), rows))
    return RefundList(refunds=rows)
