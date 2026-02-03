# Architecture

**Analysis Date:** 2026-02-03

## Pattern Overview

**Overall:** Microservices with three independent services (Backend FastAPI, Frontend React, Discord Bot) communicating via REST APIs and webhooks. Event-driven architecture for asynchronous operations (order updates, payments, notifications).

**Key Characteristics:**
- **Backend:** FastAPI with SQLAlchemy ORM, async/await throughout
- **Frontend:** React with TypeScript, context-based auth, lazy-loaded routes
- **Bot:** Discord.py with webhook server for real-time Discord notifications
- **Database:** PostgreSQL with connection pooling, async sessions
- **Communication:** REST API + webhooks for inter-service events

## Layers

**Presentation Layer (Frontend):**
- Purpose: React SPA providing customer, booster, advertiser, and admin interfaces
- Location: `frontend/src/`
- Contains: Pages, components, hooks, context providers, API client
- Depends on: REST API at `/api`
- Used by: Web browsers (customers, boosters, advertisers, admins)

**API Layer (Backend):**
- Purpose: FastAPI endpoints organized by resource type
- Location: `backend/app/routers/`
- Contains: 19 routers handling auth, orders, services, payments, applications, etc.
- Depends on: Database layer, service layer
- Used by: Frontend, Discord bot webhooks, external integrations

**Service Layer (Backend):**
- Purpose: Business logic, order calculations, notifications, analytics
- Location: `backend/app/services/`
- Contains: `order_service.py`, `auth.py`, `notification_service.py`, `operations_service.py`, `marketing_service.py`, etc.
- Depends on: Database models, external APIs
- Used by: Routers, background tasks

**Data Layer (Backend):**
- Purpose: Database models, migrations, ORM definitions
- Location: `backend/app/models/`
- Contains: 15 SQLAlchemy models (Order, User, Service, Payment, Application, etc.)
- Depends on: PostgreSQL via SQLAlchemy async engine
- Used by: Service and router layers

**Bot Layer (Discord):**
- Purpose: Discord bot with cogs and webhook server
- Location: `bot/main.py` (webhook handlers), `bot/cogs/` (command handlers)
- Contains: Order creation/completion notifications, disputes, applications, payouts
- Depends on: Backend webhooks, Discord API
- Used by: Discord server members

## Data Flow

**Order Creation Flow:**

1. Customer submits order form (Frontend)
2. POST `/orders` → OrdersRouter validates and creates Order (Backend)
3. Order created event triggers webhook: POST `/webhook/order-created` → Bot
4. Bot creates payment ticket channel in Discord with customer mention
5. Backend sends notification via POST `/webhook/notification` → Bot DM
6. WebSocket updates broadcast to customer in real-time

**Order Completion Flow:**

1. Booster marks order complete (Discord or Web)
2. PATCH `/orders/{id}` with status=completed → Backend
3. Backend transitions order state and calculates payouts
4. Booster payout webhook: POST `/webhook/booster-payout` → Bot DM
5. Advertiser payout webhook if affiliate: POST `/webhook/advertiser-payout` → Bot DM
6. Order completion webhook: POST `/webhook/order-complete` → Bot sends customer feedback link
7. WebSocket notifies customer of completion
8. Customer can leave review via frontend

**SLA Monitoring Background Task:**

1. Every 5 minutes: check active orders (pending, confirmed, in_progress)
2. For each order, call `operations_service.check_order_sla()`
3. If approaching SLA threshold:
   - Send warning webhook to bot
   - Log audit trail
4. If SLA breached:
   - Record breach in database
   - Send critical alert webhook
   - Post to admin SLA channel in Discord

**State Management:**

- Frontend: React Context (AuthContext for user, localStorage for token)
- Backend: Database as source of truth; async sessions per request
- Bot: Stateless; maintains Discord connection and webhook queue

## Key Abstractions

**Order:**
- Purpose: Represents a boosting service order with customer, booster, service, payment, and status
- Examples: `backend/app/models/order.py`, `backend/app/routers/orders.py`
- Pattern: Entity with relationships to User (customer/booster), Service, Affiliate; status machine with PENDING→CONFIRMED→IN_PROGRESS→COMPLETED workflow

**User (with Role-Based Access):**
- Purpose: Unified user model supporting customer, booster, advertiser, admin roles
- Examples: `backend/app/models/user.py`, `backend/app/services/auth.py`
- Pattern: Single table inheritance via UserRole enum; auth service provides role-based dependency injection (get_current_user, get_booster_or_admin, get_admin_user)

