# Testing Patterns

**Analysis Date:** 2024-05-24

## Test Framework

**Runner:**
- Frontend: Playwright (`@playwright/test` ^1.58.1)
  - Config: `frontend/playwright.config.ts`
- Backend: Pytest (`pytest` with `pytest-asyncio`)
  - Config: `backend/pyproject.toml` (under `[tool.pytest.ini_options]`)

**Assertion Library:**
- Frontend: Playwright's built-in `expect`.
- Backend: Pytest's standard `assert` statements.

**Run Commands:**
```bash
npx playwright test      # Run frontend E2E tests
pytest                   # Run backend tests
```

## Test File Organization

**Location:**
- Separate test directories for both frontend and backend.
  - Frontend: `frontend/tests/`
  - Backend: `backend/tests/`

**Naming:**
- Frontend: `*.spec.ts` (e.g., `functional_flow.spec.ts`)
- Backend: `test_*.py` (e.g., `test_orders.py`)

## Test Structure

**Suite Organization (Frontend):**
```typescript
import { test, expect } from '@playwright/test';

test.describe('Core Functional Flow', () => {
  test('User can browse services and navigate to lookup', async ({ page }) => {
    await page.goto('/');
    await expect(page).toHaveTitle(/Infinity Boost/);
    // ...
  });
});
```

**Suite Organization (Backend):**
```python
import pytest

pytestmark = pytest.mark.asyncio(loop_scope="session")

class TestOrderCreation:
    """Verify order creation via the API."""

    async def test_create_order_returns_pending_status(self, customer_client, test_service):
        """Customer creates order via API; status must be PENDING with WOW- prefix."""
        # Setup, Act, Assert
```

**Patterns:**
- Frontend: Relies heavily on Playwright's auto-waiting locators and navigation APIs (`page.goto`, `page.locator`).
- Backend: Uses `pytest` classes to group related tests. Test functions are asynchronous (`async def test_...`).

## Mocking

**Framework:** Pytest fixtures / Playwright interception.

**Patterns:**
- Backend: External API calls (like sending a Discord webhook) are mocked, or the tests explicitly use test-database instances separated from production. Tests create records directly via SQLAlchemy sessions to mock pre-existing state.
- Frontend: End-to-end tests interact with a running local application. API calls can be intercepted but core functional flows test against a live or simulated backend.

## Fixtures and Factories

**Test Data (Backend):**
```python
async def _create_order_in_db(
    db_session,
    customer_id: uuid.UUID,
    service_id: uuid.UUID,
    *,
    status: OrderStatus = OrderStatus.PENDING,
) -> Order:
    """Insert an order directly into the DB for test setup."""
    # ...
    db_session.add(order)
    await db_session.flush()
    return order
```

**Location:**
- Backend helpers are often defined at the top of the test file or inside a shared `conftest.py` file. Extensive use of Pytest fixtures for `db_session`, `customer_client` (TestClient), and `test_service`.

## Test Types

**Unit Tests:**
- Backend uses pytest to test isolated endpoints, service functions, and state transitions.

**E2E Tests:**
- Frontend uses Playwright for End-to-End tests to simulate real user journeys across the application (e.g., navigating pages, interacting with lookup forms).

## Common Patterns

**Async Testing:**
```python
# Pytest mark to ensure the suite is executed in the asyncio event loop
pytestmark = pytest.mark.asyncio(loop_scope="session")

async def test_async_function(self):
    await async_function_call()
```

---

*Testing analysis: 2024-05-24*