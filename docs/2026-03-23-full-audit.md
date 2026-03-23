# Full Application Audit — Infinity Boost

**Date:** 2026-03-23
**Scope:** Backend, Frontend, Discord Bot, Infrastructure
**Type:** Read-only audit — Security, Code Quality, Architecture/Reliability
**Total Findings:** 77 (13 CRITICAL, 23 HIGH, 30 MEDIUM, 11 LOW)

---

## Executive Summary

This audit covers the entire Infinity Boost platform: FastAPI backend (80+ files), React frontend (100+ files), Discord bot (20 files), and Docker/deployment infrastructure. The platform is production-deployed on a Hetzner VPS behind Cloudflare Tunnel.

**Key risk areas:**
1. **Secrets management** — Production credentials exist in local `.env` files and `companion/config.yaml` with live JWT tokens
2. **Rate limiting gaps** — The global rate limiter exempts ~50% of the API surface including financial endpoints
3. **Restart resilience** — Bot in-memory state (tickets, group embeds, views) is lost on every restart with no recovery
4. **Container reliability** — No restart policies, no healthchecks, no resource limits on any Docker container
5. **Authentication edge cases** — Bot-created users lack `roles` JSONB, health detail endpoint has dead JWT claim check
6. **Race conditions** — Order number generation, concurrent multi-booster tracking updates

---

## Epic: Platform Hardening

**Goal:** Address all audit findings to bring the platform to production-grade security, reliability, and code quality standards.

**Acceptance Criteria:**
- All CRITICAL and HIGH findings resolved
- MEDIUM findings resolved or documented as accepted risk
- LOW findings triaged and scheduled

---

### Story 1: Credential Rotation & Secrets Management [CRITICAL] - SKIP

**Priority:** P0 — Do immediately
**Effort:** S (1-2 hours)
**Component:** Infrastructure

**Tasks:**
- [ ] Rotate Discord bot token via Discord Developer Portal
- [ ] Rotate Discord client secret
- [ ] Rotate backend `SECRET_KEY` (will invalidate all JWTs — coordinate with downtime)
- [ ] Rotate `DB_PASSWORD` and `APP_DB_PASSWORD`
- [ ] Rotate `BOT_API_KEY`
- [ ] Rotate VAPID key pair
- [ ] Revoke JWT tokens in `companion/config.yaml`
- [ ] Add `companion/config.yaml` to `.gitignore`
- [ ] Verify with `git log --all --full-history -- postgres/ssl/` that SSL keys were never committed
- [ ] Remove `NGROK_DOMAIN` from root `.env`
- [ ] Document secrets rotation procedure for future use

**References:**
- Infra finding C-1: Production secrets in local `.env` files
- Infra finding C-2: SSL certificates in working tree
- Infra finding M-7: `companion/config.yaml` contains live JWT tokens
- Infra finding L-3: Live ngrok domain in root `.env`

---

### Story 2: Docker Compose Hardening [CRITICAL] — COMPLETED 2026-03-23

**Priority:** P0
**Effort:** S (1-2 hours)
**Component:** Infrastructure
**Status:** DEPLOYED — commit `6ae146e`

**Tasks:**
- [x] Add `restart: unless-stopped` to all 5 services (db, backend, bot, redis, frontend)
- [x] Add healthcheck to backend service (python urllib)
- [x] Add healthcheck to frontend service (wget)
- [x] Change bot dependency on backend to `condition: service_healthy`
- [x] Change redis dependency from `service_started` to `service_healthy`
- [x] Add `deploy.resources.limits` to all services (db: 1.5GB, backend: 512MB, bot: 256MB, redis: 256MB, frontend: 64MB)
- [x] Add Docker log rotation to all services (`max-size: 50m`, `max-file: 5`)
- [x] Upgrade Redis image to `redis:7.4-alpine` with digest pin note for VPS
- [x] Document that Redis is cache-only (data loss on restart is acceptable)

**References:**
- Infra finding C-3: No restart policy on any container
- Infra finding H-1: No resource limits
- Infra finding H-6: No healthcheck on backend/frontend
- Infra finding M-1: Redis has no persistence volume
- Infra finding M-4: Redis image uses mutable tag
- Infra finding M-6: No log rotation

---

### Story 3: Rate Limiter Overhaul [CRITICAL] — COMPLETED 2026-03-23

**Priority:** P0
**Effort:** M (3-4 hours)
**Component:** Backend
**Status:** DEPLOYED — commits `6ae146e`, `675a711`

