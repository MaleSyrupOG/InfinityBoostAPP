# Architecture Patterns

**Project:** WoW Boosting Platform (Infinity Boost) -- Multi-Booster & Code Quality Milestone
**Researched:** 2026-02-03
**Mode:** Architecture dimension for existing 3-service platform

## Current Architecture Overview

The platform is a 3-service system:

```
                  +-------------------+
                  |   React Frontend  |
                  |  (Vite, port 5173)|
                  +--------+----------+
                           |
                    REST / WebSocket
                           |
                  +--------v----------+
                  |  FastAPI Backend   |
                  |  (uvicorn, :8000)  |
                  |  20 routers        |
                  |  11 services       |
                  |  15+ models        |
                  +--------+----------+
                    |      |        |
                    |      |  HTTP webhooks
                    |      |  (X-Bot-Key auth)
                    |      |        |
           +--------v---+  +-------v---------+
           | PostgreSQL  |  | Discord Bot     |
           | (asyncpg)   |  | (discord.py)    |
           |             |  | 7 cogs          |
           +-------------+  | webhook :8080   |
                             +-----------------+
```

**Key characteristics of the current system:**
- Backend uses `Base.metadata.create_all()` at startup (no Alembic migrations)
- Single manual SQL migration file exists: `001_add_advertiser_system.sql`
- In-memory rate limiting (lost on restart)
- Bot communicates with backend via HTTP webhooks (not shared DB)
- Frontend api.ts is a single 1355-line file with all API modules
- AdminDashboard.tsx is 5006 lines with 14 tabs, some already extracted (AuditLogTab, WebhooksTab, BulkImportTab at bottom of file as local functions)
- Zero test infrastructure -- no conftest.py, no test files, no pytest config
- 45 bare `except Exception` handlers across routers and services
- Order model has single `booster_id` FK -- one booster per order

---

## 1. Multi-Booster Data Model Integration

### Current Order-Booster Relationship

```
orders                          users
+-------------------+           +------------------+
| id (PK)           |           | id (PK)          |
| customer_id (FK)  |--->       | discord_id       |
| booster_id (FK)   |---------->| role             |
| advertiser_id(FK) |--->       | ...              |
| roll_winner_id(FK)|--->       +------------------+
| status            |
| total_gold        |
| ...               |
+-------------------+
```

The `booster_id` column is a nullable FK to `users.id`. Existing logic:
- Bot sets `booster_id` when assigning (via `BotOrderUpdate.booster_discord_id`)
- Admin dashboard assigns via `adminApi.assignBooster(orderId, boosterId)`
- Roll system selects a winner and sets `roll_winner_id`, then `booster_id`
- Booster dashboard queries `Order.booster_id == user.id`
- Order completion checks `booster_id` to calculate 65% payout

### Recommended: OrderBooster Junction Table (Association Object Pattern)

**Confidence: HIGH** -- This follows standard SQLAlchemy 2.0 Association Object pattern for junction tables with extra columns.

Use the Association Object pattern rather than a bare `Table` because the junction needs metadata (role, contribution percentage, status, assignment time).

```python
# New model: backend/app/models/order_booster.py

class BoosterRole(str, enum.Enum):
    LEADER = "leader"          # Primary booster / group leader
    MEMBER = "member"          # Group member
    CARRY = "carry"            # Carry role (DPS/healer/tank)

class OrderBoosterStatus(str, enum.Enum):
    ASSIGNED = "assigned"      # Assigned but not started
    ACTIVE = "active"          # Currently working
    COMPLETED = "completed"    # Finished their part
    DROPPED = "dropped"        # Left the group

class OrderBooster(Base):
    __tablename__ = "order_boosters"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("orders.id", ondelete="CASCADE"), index=True
    )
    booster_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), index=True
    )
    role: Mapped[BoosterRole] = mapped_column(
        Enum(BoosterRole), default=BoosterRole.MEMBER
    )
    status: Mapped[OrderBoosterStatus] = mapped_column(
        Enum(OrderBoosterStatus), default=OrderBoosterStatus.ASSIGNED
    )
    contribution_percent: Mapped[int] = mapped_column(
        default=100  # Percentage of booster cut this member receives
    )
    assigned_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc)
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Unique constraint: one booster per order
    __table_args__ = (
        UniqueConstraint('order_id', 'booster_id', name='uq_order_booster'),
    )

    # Relationships
    order: Mapped["Order"] = relationship("Order", back_populates="order_boosters")
    booster: Mapped["User"] = relationship("User")
```

