# Security Audit Report — Infinity Boost (2026-03-12)

## Tools Used
- **Trivy v0.69.3** — Container/dependency scanning (CVEs, Dockerfiles, secrets)
- **Semgrep** — SAST (OWASP Top 10, Python, TypeScript, Docker rules)
- **Manual code audit** — 6 parallel agents covering auth, payments, IDOR, injection, infra, bot

## Pre-Audit Fixes (Trivy/Semgrep automated scan)
- [x] Upgraded aiohttp 3.11.11 -> 3.13.3 in bot (CVE-2025-69223 HIGH + 3 MEDIUM)
- [x] Deleted .playwright-mcp/ logs (leaked JWT tokens) + added to .gitignore
- [x] postgres/Dockerfile USER directive — false positive (entrypoint drops to postgres via gosu)

---

## CRITICAL (4 findings)

### C1: Race condition on affiliate balance deduction
- **File:** `backend/app/routers/orders.py`
- **Issue:** No `SELECT FOR UPDATE` on Affiliate row when deducting balance. Two concurrent orders can double-spend.
- **Fix:** Added `.with_for_update()` to Affiliate query during order creation
- **Status:** [x] FIXED

### C2: Bot endpoint bypasses order state machine
- **File:** `backend/app/routers/bot.py`
- **Issue:** Sets `order.status` directly without calling `execute_status_transition()`, bypassing validation, history, version counter.
- **Fix:** All 6 status change sites now use `execute_status_transition()` (update, transaction, start-roll, end-roll)
- **Status:** [x] FIXED

### C3: Unvalidated redirect_uri in Discord OAuth
- **File:** `backend/app/routers/auth.py`
- **Issue:** `redirect_uri` from client passed to Discord token exchange without allowlist validation.
- **Fix:** Added `ALLOWED_REDIRECT_URIS` frozenset built from settings; rejects unrecognized URIs with 400
- **Status:** [x] FIXED

### C4: No OAuth state parameter (login CSRF)
- **File:** `backend/app/routers/auth.py`, `frontend/src/utils/security.ts`
- **Issue:** No `state` parameter for CSRF protection in Discord OAuth flow.
- **Fix:** Frontend generates nonce via `buildOAuthState()` in all 5 login locations (Layout, Affiliate, BecomeAdvertiser, ServiceDetail, JoinTeam), stores in sessionStorage, passes as `state` to Discord. `validateOAuthState()` in AuthCallback validates nonce before code exchange. Backend logs missing state as security warning.
- **Status:** [x] FIXED (full frontend + backend)

---

## HIGH (8 findings)

### H1: No token revocation / logout mechanism
- **File:** `backend/app/services/auth.py`, `backend/app/routers/auth.py`
- **Issue:** No logout endpoint, no token blacklist. Stolen JWT valid for 24h.
- **Fix:** Implemented Redis-backed token blacklist (`blacklist:{jti}` keys with TTL). Added `POST /auth/logout` endpoint that blacklists current access token and revokes refresh token. `get_current_user` now checks blacklist before granting access. Frontend calls logout endpoint on sign-out (fire-and-forget for UX).
- **Status:** [x] FIXED

### H2: Bot can set arbitrary total_gold
- **File:** `backend/app/routers/bot.py`
- **Issue:** Bot endpoints allow overriding `order.total_gold` — enables commission fraud.
- **Fix:** Added `total_gold >= gold_paid` validation on both PATCH and POST /transactions. Added audit logging for price changes.
- **Status:** [x] FIXED

### H3: Cancelled orders don't refund affiliate balance
- **File:** `backend/app/routers/orders.py`
- **Issue:** When PENDING order with `affiliate_balance_used > 0` is cancelled, balance is never restored.
- **Fix:** `cancel_order` now fetches Affiliate with `FOR UPDATE`, restores balance, logs audit event
- **Status:** [x] FIXED

### H4: update_order lacks FOR UPDATE — double completion race
- **File:** `backend/app/routers/orders.py`
- **Issue:** `PATCH /orders/{id}` reads order without row lock. Two concurrent completions = double commission.
- **Fix:** Added `.with_for_update()` to order query in `update_order`
- **Status:** [x] FIXED

### H5: WebSocket auth bypasses ban check
- **File:** `backend/app/main.py`
- **Issue:** WebSocket validates JWT but never checks DB for user existence or ban status.
- **Fix:** Added DB lookup + ban check after auth. Connection accepted first (required by ASGI protocol), auth validated before registering with broadcast manager — unauthenticated clients never receive data. Closes with 4001 (auth failure) or 4003 (banned).
- **Status:** [x] FIXED

### H6: Client IP spoofing in auth router
- **File:** `backend/app/routers/auth.py`
- **Issue:** `get_client_ip()` trusts `X-Forwarded-For` unconditionally.
- **Fix:** Replaced with `_extract_client_ip()` from middleware (validates trusted proxy CIDRs)
- **Status:** [x] FIXED