**Tasks:**
- [x] Reduce `_EXEMPT_PREFIXES` to `("/bot/", "/health", "/webhook/")` — removed 6 exempt prefixes
- [x] Wire `rate_limit_payment_mutations` (10/min) to 11 payment mutation endpoints
- [x] Wire `rate_limit_strict` (5/min) to dispute creation
- [x] Wire `rate_limit_admin_mutations` (30/min) to SLA config mutations
- [x] Remove unused `rate_limit_bot` and dead import in `bot.py`
- [x] Document rate limiting architecture in middleware.py comments
- [ ] ~~Add per-route limiters to admin reads~~ — Not needed, global 60/min sufficient for human admins
- [ ] ~~Migrate rate limiter to Redis~~ — Deferred, single-container deployment

**References:**
- Backend finding CRITICAL: Global rate limiter exempts critical paths
- Infra finding C-4: Same issue identified from infrastructure perspective
- Backend finding MEDIUM: `BoundedRateLimiter` and `RouteRateLimiter` redundancy

---

### Story 4: Fix Order Number Generation Race Condition [CRITICAL] — COMPLETED 2026-03-23

**Priority:** P0
**Effort:** M (3-4 hours)
**Component:** Backend
**Status:** PENDING DEPLOY

**Tasks:**
- [x] Create PostgreSQL sequence `order_number_seq` via Alembic migration (`047_order_number_seq`)
- [x] Replace `MAX(CAST(...))` in `generate_order_number()` with `nextval('order_number_seq')` (atomic, collision-free)
- [x] Fix `reorder_from_favorite` in `customer_experience.py` to use `generate_order_number()` instead of `COUNT(*) + 1`
- [x] Fix `reorder_from_favorite` to call `generate_payment_code()` for verification codes with collision-safe loop
- [ ] ~~Add `IntegrityError` retry loop~~ — Not needed, PG sequence guarantees uniqueness
- [ ] ~~Add test for concurrent order creation~~ — Deferred to test sprint

**References:**
- Backend finding CRITICAL: `reorder_from_favorite` creates orders without unique verification codes
- Backend finding HIGH: Race condition in `generate_order_number`

---

### Story 5: Path Traversal & Input Validation Fixes [CRITICAL] — COMPLETED 2026-03-23

**Priority:** P0
**Effort:** S (1-2 hours)
**Component:** Backend
**Status:** PENDING DEPLOY

**Tasks:**
- [x] Move path traversal check in dispute evidence endpoint BEFORE `filepath.is_file()` call (`main.py`)
- [x] Add `filepath.resolve().is_relative_to(UPLOAD_DIR / "disputes")` assertion
- [x] Add `Field(..., gt=0, le=999_999_999)` to `InitiatePaymentRequest.amount` in `advertiser_payments.py`
- [x] Add `Field(..., min_length=6, max_length=32)` to `ConfirmPaymentRequest.payment_code` in both `booster_payments.py` and `advertiser_payments.py`
- [x] Remove duplicate `sanitize_string` and `validate_wow_name` from `customer.py` — import from `app.validation`
- [x] Clean up unused `re` and `html` imports from `customer.py`

**References:**
- Backend finding CRITICAL: Path traversal check executes after file access
- Backend finding HIGH: `InitiatePaymentRequest.amount` has no lower bound
- Backend finding MEDIUM: `ConfirmPaymentRequest` has no length constraint
- Backend finding MEDIUM: Duplicated validation helpers

---

### Story 6: Fix Health Detail Endpoint & Bot User Creation [HIGH]

**Priority:** P1
**Effort:** S (1-2 hours)
**Component:** Backend

**Tasks:**
- [ ] Replace manual JWT `role` claim check in health detail endpoint with `get_current_user` + `get_admin_user` dependencies (`main.py:1283-1293`)
- [ ] Fix bot user creation in `routers/bot.py` to initialize `roles=["customer"]` for customer users and `roles=["customer", "advertiser"]` for advertiser users
- [ ] Add `(roles or [])` guard in `compute_primary_role` in `models/user.py`
- [ ] Replace raw `x-forwarded-for` header reads in `admin.py:304` and `orders.py:1423` with `_extract_client_ip(request)` from `middleware.py`

**References:**
- Backend finding CRITICAL: Health detail mode always blocks admins (dead JWT claim check)
- Backend finding HIGH: Bot endpoint creates users with no `roles` JSONB
- Backend finding MEDIUM: Audit log uses unvalidated `x-forwarded-for`
- Backend finding LOW: `compute_primary_role` crashes on `None` roles

---

### Story 7: Fix WebSocket Double Broadcast & Background Task Issues [HIGH]

**Priority:** P1
**Effort:** S (1-2 hours)
**Component:** Backend

