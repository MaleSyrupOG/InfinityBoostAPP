"""Idempotently initialize the dedicated local database after Alembic."""
import asyncio
import os
import re
from uuid import UUID

from sqlalchemy import select, text
from app.database import engine, async_session
from app.models import RaidPrice, Service, ServiceCategory, User, UserRole
from app.models.game import Game
from app.services.raid_prices import price_from_list
from demo_profiles import PROFILES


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

    async with async_session.begin() as db:
        for key, (ident, role, name) in PROFILES.items():
            if not await db.scalar(select(User.id).where(User.discord_id == ident)):
                db.add(User(
                    discord_id=ident, discord_username=name,
                    role=role, roles=list(dict.fromkeys(["customer", role.value])),
                    is_guild_member=True, is_available=role == UserRole.BOOSTER,
                    # Local Admin needs none here: they are the owner (OWNER_DISCORD_ID in compose.yaml)
                    admin_permissions=[],
                    has_seen_walkthrough=True, booster_specialties=SPECIALTIES.get(key),
                ))
        game_id = await db.scalar(select(Game.id).where(Game.slug == "wow-midnight"))
        if not game_id:
            raise RuntimeError("Missing game from migrations")
        is_new = not await db.scalar(select(Service.id).limit(1))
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
                    description="Servicio de prueba con oro ficticio.", is_active=True,
                    price_eu=price, price_us=price, price_kr=price, price_tw=price,
                    estimated_minutes=30, sort_order=i, default_boosters_required=4 if i == 4 else 1,
                ))
        if is_new:  # a demo that somebody uses already gets no other service: its raids are made in the panel
            raid = Service(
                id=UUID("11111111-2222-4333-8444-000000000005"), game_id=game_id, name="The Venomous Abyss Heroic · Local",
                category=ServiceCategory.RAID, description="Raid de prueba con oro ficticio. Se vende por plazas, en sus runs.",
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
    await engine.dispose()
    print("Local database and demo accounts ready")


if __name__ == "__main__":
    asyncio.run(seed())