### Migration Path: Backward-Compatible Transition

**This is the critical architectural decision.** The existing `booster_id` FK on the Order table is referenced in approximately 15-20 places across backend routers, bot cogs, and frontend components. A big-bang replacement would break everything simultaneously.

**Recommended: Dual-write strategy with phased deprecation.**

**Phase A -- Add junction table alongside existing column:**
1. Create `order_boosters` table via Alembic migration
2. Add `order_boosters` relationship to Order model
3. Keep `booster_id` column on Order as the "primary/leader booster" shortcut
4. All existing code continues to work unchanged

**Phase B -- Populate junction table from writes:**
1. Whenever `booster_id` is set (assignment, roll winner), also create an `OrderBooster` row
2. New multi-booster endpoints read from `order_boosters`
3. Existing single-booster endpoints continue reading `booster_id`
4. Add a helper property on Order:

```python
@property
def primary_booster_id(self) -> uuid.UUID | None:
    """Backward-compat: returns booster_id (leader) from junction table or legacy column."""
    if self.order_boosters:
        leaders = [ob for ob in self.order_boosters if ob.role == BoosterRole.LEADER]
        if leaders:
            return leaders[0].booster_id
    return self.booster_id
```

**Phase C -- Migrate reads to junction table:**
1. Update booster dashboard to query `OrderBooster` instead of `Order.booster_id`
2. Update payout calculations to use `contribution_percent` from junction
3. Update bot cog to read from junction table
4. Deprecate direct `booster_id` usage (but keep column for backward compat)

**Rationale:** This avoids a risky flag day. The `booster_id` column remains as a denormalized shortcut for the leader, which is useful for simple queries and backward compatibility. The junction table enables multi-booster groups without breaking existing workflows.

### Payment Split Logic

The current payout model is:
- With advertiser: booster 65%, advertiser 30%, server 5%
- Without advertiser: booster 65%, server 35%

For multi-booster orders, the 65% booster share is split among group members according to `contribution_percent`:

```python
async def calculate_booster_payouts(order: Order, db: AsyncSession) -> list[dict]:
    """Calculate individual booster payouts for a multi-booster order."""
    booster_share = int(order.total_gold * 0.65)

    result = await db.execute(
        select(OrderBooster)
        .where(OrderBooster.order_id == order.id)
        .where(OrderBooster.status == OrderBoosterStatus.COMPLETED)
    )
    boosters = result.scalars().all()

    total_contribution = sum(ob.contribution_percent for ob in boosters)

    payouts = []
    for ob in boosters:
        payout_gold = int(booster_share * ob.contribution_percent / total_contribution)
        payouts.append({
            "booster_id": ob.booster_id,
            "gold_amount": payout_gold,
            "contribution_percent": ob.contribution_percent,
        })
    return payouts
```

### Alembic Setup (Required Before Any Schema Change)

**Confidence: HIGH** -- The project currently uses `create_all()` with a manual SQL migration file. This must be formalized before adding the junction table.

**Steps to adopt Alembic:**
1. Install: `pip install alembic`
2. Initialize: `alembic init alembic` (inside backend/)
3. Configure `alembic.ini` with async driver
4. Configure `env.py` to use `target_metadata = Base.metadata`
5. **Stamp current state:** `alembic stamp head` on production DB (marks current schema as baseline)
6. Generate first real migration: `alembic revision --autogenerate -m "add order_boosters junction table"`
7. Remove `await conn.run_sync(Base.metadata.create_all)` from startup lifespan (or keep only for dev/test)

The `env.py` must be configured for async:

