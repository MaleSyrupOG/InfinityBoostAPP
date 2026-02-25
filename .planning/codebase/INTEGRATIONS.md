# External Integrations

**Analysis Date:** 2024-05-24

## APIs & External Services

**Discord API:**
- Discord OAuth & Bot API - Authentication, User Roles verification, Automated Order Rolling, Tickets, Audit logs, Order status updates.
  - SDK/Client: `discord.py` (bot), `httpx` (backend OAuth)
  - Auth: `DISCORD_CLIENT_ID`, `DISCORD_CLIENT_SECRET`, `DISCORD_BOT_TOKEN`, `DISCORD_GUILD_ID`

**Web Push Notifications:**
- Web Push Protocol - Sending browser push notifications to users.
  - SDK/Client: `pywebpush` (backend)
  - Auth: `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`

**Email (SMTP):**
- Standard SMTP - Optional order notifications to users via email.
  - SDK/Client: Built-in Python standard libraries or custom SMTP client
  - Auth: `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`

## Data Storage

**Databases:**
- PostgreSQL
  - Connection: `DATABASE_URL`, `DB_PASSWORD`
  - Client: `SQLAlchemy` (with `asyncpg`), `Alembic` for migrations

**File Storage:**
- Local filesystem only (`/app/uploads` volume in Docker)

**Caching:**
- Redis
  - Connection: `REDIS_URL` in docker-compose
  - Client: `redis` (Python package)
- Cloudflare Edge Caching (via custom `CacheControlMiddleware` in `backend/app/main.py`)

## Authentication & Identity

**Auth Provider:**
- Custom JWT with Discord OAuth
  - Implementation: Users authenticate via Discord OAuth2 flow. The backend generates custom JWTs (`PyJWT`) using `SECRET_KEY` for session management. Discord roles are synced to determine permissions (Admin, Booster, Advertiser).

## Monitoring & Observability

**Error Tracking:**
- None external (No Sentry or similar detected). Uses custom exception handlers (`app.errors.register_exception_handlers`).

**Logs:**
- Custom Python logging setup writing to local files (`/app/logs/audit.log`) and stdout for Docker Compose to capture. A specific `audit_logger` is used for critical security and business events.

## CI/CD & Deployment

**Hosting:**
- Hetzner VPS (Ubuntu) running Docker Compose. Network exposure handled via Cloudflare Tunnels (`cloudflared`).

**CI Pipeline:**
- None automated. Uses a manual deployment script (`scripts/deploy.sh`) which clones/pulls the repository and runs `docker compose build` & `up`.

## Environment Configuration

**Required env vars:**
- `DISCORD_CLIENT_ID`, `DISCORD_CLIENT_SECRET`, `DISCORD_BOT_TOKEN`, `DISCORD_GUILD_ID`
- `SECRET_KEY`, `BOT_API_KEY`
- `DATABASE_URL`, `DB_PASSWORD`
- `FRONTEND_URL`

**Secrets location:**
- `.env` files located in project root, `backend/`, and `frontend/`. Passed into Docker containers via `docker-compose.yml`.

## Webhooks & Callbacks

**Incoming:**
- `http://bot:8080/webhook/*` - The Discord bot receives internal webhooks from the backend for events like SLA alerts, new orders, payouts, and notifications.
- `/auth/callback` - OAuth callback for Discord login.

**Outgoing:**
- Admin-configured webhooks via `/admin/webhooks` endpoint in the backend. Allows system administrators to configure custom endpoints to receive JSON payloads for system events (`WebhookEventType`).
