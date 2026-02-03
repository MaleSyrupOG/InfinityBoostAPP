# Coding Conventions

**Analysis Date:** 2026-02-03

## Naming Patterns

**Files:**
- Python backend: `snake_case.py` (e.g., `order_service.py`, `auth.py`)
- TypeScript/React frontend: `PascalCase.tsx` for components (e.g., `OrderModal.tsx`, `Dashboard.tsx`), `camelCase.ts` for utilities (e.g., `useReferral.ts`, `api.ts`)
- Models: `singular_noun.py` (e.g., `order.py`, `user.py`, `notification.py`)
- Routers/API handlers: `plural_or_feature_name.py` (e.g., `orders.py`, `booster_applications.py`, `admin.py`)
- Schemas/DTOs: Same as models, organized in `schemas/` directory

**Functions:**
- Python: `snake_case` for all functions and async functions (e.g., `generate_order_number()`, `get_discord_user()`)
- TypeScript: `camelCase` for regular functions, `PascalCase` for React components
- Async functions prefix with `async` keyword: `async def get_order_stats()`

**Variables:**
- Python: `snake_case` for all variables and parameters (e.g., `customer_id`, `total_gold`, `user_role`)
- TypeScript: `camelCase` for variables (e.g., `orderNumber`, `affiliateBalance`, `isAuthenticated`)
- Constants: `UPPER_SNAKE_CASE` (e.g., `BOT_WEBHOOK_URL`, `REFERRAL_EXPIRY_DAYS`, `DISCORD_API_URL`)

**Types:**
- Python enums: `PascalCase` (e.g., `UserRole`, `OrderStatus`, `OrderRoll`, `BoostStep`)
- TypeScript interfaces: `PascalCase` with `Props` suffix for component props (e.g., `OrderModalProps`, `AuthContextType`)
- Database enums: lowercase values in enum definitions (e.g., `UserRole.CUSTOMER = "customer"`)

## Code Style

**Formatting:**
- TypeScript: ES2020 target, strict mode enabled
- Python: Follows PEP 8 conventions
- Line length: No explicit limit enforced, but generally readable (80-120 chars)
- Indentation: 2 spaces (TypeScript/JavaScript), 4 spaces (Python)

**Linting:**
- TypeScript: tsconfig.json enforces `strict: true`, `noUnusedLocals: true`, `noUnusedParameters: true`, `noFallthroughCasesInSwitch: true`
- Python: No explicit linter configured (flake8/black not detected)
- No ESLint or Prettier configuration found in root

## Import Organization

**Python backend - Order:**
1. Standard library imports (`from datetime import...`, `from pathlib import...`)
2. Third-party framework imports (`from fastapi import...`, `from sqlalchemy import...`)
3. App configuration/database (`from app.config import...`, `from app.database import...`)
4. App models (`from app.models.* import...`)
5. App schemas (`from app.schemas.* import...`)
6. App services (`from app.services.* import...`)

Example from `C:/Users/krase/Desktop/ClaudeCLI/WoW_POS/backend/app/routers/auth.py`:
```python
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.database import get_db
from app.models.user import User, UserRole
from app.schemas.user import UserResponse, TokenResponse, UserUpdate
from app.services.auth import (
    exchange_discord_code, get_discord_user, create_access_token,
    get_current_user, get_discord_guild_member, determine_user_role,
    get_discord_roles_json
)
```

**TypeScript frontend - Order:**
1. React and core dependencies
2. React Router
3. TanStack React Query
4. Internal services and utilities
5. Context providers
6. Components
7. Styling (via Tailwind classes)

Example from `C:/Users/krase/Desktop/ClaudeCLI/WoW_POS/frontend/src/components/OrderModal.tsx`:
```typescript
import { useState, useEffect } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import { Service, ordersApi, marketingApi, CreateOrderData } from '../services/api'
import { getStoredReferralCode } from '../hooks/useReferral'
import { useAuth } from '../context/AuthContext'
```

**Path Aliases:**
- Frontend TypeScript: `@/*` maps to `src/*` (defined in tsconfig.json)

## Error Handling

**Pattern: FastAPI HTTPException**
- Backend raises `HTTPException` with explicit status codes and detail messages
- Example from `C:/Users/krase/Desktop/ClaudeCLI/WoW_POS/backend/app/routers/admin.py`:
```python
if not user:
    raise HTTPException(status_code=404, detail="User not found")
```

**Pattern: Service-level exceptions**
- Auth service (`C:/Users/krase/Desktop/ClaudeCLI/WoW_POS/backend/app/services/auth.py`):
```python
try:
    payload = jwt.decode(token, settings.secret_key, algorithms=[settings.algorithm])
    return payload
except JWTError:
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid authentication token"
    )
```

**Pattern: Promise rejection in frontend**
- Axios interceptor catches 401 errors and redirects:
```typescript
api.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response?.status === 401) {
      localStorage.removeItem('token')
      window.location.href = '/'
    }
    return Promise.reject(error)
  }
)
```

**Pattern: React Query error handling**
- Errors are returned in mutation/query hooks, then checked before rendering
- No try-catch blocks in components; state is used instead
- Example from `C:/Users/krase/Desktop/ClaudeCLI/WoW_POS/frontend/src/components/OrderModal.tsx`:
```typescript
const createOrder = useMutation({
  mutationFn: (data: CreateOrderData) => ordersApi.create(data),
  onSuccess: (response) => {
    setOrderNumber(response.data.order_number)
  },
})
```