```python
# alembic/env.py
from sqlalchemy.ext.asyncio import create_async_engine

async def run_async_migrations():
    connectable = create_async_engine(config.get_main_option("sqlalchemy.url"))
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
```

---

## 2. AdminDashboard Component Split Strategy

### Current Structure Analysis

The AdminDashboard.tsx (5006 lines) contains:

| Tab Name | Lines (approx) | State Variables | Queries | Mutations | Already Extracted? |
|----------|---------|-----------------|---------|-----------|-------------------|
| orders | 744-886 | 3 (statusFilter, selectedOrder, payoutOrder) | 2 | 1 | No |
| services | 887-1108 | 3 (editingService, isCreatingService, showServiceImport) | 2 | 3 | No |
| transactions | 1109-1223 | 0 | 2 | 0 | No |
| booster-pays | 1224-1419 | 3 (initiatingPayment, generatedPaymentCode, paymentCodeCopied) | 2 | 3 | No |
| advertiser-pays | 1420-1642 | 2 (initiatingAdvertiserPayment, generatedAdvertiserPaymentCode) | 2 | 3 | No |
| applications | 1643-1934 | 4 (filters, reviewing states) | 4 | 0 | No |
| reviews | 1935-2119 | 0 | 1 | 0 | No |
| users | 2120-2456 | 4 (search, roleFilter, selectedUser, banModal) | 1 | 2 | No |
| analytics | 2457-2764 | 1 (analyticsDays) | 4 | 0 | No |
| operations | 2765-3440 | 5 (SLA, disputes, shifts, autoAssign) | 7 | 5 | No |
| audit | 3443 | own state | own queries | own mutations | YES (line 4435) |
| webhooks | 3446 | own state | own queries | own mutations | YES (line 4579) |
| import | 3449 | own state | own queries | own mutations | YES (line 4872) |
| stats | 3452-3473 | 0 (uses parent stats) | 0 | 0 | No |

### Recommended Split Architecture

**Pattern: Extract each tab into its own file, with a shared context for cross-tab state.**

The existing code already demonstrates the target pattern with `AuditLogTab`, `WebhooksTab`, and `BulkImportTab` -- these are self-contained function components defined at the bottom of the file. The difference is they should live in separate files.

**Directory structure:**

```
frontend/src/pages/admin/
  AdminDashboard.tsx          -- Shell: tabs nav, stats overview, shared context
  AdminContext.tsx             -- Shared state (queryClient, common data)
  tabs/
    OrdersTab.tsx             -- Orders list, filters, assignment modal
    ServicesTab.tsx            -- CRUD services, import/export
    TransactionsTab.tsx        -- Transaction list
    BoosterPaysTab.tsx         -- Booster payment management
    AdvertiserPaysTab.tsx      -- Advertiser payment management
    ApplicationsTab.tsx        -- Booster + advertiser applications
    ReviewsTab.tsx             -- Review moderation
    UsersTab.tsx               -- User management, bans
    AnalyticsTab.tsx           -- Charts and analytics
    OperationsTab.tsx          -- SLA, disputes, shifts, capacity
    AuditLogTab.tsx            -- Already extracted, move to file
    WebhooksTab.tsx            -- Already extracted, move to file
    BulkImportTab.tsx          -- Already extracted, move to file
    StatsTab.tsx               -- Simple stats display
```

### Shared State Strategy

The main challenge is that the parent component currently holds ~30 state variables and ~25 queries/mutations. Many tabs are independent (they only fetch data when active via `enabled: activeTab === 'xxx'`), but some share data:

**Truly shared state (stays in parent or context):**
- `user`, `isAuthenticated` (from AuthContext -- already external)
- `statsData` (used by header stats AND stats tab)
- `boostersData` (used by orders tab for assignment AND operations tab for recommendations)

**Tab-local state (moves into tab component):**
- Every `useState` for filters, modals, editing states
- Every `useQuery` gated by `activeTab === 'xxx'`
- Every `useMutation` specific to one tab

**Implementation approach:**

