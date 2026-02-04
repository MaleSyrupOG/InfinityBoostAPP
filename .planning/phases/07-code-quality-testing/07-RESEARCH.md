# Phase 7: Code Quality & Testing - Research

**Researched:** 2026-02-04
**Domain:** Frontend component refactoring, API module splitting, backend pytest infrastructure
**Confidence:** HIGH

## Summary

Phase 7 has three distinct workstreams: (1) splitting the monolithic `AdminDashboard.tsx` (5,006 lines, 14 tabs) into separate tab components, (2) splitting the monolithic `api.ts` (1,355 lines, 12 API objects + 40+ type exports) into domain-specific modules, and (3) establishing pytest infrastructure with real PostgreSQL for the FastAPI backend (currently zero tests).

The frontend refactoring is straightforward -- three tabs are already extracted as self-contained components within the file (`AuditLogTab`, `WebhooksTab`, `BulkImportTab`), providing a proven pattern to follow. The API split requires a barrel export at `services/api.ts` to preserve 28+ existing import sites unchanged.

The backend testing requires `pytest-asyncio` in auto mode with `httpx.AsyncClient` for async FastAPI test client, SQLAlchemy async session fixtures with a separate test database (`infinityboost_test`) on the VPS PostgreSQL, and factory-minted JWTs for auth testing (bypassing Discord OAuth entirely).

**Primary recommendation:** Extract each AdminDashboard tab into its own file under `pages/admin/tabs/`, split api.ts into domain modules under `services/api/`, and build pytest infrastructure with `conftest.py` providing async DB session, test app, and JWT factory fixtures.

## Standard Stack

### Core (Backend Testing)

| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| pytest | latest | Test framework | De facto Python test standard |
| pytest-asyncio | latest | Async test support | Required for async FastAPI/SQLAlchemy tests; auto mode eliminates boilerplate markers |
| httpx | 0.28.1 (already installed) | Async test client | FastAPI official recommendation for async testing via `AsyncClient(app=app)` |

### Supporting (Backend Testing)

| Library | Version | Purpose | When to Use |
|---------|---------|---------|-------------|
| factory-boy | latest | Test data factories | If fixture creation becomes complex enough to warrant it; optional for initial setup |

### Not Needed

| Library | Why Not |
|---------|---------|
| pytest-docker | Tests connect to existing VPS PostgreSQL directly |
| testcontainers | Same -- real VPS DB, no local containers |
| aiosqlite / SQLite | Production uses PostgreSQL with PostgreSQL-specific features (UUID, JSONB, Enum); SQLite would mask real behavior |
| respx | Discord OAuth calls will be bypassed via factory JWTs, not mocked |
| anyio | pytest-asyncio handles event loop management; FastAPI docs show anyio but pytest-asyncio is equivalent and simpler |

**Installation:**
```bash
pip install pytest pytest-asyncio
```
Add to `requirements.txt` (dev section or separate `requirements-dev.txt`):
```
pytest>=8.0
pytest-asyncio>=0.24
```

### Frontend (No New Dependencies)

No new npm packages needed. The refactoring is purely organizational -- moving code between files and adjusting imports. TypeScript 5.9 and the existing toolchain handle everything.

## Architecture Patterns

### AdminDashboard Tab Extraction Structure

```
frontend/src/pages/
├── AdminDashboard.tsx          # Shell: auth guard, stats bar, tab navigation, renders active tab
└── admin/
    └── tabs/
        ├── OrdersTab.tsx          # ~142 lines
        ├── ServicesTab.tsx         # ~221 lines
        ├── TransactionsTab.tsx     # ~114 lines
        ├── BoosterPaysTab.tsx      # ~195 lines
        ├── AdvertiserPaysTab.tsx   # ~222 lines
        ├── ApplicationsTab.tsx     # ~291 lines
        ├── ReviewsTab.tsx          # ~184 lines
        ├── UsersTab.tsx            # ~336 lines
        ├── AnalyticsTab.tsx        # ~307 lines
        ├── OperationsTab.tsx       # ~677 lines (largest, contains SLA + disputes + shifts + auto-assign)
        ├── AuditLogTab.tsx         # ~140 lines (already self-contained function, move to file)
        ├── WebhooksTab.tsx         # ~290 lines (already self-contained function, move to file)
        ├── BulkImportTab.tsx       # ~130 lines (already self-contained function, move to file)
        └── StatsTab.tsx            # ~21 lines (tiny, uses parent stats data)
```

