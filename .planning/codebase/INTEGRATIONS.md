# External Integrations

**Analysis Date:** 2026-02-03

## APIs & External Services

**Discord:**
- OAuth 2.0 for user authentication
  - SDK/Client: discord.py, httpx
  - Auth: `DISCORD_CLIENT_ID`, `DISCORD_CLIENT_SECRET`, `DISCORD_BOT_TOKEN`
  - Endpoints: https://discord.com/api/v10/oauth2/token, /oauth2/@me
  - Scope: `identify`, `guilds`, `bot`, `applications.commands`
  - Used in: `backend/app/services/auth.py` (exchange_discord_code, get_discord_user)

- Discord Bot (slash commands, embeds, DMs)
  - SDK/Client: discord.py 2.3.2
  - Auth: Bot token via `DISCORD_BOT_TOKEN`
  - Features:
    - Slash commands for customers, boosters, advertisers, admins (20+ commands)
    - Order roll embeds in designated channel
    - Ticket system with auto-created channels
    - DM notifications to users
    - Embed responses with interactive buttons/views
  - Implementation: `bot/main.py`, `bot/cogs/` (orders, admin, tickets, services, applications, advertiser, utilities)

## Data Storage

**Databases:**
- PostgreSQL 14+ (latest stable)
  - Connection: `DATABASE_URL=postgresql+asyncpg://postgres:{password}@db:5432/wow_pos`
  - Client: SQLAlchemy 2.0.25 with asyncpg driver
  - SSL: Required for production (pool_timeout=30s, pre_ping enabled)
  - Location: `localhost:5432` (Docker: `db:5432`)
  - Tables: Users, Orders, Services, Notifications, PushSubscriptions, Webhooks, Audit logs, etc.

**File Storage:**
- Local filesystem only (no cloud storage)
  - Upload directories: `backend/uploads/`, `bot/uploads/`
  - Mounted as Docker volumes: `uploads_data` (shared between backend and bot)
  - Used for: User screenshots, service images, order attachments
  - Access: HTTP endpoints under `/uploads/` path via FastAPI StaticFiles

**Caching:**
- In-memory (Python default) and TanStack React Query client-side caching
- No persistent cache layer (Redis/Memcached) detected

## Authentication & Identity

**Auth Provider:**
- Discord OAuth 2.0 (primary)
  - Implementation: `backend/app/services/auth.py`
  - Flow: Code exchange → Discord API → JWT token creation
  - Token creation: `create_access_token()` using python-jose
  - Algorithm: HS256
  - Token expiry: 24 hours (from `settings.access_token_expire_minutes`)
  - Storage: Frontend uses Bearer tokens in Authorization header

**JWT:**
- Library: python-jose[cryptography]
- Secret: `SECRET_KEY` (required, must be strong random string)
- Claims: `sub` (discord_id), `exp` (expiration), custom claims as needed
- Verification: `decode_token()` in auth service

**Role-Based Access Control:**
- User roles: CUSTOMER, BOOSTER, ADVERTISER, ADMIN
- Verified via Discord roles mapped to database User model
- Dependencies: `get_current_user()`, `get_admin_user()`, `get_booster_or_admin()`, `get_advertiser_or_admin()`
- Location: `backend/app/services/auth.py`, `backend/app/models/user.py`

## Monitoring & Observability

**Error Tracking:**
- Not detected (no Sentry, Rollbar, etc.)

**Logs:**
- File-based audit logging
  - Location: `backend/logs/audit.log`
  - Handler: Python logging module
  - Format: `%(asctime)s - %(levelname)s - %(message)s`
  - Used for: Sensitive admin operations, order changes, user actions
  - Setup: `backend/app/main.py` lines 22-30

**Database Audit Trail:**
- Audit table in PostgreSQL: `backend/app/models/audit.py`
- Tracks: Admin actions, order modifications, user management
- Routers: `backend/app/routers/audit.py`

## CI/CD & Deployment

**Hosting:**
- Docker Compose (all services containerized)
- Services: PostgreSQL (db), FastAPI (backend), discord.py (bot), React frontend
- Deployment target: Local development or Docker-compatible server
- Production routing: Cloudflare Tunnel or reverse proxy to map:
  - `yourdomain.com` → port 3000 (frontend)
  - `api.yourdomain.com` → port 8000 (backend)

**CI Pipeline:**
- Not detected (no GitHub Actions, GitLab CI, etc.)

**Build Artifacts:**
- Frontend: `frontend/dist/` (Vite production build - static HTML/JS/CSS)
- Backend: Docker image build on startup
- Bot: Docker image build on startup

## Environment Configuration