```tsx
// AdminDashboard.tsx (shell, ~150 lines)
import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useAuth } from '../../context/AuthContext'
import { adminApi } from '../../services/api'

// Lazy-load tabs to keep initial bundle small
const OrdersTab = lazy(() => import('./tabs/OrdersTab'))
const ServicesTab = lazy(() => import('./tabs/ServicesTab'))
// ... etc

function AdminDashboard() {
  const { user, isAuthenticated } = useAuth()
  const [activeTab, setActiveTab] = useState<TabName>('orders')

  // Only truly shared queries
  const { data: statsData } = useQuery({
    queryKey: ['admin-stats'],
    queryFn: () => adminApi.getStats(),
    enabled: isAuthenticated && user?.role === 'admin',
  })

  if (!isAuthenticated || user?.role !== 'admin') return <Navigate to="/" />

  return (
    <div>
      {/* Stats header */}
      {/* Tab navigation */}
      <Suspense fallback={<TabLoader />}>
        {activeTab === 'orders' && <OrdersTab />}
        {activeTab === 'services' && <ServicesTab />}
        {/* ... */}
      </Suspense>
    </div>
  )
}
```

### Incremental Migration Strategy

Do NOT try to extract all 14 tabs at once. This is a recipe for merge conflicts and bugs.

**Order of extraction (by independence and risk):**

1. **Move existing extracted tabs to files** (audit, webhooks, import) -- zero behavior change, just file moves
2. **Extract simple read-only tabs** (stats, reviews, transactions) -- no mutations, minimal state
3. **Extract self-contained mutation tabs** (booster-pays, advertiser-pays) -- isolated state
4. **Extract complex tabs** (orders, services, applications, users) -- shared state requires AdminContext
5. **Extract operations tab** (most complex, 7 queries, 5 mutations, multiple sub-sections)
6. **Extract analytics tab** (charts, may benefit from separate lazy loading)

Each extraction is a single PR that can be reviewed independently.

---

## 3. API Module Split Strategy (api.ts)

### Current Structure

`api.ts` (1355 lines) contains:
- Axios instance configuration and interceptors (lines 1-31)
- 10+ API module objects (authApi, servicesApi, ordersApi, adminApi, customerApi, etc.)
- ~30 TypeScript interfaces
- Inline type definitions mixed with API functions

### Recommended Split

```
frontend/src/services/
  api/
    client.ts              -- Axios instance, interceptors (lines 1-31)
    types/
      index.ts             -- Re-exports all types
      order.ts             -- Order, CreateOrderData, UpdateOrderData
      user.ts              -- User, BoosterProfile
      service.ts           -- Service, ServiceOption, CreateServiceData
      application.ts       -- BoosterApplication, AdvertiserApplication, etc.
      marketing.ts         -- Bundle, FlashSale, Affiliate, SeasonalEvent types
      operations.ts        -- Dispute, SLAConfig, BoosterShift types
      analytics.ts         -- AnalyticsSummary, RevenueAnalytics, etc.
      notification.ts      -- Notification type
      payment.ts           -- Transaction, BoosterPayment types
    modules/
      auth.ts              -- authApi
      orders.ts            -- ordersApi
      services.ts          -- servicesApi
      admin.ts             -- adminApi
      customer.ts          -- customerApi
      notifications.ts     -- notificationsApi
      boosterPayments.ts   -- boosterPaymentsApi
      advertiserPayments.ts -- advertiserPaymentsApi
      applications.ts      -- boosterApplicationsApi, advertiserApplicationsApi
      customerExperience.ts -- customerExperienceApi
      marketing.ts         -- marketingApi
      analytics.ts         -- analyticsApi
      operations.ts        -- operationsApi
    index.ts               -- Re-exports everything for backward compat
```

**The `index.ts` re-export is critical** -- it means existing imports like `import { ordersApi, Order } from '../services/api'` continue to work. Migration is fully backward-compatible.

```typescript
// api/index.ts
export { api } from './client'
export { authApi } from './modules/auth'
export { ordersApi } from './modules/orders'
// ... all re-exports
export type { Order, CreateOrderData, UpdateOrderData } from './types/order'
export type { User, BoosterProfile } from './types/user'
// ... all type re-exports
```

