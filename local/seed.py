"""Idempotently initialize the dedicated local database after Alembic."""
import asyncio
import os
import re
from datetime import datetime, time, timedelta, timezone
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import engine, async_session
from app.models import RaidPrice, Service, ServiceCategory, User, UserRole
from app.models.booster_character import BoosterCharacter
from app.models.game import Game
from app.models.order import Region
from app.schemas.raid import AcceptBooster, RunLeader, RunSells, RunWrite, SeatBuy, SignupWrite
from app.schemas.transaction import ConfirmPayment
from app.services import raid_crew, raid_runs, raid_seats
from app.services.payment_confirmation import confirm_payment
from app.services.raid_prices import price_from_list
import crowd
from demo_profiles import PROFILES

RAID = UUID("11111111-2222-4333-8444-000000000005")


async def example_run(db: AsyncSession) -> None:
    """A run in five days, half full, so that each profile has something to do in it. It is made by the rules of the app, as if each of them had
    done it: only nobody is told."""
    people = {key: await db.scalar(select(User).where(User.discord_id == who.discord_id)) for key, who in {
        **crowd.LOCAL_BOOSTERS, **crowd.BOOSTERS, **crowd.CUSTOMERS}.items()}
    admin, leader = await db.scalar(select(User).where(User.discord_id == PROFILES["admin"][0])), people["booster"]
    prices = {price.name: price for price in await db.scalars(select(RaidPrice).where(RaidPrice.service_id == RAID).order_by(RaidPrice.sort_order))}
    leads = crowd.LOCAL_BOOSTERS["booster"]
    run = await raid_runs.schedule_run(db, RunWrite(
        service_id=RAID, region=Region.EU, start_at=datetime.combine(datetime.now(timezone.utc) + timedelta(days=5), time(19), timezone.utc),
        seats=8, boosters=20, roles={"tank": 2, "healer": 4, "mdps": 6, "rdps": 8},
        leader=RunLeader(user_id=leader.id, character_class=leads.character_class, spec=leads.spec),
        sells=[RunSells(raid_price_id=price.id, price=price.price_eu, max_sold=2 if price.name == "VIP" else None) for price in prices.values()],
    ), admin)
    number = run.number
    await db.commit()

    for key in ("booster", *crowd.IN_THE_EXAMPLE, *crowd.WAIT_IN_THE_EXAMPLE):
        who = {**crowd.LOCAL_BOOSTERS, **crowd.BOOSTERS}[key]
        await raid_crew.sign_up(db, number, SignupWrite(
            character_name=who.character, character_realm=who.realm, faction=crowd.faction_of(key), character_class=who.character_class, spec=who.spec,
            note=crowd.WAIT_IN_THE_EXAMPLE.get(key, ""),
        ), people[key])
        await db.commit()
        if key in crowd.IN_THE_EXAMPLE:
            await raid_crew.accept(db, number, people[key].id, AcceptBooster(), leader)
            await db.commit()

    sold = {line.name: line for line in (await raid_runs.run_of_number(db, number)).prices}
    for key, (seat, item) in {**crowd.SEATS_OF_THE_EXAMPLE, **crowd.PAID_IN_THE_EXAMPLE}.items():
        who, price = crowd.CUSTOMERS[key], sold[seat].price + (sold[item].price if item else 0)
        order = await raid_seats.buy_seat(db, number, SeatBuy(
            price_id=sold[seat].id, item_id=sold[item].id if item else None, character_name=who.character, character_realm=who.realm,
            character_class=who.character_class, faction=crowd.faction_of(key), expected_price=price, expected_to_pay=price,
        ), people[key], "web")
        order.payment_submitted_at = datetime.now(timezone.utc).replace(tzinfo=None)
        if key in crowd.SEATS_OF_THE_EXAMPLE:
            await confirm_payment(db, order, admin, None, ConfirmPayment(payment_code=order.verification_code, left=order.total_gold))
        await db.commit()


# What each booster says that they boost, so that the list of Assign Booster has something to choose by
SPECIALTIES = {
    "booster": "mythic_plus,raid", "booster2": "raid", "booster3": "mythic_plus,pvp", "booster4": "leveling,achievement",
}