### H7: JWT 24h lifetime with no refresh token
- **File:** `backend/app/config.py`, `backend/app/services/auth.py`, `frontend/src/services/api/client.ts`
- **Issue:** Single long-lived access token (24h), no refresh mechanism, no server-side revocation.
- **Fix:** Access token reduced to 15 minutes. Added refresh token system (7-day TTL, stored in Redis as `refresh:{jti}`). `POST /auth/refresh` endpoint with token rotation (old refresh revoked, new pair issued). Frontend axios interceptor auto-refreshes on 401 with coalesced concurrent requests. `POST /auth/discord` now returns both `access_token` and `refresh_token`.
- **Status:** [x] FIXED

### H8: IDOR in lookup_order — multi-booster participants
- **File:** `backend/app/routers/orders.py`
- **Issue:** `lookup_order` checks `order.booster_id` but not `order.order_boosters` participants.
- **Fix:** Added `selectinload(Order.order_boosters)` + participant check
- **Status:** [x] FIXED

---

## MEDIUM (15 findings)

### M1: IP spoofing in AuditLogMiddleware
- **File:** `backend/app/main.py`
- **Fix:** Replaced inline X-Forwarded-For parsing with `_extract_client_ip(request)`
- **Status:** [x] FIXED

### M2: Missing iat/jti JWT claims
- **File:** `backend/app/services/auth.py`
- **Fix:** Added `iat` (issued-at) and `jti` (uuid4) claims to JWT payload
- **Status:** [x] FIXED

### M3: Roles stale until next login
- **File:** `backend/app/routers/auth.py`
- **Issue:** User roles only refreshed on login. Discord role changes not reflected until next login.
- **Fix:** `GET /auth/me` now calls Discord API to sync roles on every page load. Role, guild membership, and discord_roles are updated in DB if changed. Logs role transitions for audit trail.
- **Status:** [x] FIXED

### M4: SSRF via admin webhook URL
- **File:** `backend/app/routers/audit.py`
- **Fix:** Added `_validate_webhook_url()` — enforces HTTPS, rejects private/loopback/link-local IPs and internal hostnames. Applied via field_validator on WebhookCreate/WebhookUpdate.
- **Status:** [x] FIXED

### M5: Affiliate counters use 32-bit Integer
- **File:** `backend/app/models/marketing.py`
- **Fix:** Changed 8 counter columns from Integer to BigInteger (Affiliate: total_referrals, successful_referrals, total_gold_generated, total_earnings, available_balance, lifetime_payouts; AffiliateReferral: total_purchases, total_gold_spent). Alembic migration `031_affiliate_bigint` widens columns from INTEGER to BIGINT.
- **Status:** [x] FIXED

### M6: Non-atomic bundle/flash sale counter increments
- **File:** `backend/app/routers/orders.py`, `backend/app/services/marketing_service.py`
- **Fix:** Replaced Python `+= 1` with atomic SQL `UPDATE ... SET col = col + 1`. Added `FOR UPDATE` on flash sale select.
- **Status:** [x] FIXED

### M7: No validation on price_modifier bounds
- **File:** `backend/app/services/order_service.py`
- **Fix:** Added `modifier > 0` check, `min_value/max_value` enforcement for number options, `total >= 0` guard
- **Status:** [x] FIXED

### M8: No per-route rate limits on admin/payment endpoints
- **File:** `backend/app/middleware.py`, admin/payment routers
- **Fix:** Added `rate_limit_admin_mutations` (30/min) and `rate_limit_payment_mutations` (10/min) as router-level dependencies
- **Status:** [x] FIXED

### M9: CSP unsafe-inline for styles
- **Status:** [x] ACCEPTED RISK (Tailwind requires inline styles)

### M10: Missing role check on advertiser tier endpoints
- **File:** `backend/app/routers/advertiser.py`
- **Fix:** Changed `get_current_user` to `get_advertiser_or_admin` on both tier endpoints
- **Status:** [x] FIXED

### M11: DM invitation buttons lack user identity verification
- **File:** `bot/cogs/recruitment.py`
- **Fix:** Encoded target booster Discord ID in button custom_id, added identity check in callback
- **Status:** [x] FIXED

### M12: Webhook server binds 0.0.0.0:8080
- **Status:** [x] ACCEPTED RISK (Docker internal network only, API key required)

### M13: Bot UtilitiesCog/ServicesCog init bug — code after raise
- **File:** `bot/cogs/utilities.py`, `bot/cogs/services.py`
- **Issue:** Init code placed after `raise error` in error handler — background tasks never start.
- **Fix:** Moved init code (api, audit_logger, background tasks, category dicts) to `__init__`
- **Status:** [x] FIXED

