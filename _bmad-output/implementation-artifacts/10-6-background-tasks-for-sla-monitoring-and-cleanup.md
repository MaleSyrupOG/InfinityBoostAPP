# Story 10.6: Background Tasks for SLA Monitoring and Cleanup — Verification & Hardening

Status: done

## Story

As a system,
I want the bot to run background tasks for SLA monitoring, cleanup, and scheduled operations,
so that platform health is maintained automatically without manual intervention.

## Context: What Already Exists

The platform has **17 background tasks** across bot and backend:

**Bot tasks (7):**
| Task | Interval | Cog | Purpose |
|------|----------|-----|---------|
| `check_orders_task` | 15s | tickets | Poll confirmed orders, post for roll, start pre-assigned |
| `check_cancellations_task` | 20s | tickets | Delete ticket channels, DM customer + booster |
| `check_expired_task` | 30s | recruitment | Auto-decline expired multi-booster invitations |
| `check_assembly_timeout_task` | 60s | recruitment | Alert admin on assembly timeouts |
| `update_order_status_channel` | 30s | utilities | Live dashboard embed in status channel |
| `check_inactive_tickets` | 30min | utilities | Auto-close inactive support tickets (24h) |
| `check_payment_deadlines` | 15min | utilities | Auto-cancel unpaid orders past deadline |

**Backend tasks (10):**
| Task | Interval | Purpose |
|------|----------|---------|
| `sla_monitoring_task` | 5min | Check SLA thresholds, send alerts |
| `retry_failed_sla_alerts` | 2min | Retry failed webhook deliveries |
| `stuck_order_monitoring_task` | 5min | Detect stuck orders (2x SLA) |
| `expired_assignment_task` | 60s | Expire timed-out single-booster assignments |
| `stale_payment_monitoring_task` | 5min | Detect stale AWAITING_CONFIRMATION payouts |
| `review_reminder_task` | 15min | Send review reminders after completion |
| `tier_demotion_evaluation_task` | 6h | Evaluate advertiser tier demotions |
| Rate limiter cleanup | Middleware | Clean up expired rate limit buckets |
| Login tracker cleanup | Middleware | Clean up failed login attempt records |
| Archived ticket cleanup | on_ready | Delete read-only tickets >24h |

**All 4 ACs are already satisfied:**
1. SLA monitoring runs every 5min with threshold warnings
2. Cleanup tasks handle stale tickets, expired sessions, and orphaned records
3. All tasks have try/except with logging; task scheduler continues on failure
4. All tasks resume on restart (backend via lifespan, bot via cog_load + before_loop)

## Acceptance Criteria

1. **Given** the bot is running **When** SLA monitoring executes **Then** all active orders evaluated (ALREADY DONE — backend `sla_monitoring_task`)
2. **Given** the bot is running **When** cleanup tasks execute **Then** stale tickets, expired sessions cleaned up (ALREADY DONE — 4 cleanup tasks)
3. **Given** a background task fails **When** error occurs **Then** logged with context, scheduler continues (ALREADY DONE — all tasks have try/except)
4. **Given** bot starts/restarts **When** tasks resume **Then** no duplicates or missed tasks (ALREADY DONE — AuditLog dedup + DB flags)

## Tasks / Subtasks

- [x] Task 1: Verify all background tasks are healthy (AC: #1, #2, #3, #4)
  - [x] 1.1 Verified: all 7 bot tasks start in cog __init__ and have @before_loop with wait_until_ready()
  - [x] 1.2 Verified: all 10 backend tasks start in lifespan and cancel on shutdown (lines 1003-1114)
  - [x] 1.3 Verified: all tasks have try/except with logger.error; none crash the loop
  - [x] 1.4 Verified: SLA uses AuditLog dedup (4h), cancellations use DB flag + local set, invitations expire server-side
  - [x] 1.5 Verified: all 7 bot tasks have cog_unload → .cancel()

- [x] Task 2: Audit before_loop waits (AC: #4)
  - [x] 2.1 All 7 bot tasks already have @before_loop with wait_until_ready() — no fixes needed
  - [x] 2.2 No missing before_loop decorators found

- [x] Task 3: Add task health logging on startup (AC: #3)
  - [x] 3.1 Added on_ready task health log — iterates all cogs, finds task loops, logs running/stopped status
  - [x] 3.2 Deferred /admin task-status command (low priority, logs are sufficient for now)

## Dev Notes

### Patterns Already Established
- **AuditLog dedup** (4h or 24h window) — survives restarts, no in-memory state needed
- **DB flag dedup** (e.g., `cancellation_dm_sent`) — persistent across restarts
- **Startup offsets** — backend tasks use staggered `asyncio.sleep(offset)` to reduce DB contention
- **Graceful DM failure** — catch `discord.Forbidden` separately, log warning, continue
- **Proper cancellation** — backend tasks catch `asyncio.CancelledError` and re-raise

### Key Files
- Bot: `bot/cogs/utilities.py` (3 tasks), `bot/cogs/tickets.py` (2 tasks), `bot/cogs/recruitment.py` (2 tasks)
- Backend: `backend/app/main.py` (lifespan block, lines 1003-1114)
- Shared: AuditLog dedup pattern in `backend/app/services/audit_service.py`

### Risk Assessment
- **No risk**: Task 1 is verification only
- **Low risk**: Task 2 adds `before_loop` decorators (no behavior change, just safety)
- **Low risk**: Task 3 adds logging (informational only)

## Dev Agent Record

### Agent Model Used

### Debug Log References

### Completion Notes List

### File List
