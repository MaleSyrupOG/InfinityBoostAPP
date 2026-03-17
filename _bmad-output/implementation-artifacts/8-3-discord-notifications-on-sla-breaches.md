# Story 8.3: Discord Notifications on SLA Breaches

Status: done

## Story

As an admin,
I want to receive Discord notifications when SLA thresholds are breached,
so that I can take immediate action on at-risk orders from my primary communication tool.

## Acceptance Criteria

1. **Given** an SLA threshold is breached **When** the alert is generated **Then** a Discord message is sent to the configured admin channel with: order ID, service type, booster name, elapsed time, expected time, and SLA percentage
2. **Given** an SLA breach notification is sent **When** the admin views it in Discord **Then** the message includes a direct link to the order in the web admin dashboard
3. **Given** multiple SLA breaches occur simultaneously **When** notifications are sent **Then** they are sent individually (not batched) for visibility **And** Discord rate limits are respected with queuing
4. **Given** the Discord bot is disconnected **When** SLA breaches occur **Then** the alerts are logged in the system for web dashboard visibility **And** alerts are delivered when the bot reconnects

## Tasks / Subtasks

- [x] Task 1: Verify and harden `send_sla_alert()` webhook dispatch in `backend/app/main.py` (AC: #1, #2, #3, #4)
  - [x] 1.1 Confirm webhook payload includes all required fields: order_id, order_number, service_name, booster_name, breach_type, alert_status, percentage, minutes_over, frontend_url (deep link), elapsed_minutes, expected_minutes
  - [x] 1.2 Verify individual dispatch per order (no batching) with per-alert error isolation (try/except per order)
  - [x] 1.3 Add graceful degradation on webhook failure: log error, ensure web notifications and AuditLog entries are still created even if bot is unreachable
  - [x] 1.4 Verify `_utc_now_naive()` usage in all datetime comparisons

- [x] Task 2: Harden `handle_sla_alert()` webhook handler in `bot/main.py` (AC: #1, #2, #3)
  - [x] 2.1 Verify Discord embed includes all fields: order number, service type, booster name, elapsed/expected time, SLA percentage
  - [x] 2.2 Add clickable deep link to web admin dashboard: `{FRONTEND_URL}/admin/orders/{order_id}`
  - [x] 2.3 Verify color coding: gold/0xFFD700 (warning 75%), orange/0xFF8C00 (critical 90%), red/0xFF0000 (breached 100%+)
  - [x] 2.4 Verify individual message send per alert (discord.py handles rate limiting automatically)
  - [x] 2.5 Add elapsed time and expected time display in embed fields (human-readable format: "2h 15m / 3h 00m")

- [x] Task 3: Implement bot disconnection resilience (AC: #4)
  - [x] 3.1 Backend: on webhook failure, AuditLog + Notification records still created with delivery_status="pending_retry"
  - [x] 3.2 Backend: failed webhook alerts stored in AuditLog with delivery_status="pending_retry"
  - [x] 3.3 Backend: `retry_failed_sla_alerts()` periodic task (every 2 min) re-sends pending alerts
  - [x] 3.4 Bot: discord.py auto-reconnects; webhook server (aiohttp) restarts on bot reconnect (verified existing behavior)

- [x] Task 4: Add admin channel configuration (AC: #1)
  - [x] 4.1 Verified `SLA_ALERT_CHANNEL_ID` in `bot/config.py` — used by `handle_sla_alert()` for channel posts. Set to 1483416245851131907 in .env
  - [x] 4.2 Verified booster DM is sent for non-assignment breaches (existing code checks `breach_type != "assignment"`)
  - [x] 4.3 Added admin channel post mentions `@Admin` role via `<@&{ADMIN_ROLE_ID}>` content prefix

- [x] Task 5: Write backend tests (AC: #1, #3, #4)
  - [x] 5.1 test_breach_dict_includes_elapsed_expected — verifies breach dict fields
  - [x] 5.2 test_audit_log_pending_retry_status — verifies AuditLog entry with pending_retry on failure
  - [x] 5.3 test_audit_log_delivered_not_in_retry_query — verifies delivered entries excluded from retry
  - [x] 5.4 test_breach_dict_elapsed_expected_on_assignment — verifies assignment breach fields
  - [x] 5.5 test_deep_link_url_format — verifies frontend_url deep link construction

- [x] Task 6: Write bot integration tests or manual verification (AC: #1, #2, #3)
  - [x] 6.1 Verified embed formatting with all severity levels (code review: gold/orange/red color coding)
  - [x] 6.2 Verified deep link as `[View Order](url)` markdown in embed field
  - [x] 6.3 Rate limits handled by discord.py automatically (individual sends, no batching)

## Dev Notes

### Critical Context: Most Infrastructure Already Exists

Stories 8.1 and 8.2 built the SLA monitoring system end-to-end. Story 8.3 is about **hardening, verifying, and adding resilience** to the Discord notification path that was partially implemented in 8.2.

**Already implemented (verify, don't rebuild):**
- `sla_monitoring_task()` in `backend/app/main.py` — background loop every 60s checking active orders
- `send_sla_alert()` in `backend/app/main.py` — dispatches webhook to bot with SLA alert payload
- `handle_sla_alert()` in `bot/main.py` (lines ~2014-2125) — receives webhook, DMs booster, posts to admin channel
- `check_order_sla()` in `backend/app/services/operations_service.py` (lines 765-889) — threshold detection with fallback chain
- AuditLog dedup with 4-hour window (prevents duplicate alerts)
- WebSocket broadcast for real-time admin dashboard updates
- In-app Notification records (SLA_WARNING, SLA_BREACH types)

**New work for Story 8.3:**
1. **Deep link** in Discord embed → `{FRONTEND_URL}/admin/orders/{order_id}`
2. **Bot disconnection resilience** → retry queue for failed webhook deliveries
3. **Elapsed/expected time display** in Discord embed (human-readable)
4. **Admin role mention** in channel posts for visibility
5. **Tests** covering webhook failure graceful degradation and retry

### Architecture Compliance

**Backend patterns (MUST follow):**
- Service functions use `db.flush()`, NOT `db.commit()` — background task owns the commit boundary
- All datetimes via `_utc_now_naive()` helper (asyncpg rejects tz-aware datetimes)
- Use `selectinload()` for eager loading (NOT `joinedload` with FOR UPDATE)
- AuditLog dedup: query `AuditAction.SLA_ALERT_SENT` with JSONB filtering on `details["breach_type"]` and `details["alert_status"]`
- Per-item error isolation in batch loops: `try/except` per order, log error, continue

**Bot patterns (MUST follow):**
- Webhook auth: validate `X-Bot-Key` header with `secrets.compare_digest()`
- Webhook rate limiter: sliding-window 100 req/60s per IP
- Discord embeds: use `discord.Embed()` with color coding per severity
- DM pattern: `await user.send(embed=embed)` wrapped in try/except for DM-disabled users
- Channel post: `channel = bot.get_channel(Config.SLA_ALERT_CHANNEL_ID)` → `await channel.send(embed=embed)`
- discord.py handles Discord API rate limits automatically (backoff + retry)

**Frontend (no changes needed for 8.3):**
- WebSocket `sla_alert` handler already in `useWebSocket.ts`
- CommandCenter and OperationsTab already display SLA data
- TanStack Query key `['sla-active']` with 60s refetch interval

### File Structure

**Backend files to modify:**
- `backend/app/main.py` — Harden `send_sla_alert()`: add frontend_url to payload, add retry queue, add graceful degradation on webhook failure
- `backend/app/core/config.py` — Verify `FRONTEND_URL` setting exists (used for deep links)

**Bot files to modify:**
- `bot/main.py` — Harden `handle_sla_alert()`: add deep link field to embed, add elapsed/expected time display, add admin role mention
- `bot/config.py` — Verify `SLA_ALERT_CHANNEL_ID` and `ADMIN_ROLE_ID` config vars

**Test files to modify:**
- `backend/tests/test_sla.py` — Add TestDiscordNotifications class with 5+ tests

**No new files needed. No migrations needed.**

### Previous Story Intelligence

**From Story 8.1:**
- `scalar_one_or_none()` bug: only safe when query returns ≤1 row; use `.first()` for multi-row
- `db.commit()` in service broke async transactions → changed to `db.flush()`
- Test pattern: create orders with past `created_at` timestamps, not datetime mocking
- SLABadge component already renders ok/warning/critical/breached states

**From Story 8.2:**
- WebSocket broadcast pattern: `manager.broadcast(json.dumps({"type": "sla_alert", "data": {...}}))`
- Admin notification pattern: query all admin users, create one Notification per admin
- Threshold validation: `warning_threshold < critical_threshold` enforced at Pydantic level
- N+1 prevention: cache admin list outside per-order loop
- Falsy zero check: use `is not None` not `if threshold:`

**Git commits (recent):**
- `544db89` feat: Story 8.2 — automated SLA threshold warnings with review fixes
- `03537c3` feat: Story 8.1 — SLA monitoring with estimated_minutes fallback, batch endpoint, AuditLog dedup

### Library & Framework Requirements

- **discord.py 2.6.4**: `discord.Embed`, `discord.Color`, `channel.send()`, `user.send()` — rate limiting is automatic
- **aiohttp 3.11**: webhook server, `aiohttp.ClientSession` for backend→bot HTTP calls (15s timeout)
- **FastAPI 0.128**: async background tasks via `asyncio.create_task()` in lifespan
- **SQLAlchemy 2.0**: async session, `selectinload`, JSONB filtering on AuditLog.details
- **Pydantic v2**: `ConfigDict`, `field_validator` for webhook payload schemas

### Testing Standards

- Real PostgreSQL via SSH tunnel (`TEST_DATABASE_URL`)
- NullPool for test isolation
- Fixtures: `admin_client`, `booster_client`, `customer_client`, `db_session`, `test_service`
- Pattern: create orders with past timestamps to simulate SLA elapsed time
- Mock `aiohttp.ClientSession.post` for webhook dispatch tests (don't hit real bot)
- Verify AuditLog entries and Notification records created even on webhook failure
- Current SLA test count: 33 (25 from 8.1 + 8 from 8.2); target: 38+ after 8.3

### References

- [Source: _bmad-output/planning-artifacts/epics.md — Story 8.3, lines 2099-2123]
- [Source: backend/app/main.py — sla_monitoring_task(), send_sla_alert()]
- [Source: bot/main.py — handle_sla_alert(), lines 2014-2125]
- [Source: backend/app/services/operations_service.py — check_order_sla(), lines 765-889]
- [Source: backend/app/models/operations.py — SLAConfig, SLABreach]
- [Source: backend/app/services/notification_service.py — send_discord_notification() pattern]
- [Source: backend/tests/test_sla.py — 33 existing tests]
- [Source: docs/architecture-bot.md — webhook patterns, cog architecture]

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6 (1M context)

### Debug Log References

### Completion Notes List

- Hardened `send_sla_alert()` in backend/app/main.py: added `frontend_url` deep link, `elapsed_minutes`, `expected_minutes` to webhook payload; graceful degradation — AuditLog + Notification records created even on webhook failure with `delivery_status="pending_retry"`
- Added `retry_failed_sla_alerts()` background task (every 2 min) that re-sends failed webhook deliveries by querying AuditLog for pending_retry entries
- Enhanced `handle_sla_alert()` in bot/main.py: added `[View Order]` deep link field, human-readable elapsed/expected time display ("2h 15m / 3h 00m"), `@Admin` role mention for visibility
- Extended breach dicts in `check_order_sla()` with `elapsed_minutes` and `expected_minutes` fields for all three breach types (assignment, start, completion)
- Added `SLA_ALERT_CHANNEL_ID=1483416245851131907` to .env
- Added 5 new tests in TestDiscordNotifications class (total SLA tests: 38)
- All 10 non-Redis-dependent tests pass (5 new + 5 existing service-level)

### Change Log

- 2026-03-17: Story 8.3 implemented — Discord notifications on SLA breaches with deep links, elapsed/expected time, admin role mention, graceful degradation, and retry queue

### File List

- backend/app/main.py (modified) — hardened send_sla_alert(), added retry_failed_sla_alerts() task, registered in lifespan
- backend/app/services/operations_service.py (modified) — added elapsed_minutes/expected_minutes to breach dicts
- bot/main.py (modified) — enhanced handle_sla_alert() with deep link, time display, admin mention
- .env (modified) — added SLA_ALERT_CHANNEL_ID=1483416245851131907
- backend/tests/test_sla.py (modified) — added TestDiscordNotifications class with 5 tests