**Required env vars (core functionality):**
- `DISCORD_CLIENT_ID` - OAuth client ID
- `DISCORD_CLIENT_SECRET` - OAuth client secret
- `DISCORD_BOT_TOKEN` - Bot token
- `DISCORD_GUILD_ID` - Server ID
- `ORDER_CHANNEL_ID` - Order embeds channel
- `TICKET_CATEGORY_ID` - Support ticket category
- `ADMIN_ROLE_ID` - Admin role for access control
- `BOOSTER_ROLE_ID` - Booster role for permission assignment
- `SECRET_KEY` - JWT signing key (32+ random bytes)
- `BOT_API_KEY` - Bot-to-backend authentication (32+ random bytes)
- `DB_PASSWORD` - PostgreSQL password (32+ random bytes)

**Optional env vars:**
- `ADVERTISER_ROLE_ID` - Advertiser role for trade chat order booking
- `ADVERTISER_APPLICATIONS_CHANNEL_ID` - Channel for advertiser applications
- `AUDIT_LOG_CHANNEL_ID` - Admin audit log channel
- `ORDER_STATUS_CHANNEL_ID` - Live order status dashboard
- `TRANSCRIPT_CHANNEL_ID` - Ticket transcript archive
- `WFPAYMENT_CATEGORY_ID` - Waiting for payment tickets
- `BOOSTER_APPLICATIONS_CHANNEL_ID` - Booster application embeds
- `DISPUTE_CATEGORY_ID` - Dispute ticket category
- `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, `VAPID_CLAIMS_EMAIL` - Web Push (browser notifications)
- `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD` - Email notifications
- `EMAIL_FROM_ADDRESS`, `EMAIL_FROM_NAME` - Email sender details
- `FRONTEND_URL`, `DISCORD_REDIRECT_URI` - Production domain config

**Secrets location:**
- `.env` file (root directory) - loaded by all services
- Copied to `backend/.env`, `bot/.env`, `frontend/.env` for individual service configs
- Frontend env vars prefixed with `VITE_` for Vite build-time injection

## Webhooks & Callbacks

**Incoming (webhook server in bot):**
- POST `http://bot:8080/order-complete` - Order completion notification
  - Auth: X-Bot-Key header with `BOT_API_KEY`
  - Payload: order_number, customer_discord_id, service_name, discord_channel_id, frontend_url
  - Action: Send DM to customer, post to Discord channel
  - Source: `backend/app/routers/` (orders, booster_payments, etc.)
  - Handler: `bot/main.py` line 72 `handle_order_complete()`

**Custom Webhooks (admin-configured):**
- Outgoing webhooks system for external integrations
  - Storage: `Webhook`, `WebhookDelivery`, `WebhookDeliveryStatus` models
  - Event types: Configurable per webhook (orders, users, payments, etc.)
  - Signature: HMAC-SHA256 with `X-Signature` header
  - Retry logic: Stored in `WebhookDelivery` table
  - Management: `backend/app/routers/audit.py`, `backend/app/services/webhook_service.py`

## Real-Time Communication

**WebSockets:**
- Connection: `ws://localhost:8000` (or `wss://` in production)
- Manager: `app.websocket.manager` in `backend/app/websocket.py`
- Use cases:
  - Live order status updates
  - Real-time notifications push to clients
  - Live tracker for order progress
  - Booster dashboard updates
- Authentication: JWT token required (extracted from WebSocket headers)

## Push Notifications

**Web Push (VAPID):**
- Library: pywebpush 1.14.0
- Keys: `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, `VAPID_CLAIMS_EMAIL`
- Endpoint: `/push/vapid-public-key` (GET) - returns public key for subscription
- Subscription: `/push/subscribe` (POST) - stores push subscription per user
- Database: `PushSubscription` model stores endpoint, auth_key, p256dh_key
- Used for: Browser notifications when service workers are available
- Preferences: `notify_orders`, `notify_messages`, `notify_promotions` per subscription

## Email Notifications (Optional)

**SMTP Configuration:**
- Provider: Any SMTP-compatible service (SendGrid, Mailgun, Amazon SES, custom relay)
- Vars: `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`
- Sender: `EMAIL_FROM_ADDRESS`, `EMAIL_FROM_NAME`
- Status: Optional - if not configured, only Discord/push notifications used
- Implementation location: Not fully visible in examined files (likely in `backend/app/services/`)

## API Rate Limiting

**Global Rate Limit:**
- 60 requests per minute per IP (RateLimitMiddleware)
- Location: `backend/app/main.py` lines 51-83
- Respects X-Forwarded-For header for proxy setups
- Returns 429 (Too Many Requests) on limit exceeded

## CORS & Security

**CORS:**
- Configured via CORSMiddleware in FastAPI
- Frontend domain: `FRONTEND_URL` or `http://localhost:3000`

**Security Headers:**
- X-Frame-Options: DENY (clickjacking prevention)
- X-Content-Type-Options: nosniff (MIME type sniffing prevention)
- X-XSS-Protection: 1; mode=block (XSS protection)
- Referrer-Policy: strict-origin-when-cross-origin
- Permissions-Policy: geolocation=(), microphone=(), camera=()
- HSTS: Added for HTTPS enforcement in production

---

*Integration audit: 2026-02-03*