async def seed():
    if (engine.url.host, engine.url.database, engine.url.username) != ("db", "ib_local", "ib_owner"):
        raise RuntimeError("Local database required")
    password = os.environ["RUNTIME_PASSWORD"]
    if not re.fullmatch("[0-9a-f]{64}", password):
        raise RuntimeError("Use the local launcher to generate credentials")

    async with engine.begin() as conn:
        if not await conn.scalar(text("SELECT 1 FROM pg_roles WHERE rolname='ib_app'")):
            await conn.exec_driver_sql(f"CREATE ROLE ib_app LOGIN PASSWORD '{password}'")
        await conn.exec_driver_sql("GRANT USAGE ON SCHEMA public TO ib_app")
        await conn.exec_driver_sql("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO ib_app")
        await conn.exec_driver_sql("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO ib_app")

    # All of it is saved at once, although the steps of the example save as they go: a new demo whose first start stops in the middle is still
    # new, and the next start makes it whole
    async with engine.begin() as conn, async_session(bind=conn, join_transaction_mode="create_savepoint") as db:
        is_new = not await db.scalar(select(Service.id).limit(1))  # a demo that somebody uses already gets nobody and nothing else
        others = [
            (None, (who.discord_id, role, who.name)) for role, some in ((UserRole.CUSTOMER, crowd.CUSTOMERS), (UserRole.BOOSTER, crowd.BOOSTERS))
            for who in some.values()
        ] if is_new else []
        for key, (ident, role, name) in [*PROFILES.items(), *others]:
            if not await db.scalar(select(User.id).where(User.discord_id == ident)):
                db.add(User(
                    discord_id=ident, discord_username=name,
                    role=role, roles=list(dict.fromkeys(["customer", role.value])),
                    # The ones without a button go last where boosters are chosen: nobody can answer for them
                    is_guild_member=True, is_available=role == UserRole.BOOSTER and key is not None,
                    # Local Admin needs none here: they are the owner (OWNER_DISCORD_ID in compose.yaml)
                    admin_permissions=[],
                    has_seen_walkthrough=True, booster_specialties=SPECIALTIES.get(key),
                ))
        game_id = await db.scalar(select(Game.id).where(Game.slug == "wow-midnight"))
        if not game_id:
            raise RuntimeError("Missing game from migrations")
        for i, (name, category, price) in enumerate((
            ("Mythic+ 10 · Local", ServiceCategory.MYTHIC_PLUS, 50000),
            ("Raid · Local", ServiceCategory.RAID, 100000),
            ("Arena 2v2 · Local", ServiceCategory.PVP, 25000),
            ("Mythic+ Team · Local", ServiceCategory.MYTHIC_PLUS, 50000),
        ), 1):
            service_id = UUID(f"11111111-2222-4333-8444-00000000000{i}")
            if not await db.get(Service, service_id):
                db.add(Service(
                    id=service_id, game_id=game_id, name=name, category=category,
                    description="A service to try the app with. The gold is not real.", is_active=True,
                    price_eu=price, price_us=price, price_kr=price, price_tw=price,
                    estimated_minutes=30, sort_order=i, default_boosters_required=4 if i == 4 else 1,
                ))
        if is_new:
            raid = Service(
                id=RAID, game_id=game_id, name="The Venomous Abyss Heroic · Local",
                category=ServiceCategory.RAID, description="A raid to try the app with. The gold is not real. It is sold by the seat, in its runs.",
                is_active=True, estimated_minutes=180, sort_order=5, raid_max_players=30, raid_prices=[
                    RaidPrice(
                        kind=kind, name=name, description=text, price_eu=price, price_us=price, price_kr=price, price_tw=price,
                        is_active=True, sort_order=place,
                    ) for place, (kind, name, text, price) in enumerate((
                        ("seat", "VIP", "All the loot of your armor that drops, before anybody else", 1_200_000),
                        ("seat", "Shared loot", "The loot is shared among the customers", 400_000),
                        ("item", "Trinket of the last boss", "If it does not drop, its gold comes back", 200_000),
                    ))
                ],
            )
            price_from_list(raid)
            db.add(raid)
            for key, who in crowd.BOOSTERS.items():
                alt, realm = crowd.PAID_IN.get(key, (None, None))
                db.add(BoosterCharacter(
                    discord_id=who.discord_id, character_name=who.character, character_realm=who.realm, region="eu", faction=crowd.faction_of(key),
                    payment_character_name=alt, payment_character_realm=realm,
                ))
            # It is RUN-1 in the guides. The number that a start took before it stopped would not be given again
            await db.execute(text("ALTER TABLE raid_runs ALTER COLUMN number RESTART"))
            await example_run(db)
        await db.commit()
    await engine.dispose()
    print("Local database and demo accounts ready")


if __name__ == "__main__":
    asyncio.run(seed())