### API Module Split Structure

```
frontend/src/services/
├── api.ts                      # Barrel export: re-exports everything from api/ modules
└── api/
    ├── client.ts               # Shared axios instance, interceptors (lines 1-31 of current api.ts)
    ├── auth.ts                 # authApi
    ├── services.ts             # servicesApi, Service, ServiceOption, CreateServiceData types
    ├── orders.ts               # ordersApi, Order, CreateOrderData, UpdateOrderData types
    ├── admin.ts                # adminApi, AdminReview, AdminReviewStats types
    ├── customer.ts             # customerApi, SavedCharacter, CreateCharacterData, Review, etc.
    ├── notifications.ts        # notificationsApi, Notification type
    ├── payments.ts             # boosterPaymentsApi, advertiserPaymentsApi, payment types
    ├── applications.ts         # boosterApplicationsApi, advertiserApplicationsApi, application types
    ├── marketing.ts            # marketingApi, Bundle, FlashSale, Affiliate types
    ├── analytics.ts            # analyticsApi, analytics types
    ├── operations.ts           # operationsApi, SLA, Dispute, Shift, Capacity types
    ├── customer-experience.ts  # customerExperienceApi, LiveTracking, OrderETA, OrderScreenshot types
    └── advertiser.ts           # advertiserApi, AdvertiserOrder, AdvertiserEarnings types
```

### Backend Test Structure

```
backend/
├── pyproject.toml              # pytest + pytest-asyncio configuration
└── tests/
    ├── conftest.py             # Async DB engine, session fixture, test app, JWT factory
    ├── test_auth.py            # JWT creation/validation, expired/malformed tokens, role-based access
    ├── test_orders.py          # Order lifecycle: create, status transitions, assignment, completion, cancellation
    ├── test_payments.py        # Payment initiation, code verification, double-confirm prevention, expiry
    └── test_sla.py             # SLA config CRUD, breach detection logic, stats
```

### Pattern 1: Self-Contained Tab Components (Tabs Fetch Own Data)
**What:** Each tab component owns its queries, mutations, and local state. The parent AdminDashboard only provides the tab navigation shell and the stats overview.
**When to use:** All tabs except StatsTab (which is too small and depends on parent stats data).
**Why this pattern:** The three already-extracted tabs (`AuditLogTab`, `WebhooksTab`, `BulkImportTab`) already follow this pattern -- they call `useQuery` and `useMutation` internally. Most inline tabs already use `enabled: activeTab === 'tabname'` which means data fetching is already tab-scoped.

```typescript
// Source: Existing pattern from AdminDashboard.tsx line 4435-4576
// Each extracted tab is a standalone function component:
function OrdersTab() {
  const { user } = useAuth()
  const queryClient = useQueryClient()
  const [statusFilter, setStatusFilter] = useState<string>('')
  const [selectedOrder, setSelectedOrder] = useState<Order | null>(null)

  const { data: ordersData, isLoading } = useQuery({
    queryKey: ['admin-orders', statusFilter],
    queryFn: () => ordersApi.list({ status: statusFilter || undefined, page_size: 100 }),
  })

  // ... mutations and JSX ...
}

export default OrdersTab
```

**Shared data consideration:** Some queries are used across tabs (e.g., `boostersData` is used in Orders tab for assignment and in other contexts). When extracting:
- `boostersData` (boosters list): fetched globally in parent, but should be moved to the tabs that need it (Orders for assignment, BoosterPays for earnings lookup). Each tab can independently query `adminApi.listBoosters()`.
- `servicesData` (services list): used in Services tab and for order display. Move to Services tab; orders tab can use `service_name` from order response.
- `statsData` (admin stats): used in the stats overview bar (stays in parent) and StatsTab. StatsTab receives it as a prop.

### Pattern 2: Barrel Re-export for API Modules
**What:** The original `services/api.ts` file becomes a barrel that re-exports everything from the domain modules.
**When to use:** Always -- preserves all 28+ existing import sites unchanged.

