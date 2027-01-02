"""Pytest fixtures for backend integration tests.

Provides:
- Async database engine and session against a real PostgreSQL test database
- FastAPI test app with dependency overrides
- User factories for customer, booster, and admin roles
- JWT token factories using the app's own create_access_token
- Pre-authenticated HTTP clients for each role
- Common test data fixtures (services)

Architecture:
- NullPool eliminates connection-pool reuse issues that cause stale
  prepared-statement caches in asyncpg after schema resets.
- Seed data (users, services) is committed once at session start.
- Each test runs inside a SAVEPOINT that is rolled back after the test
  completes, providing full isolation without accumulating data.
- ``session.commit()`` inside endpoints commits only the SAVEPOINT,
  and a fresh nested transaction is started automatically.
"""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timedelta, timezone

import httpx
import pytest
import pytest_asyncio
import sqlalchemy
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

# Disable bot webhook in test environment to prevent background tasks from failing
os.environ["BOT_WEBHOOK_URL"] = ""
os.environ["BOT_API_KEY"] = "test-bot-api-key-12345"

# Forward TEST_REDIS_URL to the config key the app reads (REDIS_URL).
# Without this, the app connects to localhost:6379 which fails in CI/tunnel setups.
if os.environ.get("TEST_REDIS_URL"):
    os.environ["REDIS_URL"] = os.environ["TEST_REDIS_URL"]

from app.config import get_settings
get_settings.cache_clear()
_test_settings = get_settings()
_test_settings.bot_webhook_url = ""
_test_settings.bot_api_key = "test-bot-api-key-12345"

# Redis: the lazy proxy in app.redis reads settings on first access,
# so the REDIS_URL override above is automatically picked up.

from app.database import Base, get_db
import app.models  # noqa: F401 — import all models to register with Base.metadata
from app.models import AdvertiserTier, ReferralRewardConfig, TierConfig, User, UserRole, Service, ServiceCategory
from app.models.game import Game
from app.permissions import ALL_PERMISSIONS
from app.services.auth import create_access_token


def _utc_now_naive() -> datetime:
    """Return current UTC time as a naive datetime.

    The model defaults use ``datetime.now(timezone.utc)`` which produces
    timezone-aware datetimes, but the DB columns are ``TIMESTAMP WITHOUT
    TIME ZONE``.  asyncpg rejects the mismatch, so test fixtures must
    supply naive UTC values explicitly.
    """
    return datetime.now(timezone.utc).replace(tzinfo=None)


# What an advertiser earns in each tier (basis points), the orders in 30 days that lead to it and the part of them that
# is completed. A real database gets these rows from its migrations, and the tests make their tables without them.
ADVERTISER_TIER_ROWS = {
    AdvertiserTier.BRONZE: (1500, 0, 0.0), AdvertiserTier.SILVER: (2000, 10, 0.80), AdvertiserTier.GOLD: (2500, 25, 0.85),
    AdvertiserTier.PLATINUM: (3000, 50, 0.90), AdvertiserTier.DIAMOND: (3200, None, 0.90),
}

# ---------------------------------------------------------------------------
# Database engine (session-scoped: created once, shared across all tests)
# ---------------------------------------------------------------------------

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")

_found: dict = {}  # once a test asks for the database: its engine, and how many rows each table has between two files

# Production database names that must NEVER be targeted by tests.
# The test suite runs DROP SCHEMA CASCADE which destroys ALL data.
_FORBIDDEN_DB_NAMES = frozenset({"wow_pos", "infinityboost", "production", "ib_local"})


@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def db_engine():
    """Create async engine, reset schema, create all tables, yield, tear down.

    Uses NullPool so that each ``engine.connect()`` opens a fresh TCP
    connection to PostgreSQL and each ``.close()`` disconnects immediately.
    This avoids asyncpg's per-connection prepared-statement cache causing
    stale-OID errors after the schema reset.
    """
    if not TEST_DATABASE_URL:
        pytest.skip(
            "TEST_DATABASE_URL environment variable not set. "
            "Expected format: postgresql+asyncpg://user:pass@host:port/dbname"
        )

    # Safety: refuse to run against production databases
    db_name = (sqlalchemy.engine.make_url(TEST_DATABASE_URL).database or "").lower()
    if db_name in _FORBIDDEN_DB_NAMES or not (
        db_name == "test" or db_name.endswith("_test") or db_name.startswith("test_")
    ):
        pytest.fail(
            f"REFUSING to run tests against database '{db_name}'. "
            f"Tests use DROP SCHEMA CASCADE which destroys ALL data. "
            f"Use a dedicated test database (e.g. infinityboost_test)."
        )

    engine = create_async_engine(
        TEST_DATABASE_URL, echo=False, poolclass=NullPool,
        connect_args={"timeout": 300, "command_timeout": 120},
    )

    # Fresh schema every test run.  DROP SCHEMA CASCADE removes tables *and*
    # PostgreSQL enum types; plain metadata.drop_all leaves enum types behind
    # which causes "duplicate key" errors on subsequent CREATE TYPE statements.
    async with engine.begin() as conn:
        await conn.execute(text("DROP SCHEMA public CASCADE"))
        await conn.execute(text("CREATE SCHEMA public"))
        await conn.run_sync(Base.metadata.create_all)
        # Create sequences that Alembic migrations add outside of SQLAlchemy models
        await conn.execute(text("CREATE SEQUENCE IF NOT EXISTS order_number_seq START WITH 1 INCREMENT BY 1"))

    _found.update(engine=engine, rows=await _rows(engine))
    yield engine
    _found.clear()

    # Teardown: drop everything and dispose
    async with engine.begin() as conn:
        await conn.execute(text("DROP SCHEMA public CASCADE"))
        await conn.execute(text("CREATE SCHEMA public"))
    await engine.dispose()


