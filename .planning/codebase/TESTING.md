# Testing Patterns

**Analysis Date:** 2026-02-03

## Test Framework

**Runner:**
- No test framework detected in backend (no pytest, unittest configuration)
- No test framework detected in frontend (no Jest, Vitest configuration)

**Assertion Library:**
- Not applicable - no testing infrastructure configured

**Run Commands:**
- Frontend `package.json` has no test script defined
- Backend has no test directory or configuration

## Test File Organization

**Status:**
- No test files found in codebase (`*test*.py`, `*.spec.ts`, `*.test.tsx` not present)
- No test directories (`tests/`, `__tests__/`, `test/`) detected

**Current State:**
- Project relies on manual testing or external testing infrastructure
- No automated unit test coverage

## Recommended Testing Structure (When Implemented)

### Python Backend Tests

**Location:**
- Tests should be in `C:/Users/krase/Desktop/ClaudeCLI/WoW_POS/backend/tests/` directory
- Structure: `tests/test_<module_name>.py`

**File Organization:**
```
backend/
├── app/
│   ├── routers/
│   ├── services/
│   ├── models/
│   └── schemas/
└── tests/
    ├── __init__.py
    ├── conftest.py           # Pytest fixtures
    ├── test_auth.py          # Auth router and service tests
    ├── test_orders.py        # Order router and service tests
    ├── test_admin.py         # Admin router tests
    ├── services/
    │   ├── test_auth_service.py
    │   ├── test_order_service.py
    │   ├── test_marketing_service.py
    │   └── ...
    ├── routers/
    │   ├── test_auth.py
    │   ├── test_orders.py
    │   └── ...
    └── fixtures/
        ├── user_fixtures.py
        ├── order_fixtures.py
        └── ...
```

### TypeScript Frontend Tests

**Location:**
- Tests should be in `C:/Users/krase/Desktop/ClaudeCLI/WoW_POS/frontend/src/` alongside source
- Structure: `<feature>.test.tsx` or `<feature>.spec.ts`

**File Organization:**
```
frontend/src/
├── components/
│   ├── OrderModal.tsx
│   ├── OrderModal.test.tsx
│   ├── Dashboard.tsx
│   ├── Dashboard.test.tsx
│   └── ...
├── hooks/
│   ├── useReferral.ts
│   ├── useReferral.test.ts
│   ├── useWebSocket.ts
│   └── useWebSocket.test.ts
├── context/
│   ├── AuthContext.tsx
│   ├── AuthContext.test.tsx
│   └── ...
├── services/
│   ├── api.ts
│   ├── api.test.ts
│   └── ...
└── __tests__/
    ├── setup.ts
    └── fixtures/
```

## Test Structure Pattern (Based on Project Architecture)

### Python Backend Test Pattern

**Setup with pytest fixtures:**
```python
# backend/tests/conftest.py
import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker

from app.main import app
from app.database import Base, get_db
from app.models.user import User, UserRole
from app.config import Settings

@pytest.fixture
async def test_db():
    """Create test database session."""
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async_session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def get_test_db():
        async with async_session() as session:
            yield session

    app.dependency_overrides[get_db] = get_test_db
    yield async_session
    app.dependency_overrides.clear()

@pytest.fixture
async def client(test_db):
    """Create test client with database override."""
    async with AsyncClient(app=app, base_url="http://test") as ac:
        yield ac

@pytest.fixture
async def admin_user(test_db):
    """Create test admin user."""
    async with test_db() as session:
        user = User(
            discord_id="123456789",
            discord_username="test_admin",
            role=UserRole.ADMIN.value
        )
        session.add(user)
        await session.commit()
        await session.refresh(user)
        return user
```