### M14: HTTPS redirect trusts X-Forwarded-Proto without proxy check
- **File:** `backend/app/main.py`
- **Fix:** Added `_is_trusted_proxy()` check before trusting X-Forwarded-Proto header
- **Status:** [x] FIXED

### M15: --legacy-peer-deps in frontend Docker build
- **File:** `frontend/Dockerfile`
- **Fix:** Verified no peer dep conflicts exist with current dependency versions. Removed `--legacy-peer-deps` flag from `npm install` in Dockerfile.
- **Status:** [x] FIXED

---

## LOW (12 findings)

### L1: Missing OrderUpdate.notes length/sanitization
- **Fix:** Added `sanitize_string(v, max_length=2000)` field_validator
- **Status:** [x] FIXED

### L2: Missing Discord ID validation in InviteBoostersRequest
- **Fix:** Applied `validate_discord_id()` to each list entry
- **Status:** [x] FIXED

### L3: Path traversal guard missing on bundle/game image delete
- **Fix:** Added `resolve().is_relative_to()` check on both endpoints
- **Status:** [x] FIXED

### L4: File upload reads full content before size check
- **File:** `backend/app/routers/games.py`, `audit.py`, `customer_experience.py`, `operations.py`
- **Fix:** Replaced `await file.read()` with chunked streaming reads (1MB chunks) with early 413 rejection on size limit exceeded. Images: 5MB limit, screenshots/CSV: 10MB limit. Pattern matches existing implementation in `services.py` and `marketing.py`.
- **Status:** [x] FIXED

### L5: JWT in localStorage
- **Status:** [x] ACCEPTED RISK (strong CSP mitigates, access token now 15min with refresh rotation)

### L6: Unauthenticated capacity check leaks operational metrics
- **Fix:** Public response now returns only `available` and `reason`, stripped internal counters
- **Status:** [x] FIXED

### L7: Application status endpoints expose role info
- **Fix:** Removed `is_booster`/`is_advertiser` from public response schemas
- **Status:** [x] FIXED

### L8: Webhook rate limiter never prunes stale entries
- **Fix:** Empty keys deleted from `_requests` dict after timestamp pruning
- **Status:** [x] FIXED

### L9: Bot order_number not regex-validated
- **Fix:** Created `bot/validation.py` with `validate_order_number()`, applied to all 10+ slash command entry points
- **Status:** [x] FIXED

### L10: Unused database.py in bot holds idle DB connection
- **Fix:** Deleted `bot/database.py` (confirmed no imports)
- **Status:** [x] FIXED

### L11: No hash pinning on dependencies
- **File:** `backend/requirements.txt`, `bot/requirements.txt`, `backend/Dockerfile`, `bot/Dockerfile`
- **Fix:** Generated SHA256 hashes for all Python dependencies via `pip-compile --generate-hashes` inside a Linux Docker container (matching the target platform). Created `requirements.in` source files for pip-tools workflow. Dockerfiles use `pip install --require-hashes` to enforce hash verification at build time. To update deps: edit `requirements.in`, then run `docker run --rm -v ./backend:/work -w /work python:3.12-slim bash -c "pip install pip-tools -q && pip-compile --generate-hashes --strip-extras --no-header --allow-unsafe -o requirements.txt requirements.in"`.
- **Status:** [x] FIXED

### L12: Docker images not pinned to SHA256
- **File:** `backend/Dockerfile`, `bot/Dockerfile`, `frontend/Dockerfile`, `postgres/Dockerfile`
- **Fix:** All 4 Dockerfiles now pin base images to SHA256 digests (e.g., `python:3.12-slim@sha256:ccc708...`, `node:20-alpine@sha256:b88333...`, `postgres:15-alpine@sha256:fceb6f...`).
- **Status:** [x] FIXED

---

## Summary

| Severity | Total | Fixed | Accepted Risk | Deferred |
|----------|-------|-------|---------------|----------|
| CRITICAL | 4 | 4 | 0 | 0 |
| HIGH | 8 | 8 | 0 | 0 |
| MEDIUM | 15 | 13 | 2 | 0 |
| LOW | 12 | 11 | 1 | 0 |

**36 of 39 findings fixed. 3 accepted risks. 0 deferred.**

## Accepted Risks
1. **M9: CSP unsafe-inline for styles** — Required by Tailwind CSS framework. Removing breaks all frontend styling.
2. **M12: Webhook server binds 0.0.0.0:8080** — Docker internal network only, API key required for all requests.
3. **L5: JWT in localStorage** — Mitigated by strong CSP, 15-minute access token lifetime, and refresh token rotation.

## Dependency Update Workflow
To update Python dependencies after this audit:
1. Edit `backend/requirements.in` or `bot/requirements.in` with new version pins
2. Run: `pip-compile --generate-hashes --strip-extras --no-header --allow-unsafe --output-file=requirements.txt requirements.in`
3. Rebuild Docker images — `--require-hashes` flag enforces hash verification
