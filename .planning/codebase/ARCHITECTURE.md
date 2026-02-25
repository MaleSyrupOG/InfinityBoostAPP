# Architecture

**Analysis Date:** 2024-05-24

## Pattern Overview

**Overall:** Layered Full-Stack Application (REST API, React SPA, Event-Driven Discord Bot)

**Key Characteristics:**
- **Backend**: FastAPI layered architecture (Routers -> Services -> Models)
- **Frontend**: Component-based React SPA with role-based code splitting and routing.
- **Discord Bot**: Event-driven Discord.py application combined with an aiohttp webhook server to receive events from the backend.
- **Data layer**: PostgreSQL managed with SQLAlchemy and Alembic migrations.

## Layers

**Backend Routers:**
- Purpose: Defines API endpoints, handles request validation via Pydantic, and delegates logic.
- Location: `backend/app/routers/`
- Contains: Endpoint definitions and HTTP method handlers.
- Depends on: Pydantic schemas, FastAPI dependencies (like DB sessions), and Service layer.
- Used by: Frontend client, Discord Bot.

**Backend Services:**
- Purpose: Contains the core business logic (e.g., SLA tracking, order processing).
- Location: `backend/app/services/`
- Contains: Business logic functions.
- Depends on: SQLAlchemy Models, Database Session.
- Used by: Backend Routers.

**Backend Models:**
- Purpose: Defines database schemas using SQLAlchemy.
- Location: `backend/app/models/`
- Contains: SQLAlchemy declarative base classes.
- Depends on: SQLAlchemy.
- Used by: Services and Database Initialization.

**Frontend Pages & Components:**
- Purpose: Presentation layer and user interaction. Pages are organized by user role (`admin`, `advertiser`, `booster`, `public`).
- Location: `frontend/src/pages/` and `frontend/src/components/`
- Contains: React Functional Components.
- Depends on: React, Context API, Hooks, Axios/Fetch for API calls.
- Used by: React Router (`frontend/src/App.tsx`).

**Bot Cogs:**
- Purpose: Modularizes Discord bot commands and event listeners.
- Location: `bot/cogs/`
- Contains: Discord.py Cog classes (e.g., `orders.py`, `admin.py`, `tickets.py`).
- Depends on: Discord.py, `api_client.py` (Backend REST API Client).
- Used by: `bot/main.py`.

## Data Flow

**Order Creation Flow:**
1. **Frontend**: User initiates order creation via the UI.
2. **Backend**: FastAPI receives the request, validates the schema, saves the `Order` in PostgreSQL, and dispatches a webhook event.
3. **Discord Bot Webhook**: The aiohttp server in `bot/main.py` receives the webhook (`/webhook/order-created`), and uses the Discord.py API to create a payment ticket channel in the Discord server.

**State Management:**
- **Frontend**: Uses React Context (`AuthContext`) for global authentication state, and local React state (`useState`, `useReducer`) for component-level state.
- **Backend**: Stateless REST API. User sessions are managed via JWT tokens. Websockets (`backend/app/websocket.py`) are used for real-time order updates.

## Key Abstractions

**Discord Bot API Client:**
- Purpose: A wrapper around `aiohttp` for the Discord Bot to securely communicate with the FastAPI backend.
- Examples: `bot/api_client.py`
- Pattern: API Gateway/Wrapper pattern.

**Backend Service Layer:**
- Purpose: Encapsulates domain logic away from route definitions to allow reuse.
- Examples: `backend/app/services/operations_service.py`, `backend/app/services/order_service.py`
- Pattern: Service / Facade pattern.

## Entry Points

**FastAPI Backend:**
- Location: `backend/app/main.py`
- Triggers: Uvicorn ASGI server.
- Responsibilities: Initializes DB connection, sets up middleware (CORS, Rate Limiting, Logging), includes routers, mounts static files, starts background tasks (SLA monitoring).

**React Frontend:**
- Location: `frontend/src/main.tsx` and `frontend/src/App.tsx`
- Triggers: Web browser.
- Responsibilities: Sets up React Router with lazy-loaded role-based routes (Advertiser, Booster, Admin, Public).

**Discord Bot:**
- Location: `bot/main.py`
- Triggers: Python script execution (`asyncio.run(main())`).
- Responsibilities: Starts the Discord bot client, loads cogs, starts an aiohttp webhook server to listen for backend events.

## Error Handling

**Strategy:** Centralized exception handling on the backend, and global error boundary / interceptors on the frontend.

**Patterns:**
- **Backend**: Registers global exception handlers (`backend/app/errors.py`) to return structured JSON responses.
- **Bot**: Global tree error handler (`bot/error_handler.py`) to catch interaction exceptions cleanly.

## Cross-Cutting Concerns

**Logging:** Configured centrally via `backend/app/logging_config.py` with custom PII redaction and an AuditLogMiddleware (`backend/app/main.py`) to log sensitive endpoints to `audit.log`.
**Validation:** Pydantic schemas in `backend/app/schemas/` enforce request/response data shapes.
**Authentication:** JWT token-based authentication handled by `backend/app/services/auth.py` and validated via FastAPI dependency injection.

---

*Architecture analysis: 2024-05-24*