# ---------------------------------------------------------------------------
# Each file leaves the database as it found it
# ---------------------------------------------------------------------------


async def _rows(engine) -> dict[str, int]:
    tables = " UNION ALL ".join(f"SELECT '{name}', count(*) FROM {name}" for name in Base.metadata.tables)
    async with engine.connect() as conn:
        return dict(tuple(row) for row in await conn.execute(text(tables)))


@pytest_asyncio.fixture(scope="module", loop_scope="session", autouse=True)
async def _nothing_is_left(request):
    """A test that opens its own connections saves what it writes, and takes it away in the end. What it forgets would only break
    another file, and only in some orders: the suite runs whole in one place and in parts in another."""
    yield
    if _found:
        before, _found["rows"] = _found["rows"], await _rows(_found["engine"])
        left = {name: f"{before[name]} -> {rows}" for name, rows in _found["rows"].items() if rows != before[name]}
        assert not left, f"{request.node.name} changed how many rows there are: {left}"


# ---------------------------------------------------------------------------
# Rate limiter reset (prevents 429s accumulating across tests)
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _reset_rate_limiters():
    """Clear all in-memory rate limiter state before each test."""
    from app.middleware import (
        BoundedRateLimiter,
        good_partner_keys,
        rate_limit_auth,
        rate_limit_strict,
        rate_limit_submissions,
        rate_limit_uploads,
        rate_limit_evidence,
        rate_limit_orders,
        rate_limit_advertiser_orders,
        rate_limit_admin_mutations,
        rate_limit_payment_mutations,
        rate_limit_partner,
    )
    from app.websocket import manager
    global_limiter = BoundedRateLimiter.get_instance()
    if global_limiter is not None:
        global_limiter.requests.clear()
    good_partner_keys.clear()
    for limiter in (
        rate_limit_auth,
        rate_limit_strict,
        rate_limit_submissions,
        rate_limit_uploads,
        rate_limit_evidence,
        rate_limit_orders,
        rate_limit_advertiser_orders,
        rate_limit_admin_mutations,
        rate_limit_payment_mutations,
        rate_limit_partner,
    ):
        limiter._hits.clear()
    manager.opened._hits.clear()


# ---------------------------------------------------------------------------
# Session factory
# ---------------------------------------------------------------------------


@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def session_factory(db_engine):
    """Return a session factory bound to the test engine."""
    return async_sessionmaker(
        db_engine, class_=AsyncSession, expire_on_commit=False
    )


# ---------------------------------------------------------------------------
# Seed data: users and services created once for the entire test session
# ---------------------------------------------------------------------------


