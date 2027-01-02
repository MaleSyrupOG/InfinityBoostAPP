"""The price list of a raid, and the rule that nobody sells one without a run."""
from collections.abc import Iterable, Sequence

from fastapi import HTTPException
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models.marketing import Bundle, BundleItem
from app.models.order import Region
from app.models.raid import ENDED, RaidPrice, RaidRun, RaidRunPrice, RaidSeat
from app.models.service import Service
from app.schemas.raid import RaidPriceWrite

_WRITTEN = ("name", "description", *(f"price_{region.value}" for region in Region), "is_active")


def only_in_runs(service: Service | None) -> str | None:
    """Why this service is not ordered like any other. None: it is not a raid."""
    if service is None or service.raid_max_players is None:
        return None
    return f"{service.name} is only sold in its runs: {get_settings().frontend_url.rstrip('/')}/raids?raid={service.id}"


def refuse_raids(*services: Service | None) -> None:
    """Whatever creates an order that is not a seat of a run calls it, with everything that it sells (test_only_in_runs.py)."""
    for service in services:
        if why := only_in_runs(service):
            raise HTTPException(400, why)


def price_from_list(service: Service) -> None:
    """What a raid costs in the catalogues is its cheapest seat of each region, so the filters and the sales work for it too.
    0 where no seat is sold. Call it after any change of its list."""
    for region in Region:
        column = f"price_{region.value}"
        costs = [getattr(price, column) for price in service.raid_prices if price.kind == "seat" and price.is_active]
        setattr(service, column, min(filter(None, costs), default=0))


def new_list(rows: Iterable[RaidPriceWrite]) -> list[RaidPrice]:
    return [
        RaidPrice(kind=row.kind, sort_order=place, **row.model_dump(include=set(_WRITTEN))) for place, row in enumerate(rows)
    ]


def as_logged(prices: Iterable[RaidPrice]) -> list[dict]:
    """A price list as the audit log keeps it."""
    return [{"kind": price.kind, **{field: getattr(price, field) for field in _WRITTEN}} for price in prices]


async def save_price_list(db: AsyncSession, service: Service, rows: Sequence[RaidPriceWrite]) -> None:
    """The list is now these rows, in this order. What is missing is deleted, or refused if somebody bought it.

    The service is locked, with its list read. A row is known by its id or, from a file, by its name.
    """
    by_id = {price.id: price for price in service.raid_prices}
    # A new row can take the name that another one leaves
    said = {row.id for row in rows}
    by_name = {(price.kind, price.name.casefold()): price for price in service.raid_prices if price.id not in said}
    now = []
    for row in rows:
        price = by_id.get(row.id) if row.id else by_name.get((row.kind, row.name.casefold()))
        if row.id and (price is None or price.kind != row.kind):
            raise HTTPException(409, f"“{row.name}” is not in this list any more. Load the page again to see it")
        now.append(price or RaidPrice(kind=row.kind))
    gone = [price for price in service.raid_prices if price not in now]
    if gone:
        sold = await db.scalar(
            select(RaidPrice.name)
            .join(RaidRunPrice, RaidRunPrice.raid_price_id == RaidPrice.id)
            .join(RaidSeat, or_(RaidSeat.run_price_id == RaidRunPrice.id, RaidSeat.item_id == RaidRunPrice.id))
            .where(RaidPrice.id.in_([price.id for price in gone])).limit(1)
        )
        if sold:
            raise HTTPException(409, f"“{sold}” was sold, and its orders say what they bought. Turn it off instead")
    for place, (price, row) in enumerate(zip(now, rows)):
        for field in _WRITTEN:
            setattr(price, field, getattr(row, field))
        price.sort_order = place
    service.raid_prices = now
    price_from_list(service)


async def runs_of(db: AsyncSession, service_id, *where) -> list[RaidRun]:
    return list(await db.scalars(select(RaidRun).where(RaidRun.service_id == service_id, *where).order_by(RaidRun.number)))


def named(runs: Sequence[RaidRun]) -> str:
    """Some runs in a refusal, and not a hundred."""
    return ", ".join(run.name for run in runs[:5]) + (f" and {len(runs) - 5} more" if len(runs) > 5 else "")


async def refuse_new_size(db: AsyncSession, service: Service, players: int | None) -> None:
    """How many players fit in a raid changes, or a service becomes a raid or stops being one. The service is locked."""
    if players == service.raid_max_players:
        return
    if service.raid_max_players is None:
        bundles = (await db.scalars(
            select(Bundle.name).where(Bundle.id.in_(select(BundleItem.bundle_id).where(BundleItem.service_id == service.id)))
            .order_by(Bundle.name)
        )).all()
        if bundles:
            raise HTTPException(
                409, f"These bundles include this service: {', '.join(bundles)}. A raid is only sold in its runs, so take it out "
                     "of them first",
            )
    elif players is None:
        if runs := await runs_of(db, service.id):
            raise HTTPException(409, f"This raid has runs ({named(runs)}), so it stays a raid")
    elif full := await runs_of(db, service.id, RaidRun.status.not_in(ENDED), RaidRun.seats + RaidRun.boosters > players):
        raise HTTPException(
            409, f"{full[0].name} has {full[0].seats + full[0].boosters} people, with its seats and its boosters: they would "
                 f"not fit in {players}",
        )
