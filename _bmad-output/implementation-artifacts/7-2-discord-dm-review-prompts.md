# Story 7.2: Discord DM Review Prompts

Status: done

## Story

As a system,
I want to prompt customers for reviews via Discord DM after a configurable delay following order completion,
so that review submission rates increase through timely reminders without spamming customers who already reviewed.

## Critical Context: Immediate Completion DM Already Exists

The order completion flow ALREADY sends a Discord DM with a "Leave Feedback" button immediately when an order is marked COMPLETED. This story adds a **delayed follow-up reminder** for customers who did not review after that initial prompt.

### What Already Exists (DO NOT REBUILD)

| Component | Location | What It Does |
|---|---|---|
| FeedbackView | `bot/main.py:87-98` | Persistent URL button linking to `/lookup?order={order_number}` |
| `/webhook/order-complete` handler | `bot/main.py:102-149` | Sends immediate DM with completion embed + FeedbackView button on order completion |
| `send_order_complete_notification()` | `backend/app/services/notification_service.py:366-388` | Backend helper that POSTs to `/webhook/order-complete` |
| `notify_order_status_change()` | `backend/app/services/notification_service.py:75-176` | Called from order completion endpoint; triggers `send_order_complete_notification()` for COMPLETED orders (line 160-166) |
| Order completion endpoint | `backend/app/routers/orders.py:1379-1478` | Marks order COMPLETED, triggers notification chain |
| Review model | `backend/app/models/customer.py:11-48` | Review with rating, comment, detailed ratings, `created_at`, `updated_at` |
| `has-review` endpoint | `backend/app/routers/customer.py:415-438` | `GET /customer/orders/{id}/has-review` — checks if review exists |
| Background task pattern | `backend/app/main.py:500-580` | `stale_payment_monitoring_task()` — best reference for the new task pattern |
| Lifespan task startup | `backend/app/main.py:720-748` | Where new background tasks are registered |
| Lifespan task shutdown | `backend/app/main.py:766-777` | Where background tasks are cancelled |
| AuditLog dedup pattern | `backend/app/main.py:530-540` | Query AuditLog for recent entries to deduplicate alerts |
| Webhook auth pattern | `bot/main.py:106-108` | `X-Bot-Key` header check against `Config.BOT_API_KEY` |
| DM error handling pattern | `bot/main.py:146-149` | `discord.Forbidden` (DMs disabled) + `discord.HTTPException` — log and continue |
| `send_discord_notification()` | `backend/app/services/notification_service.py:338-363` | Generic webhook helper for bot DMs |

### What This Story Adds

| Component | Purpose |
|---|---|
| **Backend background task** | Periodic scan for completed orders missing reviews past reminder delay |
| **Bot webhook handler** | `/webhook/review-reminder` — sends softer follow-up DM with feedback button |
| **Notification service helper** | `send_review_reminder()` — POSTs to bot webhook |
| **AuditLog dedup** | Prevents sending multiple reminders per order |
| **Settings config** | `review_reminder_delay_hours` (default: 1) |
| **Tests** | Background task logic, suppression, dedup |

## Acceptance Criteria

1. **Given** an order is marked as COMPLETED
   **When** a configurable delay has passed (default: 1 hour after completion)
   **Then** the customer receives a Discord DM prompting them to leave a review
   **And** the DM includes the order summary and a link to the review page

2. **Given** a customer has already submitted a review before the reminder fires
   **When** the reminder trigger evaluates the order
   **Then** the DM is suppressed — no duplicate prompts for reviewed orders

3. **Given** the customer has DMs disabled or the bot cannot reach them
   **When** the DM fails to deliver
   **Then** the failure is logged and no retry spam occurs
   **And** the review prompt remains accessible on the web platform

4. **Given** the Discord API is rate-limited
   **When** review prompts are queued
   **Then** the system respects rate limits and delivers prompts with appropriate backoff

## Tasks / Subtasks