**Tasks:**
- [ ] Remove duplicate `await self.broadcast(message)` call in `websocket.py:150`
- [ ] Add `sla_retry_task` to shutdown cancellation and await loop in `main.py:1105-1115`
- [ ] Refactor background task loops to use per-item transaction isolation (open session inside loop body)
- [ ] Replace `logging.FileHandler` with `logging.handlers.RotatingFileHandler` in `main.py` (50MB, 5 backups)
- [ ] Add startup warning log if `previous_secret_key` is non-empty in config

**References:**
- Backend finding HIGH: `notify_order_update` broadcasts twice
- Backend finding MEDIUM: `sla_retry_task` orphaned on shutdown
- Backend finding HIGH: Background tasks share no single DB session transaction
- Backend finding MEDIUM: `decode_token` silently accepts tokens with previous key

---

### Story 8: Fix N+1 Queries & Multi-Booster Authorization [HIGH]

**Priority:** P1
**Effort:** M (3-4 hours)
**Component:** Backend

**Tasks:**
- [ ] Replace per-row query loop in screenshot listing (`customer_experience.py:590-598`) with `selectinload` or single JOIN
- [ ] Replace per-row query loop in `list_favorites` (`customer_experience.py:159-163`) with `WHERE id IN (...)` batch query
- [ ] Fix `update_order_tracking` to check `OrderBooster` table membership for multi-booster orders instead of just `order.booster_id`
- [ ] Consider adding screenshots endpoint behind authentication (currently public static files)

**References:**
- Backend finding HIGH: N+1 queries in screenshot listing
- Backend finding HIGH: `update_order_tracking` does not verify multi-booster participation
- Backend finding MEDIUM: Uploaded static files are public
- Backend finding MEDIUM: `list_favorites` N+1

---

### Story 9: Bot Referral Auth & Payout Button Security [CRITICAL]

**Priority:** P0
**Effort:** M (3-4 hours)
**Component:** Bot

**Tasks:**
- [ ] Replace `Authorization: Bearer discord:{id}` header in `/apply-referral` with JSON body parameter `discord_id` — let backend trust bot identity via `X-Bot-Key`
- [ ] Verify backend `/booster-payments/bot/confirm` enforces ownership of payment code by `discord_id` (server-side, not just bot-side check)
- [ ] Stop embedding payment codes in `PayoutConfirmButton.custom_id` in plaintext — use `order_booster_id` UUID and look up code server-side
- [ ] Add strict URL validation for `raiderio_url` and `warcraftlogs_url` — verify `netloc` ends with `raider.io` or `warcraftlogs.com`
- [ ] Add `max_length=20` and regex validation to `/apply-referral` code parameter

**References:**
- Bot finding CRITICAL: Referral endpoint uses untrustworthy client-supplied identity token
- Bot finding CRITICAL: PayoutConfirmButton identity check is client-side only
- Bot finding HIGH: `raiderio_url` and `warcraftlogs_url` embedded without URL validation
- Bot finding HIGH: `apply-referral` code has no length validation

---

### Story 10: Bot Restart Resilience [CRITICAL]

**Priority:** P0
**Effort:** L (5-8 hours)
**Component:** Bot

**Tasks:**
- [ ] Persist `active_tickets` dict — on `on_ready`, scan all channels in `TICKET_CATEGORY_ID` matching `ticket-*` to reconstruct the mapping
- [ ] Register `TicketControlView` as persistent view on bot startup (convert to `DynamicItem` or add `bot.add_view()` in `setup_hook`)
- [ ] On `cog_load` or first `update_group_embed` call, scan ticket channel history for existing group embed by title pattern to populate `group_embed_messages`
- [ ] Replace `asyncio.sleep(30)` in `PayoutConfirmButton.callback` with `asyncio.create_task` fire-and-forget pattern
- [ ] Fix `_cleanup_archived_tickets` false negative: `all()` over empty iterable returns `True` — add `len > 0` guard

**References:**
- Bot finding CRITICAL: `active_tickets` in-memory dict does not survive restarts
- Bot finding LOW: `TicketControlView` not registered as persistent view
- Bot finding HIGH: Group embed `message_id` map lost on restart
- Bot finding HIGH: `asyncio.sleep(30)` in button callback
- Bot finding LOW: `_cleanup_archived_tickets` false negative on empty overwrites

---

### Story 11: Bot Code Quality & Deduplication [HIGH]

**Priority:** P1
**Effort:** L (5-8 hours)
**Component:** Bot

