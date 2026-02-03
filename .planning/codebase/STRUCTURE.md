# Codebase Structure

**Analysis Date:** 2026-02-03

## Directory Layout

```
WoW_POS/
├── backend/                    # FastAPI REST API
│   └── app/
│       ├── main.py            # FastAPI app initialization, middleware, routers
│       ├── config.py           # Settings (env vars, database URL, etc.)
│       ├── database.py         # SQLAlchemy async engine, session factory, Base
│       ├── models/             # SQLAlchemy ORM models (15 total)
│       ├── routers/            # FastAPI route handlers (19 routers)
│       ├── schemas/            # Pydantic request/response schemas
│       ├── services/           # Business logic services (11 services)
│       ├── websocket.py        # WebSocket connection manager for real-time updates
│       └── __init__.py
├── bot/                        # Discord bot with webhook server
│   ├── main.py                # Bot initialization, webhook handlers, Discord commands
│   ├── config.py              # Bot configuration (token, guild ID, channels, roles)
│   ├── database.py            # SQLAlchemy setup (mirrors backend for local queries)
│   ├── cogs/                  # Discord command groups (7 cogs)
│   │   ├── admin.py
│   │   ├── advertiser.py
│   │   ├── applications.py
│   │   ├── orders.py
│   │   ├── services.py
│   │   ├── tickets.py
│   │   └── utilities.py
│   └── __init__.py
├── frontend/                   # React + TypeScript SPA
│   ├── src/
│   │   ├── main.tsx           # React entry point, DOM render
│   │   ├── App.tsx            # Route definitions, lazy loading
│   │   ├── components/        # Reusable UI components (20+ components)
│   │   ├── pages/             # Route pages (18 pages, lazy-loaded)
│   │   ├── context/           # React Context providers (AuthContext)
│   │   ├── hooks/             # Custom React hooks (useReferral, useWebSocket)
│   │   ├── services/          # API client (api.ts, pushNotifications.ts)
│   │   └── vite-env.d.ts      # Vite type definitions
│   ├── index.html             # HTML template
│   ├── vite.config.ts         # Vite bundler config
│   ├── tsconfig.json          # TypeScript config
│   ├── package.json           # Dependencies
│   └── dist/                  # Build output (generated)
├── postgres/                   # PostgreSQL Docker setup (if local DB)
├── scripts/                    # Utility scripts (setup, migration, etc.)
├── public/                     # Static assets (favicon, etc.)
├── legal/                      # Legal documents (ToS, Privacy Policy)
├── docker-compose.yml         # Multi-service orchestration
├── .env                       # Environment variables (NOT in git)
├── .env.example               # Template for required env vars
├── README.md                  # Project overview
├── CLAUDE.md                  # AI engineering guidelines
└── .planning/                 # Planning and documentation
    └── codebase/             # This directory for codebase analysis docs

```

## Directory Purposes

**backend/app/:**
- Purpose: FastAPI REST API serving the entire application
- Contains: Models, routers, services, database configuration, middleware
- Key files: `main.py` (entry point), `config.py` (settings), `database.py` (ORM setup)

**backend/app/models/:**
- Purpose: SQLAlchemy ORM models defining database schema
- Contains: Order, User, Service, Payment, Application, Transaction, Notification, Audit, etc.
- Key files:
  - `order.py` (central Order model with status machine)
  - `user.py` (User with role enum)
  - `service.py` (Boosting service definition)
  - `marketing.py` (Affiliate, Bundle, BundleItem for referrals)

**backend/app/routers/:**
- Purpose: FastAPI route handlers organized by domain
- Contains: 19 routers handling different resource types
- Key files:
  - `orders.py` (order CRUD, roll system, status transitions)
  - `auth.py` (Discord OAuth, JWT, user endpoints)
  - `admin.py` (admin dashboard, user management, stats)
  - `services.py` (service catalog management)
  - `booster_payments.py`, `advertiser_payments.py` (payout tracking)

**backend/app/services/:**
- Purpose: Business logic decoupled from HTTP layer
- Contains: Order calculations, notifications, analytics, SLA monitoring
- Key files:
  - `order_service.py` (order number generation, total calculation)
  - `auth.py` (JWT creation/validation, role dependencies)
  - `notification_service.py` (multi-channel notification dispatch)
  - `operations_service.py` (SLA monitoring and breach tracking)
  - `marketing_service.py` (affiliate and bundle logic)

**backend/app/schemas/:**
- Purpose: Pydantic request/response contract definitions
- Contains: Input validation, serialization, API documentation
- Pattern: `{resource}Create`, `{resource}Update`, `{resource}Response` schemas

**bot/:**
- Purpose: Discord.py bot with webhook server for event handling
- Contains: 7 cogs with slash commands, 18 webhook handlers
- Key files:
  - `main.py` (bot init, webhook handlers for 18 event types)
  - `config.py` (Discord configuration: token, guild ID, channel IDs, role IDs)
  - `cogs/orders.py` (order commands, ticket creation)
  - `cogs/applications.py` (booster/advertiser application review)

**frontend/src/:**
- Purpose: React SPA frontend for customers, boosters, advertisers, admins
- Contains: Pages, components, API client, auth context
- Key structure:
  - `pages/` (18 route pages, lazy-loaded for performance)
  - `components/` (reusable UI components)
  - `services/api.ts` (Axios client with auth interceptor)
  - `context/AuthContext.tsx` (user state, login/logout)