```typescript
// services/api.ts (barrel - preserves existing imports)
export { api } from './api/client'
export { authApi } from './api/auth'
export { servicesApi } from './api/services'
export { ordersApi } from './api/orders'
export { adminApi } from './api/admin'
export { customerApi } from './api/customer'
// ... all other modules and types

// Each domain module imports from client.ts:
// services/api/orders.ts
import { api } from './client'
import type { Order } from './types-might-be-here'
// OR types colocated in same file

export const ordersApi = {
  list: (params?: { status?: string; page?: number; page_size?: number; my_orders?: boolean }) =>
    api.get('/orders', { params }),
  // ...
}

export interface Order { /* ... */ }
```

### Pattern 3: Factory-Minted JWT Fixtures for Auth Testing
**What:** Tests create JWTs directly using the app's `create_access_token()` function, bypassing Discord OAuth entirely.
**When to use:** All backend tests that need authenticated requests.
**Why:** Discord OAuth requires real Discord API calls, redirect flows, and guild membership checks. Tests need to verify JWT validation and role-based access, not Discord API integration.

```python
# Source: Based on app/services/auth.py create_access_token pattern
import pytest_asyncio
from app.services.auth import create_access_token

@pytest_asyncio.fixture
async def admin_user(db_session):
    """Create an admin user and return it."""
    user = User(
        discord_id="test-admin-123",
        discord_username="TestAdmin",
        role=UserRole.ADMIN,
        is_guild_member=True,
    )
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    return user

@pytest_asyncio.fixture
async def admin_token(admin_user):
    """Create a valid JWT for the admin user."""
    return create_access_token({"sub": admin_user.discord_id})

@pytest_asyncio.fixture
async def admin_client(test_app, admin_token):
    """HTTP client authenticated as admin."""
    async with AsyncClient(app=test_app, base_url="http://test") as client:
        client.headers["Authorization"] = f"Bearer {admin_token}"
        yield client
```

### Pattern 4: Async Test Database with Fresh Schema Per Run
**What:** Tests connect to a separate `infinityboost_test` database on the VPS PostgreSQL. Tables are created fresh at the start of each test run using `Base.metadata.create_all`, and dropped at the end.
**When to use:** All backend tests.
**Why:** Fresh-each-run provides complete isolation. Alembic migrations are not used for test DB -- `create_all` is faster and simpler since we only need the current schema state, not migration history.

```python
# conftest.py core pattern
import pytest_asyncio
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from app.database import Base
from app.config import get_settings

TEST_DATABASE_URL = "postgresql+asyncpg://postgres:<password>@91.98.234.106:5432/infinityboost_test"

@pytest_asyncio.fixture(scope="session")
async def db_engine():
    engine = create_async_engine(TEST_DATABASE_URL, echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()

@pytest_asyncio.fixture
async def db_session(db_engine):
    async_session = async_sessionmaker(db_engine, class_=AsyncSession, expire_on_commit=False)
    async with async_session() as session:
        yield session
        await session.rollback()  # Roll back after each test for isolation

@pytest_asyncio.fixture
async def test_app(db_session):
    from app.main import app
    from app.database import get_db

    async def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    yield app
    app.dependency_overrides.clear()
```

### Anti-Patterns to Avoid

- **SQLite for testing PostgreSQL code:** The codebase uses PostgreSQL-specific types (UUID, JSONB, Enum with `create_type=False`). SQLite would fail on these.
- **Mocking the database:** Tests must verify real SQL queries against real PostgreSQL. Mock-based tests provide false confidence.
- **Sharing state between tabs:** Extracted tabs must be self-contained. Do not create a shared context/store just for the admin dashboard.
- **Circular imports in API modules:** Each domain module imports only from `client.ts`. Types used across modules (like `User` referenced in `Order`) should be colocated with their primary API module.
- **Modifying the barrel export signature:** The barrel `api.ts` must export every name that the current file exports. Any missing export will break consumers.

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| Async test event loop | Manual event loop setup | pytest-asyncio auto mode | Handles loop creation, teardown, and fixture scoping automatically |
| Test HTTP client | Manual request construction | httpx.AsyncClient(app=app) | FastAPI's recommended async test pattern; handles ASGI transport |
| JWT test tokens | Hardcoded token strings | `create_access_token()` from app | Uses real signing key and algorithm; tests actual token format |
| Test DB setup | Manual SQL DDL | `Base.metadata.create_all()` | Reflects all models automatically from SQLAlchemy metadata |
| Dependency override | Patching imports | FastAPI `app.dependency_overrides` | Official pattern; clean override and reset |