**Tasks:**
- [ ] Create unified `BotAPIClient` in `bot/api_client.py` consolidating all per-cog API client duplicates (admin, orders, tickets, recruitment, utilities, advertiser, payments)
- [ ] Extract `cog_app_command_error` into a `BaseCog` mixin — remove 14 duplicate handler implementations
- [ ] Add null check for `member` in `my_earnings` command (`orders.py:671-678`)
- [ ] Replace inline admin check in `payout_export.py` with shared `is_admin()` predicate
- [ ] Move loyalty tier logic in `/profile` command to backend API call instead of hardcoded thresholds
- [ ] Replace hardcoded `booster_rate = 0.65` in `payout_export.py` with `Config.BOOSTER_EARNINGS_RATE`
- [ ] Add `validate_character_name()` and `validate_realm_name()` to `validation.py` — use in all modal `on_submit` handlers
- [ ] Remove dead `orders_cache` dict in `OrdersCog.__init__`
- [ ] Move `import json` to top-level in `applications.py`
- [ ] Rename `_require_linked_character` to `require_linked_character` (public API)
- [ ] Add `BOT_WEBHOOK_PORT` to `Config` class
- [ ] Fix garbled emoji Unicode in status dictionaries (`admin.py:295-304`, `orders.py:486-492`)
- [ ] Set `client_max_size` on aiohttp webhook application (64KB) and validate `Content-Type` on webhook handlers
- [ ] Add backoff/error handling for rate limits in `check_inactive_tickets` per-channel loop

**References:**
- Bot findings MEDIUM: APIClient copy-pasted into 6 cogs, `cog_app_command_error` duplicated 14 times
- Bot finding HIGH: `my_earnings` null member dereference
- Bot finding HIGH: `payout_export` admin check inconsistent
- Bot findings MEDIUM: Loyalty tier hardcoded, booster_rate hardcoded, no character/realm validation
- Bot findings MEDIUM/LOW: Dead code, encoding artifacts, webhook security

---

### Story 12: Frontend Token Security & WebSocket Gate [CRITICAL]

**Priority:** P1
**Effort:** L (5-8 hours)
**Component:** Frontend

**Tasks:**
- [ ] Evaluate migration to `HttpOnly` cookie for refresh token storage (currently both tokens in `localStorage`)
  - If migrating: backend adds `Set-Cookie` on `/auth/token/refresh`, frontend removes `localStorage` refresh token
  - If accepting risk: document in security policy and tighten CSP
- [ ] Gate `WebSocketProvider` on `isAuthenticated` — do not open WS connections for anonymous visitors
- [ ] Remove the 20-attempt reconnect loop for unauthenticated users
- [ ] Add `worker-src 'self'` to CSP in `serve.json`

**References:**
- Frontend finding CRITICAL: Tokens stored in `localStorage` — XSS-accessible
- Frontend finding CRITICAL: WebSocket connects unconditionally for unauthenticated users

---

### Story 13: Frontend Data Fetching & Error Handling [HIGH]

**Priority:** P1
**Effort:** M (3-4 hours)
**Component:** Frontend

**Tasks:**
- [ ] Add dedicated `ordersApi.get(id)` query in `OrderDetail.tsx` instead of fetching 100 orders and scanning
- [ ] Add `lookupOrder` (or destructured `mutate`) to `useEffect` dependency array in `OrderLookup.tsx`
- [ ] Add file type and size validation in `BulkImportTab.tsx` before upload
- [ ] Add URL origin allowlist in `resolveUploadUrl` — only pass through URLs from known trusted origins
- [ ] Remove raw `navigator.userAgent` from push subscription — use `getDeviceName()` instead
- [ ] Fix WebSocket reconnection stale closure — store `connect` in a ref
- [ ] Add `enabled: showAssignForm` to `admin-boosters` query in `OrderDetail.tsx`

**References:**
- Frontend findings HIGH: OrderDetail O(N) scan, OrderLookup race condition, BulkImportTab no validation
- Frontend findings HIGH: resolveUploadUrl accepts arbitrary URLs, userAgent fingerprinting, WebSocket stale closure

---

### Story 14: Frontend Error Boundaries & UX Fixes [MEDIUM]

**Priority:** P2
**Effort:** M (3-4 hours)
**Component:** Frontend