**frontend/src/pages/:**
- Purpose: Route-level components (one per URL)
- Contains: Home, Services, Orders, Dashboards (customer, booster, advertiser, admin), Bundles, Affiliate, Disputes, Settings, etc.
- Pattern: Lazy-loaded with React.lazy() to reduce initial JS bundle

## Key File Locations

**Entry Points:**
- `backend/app/main.py`: FastAPI app, middleware setup, router mounting, background tasks
- `bot/main.py`: Discord bot initialization, webhook server, cogs loading
- `frontend/src/main.tsx`: React DOM render to #app element

**Configuration:**
- `backend/app/config.py`: Settings from environment (database URL, frontend URL, bot webhook URL)
- `bot/config.py`: Discord config (token, guild ID, channel IDs for tickets, applications, etc.)
- `frontend/vite.config.ts`: Build configuration, API proxy
- `docker-compose.yml`: Multi-service orchestration (backend, bot, postgres, frontend dev)

**Core Logic:**
- `backend/app/services/order_service.py`: Order number generation, total calculation
- `backend/app/services/operations_service.py`: SLA monitoring, breach recording, compliance checks
- `backend/app/services/auth.py`: JWT handling, role-based access control, current user extraction
- `frontend/src/services/api.ts`: Axios HTTP client with request/response interceptors

**Database:**
- `backend/app/database.py`: SQLAlchemy async engine, session factory, Base class
- `backend/app/models/__init__.py`: Exports all models for migration/initialization

**Testing:**
- Not explicitly found in structure; tests would typically be in `backend/tests/`, `frontend/src/**/*.test.tsx`

## Naming Conventions

**Files:**
- Python: `snake_case.py` (e.g., `order_service.py`, `booster_applications.py`)
- TypeScript: `PascalCase.tsx` for React components, `camelCase.ts` for utilities
- Models: `{entity}.py` (e.g., `order.py`, `user.py`)
- Routers: `{resource}.py` or `{resource}_{subresource}.py` (e.g., `booster_payments.py`)
- Schemas: Organized by resource in separate files (e.g., `schemas/order.py`)

**Functions/Methods:**
- Python: `snake_case` (e.g., `generate_order_number()`, `check_order_sla()`)
- TypeScript: `camelCase` (e.g., `listOrders()`, `createOrder()`)

**Variables:**
- Python: `snake_case` (e.g., `total_gold`, `order_number`)
- TypeScript: `camelCase` (e.g., `orderNumber`, `totalGold`)
- React Context: PascalCase (e.g., `AuthContext`)
- React Hooks: `useCustomHook` (e.g., `useAuth()`, `useWebSocket()`)

**Types/Classes:**
- Python Enums: `PascalCase` (e.g., `OrderStatus`, `UserRole`, `BoostStep`)
- TypeScript Interfaces: `PascalCase` (e.g., `User`, `Order`, `Service`)
- Pydantic Models: `PascalCase` (e.g., `OrderCreate`, `UserResponse`)

## Where to Add New Code

**New Feature (e.g., Dispute System):**
- Model: `backend/app/models/dispute.py` (define schema with SQLAlchemy)
- Router: `backend/app/routers/disputes.py` (create routes: GET, POST, PATCH)
- Service: `backend/app/services/dispute_service.py` (business logic)
- Schema: `backend/app/schemas/dispute.py` (Pydantic request/response)
- Frontend Page: `frontend/src/pages/DisputesPage.tsx` (route at `/disputes`)
- Bot Handler: `bot/cogs/disputes.py` or webhook in `bot/main.py`

**New Component/Module:**
- React Component: `frontend/src/components/{FeatureName}.tsx`
- Shared Utility: `frontend/src/services/{utilityName}.ts`
- Backend Service: `backend/app/services/{service_name}_service.py`
- Custom Hook: `frontend/src/hooks/use{FeatureName}.ts`

**Utilities:**
- Shared helpers (Python): `backend/app/services/{utility_name}.py`
- Shared helpers (TypeScript): `frontend/src/services/{utility_name}.ts`
- Middleware: `backend/app/middleware/` (if creating custom)
- Discord utilities: `bot/utils/` (if needed)

## Special Directories

**backend/app/__pycache__/:**
- Purpose: Python bytecode cache
- Generated: Yes
- Committed: No (in .gitignore)

**frontend/node_modules/:**
- Purpose: npm dependencies
- Generated: Yes (via npm install)
- Committed: No (in .gitignore)

**frontend/dist/:**
- Purpose: Compiled frontend assets (JS, CSS, HTML)
- Generated: Yes (via npm run build)
- Committed: No (in .gitignore)

**bot/cogs/__pycache__/:**
- Purpose: Python bytecode for Discord cogs
- Generated: Yes
- Committed: No

**.env / .env.example:**
- Purpose: Environment variables (secrets, URLs, keys)
- .env: NOT committed, contains actual secrets
- .env.example: Committed, template for required variables
- Contains: DATABASE_URL, DISCORD_TOKEN, BOT_API_KEY, FRONTEND_URL, etc.

**postgres/:**
- Purpose: PostgreSQL Docker volume or initialization scripts
- Generated: Persistent data
- Committed: Scripts only

**public/ and frontend/dist/:**
- Purpose: Static assets and build output
- Generated: Yes
- Committed: No (except public/ source files)

---

*Structure analysis: 2026-02-03*
