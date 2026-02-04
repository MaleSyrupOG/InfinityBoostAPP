"""Pytest fixtures for backend integration tests.

Provides:
- Async database engine and session against a real PostgreSQL test database
- FastAPI test app with dependency overrides
- User factories for customer, booster, and admin roles
- JWT token factories using the app's own create_access_token
- Pre-authenticated HTTP clients for each role
- Common test data fixtures (services)
"""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timedelta, timezone

import httpx
import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.database import Base, get_db
from app.models import User, UserRole, Service, ServiceCategory  # noqa: F401 -- import triggers all model registration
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


@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def db_engine():
    """Create async engine, drop/create all tables, yield, then clean up."""
    if not TEST_DATABASE_URL:
        pytest.skip(
            "TEST_DATABASE_URL environment variable not set. "
            "Expected format: postgresql+asyncpg://user:pass@host:port/dbname"
        )

    engine = create_async_engine(TEST_DATABASE_URL, echo=False)

    # Fresh schema every test run
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    yield engine

    # Teardown: drop tables and dispose
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()


# ---------------------------------------------------------------------------
# Per-test database session (rollback after each test for isolation)
# ---------------------------------------------------------------------------


@pytest_asyncio.fixture(loop_scope="session")
async def db_session(db_engine):
    """Provide a transactional database session that rolls back after each test."""
    session_factory = async_sessionmaker(
        db_engine, class_=AsyncSession, expire_on_commit=False
    )
    async with session_factory() as session:
        yield session
        await session.rollback()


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
# User factory fixtures
# ---------------------------------------------------------------------------


@pytest_asyncio.fixture(loop_scope="session")
async def customer_user(db_session):
    """Create and return a customer user."""
    now = _utc_now_naive()
    user = User(
        id=uuid.uuid4(),
        discord_id="test_customer_100001",
        discord_username="TestCustomer",
        role=UserRole.CUSTOMER,
        is_guild_member=True,
        created_at=now,
        updated_at=now,
    )
    db_session.add(user)
    await db_session.flush()
    return user


@pytest_asyncio.fixture(loop_scope="session")
async def booster_user(db_session):
    """Create and return a booster user."""
    now = _utc_now_naive()
    user = User(
        id=uuid.uuid4(),
        discord_id="test_booster_100002",
        discord_username="TestBooster",
        role=UserRole.BOOSTER,
        is_guild_member=True,
        is_available=True,
        created_at=now,
        updated_at=now,
    )
    db_session.add(user)
    await db_session.flush()
    return user


@pytest_asyncio.fixture(loop_scope="session")
async def admin_user(db_session):
    """Create and return an admin user."""
    now = _utc_now_naive()
    user = User(
        id=uuid.uuid4(),
        discord_id="test_admin_100003",
        discord_username="TestAdmin",
        role=UserRole.ADMIN,
        is_guild_member=True,
        created_at=now,
        updated_at=now,
    )
    db_session.add(user)
    await db_session.flush()
    return user


# ---------------------------------------------------------------------------
# JWT token factories
# ---------------------------------------------------------------------------


def make_token(discord_id: str, expires_delta: timedelta | None = None) -> str:
    """Create a JWT access token using the app's own token generator."""
    return create_access_token({"sub": discord_id}, expires_delta)


@pytest_asyncio.fixture(loop_scope="session")
async def customer_token(customer_user) -> str:
    """JWT token for the customer user."""
    return make_token(customer_user.discord_id)


@pytest_asyncio.fixture(loop_scope="session")
async def booster_token(booster_user) -> str:
    """JWT token for the booster user."""
    return make_token(booster_user.discord_id)


@pytest_asyncio.fixture(loop_scope="session")
async def admin_token(admin_user) -> str:
    """JWT token for the admin user."""
    return make_token(admin_user.discord_id)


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
async def admin_client(test_app, admin_token):
    """Async HTTP client authenticated as an admin."""
    transport = httpx.ASGITransport(app=test_app)
    headers = {"Authorization": f"Bearer {admin_token}"}
    async with httpx.AsyncClient(
        transport=transport, base_url="http://localhost", headers=headers
    ) as c:
        yield c


# ---------------------------------------------------------------------------
# Common data fixtures
# ---------------------------------------------------------------------------


@pytest_asyncio.fixture(loop_scope="session")
async def test_service(db_session):
    """Create and return a realistic test service."""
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
        created_at=_utc_now_naive(),
    )
    db_session.add(service)
    await db_session.flush()
    return service