**Router test pattern:**
```python
# backend/tests/routers/test_auth.py
import pytest
from app.schemas.user import TokenResponse

@pytest.mark.asyncio
async def test_discord_callback_creates_user(client, monkeypatch):
    """Test Discord OAuth callback creates new user."""
    # Mock Discord API calls
    async def mock_exchange(code, redirect_uri=None):
        return {"access_token": "test_token"}

    async def mock_get_user(token):
        return {
            "id": "987654321",
            "username": "discord_user",
            "avatar": None
        }

    monkeypatch.setattr("app.services.auth.exchange_discord_code", mock_exchange)
    monkeypatch.setattr("app.services.auth.get_discord_user", mock_get_user)

    response = await client.post(
        "/auth/discord",
        params={"code": "test_code"}
    )

    assert response.status_code == 403  # Not a guild member
    data = response.json()
    assert data["detail"] == "DISCORD_MEMBERSHIP_REQUIRED"

@pytest.mark.asyncio
async def test_get_current_user_requires_token(client):
    """Test that protected endpoints require valid token."""
    response = await client.get("/orders")
    assert response.status_code == 401
    assert "Not authenticated" in response.json()["detail"]
```

**Service test pattern:**
```python
# backend/tests/services/test_order_service.py
import pytest
from app.services.order_service import generate_order_number, calculate_order_total
from app.models.order import Order
from app.models.service import Service

@pytest.mark.asyncio
async def test_generate_order_number(test_db):
    """Test order number generation is sequential."""
    async with test_db() as session:
        # Create some orders first
        for i in range(3):
            order = Order(
                order_number=f"WOW-{i+1:04d}",
                customer_id=uuid.uuid4(),
                status="pending",
                total_gold=1000
            )
            session.add(order)
        await session.commit()

        # Generate next order number
        next_number = await generate_order_number(session)
        assert next_number == "WOW-0004"

def test_calculate_order_total_with_options():
    """Test order total calculation with service options."""
    # Mock service with options
    service = Service(
        name="Test Service",
        description="Test",
        price_us=1000,
        price_eu=1200
    )

    # Test base price
    total = calculate_order_total(service, "us", None)
    assert total == 1000

    # Test with options
    selected_options = {"key_level": "15"}
    total = calculate_order_total(service, "us", selected_options)
    assert total > 0  # Assumes option modifies price
```

### TypeScript Frontend Test Pattern

**Component test pattern (with React Testing Library):**
```typescript
// frontend/src/components/OrderModal.test.tsx
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { AuthProvider } from '../context/AuthContext'
import OrderModal from './OrderModal'

const renderWithProviders = (component: React.ReactElement) => {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })

  return render(
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        {component}
      </AuthProvider>
    </QueryClientProvider>
  )
}

describe('OrderModal', () => {
  const mockService = {
    id: '1',
    name: 'Test Service',
    price_us: 1000,
    price_eu: 1200,
    category: 'test',
  }

  it('renders form when open', () => {
    renderWithProviders(
      <OrderModal
        service={mockService}
        region="us"
        isOpen={true}
        onClose={() => {}}
      />
    )

    expect(screen.getByLabelText(/character name/i)).toBeInTheDocument()
  })

  it('calls onClose when close button clicked', () => {
    const onClose = jest.fn()
    renderWithProviders(
      <OrderModal
        service={mockService}
        region="us"
        isOpen={true}
        onClose={onClose}
      />
    )

    fireEvent.click(screen.getByLabelText(/close/i))
    expect(onClose).toHaveBeenCalled()
  })

  it('submits form with correct data', async () => {
    renderWithProviders(
      <OrderModal
        service={mockService}
        region="us"
        isOpen={true}
        onClose={() => {}}
      />
    )

    fireEvent.change(screen.getByLabelText(/character name/i), {
      target: { value: 'TestCharacter' }
    })

    fireEvent.click(screen.getByRole('button', { name: /create order/i }))

    await waitFor(() => {
      expect(screen.getByText(/order created/i)).toBeInTheDocument()
    })
  })
})
```