**Tasks:**
- [ ] Add top-level `ErrorBoundary` in `main.tsx` with fallback UI and "Refresh" button
- [ ] Add route-level error boundaries for admin, booster, and advertiser layouts
- [ ] Move `useSocialProof()` from `App` component to `Home` page only
- [ ] Fix or remove non-functional BattleTag input in `Dashboard.tsx` — either add save handler or point to Settings
- [ ] Replace `alert()` calls with toast notifications in `Layout.tsx`, `ServiceDetail.tsx`, `JoinTeam.tsx`
- [ ] Replace `String.replace(' ', '_')` with `String.replace(/ /g, '_')` in `SavedCharacters.tsx` and `OrderModal.tsx`
- [ ] Replace SW `skipWaiting` + forced reload with user-prompted update notification toast
- [ ] Add `enabled: isAdmin` guard to `useActionableCounts` hook
- [ ] Investigate and delete `AdminDashboard.tsx` if confirmed dead code (no active route)
- [ ] Add typed interfaces for Webhook, WebhookEventType, WebhookDelivery — replace `any` usage in `WebhooksTab.tsx`

**References:**
- Frontend findings MEDIUM: No error boundary, social proof on all routes, BattleTag silent data loss
- Frontend findings MEDIUM: alert() usage, replace first-only, SW forced reload, AdminDashboard dead code, any types

---

### Story 15: Deployment Script & Backup Fixes [HIGH]

**Priority:** P1
**Effort:** M (3-4 hours)
**Component:** Infrastructure

**Tasks:**
- [ ] Fix `deploy.sh` env generation: add `APP_DB_PASSWORD`, `REDIS_PASSWORD`, use `postgresql+asyncpg://` driver, use `app_user` not `postgres`
- [ ] Fix database name mismatch between deploy script (`infinityboost`) and docker-compose (`wow_pos`)
- [ ] Add offsite backup transfer to `backup-database.sh` (Hetzner Object Storage or Backblaze B2 via `rclone`)
- [ ] Add Discord webhook notification on backup success/failure
- [ ] Extend backup retention to 30 days for weekly snapshots
- [ ] Update `setup-tunnel.sh` to match actual production tunnel config (separate subdomains)
- [ ] Change `backend/.env` to use `app_user` instead of `postgres` superuser
- [ ] Remove `curl | bash` instructions from `deploy.sh` header comments
- [ ] Document rollback procedure (tag current image before deploy, rollback on health check failure)
- [ ] Make CSP header in `main.py` config-driven instead of hardcoded domain

**References:**
- Infra findings HIGH: deploy.sh broken env, backup local-only, tunnel script mismatch, no healthcheck
- Infra findings MEDIUM: CSP hardcoded, backend .env uses superuser
- Infra findings LOW: curl|bash pattern, no rollback mechanism

---

### Story 16: Backend Config Cleanup [MEDIUM]

**Priority:** P2
**Effort:** S (1-2 hours)
**Component:** Backend

**Tasks:**
- [ ] Remove default `CHANGEME` password from `config.py` `database_url` — make it fail loudly if unset
- [ ] Document that `previous_secret_key` must be cleared within 15 minutes after key rotation
- [ ] Document that the service must run as a single backend container (rate limiters are in-memory only)
- [ ] Add comment clarifying `BoosterPaymentHistoryItem.payment_code` exposure design intent

**References:**
- Backend findings MEDIUM/LOW: Config defaults, key rotation window, rate limiter scaling, payment code exposure

---

## Implementation Priority Matrix

| Priority | Stories | Status | Timeline |
|----------|---------|--------|----------|
| **P0 — Immediate** | ~~2~~, ~~3~~, ~~4~~, ~~5~~, 9, 10 | 4/6 done (Story 1 deferred — manual credential rotation) | This week |
| **P1 — Next sprint** | 6, 7, 8, 11, 12, 13, 15 | 0/7 done | Next 2 weeks |
| **P2 — Backlog** | 14, 16 | 0/2 done | When capacity allows |

## Findings Summary by Component

| Component | CRITICAL | HIGH | MEDIUM | LOW | Total |
|-----------|----------|------|--------|-----|-------|
| Backend | 4 | 6 | 6 | 3 | 19 |
| Frontend | 2 | 6 | 10 | 0 | 18 |
| Bot | 3 | 5 | 7 | 5 | 20 |
| Infrastructure | 4 | 6 | 7 | 3 | 20 |
| **Total** | **13** | **23** | **30** | **11** | **77** |

## Findings Summary by Category

| Category | CRITICAL | HIGH | MEDIUM | LOW | Total |
|----------|----------|------|--------|-----|-------|
| Security | 8 | 12 | 10 | 3 | 33 |
| Architecture/Reliability | 3 | 7 | 10 | 3 | 23 |
| Code Quality | 0 | 3 | 9 | 5 | 17 |
| Deployment | 2 | 1 | 1 | 0 | 4 |
| **Total** | **13** | **23** | **30** | **11** | **77** |