Each module imports the shared client:

```typescript
// api/modules/orders.ts
import { api } from '../client'
import type { Order, CreateOrderData, UpdateOrderData } from '../types/order'

export const ordersApi = {
  list: (params?: { status?: string; page?: number; page_size?: number; my_orders?: boolean }) =>
    api.get('/orders', { params }),
  // ...
}
```

---

## 4. Test Infrastructure Setup

### Current State

- Zero test files in the project
- No conftest.py
- No pytest configuration
- Backend uses asyncpg + SQLAlchemy async sessions
- 20 routers that need integration tests
- 11 service modules that need unit tests
- Bot cogs that call backend API (integration tests)

### Recommended Test Architecture

**Confidence: HIGH** -- Based on FastAPI official documentation and widely-adopted community patterns.

**Directory structure:**

```
backend/
  tests/
    conftest.py           -- Core fixtures (engine, session, client, auth)
    pytest.ini            -- OR pyproject.toml [tool.pytest.ini_options]
    unit/
      test_order_service.py
      test_marketing_service.py
      test_operations_service.py
    integration/
      test_orders_router.py
      test_admin_router.py
      test_bot_router.py
      test_auth_router.py
    fixtures/
      users.py            -- Factory functions for test users
      orders.py           -- Factory functions for test orders
      services.py         -- Factory functions for test services
```

### Core conftest.py Pattern

```python
# backend/tests/conftest.py
import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.pool import NullPool

from app.database import Base, get_db
from app.main import app
from app.models.user import User, UserRole
from app.services.auth import create_access_token

# Use a separate test database
TEST_DATABASE_URL = "postgresql+asyncpg://postgres:password@localhost:5432/wow_pos_test"


@pytest_asyncio.fixture(scope="session")
async def test_engine():
    """Create test database engine (session-scoped, created once)."""
    engine = create_async_engine(TEST_DATABASE_URL, poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()


@pytest_asyncio.fixture(scope="function")
async def db_session(test_engine):
    """Create a fresh database session for each test with rollback."""
    session_factory = async_sessionmaker(
        test_engine, class_=AsyncSession, expire_on_commit=False
    )
    async with session_factory() as session:
        async with session.begin():
            yield session
        # Rollback ensures test isolation
        await session.rollback()


@pytest_asyncio.fixture(scope="function")
async def client(db_session: AsyncSession):
    """Create an async test client with overridden DB dependency."""
    async def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test"
    ) as ac:
        yield ac
    app.dependency_overrides.clear()


@pytest_asyncio.fixture
async def admin_user(db_session: AsyncSession) -> User:
    """Create an admin user for testing."""
    user = User(
        discord_id="admin_test_123",
        discord_username="TestAdmin",
        role=UserRole.ADMIN.value,
    )
    db_session.add(user)
    await db_session.flush()
    return user


@pytest_asyncio.fixture
async def admin_token(admin_user: User) -> str:
    """Create a JWT token for the admin user."""
    return create_access_token(data={"sub": str(admin_user.id)})


@pytest_asyncio.fixture
async def admin_client(client: AsyncClient, admin_token: str) -> AsyncClient:
    """Client with admin authentication headers."""
    client.headers["Authorization"] = f"Bearer {admin_token}"
    return client
```

### pytest configuration:

```ini
# backend/pyproject.toml [tool.pytest.ini_options] or backend/pytest.ini
[tool.pytest.ini_options]
asyncio_mode = "auto"
testpaths = ["tests"]
python_files = ["test_*.py"]
python_functions = ["test_*"]
```

### Required packages:

```bash
pip install pytest pytest-asyncio httpx anyio
```

### Critical Path Tests (Priority Order)

1. **Order lifecycle** -- create, confirm, assign booster, complete, cancel
2. **Authentication** -- Discord OAuth flow, JWT validation, role-based access
3. **Bot integration** -- Bot order CRUD via X-Bot-Key auth
4. **Transaction recording** -- Payment recording, gold tracking
5. **Admin operations** -- User management, booster assignment