@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def _seed_data(session_factory):
    """Insert shared seed data (users, services) once for the entire session."""
    now = _utc_now_naive()

    customer = User(
        id=uuid.uuid4(),
        discord_id="900000000000100001",
        discord_username="TestCustomer",
        role=UserRole.CUSTOMER,
        roles=["customer"],
        is_guild_member=True,
        created_at=now,
        updated_at=now,
    )
    booster = User(
        id=uuid.uuid4(),
        discord_id="900000000000100002",
        discord_username="TestBooster",
        role=UserRole.BOOSTER,
        roles=["customer", "booster"],
        is_guild_member=True,
        is_available=True,
        created_at=now,
        updated_at=now,
    )

    booster2 = User(
        id=uuid.uuid4(),
        discord_id="900000000000100004",
        discord_username="TestBooster2",
        role=UserRole.BOOSTER,
        roles=["customer", "booster"],
        is_guild_member=True,
        is_available=True,
        created_at=now,
        updated_at=now,
    )
    admin = User(
        id=uuid.uuid4(),
        discord_id="900000000000100003",
        discord_username="TestAdmin",
        role=UserRole.ADMIN,
        roles=["customer", "admin"],
        is_guild_member=True,
        admin_permissions=ALL_PERMISSIONS,
        created_at=now,
        updated_at=now,
    )
    advertiser = User(
        id=uuid.uuid4(),
        discord_id="900000000000100005",
        discord_username="TestAdvertiser",
        role=UserRole.ADVERTISER,
        roles=["customer", "advertiser"],
        is_guild_member=True,
        created_at=now,
        updated_at=now,
    )
    # With a game, as in the real catalogue: an answer that shows it without reading it before fails here too.
    game = Game(id=uuid.uuid4(), name="World of Warcraft", slug="seeded-wow", created_at=now)
    service = Service(
        id=uuid.uuid4(),
        game_id=game.id,
        name="Mythic+ 10 Carry",
        category=ServiceCategory.MYTHIC_PLUS,
        description="Full Mythic+10 dungeon carry with loot trading.",
        price_eu=50000,
        price_us=45000,
        is_active=True,
        sort_order=1,
        estimated_minutes=30,
        created_at=now,
    )

    tiers = [
        TierConfig(
            tier_level=tier, display_name=tier.value.capitalize(), commission_rate_bp=rate, min_orders_30d=orders,
            min_completion_rate=completed, color="#CD7F32", sort_order=number, created_at=now, updated_at=now,
        ) for number, (tier, (rate, orders, completed)) in enumerate(ADVERTISER_TIER_ROWS.items(), 1)
    ]

    reward = ReferralRewardConfig(rate_bp=1000, max_gold=50_000, is_active=True, updated_at=now)

    async with session_factory() as session:
        session.add_all([customer, booster, booster2, admin, advertiser, game, reward, *tiers])
        await session.flush()
        session.add(service)
        await session.commit()
    _found["rows"] = await _rows(_found["engine"])

    return {
        "customer": customer,
        "booster": booster,
        "booster2": booster2,
        "admin": admin,
        "advertiser": advertiser,
        "service": service,
    }


# ---------------------------------------------------------------------------
# Expose seed data as individual session-scoped fixtures
# ---------------------------------------------------------------------------


@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def customer_user(_seed_data):
    """The customer user created during seed."""
    return _seed_data["customer"]


@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def booster_user(_seed_data):
    """The booster user created during seed."""
    return _seed_data["booster"]


@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def booster2_user(_seed_data):
    """A second booster user created during seed."""
    return _seed_data["booster2"]


@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def admin_user(_seed_data):
    """The admin user created during seed."""
    return _seed_data["admin"]


@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def advertiser_user(_seed_data):
    """The advertiser user created during seed."""
    return _seed_data["advertiser"]


@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def test_service(_seed_data):
    """The service created during seed."""
    return _seed_data["service"]


# ---------------------------------------------------------------------------
# Per-test database session
# ---------------------------------------------------------------------------


@pytest_asyncio.fixture(loop_scope="session")
async def db_session(db_engine, _seed_data):
    """Provide a database session with SAVEPOINT rollback for test isolation.

    Each test runs inside a nested transaction (SAVEPOINT).  When the test
    finishes the savepoint is rolled back, undoing any data the test created
    while preserving the session-scoped seed data.

    API endpoints that call ``session.commit()`` only commit the savepoint,
    not the outer transaction, because we intercept ``after_transaction_end``
    to restart a fresh nested transaction whenever a commit/rollback occurs.

    Depends on _seed_data to ensure users/services exist before any test.
    """
    conn = await db_engine.connect()
    txn = await conn.begin()

    session = AsyncSession(bind=conn, expire_on_commit=False)
    # Start a SAVEPOINT; commits inside the test commit only this savepoint
    nested = await conn.begin_nested()

    # When the SAVEPOINT is committed/rolled-back inside a test (e.g. via
    # session.commit()), automatically start a fresh one so subsequent
    # statements still run inside a SAVEPOINT.
    @sqlalchemy.event.listens_for(session.sync_session, "after_transaction_end")
    def _restart_savepoint(sess, trans):
        nonlocal nested
        if conn.closed:
            return
        if not nested.is_active:
            nested = conn.sync_connection.begin_nested()

    yield session

    await session.close()
    await txn.rollback()
    await conn.close()


# ---------------------------------------------------------------------------
# FastAPI test app with dependency override
# ---------------------------------------------------------------------------


@pytest_asyncio.fixture(loop_scope="session")
async def test_app(db_session):
    """Return the FastAPI app with get_db overridden to use the test session."""
    from app.main import app

    async def _override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    yield app
    app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# Unauthenticated HTTP client