## Logging

**Framework:**
- Python: Standard `logging` module with `logging.basicConfig()`
- Frontend: `console.log()` with prefixed messages (e.g., `[Orders]`, `[Referral]`, `[Bot]`)

**Patterns:**
- Backend audit logging in `C:/Users/krase/Desktop/ClaudeCLI/WoW_POS/backend/app/main.py`:
```python
audit_logger = logging.getLogger("audit")
audit_handler = logging.FileHandler(LOGS_DIR / "audit.log")
audit_handler.setFormatter(logging.Formatter('%(asctime)s - %(levelname)s - %(message)s'))
audit_logger.addHandler(audit_handler)
```

- Frontend console logging with context prefix:
```typescript
console.log(`[Referral] Stored referral code: ${code.toUpperCase()} (expires in ${REFERRAL_EXPIRY_DAYS} days)`)
console.log(`[Orders] Notified bot of order completion: ${order_number}`)
```

## Comments

**When to Comment:**
- Docstrings for public functions and classes (Python and TypeScript)
- Complex business logic that isn't self-documenting
- Enum descriptions (seen in `C:/Users/krase/Desktop/ClaudeCLI/WoW_POS/backend/app/models/order.py`)
- Non-obvious algorithm explanations (e.g., revenue calculation in `order_service.py`)

**JSDoc/TSDoc:**
- Used in utility functions: `C:/Users/krase/Desktop/ClaudeCLI/WoW_POS/frontend/src/hooks/useReferral.ts` has JSDoc comments:
```typescript
/**
 * Get stored referral code if not expired
 */
export function getStoredReferralCode(): string | null { ... }

/**
 * Hook that automatically captures referral codes from URL
 * Usage: Call useReferralCapture() in your App or Layout component
 */
export function useReferralCapture(): void { ... }
```

- Python docstrings for async functions:
```python
async def get_discord_user(access_token: str) -> dict:
    """Get Discord user info from access token."""
```

## Function Design

**Size:**
- Generally compact, focused on single responsibility
- Async functions in `C:/Users/krase/Desktop/ClaudeCLI/WoW_POS/backend/app/services/auth.py` are under 20 lines typically
- Router handlers in `C:/Users/krase/Desktop/ClaudeCLI/WoW_POS/backend/app/routers/auth.py` range from 5-50 lines

**Parameters:**
- Backend: Heavy use of FastAPI `Depends()` for injecting database sessions and authenticated users
- Example: `async def discord_callback(code: str, request: Request, redirect_uri: str | None = None, db: AsyncSession = Depends(get_db))`
- Frontend: Props passed as single interface object in components
- Example: `function OrderModal({ service, region, isOpen, onClose }: OrderModalProps)`

**Return Values:**
- Backend: Return Pydantic schemas (e.g., `UserResponse`, `OrderDetailResponse`)
- Frontend: Return JSX elements from components, or data from hooks
- Async functions return typed values or raise HTTPException

## Module Design

**Exports:**
- Python: Functions and classes exported explicitly at module level
- TypeScript: Named exports for utilities, default exports for React components
- Example from `C:/Users/krase/Desktop/ClaudeCLI/WoW_POS/frontend/src/context/AuthContext.tsx`:
```typescript
export function AuthProvider({ children }: { children: ReactNode }) { ... }
export function useAuth() { ... }
```

**Barrel Files:**
- Python: `__init__.py` files exist but are typically empty or minimal
- Frontend: No barrel files detected; imports are from specific files

**Dependency Injection:**
- Backend uses FastAPI's `Depends()` pattern extensively
- Auth guard functions: `get_current_user()`, `get_admin_user()`, `get_booster_or_admin()`
- Example from `C:/Users/krase/Desktop/ClaudeCLI/WoW_POS/backend/app/routers/admin.py`:
```python
@router.patch("/users/{user_id}", response_model=UserResponse)
async def update_user(
    user_id: UUID,
    data: UserUpdate,
    admin: User = Depends(get_admin_user),
    db: AsyncSession = Depends(get_db)
):
```

## Data Validation

**Backend (Pydantic):**
- Used extensively in schemas for input validation
- Example from `C:/Users/krase/Desktop/ClaudeCLI/WoW_POS/backend/app/schemas/user.py`:
```python
class UserBase(BaseModel):
    discord_username: str
    battle_tag: str | None = None
    email: str | None = None
```

- Field validators used in application schemas:
```python
from pydantic import BaseModel, field_validator
```

**Frontend:**
- Form validation in components
- No dedicated validation library detected; validation done inline with form state

## Typing

**Python:**
- Modern Python type hints with union syntax (`str | None`)
- SQLAlchemy mapped types: `Mapped[uuid.UUID]`, `Mapped[datetime]`, etc.
- Example from `C:/Users/krase/Desktop/ClaudeCLI/WoW_POS/backend/app/models/user.py`:
```python
id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))
```

**TypeScript:**
- Strict mode enabled (`strict: true`)
- No unused locals or parameters allowed (`noUnusedLocals: true`, `noUnusedParameters: true`)
- All external data typed explicitly (e.g., `Service`, `Order`, `User` interfaces in `api.ts`)

---

*Convention analysis: 2026-02-03*