### Test for Multi-Booster Feature

```python
# backend/tests/integration/test_multi_booster.py

async def test_add_boosters_to_order(admin_client, db_session):
    """Test adding multiple boosters to a single order."""
    # Create order, create boosters, assign them
    # Verify junction table entries
    # Verify payout calculations split correctly

async def test_booster_contribution_split(admin_client, db_session):
    """Test that payout splits according to contribution_percent."""
    # Create order worth 100,000g
    # Add 2 boosters: 60% / 40% contribution
    # Verify payouts: 65% of 100k = 65k, split 39k / 26k

async def test_backward_compat_single_booster(admin_client, db_session):
    """Test that existing single-booster flow still works."""
    # Assign single booster via legacy booster_id
    # Verify junction table entry auto-created
    # Verify primary_booster_id property returns correct value
```

---

## 5. Error Handling Migration Strategy

### Current State Assessment

45 bare `except Exception` handlers across the codebase. Two categories:

**Category 1: Fire-and-forget notifications (acceptable pattern, needs logging):**
These are in webhook notification functions (notify_bot_order_complete, notify_bot_order_created, etc.). The pattern of catching all exceptions when notifying an external service is architecturally correct -- you do not want a failed Discord notification to crash an order creation. But the current handlers use `print()` instead of structured logging.

```python
# Current (throughout routers/orders.py, routers/bot.py)
except Exception as e:
    print(f"[Orders] Failed to notify bot: {e}")
```

**Category 2: Catch-all in business logic (bad pattern, needs fixing):**
These swallow real errors in admin operations, application processing, and transaction handling. They hide bugs and make debugging impossible.

```python
# Example from routers/admin.py line ~223, routers/services.py line ~458
except Exception as e:
    # Silently converts any bug into a 500 with minimal info
```

### Recommended Error Handling Architecture

**Confidence: HIGH** -- Based on FastAPI official documentation and established patterns.

**Step 1: Define custom exception hierarchy**

```python
# backend/app/exceptions.py

class AppError(Exception):
    """Base exception for application errors."""
    def __init__(self, message: str, error_code: str, status_code: int = 500):
        self.message = message
        self.error_code = error_code
        self.status_code = status_code
        super().__init__(message)

class NotFoundError(AppError):
    def __init__(self, resource: str, identifier: str):
        super().__init__(
            message=f"{resource} not found: {identifier}",
            error_code="NOT_FOUND",
            status_code=404,
        )

class ValidationError(AppError):
    def __init__(self, message: str, field: str | None = None):
        super().__init__(
            message=message,
            error_code="VALIDATION_ERROR",
            status_code=422,
        )

class AuthorizationError(AppError):
    def __init__(self, message: str = "Insufficient permissions"):
        super().__init__(
            message=message,
            error_code="FORBIDDEN",
            status_code=403,
        )

class ExternalServiceError(AppError):
    """For failures communicating with Discord bot, etc."""
    def __init__(self, service: str, message: str):
        super().__init__(
            message=f"External service error ({service}): {message}",
            error_code="EXTERNAL_SERVICE_ERROR",
            status_code=502,
        )
```

**Step 2: Register global exception handlers**

```python
# In main.py
from starlette.exceptions import HTTPException as StarletteHTTPException
from app.exceptions import AppError

@app.exception_handler(AppError)
async def app_error_handler(request: Request, exc: AppError):
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": exc.error_code,
            "message": exc.message,
            "path": str(request.url.path),
        },
    )

@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": "HTTP_ERROR",
            "message": exc.detail,
            "path": str(request.url.path),
        },
    )
```

**Step 3: Replace print() with structured logging**

```python
# Replace all print() statements with proper logging
import logging
logger = logging.getLogger(__name__)

# Instead of: print(f"[Orders] Failed to notify bot: {e}")
# Use: logger.warning("Failed to notify bot of order completion", extra={"order": order_number, "error": str(e)})
```

### Incremental Migration Strategy

Do NOT do a big-bang replacement. Migrate one router at a time.