- [x] Task 1: Add `review_reminder_delay_hours` setting (AC: #1)
  - [x] 1.1 Add `review_reminder_delay_hours: int = 1` to Settings in `backend/app/config.py`
- [x] Task 2: Backend background task — `review_reminder_task()` (AC: #1, #2)
  - [x] 2.1 Implement `review_reminder_task()` in `backend/app/main.py` following `stale_payment_monitoring_task()` pattern
  - [x] 2.2 Query: orders WHERE status=COMPLETED AND completed_at < now - delay AND completed_at > now - 7d AND no Review row exists AND no REVIEW_REMINDER_SENT audit log within 24h
  - [x] 2.3 For each qualifying order: call `send_review_reminder()`, write AuditLog entry for dedup
  - [x] 2.4 Register task in lifespan startup (line ~748) and shutdown (line ~771)
- [x] Task 3: Add `REVIEW_REMINDER_SENT` audit action (AC: #2)
  - [x] 3.1 Add `REVIEW_REMINDER_SENT = "REVIEW_REMINDER_SENT"` to `AuditAction` enum in `backend/app/models/audit.py`
  - [x] 3.2 Create Alembic migration to add the new enum value (chain from current head 026)
- [x] Task 4: Notification service helper (AC: #1)
  - [x] 4.1 Add `send_review_reminder()` to `backend/app/services/notification_service.py` — POST to `/webhook/review-reminder`
  - [x] 4.2 Payload: `customer_discord_id`, `order_number`, `service_name`, `frontend_url`
- [x] Task 5: Bot webhook handler `/webhook/review-reminder` (AC: #1, #3, #4)
  - [x] 5.1 Add `handle_review_reminder()` handler in `bot/main.py`
  - [x] 5.2 Build embed: softer reminder tone (not duplicate of completion DM), include service name and order number
  - [x] 5.3 Reuse existing `FeedbackView` for the feedback button
  - [x] 5.4 Handle `discord.Forbidden` and `discord.HTTPException` — log warning, return success (AC: #3)
  - [x] 5.5 Register route in webhook server setup (line ~2094)
- [x] Task 6: Tests (AC: all)
  - [x] 6.1 Test reminder task sends webhook for qualifying orders (completed > delay, no review)
  - [x] 6.2 Test reminder suppressed when review exists
  - [x] 6.3 Test reminder dedup — no second reminder within 24h (AuditLog check)
  - [x] 6.4 Test reminder not sent for non-COMPLETED orders
  - [x] 6.5 Test configurable delay honored

## Dev Notes

### Architecture Decision: Backend Background Task

Use the same pattern as `stale_payment_monitoring_task()` in `backend/app/main.py:500-580`:
- Infinite `while True` loop with `asyncio.sleep()` interval
- Uses `async_session()` context manager for DB access
- AuditLog-based dedup (query for recent entries, skip if found)
- Webhook call to bot for DM delivery
- All errors caught and logged, task never crashes

**Run interval:** Every 15 minutes (same ballpark as `check_payment_deadlines` in bot).
**Initial offset:** `await asyncio.sleep(240)` — stagger from other tasks (SLA=0, stuck=60, assignment=120, stale_payment=180).

### Background Task Implementation

```python
async def review_reminder_task():
    """Send review reminder DMs for completed orders past the configured delay."""
    from app.database import async_session
    from app.models.order import Order, OrderStatus
    from app.models.customer import Review
    from app.models.audit import AuditLog, AuditAction
    from app.services.audit_service import log_audit_event
    from app.services.notification_service import send_review_reminder
    from sqlalchemy.orm import selectinload

    await asyncio.sleep(240)  # Offset from other tasks

    while True:
        try:
            delay_hours = settings.review_reminder_delay_hours
            cutoff = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=delay_hours)
            max_age = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=7)

            async with async_session() as db:
                # Find completed orders past delay with no review (max 7 days old)
                result = await db.execute(
                    select(Order)
                    .options(selectinload(Order.customer), selectinload(Order.service))
                    .outerjoin(Review, Review.order_id == Order.id)
                    .where(
                        Order.status == OrderStatus.COMPLETED,
                        Order.completed_at < cutoff,
                        Order.completed_at > max_age,  # Don't spam for old orders
                        Review.id.is_(None),  # No review exists
                    )
                )
                orders = result.scalars().all()

                for order in orders:
                    try:
                        # Dedup: skip if reminder already sent in last 24h
                        dedup_cutoff = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=24)
                        existing = await db.execute(
                            select(AuditLog).where(
                                AuditLog.action == AuditAction.REVIEW_REMINDER_SENT,
                                AuditLog.resource_id == str(order.id),
                                AuditLog.created_at > dedup_cutoff,
                            )
                        )
                        if existing.scalar_one_or_none():
                            continue

                        # Skip if customer has no Discord linked
                        customer_discord_id = order.customer.discord_id if order.customer else None
                        if not customer_discord_id:
                            continue

                        # Send reminder webhook
                        await send_review_reminder(
                            discord_id=customer_discord_id,
                            order_number=order.order_number,
                            service_name=order.service.name if order.service else None,
                        )

                        # Record audit log for dedup
                        await log_audit_event(
                            db=db,
                            action=AuditAction.REVIEW_REMINDER_SENT,
                            user=None,  # System action
                            resource_type="order",
                            resource_id=str(order.id),
                            details={"order_number": order.order_number},
                        )
                        await db.commit()
                    except Exception:
                        logger.exception("Failed to send review reminder for order %s", order.id)
                        await db.rollback()

        except Exception:
            logger.exception("Review reminder task error")

        await asyncio.sleep(900)  # 15 minutes
```

**Important:** The query needs `selectinload(Order.customer)` and `selectinload(Order.service)` to avoid lazy-load MissingGreenlet errors. Check if `Order.customer` relationship exists — if not, join to `users` table by `Order.customer_id` and select `discord_id` directly.

### Order Model Relationships (Verified)

- `Order.customer_id` (line 112) — FK to `users.id`
- `Order.customer` (line 210) — relationship to `User` (has `discord_id` field)
- `Order.service_id` (line 121) — FK to `services.id` (nullable)
- `Order.service` (line 219) — relationship to `Service` (has `name` field)
- `Order.completed_at` (line 170) — nullable DateTime, set when order reaches COMPLETED
- `Order.order_number` (line 104) — String(20), unique, indexed
- Use `selectinload(Order.customer)` and `selectinload(Order.service)` in queries to avoid MissingGreenlet

### Alembic Migration for AuditAction Enum

The `AuditAction` enum is a PostgreSQL enum type. Adding a new value requires:
```python
# In migration upgrade():
op.execute("ALTER TYPE auditaction ADD VALUE 'REVIEW_REMINDER_SENT'")

# In migration downgrade():
# PostgreSQL does not support removing enum values easily.
# Use the standard pattern: create new type without the value, migrate column, drop old type
```

**Revision ID constraint:** <=32 chars. Use something like `027_review_reminder_audit`.
**Chain from:** Current head is migration 026 (`026_review_updated_at`).

### Bot Webhook Handler

```python
async def handle_review_reminder(request):
    """Handle review reminder webhook — send follow-up DM to customer."""
    try:
        api_key = request.headers.get("X-Bot-Key")
        if api_key != Config.BOT_API_KEY:
            return web.json_response({"error": "Unauthorized"}, status=401)

        data = await request.json()
        customer_discord_id = data.get("customer_discord_id")
        order_number = data.get("order_number")
        service_name = data.get("service_name", "N/A")
        frontend_url = data.get("frontend_url", "http://localhost:3000")

        if customer_discord_id:
            try:
                customer = await bot.fetch_user(int(customer_discord_id))
                if customer:
                    embed = discord.Embed(
                        title="How was your boost?",
                        description=f"Your order **{order_number}** was completed recently. We'd love to hear your feedback!",
                        color=discord.Color.blue()
                    )
                    embed.add_field(name="Service", value=service_name, inline=True)
                    embed.add_field(
                        name="Share Your Experience",
                        value="Your review helps other customers and our boosters improve.",
                        inline=False
                    )
                    embed.set_footer(text="This is a one-time reminder. No further messages will be sent about this order.")

                    view = FeedbackView(order_number, frontend_url)
                    await customer.send(embed=embed, view=view)
                    logger.info("[Webhook] Sent review reminder to customer %s for order %s", customer_discord_id, order_number)
            except discord.Forbidden:
                logger.warning("[Webhook] Cannot DM customer %s - DMs disabled", customer_discord_id)
            except discord.HTTPException as e:
                logger.error("[Webhook] Failed to send review reminder: %s", e)

        return web.json_response({"success": True})
    except Exception as e:
        logger.error("[Webhook] Review reminder error: %s", e)
        return web.json_response({"error": str(e)}, status=500)
```

**Tone difference from completion DM:**
- Completion DM: celebratory ("Order Completed!", green, thank you)
- Reminder DM: friendly/casual ("How was your boost?", blue, one-time reminder note)

### Notification Service Helper

Add to `backend/app/services/notification_service.py`, following `send_order_complete_notification()` pattern (line 366-388):

```python
async def send_review_reminder(
    discord_id: str,
    order_number: str,
    service_name: str = None,
):
    """Send review reminder DM via bot webhook."""
    try:
        async with httpx.AsyncClient() as client:
            await client.post(
                f"{BOT_WEBHOOK_URL}/webhook/review-reminder",
                json={
                    "customer_discord_id": discord_id,
                    "order_number": order_number,
                    "service_name": service_name,
                    "frontend_url": FRONTEND_URL,
                },
                headers={"X-Bot-Key": BOT_API_KEY},
                timeout=10.0,
            )
    except httpx.HTTPError as e:
        logger.warning("Failed to send review reminder: %s", e)
```

### Testing Strategy

Tests go in `backend/tests/test_reviews.py` (created in story 7.1 with 12 tests). Add new tests there.

**Test approach:** Mock the `send_review_reminder` call (it's an HTTP POST to bot, not testable against real bot). Test the background task query logic by:
1. Creating orders in COMPLETED status with appropriate timestamps
2. Creating/not creating Review rows
3. Creating/not creating AuditLog dedup entries
4. Verifying the task logic correctly identifies qualifying orders

**Alternative:** Extract the query logic into a testable service function (e.g., `get_orders_needing_review_reminder(db, delay_hours)`) and test that directly. This is cleaner than testing the full background task loop.

### Project Structure Notes

- **Backend config:** `backend/app/config.py` — add `review_reminder_delay_hours`
- **Backend task:** `backend/app/main.py` — add `review_reminder_task()` function and lifespan registration
- **Backend notification:** `backend/app/services/notification_service.py` — add `send_review_reminder()`
- **Backend audit enum:** `backend/app/models/audit.py` — add `REVIEW_REMINDER_SENT` to `AuditAction`
- **Backend migration:** `backend/alembic/versions/027_review_reminder_audit.py` — new enum value
- **Bot webhook:** `bot/main.py` — add `handle_review_reminder()` handler and route registration
- **Tests:** `backend/tests/test_reviews.py` — add reminder tests

### Anti-Patterns to Avoid

- **DO NOT** create a bot task loop for this — backend owns the DB query logic and scheduling
- **DO NOT** add a `review_reminder_sent_at` column to Order — use AuditLog for dedup (consistent with stale payment pattern)
- **DO NOT** send reminders for orders older than 7 days — add a max age check to avoid spamming for ancient orders
- **DO NOT** retry DM delivery on failure — log and move on (existing pattern)
- **DO NOT** use `db.commit()` inside the notification service helper — it's an HTTP call, not DB
- **DO NOT** create a separate cog for this — it's a single webhook handler in bot/main.py
- **DO NOT** send the reminder if `customer_discord_id` is null/empty — some customers may not have Discord linked

### Key Patterns from Story 7.1

- **Alembic revision ID limit:** <=32 chars in varchar(32) column
- **asyncpg datetime:** All datetimes must be naive UTC — `datetime.now(timezone.utc).replace(tzinfo=None)`
- **Service functions MUST NOT commit:** Use `db.flush()` only; callers own commit
- **Flush before referencing auto-generated IDs:** Always flush after `db.add()` before using the ID
- **MissingGreenlet prevention:** Save needed fields (IDs, discord_id) to local vars before `db.commit()` or `session.expire_all()`
- **AuditLog for dedup:** Query recent entries instead of in-memory tracking (survives restarts)

### References

- [Source: bot/main.py#L87-98] — FeedbackView (reuse for reminder button)
- [Source: bot/main.py#L102-149] — `/webhook/order-complete` handler (DM pattern reference)
- [Source: backend/app/main.py#L500-580] — `stale_payment_monitoring_task()` (background task pattern)
- [Source: backend/app/main.py#L720-748] — Lifespan task startup
- [Source: backend/app/main.py#L766-777] — Lifespan task shutdown
- [Source: backend/app/services/notification_service.py#L366-388] — `send_order_complete_notification()` (webhook helper pattern)
- [Source: backend/app/services/notification_service.py#L338-363] — `send_discord_notification()` (generic DM pattern)
- [Source: backend/app/models/customer.py#L11-48] — Review model
- [Source: backend/app/routers/customer.py#L415-438] — `has-review` endpoint
- [Source: backend/app/models/audit.py] — AuditAction enum, AuditLog model
- [Source: backend/app/services/audit_service.py] — `log_audit_event()` helper
- [Source: backend/tests/test_reviews.py] — Existing review tests (add reminder tests here)
- [Source: _bmad-output/planning-artifacts/epics.md#Story-7.2] — Original acceptance criteria
- [Source: _bmad-output/implementation-artifacts/7-1-submit-reviews-with-star-ratings.md] — Previous story context

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

None — clean implementation, no debug issues.

### Completion Notes List

- Task 1: Added `review_reminder_delay_hours: int = 1` to Settings in config.py
- Task 2: Implemented `review_reminder_task()` in main.py following stale_payment_monitoring_task pattern. 240s initial offset, 15min interval. Query uses selectinload for Order.customer and Order.service, outerjoin to Review to filter unreviewed orders, AuditLog dedup within 24h. Saves fields to local vars before potential session expiry.
- Task 3: Added `REVIEW_REMINDER_SENT = "review_reminder_sent"` to AuditAction enum. Created Alembic migration 027_review_reminder_audit chaining from 026_review_updated_at.
- Task 4: Added `send_review_reminder()` to notification_service.py. POSTs to `/webhook/review-reminder` with customer_discord_id, order_number, service_name, frontend_url.
- Task 5: Added `handle_review_reminder()` webhook handler in bot/main.py. Uses blue embed with softer "How was your boost?" tone. Reuses FeedbackView. Handles discord.Forbidden and discord.HTTPException gracefully. Registered route at `/webhook/review-reminder`.
- Task 6: Added 5 tests in TestReviewReminderQuery class. Extracted `_get_orders_needing_reminder()` helper for testable query logic. All 17 tests pass (12 existing + 5 new).

### File List

- `backend/app/config.py` — Added review_reminder_delay_hours setting
- `backend/app/main.py` — Added review_reminder_task(), registered in lifespan startup/shutdown
- `backend/app/models/audit.py` — Added REVIEW_REMINDER_SENT to AuditAction enum
- `backend/alembic/versions/027_review_reminder_audit.py` — New migration for audit enum value
- `backend/app/services/notification_service.py` — Added send_review_reminder() helper
- `backend/app/services/review_reminder_service.py` — Extracted query logic for testability (code review fix)
- `bot/main.py` — Added handle_review_reminder() handler and route registration
- `backend/tests/test_reviews.py` — 6 review reminder query tests (5 original + 1 max_age boundary)

## Senior Developer Review (AI)

**Reviewer:** MaleSyrup on 2026-03-09

### Findings & Fixes Applied

| ID | Severity | Issue | Fix |
|---|---|---|---|
| H1 | HIGH | `scalar_one_or_none()` in dedup check could raise `MultipleResultsFound` if 2+ audit logs exist for same order | Changed to `scalars().first()` in both main.py and extracted service |
| M1 | MEDIUM | Test helper duplicated production query logic — tests don't verify actual production code path | Extracted query into `review_reminder_service.py`, imported in both task and tests |
| M2 | MEDIUM | No test for 7-day max_age boundary exclusion | Added `test_old_order_excluded_after_7_days` |
| L1 | LOW | No test for customer without discord_id | False finding — `discord_id` is NOT NULL in schema; defensive check is harmless |
| L2 | LOW | `int(customer_discord_id)` unguarded in bot handler | Added `ValueError` catch with warning log |

**Test count:** 18 total (12 existing + 6 reminder tests)
