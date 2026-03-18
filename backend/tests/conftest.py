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
- Each test gets its own session (function-scoped).  API endpoints that
  call ``session.commit()`` write to the real database.  Data created by
  tests accumulates (each test uses unique IDs to avoid collisions).
"""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timedelta, timezone

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

# Disable bot webhook in test environment to prevent background tasks from failing
os.environ["BOT_WEBHOOK_URL"] = ""
os.environ["BOT_API_KEY"] = ""

from app.config import get_settings
get_settings.cache_clear()
_test_settings = get_settings()
_test_settings.bot_webhook_url = ""
_test_settings.bot_api_key = ""

from app.database import Base, get_db
from app.models import User, UserRole, Service, ServiceCategory  # noqa: F401
from app.services.auth import create_access_token


def _utc_now_naive() -> datetime:
    """Return current UTC time as a naive datetime.

    The model defaults use ``datetime.now(timezone.utc)`` which produces
    timezone-aware datetimes, but the DB columns are ``TIMESTAMP WITHOUT
    TIME ZONE``.  asyncpg rejects the mismatch, so test fixtures must
    supply naive UTC values explicitly.
    """
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ---------------------------------------------------------------------------
# Database engine (session-scoped: created once, shared across all tests)
# ---------------------------------------------------------------------------

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")

# Production database names that must NEVER be targeted by tests.
# The test suite runs DROP SCHEMA CASCADE which destroys ALL data.
_FORBIDDEN_DB_NAMES = frozenset({"wow_pos", "infinityboost", "production"})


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
    db_name = TEST_DATABASE_URL.rsplit("/", 1)[-1].split("?")[0]
    if db_name in _FORBIDDEN_DB_NAMES:
        pytest.fail(
            f"REFUSING to run tests against database '{db_name}'. "
            f"Tests use DROP SCHEMA CASCADE which destroys ALL data. "
            f"Use a dedicated test database (e.g. infinityboost_test)."
        )

    engine = create_async_engine(TEST_DATABASE_URL, echo=False, poolclass=NullPool)

    # Fresh schema every test run.  DROP SCHEMA CASCADE removes tables *and*
    # PostgreSQL enum types; plain metadata.drop_all leaves enum types behind
    # which causes "duplicate key" errors on subsequent CREATE TYPE statements.
    async with engine.begin() as conn:
        await conn.execute(text("DROP SCHEMA public CASCADE"))
        await conn.execute(text("CREATE SCHEMA public"))
        await conn.run_sync(Base.metadata.create_all)

    yield engine

    # Teardown: drop everything and dispose
    async with engine.begin() as conn:
        await conn.execute(text("DROP SCHEMA public CASCADE"))
        await conn.execute(text("CREATE SCHEMA public"))
    await engine.dispose()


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
        discord_id="test_customer_100001",
        discord_username="TestCustomer",
        role=UserRole.CUSTOMER,
        roles=["customer"],
        is_guild_member=True,
        created_at=now,
        updated_at=now,
    )
    booster = User(
        id=uuid.uuid4(),
        discord_id="test_booster_100002",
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
        discord_id="test_booster2_100004",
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
        discord_id="test_admin_100003",
        discord_username="TestAdmin",
        role=UserRole.ADMIN,
        roles=["customer", "admin"],
        is_guild_member=True,
        admin_permissions=["*"],
        created_at=now,
        updated_at=now,
    )
    advertiser = User(
        id=uuid.uuid4(),
        discord_id="test_advertiser_100005",
        discord_username="TestAdvertiser",
        role=UserRole.ADVERTISER,
        roles=["customer", "advertiser"],
        is_guild_member=True,
        created_at=now,
        updated_at=now,
    )
    service = Service(
        id=uuid.uuid4(),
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

    async with session_factory() as session:
        session.add_all([customer, booster, booster2, admin, advertiser, service])
        await session.commit()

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
async def db_session(session_factory, _seed_data):
    """Provide a database session for each test.

    Depends on _seed_data to ensure users/services exist before any test.
    With NullPool each session opens a fresh connection; no stale caches.
    Endpoint commits persist; tests that create data should use unique IDs.
    """
    async with session_factory() as session:
        yield session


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
    """Create a JWT access token using the app's own token generator."""
    return create_access_token({"sub": discord_id}, expires_delta)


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
async def bot_client(test_app):
    """Async HTTP client with bot API key for /bot/ endpoints."""
    from app.config import get_settings
    transport = httpx.ASGITransport(app=test_app)
    headers = {"X-Bot-Key": get_settings().bot_api_key}
    async with httpx.AsyncClient(
        transport=transport, base_url="http://localhost", headers=headers
    ) as c:
        yield c