**Priority order (by risk and frequency):**

1. **orders.py** (4 bare exceptions) -- most business-critical, migrate first
2. **bot.py** (2 bare exceptions) -- integration point, needs reliable error reporting
3. **admin.py** (3 bare exceptions) -- admin operations should surface errors clearly
4. **services.py** (2 bare exceptions) -- file upload/import operations
5. **notification_service.py** (10 bare exceptions) -- these are mostly fire-and-forget, convert print to logger.warning
6. **Remaining routers** -- one at a time

**Per-router migration checklist:**
- [ ] Import custom exceptions
- [ ] Replace `except Exception as e: print(...)` with specific exception types
- [ ] For fire-and-forget (webhook notifications): keep broad catch, replace print with logger.warning
- [ ] For business logic: narrow catch to specific exceptions (ValueError, IntegrityError, etc.)
- [ ] For external calls: use ExternalServiceError
- [ ] Add test coverage for the error paths

---

## 6. Build Order Dependencies

### Dependency Graph

```
[1] Alembic Setup
     |
     v
[2] OrderBooster Junction Table -----> [5] Multi-Booster Endpoints
     |                                       |
     v                                       v
[3] Test Infrastructure -------> [6] Multi-Booster Tests
     |
     v
[4] Error Handling Foundation
     |
     +---> [7] Router Error Migration (incremental)
     |
     +---> [8] AdminDashboard Split (independent, parallel)
     |
     +---> [9] api.ts Split (independent, parallel)
```

### Recommended Phase Order

**Phase 1: Foundation (must come first)**
- Set up Alembic (blocks all schema changes)
- Set up test infrastructure (conftest.py, fixtures, first smoke test)
- Define custom exception hierarchy and global handlers

**Phase 2: Data Model (depends on Phase 1)**
- Create OrderBooster junction table migration
- Add OrderBooster model and relationships
- Write dual-write logic (set booster_id AND create OrderBooster row)
- Write tests for junction table CRUD

**Phase 3: Code Quality (parallel with Phase 2)**
- Split api.ts into modules (zero behavior change, backward-compat re-exports)
- Begin AdminDashboard tab extraction (start with already-extracted tabs, then simple ones)
- Begin error handling migration (start with orders.py)

**Phase 4: Multi-Booster Feature (depends on Phase 2)**
- Add multi-booster API endpoints
- Add group assembly logic (Discord bot integration)
- Add payout split calculation
- Update AdminDashboard orders tab for multi-booster display
- Write integration tests

**Phase 5: Completion**
- Finish remaining AdminDashboard tab extractions
- Finish remaining error handling migration
- Add test coverage for critical paths
- Deprecation warnings for direct booster_id usage

### Why This Order

1. **Alembic first** because you cannot safely add the junction table without proper migrations, and the current `create_all()` approach is a ticking time bomb for production schema changes.

2. **Test infrastructure early** because every subsequent change should have tests. Adding tests after the fact is harder than writing them alongside new code.

3. **Error handling foundation early** because the global exception handlers and custom exceptions can be added once and benefit all subsequent development.

4. **api.ts and AdminDashboard splits are independent** of the data model work and can proceed in parallel by different developers or in interleaved PRs.

5. **Multi-booster endpoints last** because they depend on the junction table, Alembic, and ideally have test infrastructure ready.

---

## Anti-Patterns to Avoid

### Anti-Pattern 1: Big-Bang Schema Migration
**What:** Removing `booster_id` from Order and replacing all references with junction table queries in one PR.
**Why bad:** Breaks every component that reads `booster_id` simultaneously. If anything goes wrong, there is no rollback path.
**Instead:** Dual-write strategy. Keep `booster_id` as denormalized leader reference. Migrate reads incrementally.

### Anti-Pattern 2: Shared Mutable State in Tab Components
**What:** Passing 30 state variables and setters as props from AdminDashboard to tab components.
**Why bad:** Creates tight coupling. Every tab re-renders when any state changes. Props drilling nightmare.
**Instead:** Each tab owns its state. Only truly shared data (stats, boosters list) is lifted to context or parent.