**Key insight:** The FastAPI test pattern (dependency overrides + httpx.AsyncClient) is well-documented and battle-tested. The auth service already has pure functions (`create_access_token`, `decode_token`) that make JWT testing trivial without needing Discord API mocks.

## Common Pitfalls

### Pitfall 1: Stale Query Keys After Tab Extraction
**What goes wrong:** After extracting tabs, queries that were previously invalidated by mutations in other tabs may stop being invalidated because the mutation is now in a different component.
**Why it happens:** `queryClient.invalidateQueries()` calls are colocated with mutations. When mutations move to a different tab component, cross-tab invalidation patterns must be preserved.
**How to avoid:** Audit all `invalidateQueries` calls before extraction. Document which mutations invalidate which query keys. After extraction, verify that `useQueryClient()` still invalidates the correct keys (it will, since QueryClient is global from the React Query provider).
**Warning signs:** Data not refreshing when switching tabs after a mutation in another tab.

### Pitfall 2: Missing Exports from Barrel
**What goes wrong:** Splitting api.ts and forgetting to re-export a type or API object from the barrel breaks downstream imports silently (TypeScript catches it, but it's tedious to debug).
**Why it happens:** The current api.ts exports ~50+ named exports (12 API objects, 40+ interfaces/types). Easy to miss one.
**How to avoid:** Before splitting, generate a complete list of all exports. After splitting, run `tsc` and verify zero errors. Use `export * from './api/module'` where safe, or explicit re-exports for clarity.
**Warning signs:** TypeScript compilation errors referencing missing exports.

### Pitfall 3: Event Loop Conflicts in pytest-asyncio
**What goes wrong:** Tests hang or fail with event loop errors when mixing scopes or when the session fixture tries to share a connection across a different event loop.
**Why it happens:** pytest-asyncio creates a fresh event loop per test function by default. Session-scoped fixtures need `loop_scope="session"` to share the same loop.
**How to avoid:** Use `asyncio_mode = "auto"` and set `loop_scope="session"` on session-scoped fixtures (like `db_engine`). Keep per-test fixtures at function scope.
**Warning signs:** `RuntimeError: Event loop is closed` or `got Future <Future pending> attached to a different loop`.

### Pitfall 4: Transaction Isolation in Tests
**What goes wrong:** Test data leaks between tests, causing flaky test ordering dependencies.
**Why it happens:** If tests commit data without rollback, subsequent tests see leftover rows.
**How to avoid:** Use `await session.rollback()` after each test (in the fixture teardown). Alternatively, wrap each test in a SAVEPOINT that gets rolled back. The recommended approach is rollback-per-test via the session fixture.
**Warning signs:** Tests pass individually but fail when run together, or test order affects results.

### Pitfall 5: VPS PostgreSQL Connection for Tests
**What goes wrong:** Tests fail to connect because VPS PostgreSQL only listens on localhost (Docker internal network), not on the public IP.
**Why it happens:** The docker-compose binds port 5432 to `127.0.0.1:5432` (localhost only). The VPS firewall or PostgreSQL `pg_hba.conf` may not allow external connections.
**How to avoid:** Two options: (a) SSH tunnel: `ssh -L 5432:127.0.0.1:5432 root@91.98.234.106` then connect to `localhost:5432` locally; (b) modify docker-compose to expose 5432 on a restricted IP/port with proper `pg_hba.conf` (less safe). SSH tunnel is recommended.
**Warning signs:** `connection refused` or `timeout` when running tests locally against VPS DB.

### Pitfall 6: Shared Data Between Tabs (statsData, boostersData)
**What goes wrong:** After extraction, tabs that relied on data fetched in the parent component lose access to that data.
**Why it happens:** The parent `AdminDashboard` currently fetches `statsData`, `ordersData`, `boostersData`, and `servicesData` at the top level. Some of these feed multiple tabs.
**How to avoid:** Analysis of current data dependencies:
- `statsData` -- used in stats overview bar (parent) and StatsTab. Keep in parent, pass to StatsTab as prop.
- `ordersData` -- used only in OrdersTab. Move to OrdersTab.
- `boostersData` -- used in OrdersTab (for assignment modal) and in booster pay calculations. Each tab can independently query `adminApi.listBoosters()` since TanStack Query deduplicates identical query keys.
- `servicesData` -- used in ServicesTab and bundles section. Move to ServicesTab; other tabs reference service_name from their own data.
- `bundlesData` -- used in ServicesTab. Move to ServicesTab.
**Warning signs:** Undefined data in extracted tabs.

## Code Examples

### conftest.py: Complete Test Infrastructure

```python
# Source: FastAPI docs + pytest-asyncio docs, adapted for this codebase
import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from datetime import timedelta

from app.database import Base, get_db
from app.models.user import User, UserRole
from app.models.service import Service, ServiceCategory
from app.services.auth import create_access_token

# Test DB URL -- connect via SSH tunnel to VPS PostgreSQL
# Run: ssh -L 15432:127.0.0.1:5432 root@91.98.234.106
TEST_DATABASE_URL = "postgresql+asyncpg://postgres:{password}@localhost:15432/infinityboost_test"


@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def db_engine():
    """Create test database engine and tables."""
    engine = create_async_engine(TEST_DATABASE_URL, echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()


@pytest_asyncio.fixture
async def db_session(db_engine):
    """Provide a transactional database session that rolls back after each test."""
    session_factory = async_sessionmaker(db_engine, class_=AsyncSession, expire_on_commit=False)
    async with session_factory() as session:
        yield session
        await session.rollback()


@pytest_asyncio.fixture
async def test_app(db_session):
    """FastAPI app with overridden database dependency."""
    from app.main import app

    async def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    yield app
    app.dependency_overrides.clear()


@pytest_asyncio.fixture
async def client(test_app):
    """Unauthenticated HTTP client."""
    transport = ASGITransport(app=test_app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


# === User Factories ===

@pytest_asyncio.fixture
async def customer_user(db_session) -> User:
    user = User(
        discord_id="test-customer-001",
        discord_username="TestCustomer",
        role=UserRole.CUSTOMER,
        is_guild_member=True,
    )
    db_session.add(user)
    await db_session.flush()
    return user


@pytest_asyncio.fixture
async def booster_user(db_session) -> User:
    user = User(
        discord_id="test-booster-001",
        discord_username="TestBooster",
        role=UserRole.BOOSTER,
        is_guild_member=True,
        is_available=True,
    )
    db_session.add(user)
    await db_session.flush()
    return user


@pytest_asyncio.fixture
async def admin_user(db_session) -> User:
    user = User(
        discord_id="test-admin-001",
        discord_username="TestAdmin",
        role=UserRole.ADMIN,
        is_guild_member=True,
    )
    db_session.add(user)
    await db_session.flush()
    return user


# === JWT Factories ===

def make_token(discord_id: str, expires_delta: timedelta | None = None) -> str:
    """Create a JWT token for testing."""
    return create_access_token({"sub": discord_id}, expires_delta)


@pytest_asyncio.fixture
async def customer_token(customer_user) -> str:
    return make_token(customer_user.discord_id)


@pytest_asyncio.fixture
async def booster_token(booster_user) -> str:
    return make_token(booster_user.discord_id)


@pytest_asyncio.fixture
async def admin_token(admin_user) -> str:
    return make_token(admin_user.discord_id)


# === Authenticated Clients ===

@pytest_asyncio.fixture
async def customer_client(test_app, customer_token):
    transport = ASGITransport(app=test_app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        ac.headers["Authorization"] = f"Bearer {customer_token}"
        yield ac


@pytest_asyncio.fixture
async def booster_client(test_app, booster_token):
    transport = ASGITransport(app=test_app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        ac.headers["Authorization"] = f"Bearer {booster_token}"
        yield ac


@pytest_asyncio.fixture
async def admin_client(test_app, admin_token):
    transport = ASGITransport(app=test_app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        ac.headers["Authorization"] = f"Bearer {admin_token}"
        yield ac


# === Common Data Fixtures ===

@pytest_asyncio.fixture
async def test_service(db_session) -> Service:
    service = Service(
        name="Test Mythic+ Boost",
        category=ServiceCategory.MYTHIC_PLUS,
        description="Test service for M+ boost",
        price_eu=100000,
        price_us=120000,
        price_kr=90000,
        price_tw=90000,
        is_active=True,
    )
    db_session.add(service)
    await db_session.flush()
    return service
```

### Auth Test Examples

```python
# tests/test_auth.py
import pytest
from datetime import timedelta
from app.services.auth import create_access_token

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def test_valid_jwt_returns_user(admin_client, admin_user):
    """Valid JWT should return the authenticated user."""
    response = await admin_client.get("/auth/me")
    assert response.status_code == 200
    data = response.json()
    assert data["discord_id"] == admin_user.discord_id
    assert data["role"] == "admin"


async def test_expired_jwt_returns_401(test_app, admin_user):
    """Expired JWT should be rejected."""
    from httpx import AsyncClient, ASGITransport
    expired_token = create_access_token(
        {"sub": admin_user.discord_id},
        expires_delta=timedelta(seconds=-1)
    )
    transport = ASGITransport(app=test_app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        ac.headers["Authorization"] = f"Bearer {expired_token}"
        response = await ac.get("/auth/me")
    assert response.status_code == 401


async def test_malformed_jwt_returns_401(client):
    """Malformed JWT should be rejected."""
    client.headers["Authorization"] = "Bearer not-a-valid-jwt"
    response = await client.get("/auth/me")
    assert response.status_code == 401


async def test_wrong_signing_key_returns_401(test_app, admin_user):
    """JWT signed with wrong key should be rejected."""
    import jwt
    from httpx import AsyncClient, ASGITransport
    wrong_key_token = jwt.encode(
        {"sub": admin_user.discord_id, "exp": 9999999999},
        "wrong-secret-key",
        algorithm="HS256"
    )
    transport = ASGITransport(app=test_app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        ac.headers["Authorization"] = f"Bearer {wrong_key_token}"
        response = await ac.get("/auth/me")
    assert response.status_code == 401


async def test_missing_auth_header_returns_401(client):
    """Request without Authorization header should be rejected."""
    response = await client.get("/auth/me")
    assert response.status_code == 401


async def test_customer_cannot_access_admin_endpoint(customer_client):
    """Customer role should be denied access to admin endpoints."""
    response = await customer_client.get("/admin/stats")
    assert response.status_code == 403


async def test_booster_cannot_access_admin_endpoint(booster_client):
    """Booster role should be denied access to admin endpoints."""
    response = await booster_client.get("/admin/stats")
    assert response.status_code == 403


async def test_admin_can_access_admin_endpoint(admin_client):
    """Admin role should have access to admin endpoints."""
    response = await admin_client.get("/admin/stats")
    assert response.status_code == 200
```

### Order Lifecycle Test Examples

```python
# tests/test_orders.py
import pytest

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def test_create_order(customer_client, test_service):
    """Customer can create an order."""
    response = await customer_client.post("/orders", json={
        "service_id": str(test_service.id),
        "character_name": "TestChar",
        "character_realm": "TestRealm",
        "faction": "alliance",
        "region": "eu",
    })
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "pending"
    assert data["order_number"].startswith("WOW-")


async def test_admin_can_update_order_status(admin_client, db_session, customer_user, test_service):
    """Admin can transition order from pending to confirmed."""
    from app.models.order import Order, OrderStatus, Faction, Region
    from app.services.order_service import generate_order_number

    order_number = await generate_order_number(db_session)
    order = Order(
        order_number=order_number,
        customer_id=customer_user.id,
        service_id=test_service.id,
        total_gold=100000,
        character_name="TestChar",
        character_realm="TestRealm",
        faction=Faction.ALLIANCE,
        region=Region.EU,
        status=OrderStatus.PENDING,
    )
    db_session.add(order)
    await db_session.flush()

    response = await admin_client.patch(f"/orders/{order.id}", json={
        "status": "confirmed",
    })
    assert response.status_code == 200
    assert response.json()["status"] == "confirmed"
```

### pyproject.toml Configuration

```toml
[tool.pytest.ini_options]
asyncio_mode = "auto"
testpaths = ["tests"]
python_files = ["test_*.py"]
python_classes = ["Test*"]
python_functions = ["test_*"]
```

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| `@pytest.mark.asyncio` on every test | `asyncio_mode = "auto"` in config | pytest-asyncio 0.21+ | No manual markers needed |
| `event_loop` fixture override | `loop_scope` parameter | pytest-asyncio 0.23+ | Cleaner loop scoping, no deprecation warnings |
| `TestClient` (sync) | `httpx.AsyncClient` with `ASGITransport` | FastAPI 0.100+ / httpx 0.23+ | Required for async endpoint testing |
| `app.dependency_overrides[get_db]` | Same (still current) | FastAPI 0.50+ | Still the recommended pattern |

**Deprecated/outdated:**
- `event_loop` fixture: Deprecated in pytest-asyncio 0.22+. Use `loop_scope` parameter instead.
- `httpx.AsyncClient(app=app)`: The `app` parameter is deprecated in httpx 0.27+. Use `ASGITransport(app=app)` instead.
- `@pytest.fixture` for async fixtures in auto mode: Use `@pytest_asyncio.fixture` when you need explicit `loop_scope` control; in auto mode, `@pytest.fixture` works for async fixtures but `@pytest_asyncio.fixture` is more explicit.

## Open Questions

1. **VPS PostgreSQL Access for Local Tests**
   - What we know: Docker exposes PostgreSQL on `127.0.0.1:5432` (localhost only on VPS). External connections are blocked.
   - What's unclear: Whether `pg_hba.conf` allows the test database connection even via SSH tunnel. Whether the test database `infinityboost_test` needs to be created manually first.
   - Recommendation: SSH tunnel approach (`ssh -L 15432:127.0.0.1:5432 root@91.98.234.106`). Document the one-time setup: `CREATE DATABASE infinityboost_test;` via psql over the tunnel. The planning step should include a setup task for creating the test database.

2. **Test Database Password**
   - What we know: The production DB password is in `.env` as `DB_PASSWORD`. Tests need this same password to connect.
   - What's unclear: How to securely provide the password to test configuration without committing it.
   - Recommendation: Use environment variable `TEST_DATABASE_URL` that developers set locally. Provide a `.env.test.example` template. Never commit actual credentials.

3. **Settings Singleton Interference**
   - What we know: `get_settings()` uses `@lru_cache()`, meaning it returns the same Settings instance for the entire process. Tests that override settings may affect other tests.
   - What's unclear: Whether any tests will need different settings (e.g., different secret key).
   - Recommendation: Override `get_settings` via `app.dependency_overrides` if needed. For JWT testing, the real `create_access_token()` with the real secret key is actually what we want -- it proves the token validation pipeline works end-to-end.

4. **Bot Webhook Calls During Tests**
   - What we know: Order creation and completion trigger `background_tasks.add_task(notify_bot_*)` calls that make HTTP requests to `BOT_WEBHOOK_URL`.
   - What's unclear: Whether these fire during tests and cause failures (connection refused to bot service).
   - Recommendation: These are `BackgroundTasks` which run after the response. In test context with `httpx.AsyncClient`, they may or may not execute. If they fail, they log warnings but don't affect the response. Monitor during initial test runs; if problematic, override `BOT_WEBHOOK_URL` to a non-routable address or mock at the httpx level for bot calls only.

## Sources

### Primary (HIGH confidence)
- Codebase analysis: `AdminDashboard.tsx` (5,006 lines, 14 tabs, 3 already extracted)
- Codebase analysis: `api.ts` (1,355 lines, 12 API objects, 40+ types)
- Codebase analysis: `backend/app/` (models, routers, services -- complete auth, order, payment, SLA flows)
- Context7 `/pytest-dev/pytest-asyncio` -- auto mode, loop_scope, fixture patterns
- Context7 `/fastapi/fastapi/0.128.0` -- async testing with httpx, dependency overrides

### Secondary (MEDIUM confidence)
- FastAPI docs: async-tests.md, testing-dependencies.md (verified via Context7)
- pytest-asyncio docs: concepts.md, migration guide (verified via Context7)

### Tertiary (LOW confidence)
- None -- all findings verified with primary or secondary sources

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH -- pytest-asyncio + httpx is the documented FastAPI testing stack; verified via Context7
- Architecture: HIGH -- patterns derived from existing codebase analysis (3 already-extracted tabs prove the pattern)
- Pitfalls: HIGH -- derived from direct codebase analysis of data dependencies and connection topology

**Research date:** 2026-02-04
**Valid until:** 2026-03-06 (stable domain, no fast-moving dependencies)