**Hook test pattern (with React Hook Testing Library):**
```typescript
// frontend/src/hooks/useReferral.test.ts
import { renderHook, act } from '@testing-library/react'
import { getStoredReferralCode, storeReferralCode, clearStoredReferralCode } from './useReferral'

describe('useReferral', () => {
  beforeEach(() => {
    localStorage.clear()
    jest.clearAllTimers()
  })

  it('stores and retrieves referral code', () => {
    storeReferralCode('ABC123')

    const code = getStoredReferralCode()
    expect(code).toBe('ABC123')
  })

  it('returns null for expired code', () => {
    // Mock time to be in future (after expiry)
    jest.useFakeTimers()

    storeReferralCode('ABC123')

    // Fast forward 31 days
    act(() => {
      jest.advanceTimersByTime(31 * 24 * 60 * 60 * 1000)
    })

    const code = getStoredReferralCode()
    expect(code).toBeNull()

    jest.useRealTimers()
  })

  it('clears stored code', () => {
    storeReferralCode('ABC123')
    clearStoredReferralCode()

    const code = getStoredReferralCode()
    expect(code).toBeNull()
  })
})
```

**Context/Provider test pattern:**
```typescript
// frontend/src/context/AuthContext.test.tsx
import { render, screen, waitFor } from '@testing-library/react'
import { AuthProvider, useAuth } from './AuthContext'
import * as api from '../services/api'

jest.mock('../services/api')

const TestComponent = () => {
  const { user, isAuthenticated, isLoading } = useAuth()

  if (isLoading) return <div>Loading...</div>
  if (!isAuthenticated) return <div>Not authenticated</div>
  return <div>Hello, {user?.discord_username}</div>
}

describe('AuthContext', () => {
  beforeEach(() => {
    localStorage.clear()
    jest.clearAllMocks()
  })

  it('loads user from token on mount', async () => {
    const mockUser = {
      id: 'user-1',
      discord_username: 'testuser',
      role: 'customer',
    }

    localStorage.setItem('token', 'test_token')
    ;(api.authApi.getMe as jest.Mock).mockResolvedValue({ data: mockUser })

    render(
      <AuthProvider>
        <TestComponent />
      </AuthProvider>
    )

    await waitFor(() => {
      expect(screen.getByText('Hello, testuser')).toBeInTheDocument()
    })
  })

  it('clears token on 401 error', async () => {
    localStorage.setItem('token', 'invalid_token')
    ;(api.authApi.getMe as jest.Mock).mockRejectedValue(
      new Error('Unauthorized')
    )

    render(
      <AuthProvider>
        <TestComponent />
      </AuthProvider>
    )

    await waitFor(() => {
      expect(localStorage.getItem('token')).toBeNull()
      expect(screen.getByText('Not authenticated')).toBeInTheDocument()
    })
  })
})
```

## Mocking

**Framework:**
- Python: `pytest-mock` with `monkeypatch` fixture
- TypeScript: Jest (not installed but recommended)

**Patterns:**

**Python Service Mocking:**
```python
# Mock external HTTP calls
@pytest.mark.asyncio
async def test_order_completion_notifies_bot(client, monkeypatch):
    """Test that order completion sends webhook to bot."""
    webhook_called = False

    async def mock_post(*args, **kwargs):
        nonlocal webhook_called
        webhook_called = True

        class MockResponse:
            status_code = 200
        return MockResponse()

    monkeypatch.setattr("httpx.AsyncClient.post", mock_post)

    # ... create and complete order ...

    assert webhook_called
```

**TypeScript API Mocking:**
```typescript
// Mock axios API calls
jest.mock('../services/api', () => ({
  ordersApi: {
    create: jest.fn(),
    list: jest.fn(),
    get: jest.fn(),
  },
  authApi: {
    discordCallback: jest.fn(),
    getMe: jest.fn(),
  },
}))
```

**What to Mock:**
- External API calls (Discord, email services, webhooks)
- Database operations (mock with in-memory DB fixtures)
- Async operations that have side effects
- Date/time functions for deterministic testing

**What NOT to Mock:**
- Core business logic (order calculation, status transitions)
- Data validation (Pydantic validators)
- Authentication middleware
- Router/endpoint handlers (test with real client)

## Fixtures and Factories