**Service (Boosting Service Definition):**
- Purpose: Catalog of boosting services with options, pricing, images
- Examples: `backend/app/models/service.py`, `backend/app/routers/services.py`
- Pattern: Parent service with JSONifiable selected_options; supports import/export for bulk management

**Notification:**
- Purpose: Multi-channel notification delivery (Discord DM, email, push)
- Examples: `backend/app/models/notification.py`, `backend/app/services/notification_service.py`
- Pattern: Webhook-based dispatch; bot webhook for Discord DMs, email service for emails, push service for web notifications

**Webhook:**
- Purpose: Event delivery to bot for real-time Discord actions
- Examples: `bot/main.py` (webhook handlers starting at line 72)
- Pattern: POST to Bot at `/webhook/{event-type}`, verified with X-Bot-Key header, async handler responds with JSON

**Marketing/Affiliate:**
- Purpose: Track customer referrals and calculate advertiser payouts (30% commission)
- Examples: `backend/app/models/marketing.py`, `backend/app/routers/marketing.py`
- Pattern: Affiliate joins via web form, gets approved by admin, tracks referrals via discord_username, earns 30% on referred orders

## Entry Points

**Backend API:**
- Location: `backend/app/main.py`
- Triggers: Docker container startup (uvicorn at 0.0.0.0:8000)
- Responsibilities:
  - Initialize database (Alembic migrations via init_db())
  - Load middleware stack (rate limiting, security headers, audit logging, cache control)
  - Mount 19 routers for domain-specific endpoints
  - Start SLA monitoring background task
  - Serve static files from /uploads
  - WebSocket gateway for order updates

**Frontend App:**
- Location: `frontend/src/main.tsx`
- Triggers: Webpack dev server or build output in browser
- Responsibilities:
  - Initialize AuthProvider context
  - Render Routes with lazy-loaded pages
  - Intercept API requests to add auth token
  - Redirect on 401 (token expired)

**Discord Bot:**
- Location: `bot/main.py`
- Triggers: Docker container startup
- Responsibilities:
  - Load 7 cogs (admin, advertiser, applications, orders, services, tickets, utilities)
  - Sync slash commands to guild
  - Start webhook server on 0.0.0.0:8080
  - Handle 18 webhook types from backend

## Error Handling

**Strategy:** Layered error handling with clear boundaries

**Patterns:**

- **API Layer:** HTTPException with status codes; 401 Unauthorized for auth failures, 403 Forbidden for permission denials, 422 for validation, 500 for system errors
- **Service Layer:** Raises custom exceptions caught by routers; audit logs for sensitive operations
- **Database Layer:** Async session rollback on exception; connection pooling with pre_ping for stale connections
- **Bot:** Try-catch per webhook handler; logs failures but responds 500 to backend; graceful degradation (e.g., if channel already deleted, return success anyway)
- **Rate Limiting:** RateLimitMiddleware returns 429 Too Many Requests per IP; includes X-Forwarded-For header support for reverse proxy

## Cross-Cutting Concerns

**Logging:**
- Backend: Python logging module; audit logger writes to `/app/logs/audit.log`
- Bot: Print statements to stdout (Docker logs)
- Frontend: Browser console only

**Validation:**
- Backend: Pydantic schemas in `backend/app/schemas/` define request/response contracts with type checking
- Frontend: Form validation in pages (character name, email, battle tag)
- Bot: Message content validation per command

**Authentication:**
- Backend: Discord OAuth2 flow via `backend/app/services/auth.py`; JWT token stored in localStorage; `get_current_user` dependency extracts and validates JWT from Authorization header
- Frontend: AuthProvider context manages token lifecycle; auto-logout on 401
- Bot: X-Bot-Key header verification (shared secret) for webhooks; no user-level auth

**Security Headers:**
- X-Frame-Options: DENY (clickjacking)
- X-Content-Type-Options: nosniff (MIME sniffing)
- X-XSS-Protection: 1; mode=block
- Strict-Transport-Security: max-age=31536000 (HSTS)
- Permissions-Policy: geolocation=(), microphone=(), camera=()
- Referrer-Policy: strict-origin-when-cross-origin

**Caching:**
- Frontend: Lazy route loading, static assets cached by browser
- Backend: Cache-Control middleware distinguishes public (1 hour), private (no cache), and default (1 minute)
- Cloudflare edge caching for health checks and root endpoint

**Rate Limiting:**
- 120 requests per minute per IP (RateLimitMiddleware)
- Failed login attempts: 5 maximum, 15-minute lockout (LoginAttemptTracker)

---

*Architecture analysis: 2026-02-03*