# ---------------------------------------------------------------------------


@pytest_asyncio.fixture(loop_scope="session")
async def client(test_app):
    """Async HTTP client bound to the test app (no auth headers)."""
    transport = httpx.ASGITransport(app=test_app)
    async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as c:
        yield c


# ---------------------------------------------------------------------------
# JWT token factories
# ---------------------------------------------------------------------------


def make_token(discord_id: str, expires_delta: timedelta | None = None) -> str:
    """A token made as the app makes it. It outlives a slow run: the ones of the clients are made once for all the tests, and the app gives 15 minutes."""
    return create_access_token({"sub": discord_id}, expires_delta or timedelta(hours=6))


def channel_id(ago: timedelta = timedelta(), number: int = 0) -> str:
    """The id of a channel that Discord made then: the id says when."""
    since = datetime.now(timezone.utc) - ago - datetime(2015, 1, 1, tzinfo=timezone.utc)
    return str((since // timedelta(milliseconds=1) << 22) + number)


@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def customer_token(customer_user) -> str:
    """JWT token for the customer user."""
    return make_token(customer_user.discord_id)


@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def booster_token(booster_user) -> str:
    """JWT token for the booster user."""
    return make_token(booster_user.discord_id)


@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def booster2_token(booster2_user) -> str:
    """JWT token for the second booster user."""
    return make_token(booster2_user.discord_id)


@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def admin_token(admin_user) -> str:
    """JWT token for the admin user."""
    return make_token(admin_user.discord_id)


@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def advertiser_token(advertiser_user) -> str:
    """JWT token for the advertiser user."""
    return make_token(advertiser_user.discord_id)


# ---------------------------------------------------------------------------
# Authenticated HTTP clients (one per role)
# ---------------------------------------------------------------------------


@pytest_asyncio.fixture(loop_scope="session")
async def customer_client(test_app, customer_token):
    """Async HTTP client authenticated as a customer."""
    transport = httpx.ASGITransport(app=test_app)
    headers = {"Authorization": f"Bearer {customer_token}"}
    async with httpx.AsyncClient(
        transport=transport, base_url="http://localhost", headers=headers
    ) as c:
        yield c


@pytest_asyncio.fixture(loop_scope="session")
async def booster_client(test_app, booster_token):
    """Async HTTP client authenticated as a booster."""
    transport = httpx.ASGITransport(app=test_app)
    headers = {"Authorization": f"Bearer {booster_token}"}
    async with httpx.AsyncClient(
        transport=transport, base_url="http://localhost", headers=headers
    ) as c:
        yield c


@pytest_asyncio.fixture(loop_scope="session")
async def booster2_client(test_app, booster2_token):
    """Async HTTP client authenticated as a second booster."""
    transport = httpx.ASGITransport(app=test_app)
    headers = {"Authorization": f"Bearer {booster2_token}"}
    async with httpx.AsyncClient(
        transport=transport, base_url="http://localhost", headers=headers
    ) as c:
        yield c


@pytest_asyncio.fixture(loop_scope="session")
async def admin_client(test_app, admin_token):
    """Async HTTP client authenticated as an admin."""
    transport = httpx.ASGITransport(app=test_app)
    headers = {"Authorization": f"Bearer {admin_token}"}
    async with httpx.AsyncClient(
        transport=transport, base_url="http://localhost", headers=headers
    ) as c:
        yield c


@pytest.fixture
def the_owner(monkeypatch, admin_user):
    """The admin of the tests is the owner of the website: Rates & Rewards are only for them to change."""
    monkeypatch.setattr(get_settings(), "owner_discord_id", admin_user.discord_id)


@pytest_asyncio.fixture(loop_scope="session")
async def advertiser_client(test_app, advertiser_token):
    """Async HTTP client authenticated as an advertiser."""
    transport = httpx.ASGITransport(app=test_app)
    headers = {"Authorization": f"Bearer {advertiser_token}"}
    async with httpx.AsyncClient(
        transport=transport, base_url="http://localhost", headers=headers
    ) as c:
        yield c


@pytest_asyncio.fixture(loop_scope="session")
async def bot_client(test_app, admin_user):
    """The bot, while the admin of the tests types the commands. The routes of the admins read who it is, and a test about
    somebody else sends another `admin_discord_id` (test_discord_admins.py has the bot on its own)."""
    from app.config import get_settings
    transport = httpx.ASGITransport(app=test_app)
    headers = {"X-Bot-Key": get_settings().bot_api_key}
    async with httpx.AsyncClient(
        transport=transport, base_url="http://localhost", headers=headers, params={"admin_discord_id": admin_user.discord_id},
    ) as c:
        yield c