**Test Data (Planned):**
```python
# backend/tests/fixtures/user_fixtures.py
@pytest.fixture
def customer_user(test_db):
    """Create test customer user."""
    return User(
        discord_id="cust_123",
        discord_username="customer",
        role=UserRole.CUSTOMER.value,
        email="customer@example.com"
    )

@pytest.fixture
def booster_user(test_db):
    """Create test booster user."""
    return User(
        discord_id="boost_123",
        discord_username="booster",
        role=UserRole.BOOSTER.value,
        is_available=True,
        booster_specialties="Key runs, M+"
    )

@pytest.fixture
def order_factory(test_db, customer_user):
    """Factory for creating orders with various states."""
    async def _create_order(status="pending", booster=None, total_gold=1000):
        async with test_db() as session:
            order = Order(
                order_number=f"WOW-{uuid.uuid4().hex[:4]}",
                customer_id=customer_user.id,
                booster_id=booster.id if booster else None,
                status=status,
                total_gold=total_gold,
                character_name="TestChar",
                character_realm="Area 52",
                faction="alliance"
            )
            session.add(order)
            await session.commit()
            await session.refresh(order)
            return order

    return _create_order
```

**Location:**
- Python: `C:/Users/krase/Desktop/ClaudeCLI/WoW_POS/backend/tests/fixtures/`
- TypeScript: `C:/Users/krase/Desktop/ClaudeCLI/WoW_POS/frontend/src/__tests__/fixtures/`

## Coverage

**Requirements:**
- Currently: No coverage enforcement
- Recommended target: 80% for critical paths (auth, orders, payments)
- Minimum for merge: 70%

**View Coverage (When Tests Exist):**
```bash
# Backend with pytest-cov
pytest --cov=app --cov-report=html backend/tests/

# Frontend with Jest
npm test -- --coverage
```

## Test Types

**Unit Tests:**
- Scope: Individual functions, classes, and business logic
- Approach: Mock all dependencies (DB, external APIs)
- Location: `tests/services/`, `tests/utils/`
- Example: `test_calculate_order_total()`, `test_generate_order_number()`

**Integration Tests:**
- Scope: Multiple components working together (router + service + DB)
- Approach: Use test database, mock external APIs only
- Location: `tests/routers/`
- Example: Full order creation flow with payment and booster assignment

**E2E Tests:**
- Framework: Not configured (Playwright or Cypress recommended)
- Scope: Full user workflows
- Example: "Customer creates order → Payment → Booster accepts → Completes"
- Recommended for: Critical paths (auth flow, order lifecycle, payments)

## Common Patterns

**Async Testing (Python):**
```python
@pytest.mark.asyncio
async def test_async_function():
    result = await some_async_function()
    assert result == expected_value
```

**Error Testing:**
```python
# Backend - HTTP error response
@pytest.mark.asyncio
async def test_invalid_token_returns_401(client):
    response = await client.get(
        "/admin/users",
        headers={"Authorization": "Bearer invalid_token"}
    )
    assert response.status_code == 401
    assert "Invalid authentication token" in response.json()["detail"]

# Frontend - Component error state
it('displays error message on failed mutation', async () => {
  ;(ordersApi.create as jest.Mock).mockRejectedValue(
    new Error('Server error')
  )

  renderWithProviders(<OrderModal ... />)

  fireEvent.click(screen.getByRole('button', { name: /create order/i }))

  await waitFor(() => {
    expect(screen.getByText(/failed to create order/i)).toBeInTheDocument()
  })
})
```

**Database State Testing:**
```python
@pytest.mark.asyncio
async def test_order_status_transition(test_db, order_factory):
    """Test that order transitions through correct states."""
    order = await order_factory(status="pending")

    async with test_db() as session:
        # Transition to confirmed
        result = await session.execute(select(Order).where(Order.id == order.id))
        order = result.scalar_one()
        order.status = OrderStatus.CONFIRMED
        await session.commit()

        # Verify state persisted
        result = await session.execute(select(Order).where(Order.id == order.id))
        order = result.scalar_one()
        assert order.status == OrderStatus.CONFIRMED
```

---

*Testing analysis: 2026-02-03*