### Anti-Pattern 3: Testing Against Production Database
**What:** Running tests against the development or production PostgreSQL instance.
**Why bad:** Tests pollute real data. Tests break when real data changes. No isolation.
**Instead:** Separate `wow_pos_test` database. Fixtures create all needed data. Rollback after each test.

### Anti-Pattern 4: Replacing All Error Handlers at Once
**What:** Opening all 19 router files and replacing every `except Exception` in one commit.
**Why bad:** Subtle behavior changes across the entire API surface. Impossible to review properly. Silent regressions.
**Instead:** One router per PR. Add tests for error paths in the same PR.

### Anti-Pattern 5: Eager Loading Everything in Junction Table Queries
**What:** Always using `selectinload(Order.order_boosters).selectinload(OrderBooster.booster)` on every order query.
**Why bad:** N+1 queries become N*M queries. Most order lists do not need full booster details.
**Instead:** Load order_boosters only when needed (detail views, payout calculations). Use `selectinload` for list views that need booster count (use a subquery count instead).

---

## Scalability Considerations

| Concern | Current (single booster) | Multi-booster (2-5 per order) | At scale (1000+ active orders) |
|---------|-------------------------|-------------------------------|-------------------------------|
| Order list query | Simple FK join | Add subquery for booster count | Index order_boosters(order_id) |
| Booster dashboard | WHERE booster_id = X | JOIN order_boosters WHERE booster_id = X | Index order_boosters(booster_id) |
| Payout calculation | order.total_gold * 0.65 | SUM(contribution_percent) normalization | Batch calculation, not per-request |
| Discord notifications | 1 DM per order | 1 DM per booster in group | Rate limit awareness (50 DMs/sec) |
| Admin assignment | Single dropdown | Group builder UI | Booster recommendation service |

---

## Sources

### Official Documentation (HIGH confidence)
- [SQLAlchemy 2.0 Basic Relationships](https://docs.sqlalchemy.org/en/20/orm/basic_relationships.html)
- [SQLAlchemy 2.0 Async I/O](https://docs.sqlalchemy.org/en/20/orm/extensions/asyncio.html)
- [FastAPI Async Tests](https://fastapi.tiangolo.com/advanced/async-tests/)
- [FastAPI Error Handling](https://fastapi.tiangolo.com/tutorial/handling-errors/)
- [Alembic Tutorial](https://alembic.sqlalchemy.org/en/latest/tutorial.html)
- [Alembic Cookbook](https://alembic.sqlalchemy.org/en/latest/cookbook.html)

### Community Sources (MEDIUM confidence)
- [FastAPI + async SQLAlchemy 2.0 with pytest](https://praciano.com.br/fastapi-and-async-sqlalchemy-20-with-pytest-done-right.html)
- [Async SQLAlchemy v2 Many-to-Many Gist](https://gist.github.com/wwnbb/c06899383e2cc1aa6dec96a9cd95fc3f)
- [Fast and furious: async testing with FastAPI and pytest](https://weirdsheeplabs.com/blog/fast-and-furious-async-testing-with-fastapi-and-pytest/)
- [SQLAlchemy + pytest + asyncio optimization](https://blacksheephacks.pl/sqlalchemy-pytest-asyncio-optimization/)
- [Better Stack: FastAPI Error Handling Patterns](https://betterstack.com/community/guides/scaling-python/error-handling-fastapi/)
- [Robust Exception Handling in FastAPI](https://blog.amritpanta.com.np/2025/5/5/robust-exception-handling-in-fastapi-best-practices-and-real-world-examples/)
- [Kent C. Dodds: When to Break Up a Component](https://kentcdodds.com/blog/when-to-break-up-a-component-into-multiple-components)
- [Thinking in React](https://react.dev/learn/thinking-in-react)
- [React Design Patterns 2025](https://www.telerik.com/blogs/react-design-patterns-best-practices)
- [Many-to-Many Relationships in FastAPI](https://www.gormanalysis.com/blog/many-to-many-relationships-in-fastapi/)
