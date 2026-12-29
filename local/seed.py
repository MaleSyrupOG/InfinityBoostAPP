"""Idempotently initialize the dedicated local database after Alembic."""
import asyncio
import os
import re
from uuid import UUID

from sqlalchemy import select, text
from app.database import engine, async_session
from app.models import Service, ServiceCategory, User, UserRole
from app.models.game import Game
from demo_profiles import PROFILES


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
        for ident, role, name in PROFILES.values():
            if not await db.scalar(select(User.id).where(User.discord_id == ident)):
                db.add(User(
                    discord_id=ident, discord_username=name,
                    role=role, roles=list(dict.fromkeys(["customer", role.value])),
                    is_guild_member=True, is_available=role == UserRole.BOOSTER,
                    # Local Admin needs none here: they are the owner (OWNER_DISCORD_ID in compose.yaml)
                    admin_permissions=[],
                    has_seen_walkthrough=True,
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
                    description="Servicio de prueba con oro ficticio.", is_active=True,
                    price_eu=price, price_us=price, price_kr=price, price_tw=price,
                    estimated_minutes=30, sort_order=i, default_boosters_required=4 if i == 4 else 1,
                ))
    await engine.dispose()
    print("Local database and demo accounts ready")


if __name__ == "__main__":
    asyncio.run(seed())
