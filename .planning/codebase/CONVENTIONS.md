# Coding Conventions

**Analysis Date:** 2024-05-24

## Naming Patterns

**Files:**
- React Components/Pages: PascalCase (e.g., `ServiceCard.tsx`, `Home.tsx`)
- TypeScript Utilities/Hooks/Tests: camelCase or snake_case (e.g., `functional_flow.spec.ts`)
- Python Files: snake_case (e.g., `api_client.py`, `order_service.py`)

**Functions:**
- React/TypeScript: camelCase (e.g., `animateNumber`, `getRarityTier`)
- Python: snake_case (e.g., `notify_bot_order_complete`, `list_orders`, `calculate_payout_per_booster`)

**Variables:**
- TypeScript: camelCase
- Python: snake_case

**Types/Classes:**
- TypeScript: PascalCase for Interfaces and Types (e.g., `ServiceCardProps`, `RarityTier`)
- Python: PascalCase for Classes and Models (e.g., `OrderBooster`, `APIClient`, `TestOrderCreation`)

## Code Style

**Formatting:**
- Frontend: Prettier/ESLint defaults for Vite/React setup. Single quotes for strings (`'react'`), no semicolons in typical component files (though some config files use them).
- Backend: Standard PEP 8 formatting (4 spaces for indentation). 

**Linting:**
- Frontend: Standard ESLint configuration for React/TypeScript Vite projects.
- Backend: Standard Python type hints and linting.

## Import Organization

**Order:**
1. Standard Library / Core Framework (e.g., `import { useState } from 'react'` in TS, `import logging` in Python).
2. Third-Party Packages (e.g., `from fastapi import APIRouter`, `import { motion } from 'framer-motion'`).
3. Internal Modules/Components (e.g., `import { get_db } from 'app.database'`, `import FlashSaleBanner from '../components/FlashSaleBanner'`).

**Path Aliases:**
- Backend: Uses absolute imports originating from the `app` module (e.g., `from app.models.order import Order`).
- Frontend: Uses relative path imports (e.g., `../components/...`).

## Error Handling

**Patterns:**
- Backend: External calls are wrapped in `try-except` blocks. Expected HTTP errors are caught, logged via `logger.warning` or `logger.error`, and handled gracefully. FastAPI routes raise `HTTPException` for client-facing errors.
- Frontend: UI errors are handled gracefully. E.g., image loading errors utilize `onError` to fallback to alternative displays. Optional chaining is used extensively to avoid null pointer exceptions. User feedback provided via toasts (e.g., `sonner`).

## Logging

**Framework:** 
- Backend/Bot: Standard Python `logging` module.
- Frontend: Browser `console` for debugging and UI toast notifications (`sonner` package) for user-facing events.

**Patterns:**
- Backend: `logger = logging.getLogger(__name__)` instantiated at the top of the module.
- `logger.info` for significant lifecycle events (e.g., "Notified bot of order completion").
- `logger.warning` / `logger.error` for caught exceptions and failed external integrations.

## Comments

**When to Comment:**
- Python: Docstrings used heavily for classes and functions to explain intent and parameters (e.g., `"""Order lifecycle tests: creation, status transitions..."""`).
- TypeScript: Comments are sparse and reserved for complex logic (like regex parsing or complex animations).

## Function Design

**Size:** Keep functions focused. Helper functions are extracted for distinct logic blocks (e.g., `animateNumber`, `animateDecimal`).

**Parameters:** 
- TypeScript: Strongly typed object parameters using interfaces (e.g., `({ service, categoryName }: ServiceCardProps)`).
- Python: Explicit type hints used for all function arguments (`order_number: str, customer_discord_id: str`). Keyword-only arguments are used for clarity (`*, status: OrderStatus`).

**Return Values:** 
- Python: Type hints strictly define return types (e.g., `-> dict | None`).
- TypeScript: Return types are generally inferred for React components but explicit for utility functions.

## Module Design

**Exports:** 
- Frontend: React components and pages typically use `export default function`. Shared utilities use named exports.
- Backend: Everything explicitly imported via standard Python import paths.

---

*Convention analysis: 2024-05-24*