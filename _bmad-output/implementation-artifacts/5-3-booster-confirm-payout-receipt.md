# Story 5.3: Booster Confirm Payout Receipt

Status: done
Created: 2026-03-04
Epic: 5 — Payment & Payout Management
Priority: High (blocks 5.4 lifecycle tracking and 5.5 edge cases)

## Story

As a booster,
I want to confirm payout receipt using the verification code,
so that the payment is officially recorded as completed.

## Acceptance Criteria

1. **Given** a booster has received gold and the verification code
   **When** they enter the verification code to confirm receipt
   **Then** the payout status advances from INITIATED to CONFIRMED
   **And** the confirmation timestamp is recorded

2. **Given** a booster enters an incorrect verification code
   **When** the confirmation is attempted
   **Then** the system rejects it with an error message
   **And** the payout remains in INITIATED status

3. **Given** a booster confirms a payout
   **When** the confirmation is processed
   **Then** the payout amount moves from "pending" to "confirmed" in their earnings dashboard
   **And** the admin is notified of the confirmation

## Tasks / Subtasks

- [x] Task 1: Add `/webhook/payment-initiated` handler to bot (AC: 1, completing 5.2 gap)
  - [x] 1.1 Add route `/webhook/payment-initiated` to `start_webhook_server()` route table in `bot/main.py` — register `handle_payment_initiated` handler
  - [x] 1.2 Implement `handle_payment_initiated()` in `bot/main.py` — verify `X-Bot-Key`, extract `booster_discord_id`, `amount`, `payment_code`, `order_numbers`, `admin_name` from JSON body
  - [x] 1.3 Send DM embed to booster: title "Payout Initiated", color gold, fields for Amount (`{amount:,}g`), Verification Code (`payment_code` in monospace), Orders (comma-joined `order_numbers` or count if >5), Admin (`admin_name`)
  - [x] 1.4 Include instruction text in embed: "Confirm receipt via `/confirm-payout` in Discord or on your Earnings page at infinityboost.me"
  - [x] 1.5 Return `{"success": true}` on success, log warning and return error on DM failure (non-fatal)

- [x] Task 2: Add `/confirm-payout` slash command to bot (AC: 1, 2)
  - [x] 2.1 Add `confirm_payout` slash command to `AdminCog` or create new `PaymentsCog` — `@app_commands.command(name="confirm-payout", description="Confirm you received a payout")` with parameter `code: str` (the PAY-XXXXXX code)
  - [x] 2.2 Defer interaction, call `POST /booster-payments/bot/confirm?discord_id={user.id}&payment_code={code}` via bot's `APIClient`
  - [x] 2.3 On success (`{"success": true}`): send followup embed "Payment Confirmed!" with amount and orders_updated count
  - [x] 2.4 On failure (`{"success": false}`): send followup error message from `response["error"]` — generic "Invalid request" (no info leakage, matching bot_confirm_payment behavior)
  - [x] 2.5 Add `confirm_payout` to `APIClient` inner class in the cog: `POST {API_URL}/booster-payments/bot/confirm` with `X-Bot-Key` header, query params `discord_id` and `payment_code`

- [x] Task 3: Add admin notification on booster confirmation (AC: 3)
  - [x] 3.1 Create `notify_bot_payment_confirmed_admin()` async function in `backend/app/routers/booster_payments.py` — sends webhook to `{BOT_WEBHOOK_URL}/webhook/payout-confirmed-admin` with payload: `admin_discord_id`, `booster_name`, `amount`, `payment_code`, `orders_updated`
  - [x] 3.2 Wire into `confirm_payment()` endpoint — after successful confirmation, add background task `notify_bot_payment_confirmed_admin()` passing the initiating admin's discord_id (from `payment.admin` relationship)
  - [x] 3.3 Wire into `bot_confirm_payment()` endpoint — same admin notification background task
  - [x] 3.4 Add route `/webhook/payout-confirmed-admin` to bot's `start_webhook_server()` route table
  - [x] 3.5 Implement `handle_payout_confirmed_admin()` in `bot/main.py` — verify `X-Bot-Key`, send DM to admin: embed "Payout Confirmed by Booster" with fields: Booster (`booster_name`), Amount (`{amount:,}g`), Code (`payment_code`), Orders Updated (`orders_updated`)

- [x] Task 4: Enhance EarningsPage.tsx with confirmation feedback (AC: 3)
  - [x] 4.1 After successful confirmation mutation, show a toast/banner with the confirmed amount: "Payment of {amount}g confirmed! Your earnings have been updated."
  - [x] 4.2 Add visual distinction in pending payments list — payments with status `awaiting_confirmation` should show a prominent "Enter Code" badge (already exists) with the payment amount highlighted
  - [x] 4.3 Add confirmed_at display in the Payment History section — show the confirmation date alongside each confirmed payment

- [x] Task 5: Write integration tests (AC: 1, 2, 3)
  - [x] 5.1 Add tests to existing `backend/tests/test_booster_payments.py` — do NOT create a new file
  - [x] 5.2 Test booster confirm via web: `POST /booster-payments/confirm` with correct code → 200, payment confirmed, OrderBooster.payment_status = PAID (partially covered by 5.2 tests — verify no duplication, extend if needed)
  - [x] 5.3 Test booster confirm wrong code: 404 with generic error (already in 5.2 — verify coverage)
  - [x] 5.4 Test booster confirm expired: 400 (already in 5.2 — verify coverage)
  - [x] 5.5 Test booster cannot confirm other booster's payment: `POST /confirm` with code belonging to different booster → 403
  - [x] 5.6 Test double confirmation: confirm same code twice → second returns 400 "already confirmed"
  - [x] 5.7 Test `GET /my-payments` reflects confirmed payment in `confirmed` list with correct `total_earned`

## Dev Notes

### Existing Infrastructure — DO NOT Rebuild

**`POST /booster-payments/confirm` — EXISTS, fully functional:**
- Location: `backend/app/routers/booster_payments.py:720-825`
- Auth: JWT (`get_current_user`), ownership check `payment.booster_id == user.id`
- Normalizes code (strip + upper), validates ownership, checks status guards (CONFIRMED/CANCELLED/EXPIRED)
- Calls `payment.confirm()`, creates PAYOUT Transaction per order_id, sets `OrderBooster.payment_status = PAID`
- Background task: `notify_bot_payment_confirmed()` → webhook to bot
- Returns `{"message": "Payment confirmed successfully", "amount": int, "confirmed_at": str, "orders_updated": int}`

**`POST /booster-payments/bot/confirm` — EXISTS, fully functional:**
- Location: `backend/app/routers/booster_payments.py:830-929`
- Auth: `X-Bot-Key` header, resolves `discord_id` → User
- Identical business logic to `confirm_payment()` but returns `{"success": bool, "error": str}` format
- Does NOT fire bot notification webhook (prevents bot-calls-bot loop)
- All errors return same `{"success": false, "error": "Invalid request"}` (prevents enumeration)

**`GET /booster-payments/my-payments` — EXISTS, fully functional:**
- Location: `backend/app/routers/booster_payments.py:604-665`
- Auth: JWT, role check (BOOSTER or ADMIN)
- Returns `BoosterPaymentListResponse`: `pending` (PENDING/AWAITING_CONFIRMATION), `confirmed` (CONFIRMED), `total_earned` (sum of confirmed amounts)
- Auto-expires stale codes on read
- Payment code is NOT exposed (no `payment_code` field in `BoosterPaymentResponse`)

**`EarningsPage.tsx` — EXISTS, has payment confirmation UI:**
- Location: `frontend/src/pages/booster/EarningsPage.tsx`
- 5 sections: Earnings Dashboard, Confirm Payment (code input form), Payment Summary stats, Pending Payments list, Payment History
- `boosterPaymentsApi.confirm(code)` mutation with success/error feedback
- `boosterPaymentsApi.getMyPayments()` query with 10s refetch interval
- `queryClient.invalidateQueries(['my-payments', 'booster-earnings'])` on success

**`/webhook/payment-confirmed` — EXISTS in bot:**
- Location: `bot/main.py:1408`
- Sends "Payment Confirmed!" DM embed to booster with amount, code, orders

**`notify_bot_payment_initiated()` — EXISTS in backend:**
- Location: `backend/app/routers/booster_payments.py:668`
- POSTs to `{BOT_WEBHOOK_URL}/webhook/payment-initiated` with booster_discord_id, amount, payment_code, order_numbers, admin_name
- Called as background task from `initiate_payment()` and `initiate_bulk_payments()`
- **BUT: Bot has NO handler for this webhook** — the route is missing from `start_webhook_server()`. Calls fail silently.

**Bot webhook server — EXISTS:**
- Location: `bot/main.py:1882-1906` (route table in `start_webhook_server()`)
- 21 registered routes including `/webhook/payment-confirmed` and `/webhook/advertiser-payment-confirmed`
- Missing: `/webhook/payment-initiated` (story 5.2 gap)
- Auth: all handlers verify `X-Bot-Key` via shared `verify_bot_key()` utility

**Bot `APIClient` pattern — EXISTS in all cogs:**
- Inner class `APIClient` wrapping `bot.api_client.session` (shared aiohttp session)
- Methods call `{API_URL}/endpoint` with `X-Bot-Key` header
- Errors return `None` — never raise from API calls

### Key Design Decisions

1. **Complete the 5.2 bot gap first** — `/webhook/payment-initiated` handler was specified in 5.2 task 2.3 but not implemented. This is prerequisite for the full booster confirmation flow (booster needs to receive the code via DM).

2. **`/confirm-payout` slash command, NOT persistent DM button** — A slash command is simpler and reusable. Persistent buttons would require DynamicItem registration and add complexity for a one-time action per payment. The booster also has the web UI as an alternative.

3. **Admin notification is a NEW webhook** — `notify_bot_payment_confirmed()` only notifies the booster. AC3 requires admin notification. Add a separate `notify_bot_payment_confirmed_admin()` to avoid breaking existing booster DM behavior.

4. **No new backend endpoints needed** — Both `confirm_payment()` (JWT) and `bot_confirm_payment()` (X-Bot-Key) are fully functional. Story 5.3 only needs: (a) bot-side handlers for webhook + slash command, (b) admin notification webhook, (c) minor frontend polish.

5. **No new migration** — No database schema changes. BoosterPayment, OrderBooster, and all status enums already exist.

6. **`bot_confirm_payment()` does NOT trigger bot notification** — This is intentional (prevents feedback loop). The slash command should display success inline via `interaction.followup.send()`, not rely on a webhook DM.

7. **Duplicate confirm logic risk** — `confirm_payment()` and `bot_confirm_payment()` share identical business logic with no shared helper. Adding admin notification to both means careful duplication. Consider extracting a shared helper in the future (story 5.4/5.5 scope), but for now duplicate the background task call to maintain the existing pattern.

### Architecture Compliance

**Backend patterns to follow:**
- `get_settings()` for `bot_webhook_url`, `bot_api_key` — already used in `booster_payments.py:24-26`
- Background tasks for Discord webhooks — fire-and-forget, do not block response
- `httpx.AsyncClient` with 10s timeout for webhook calls — already established pattern
- `selectinload()` for `payment.admin` relationship — needed to get admin's discord_id for notification
- Service functions do NOT commit — routers own the commit

**Bot patterns to follow:**
- Webhook handlers verify `X-Bot-Key` via `verify_bot_key()` — already used by all 21 handlers
- DM embeds use `discord.Embed(color=0xFFD700)` for gold-themed notifications
- All slash commands: `await interaction.response.defer()` first, then `interaction.followup.send()`
- API calls return `None` on error — caller checks for None
- Cog inner `APIClient` wraps shared `bot.api_client.session`

**Frontend patterns to follow:**
- TanStack React Query for all server state — already used in EarningsPage
- `queryClient.invalidateQueries()` after mutations — already established
- Tailwind utility classes only — no CSS modules
- Error display from `(error as any)?.response?.data?.detail` — established pattern

### Library & Framework Requirements

| Technology | Version | Usage in This Story |
|---|---|---|
| discord.py | 2.6.4 | Slash command + webhook handler |
| aiohttp | 3.11.11 | Bot webhook server route + API client calls |
| FastAPI | 0.128.0 | Extending existing endpoints with admin notification |
| httpx | (current) | Admin notification webhook call from backend |
| React | 19.2.4 | Minor EarningsPage enhancements |
| TanStack Query | 5.90.20 | Already used, no changes |

### File Structure Requirements

**Files to CREATE:**
- None (all changes go into existing files)

**Files to MODIFY:**
- `bot/main.py` — Add `/webhook/payment-initiated` handler + route, add `/webhook/payout-confirmed-admin` handler + route
- `bot/cogs/admin.py` — Add `/confirm-payout` slash command with `APIClient.confirm_payout()` method (or create a new `PaymentsCog` if admin.py is too large)
- `backend/app/routers/booster_payments.py` — Add `notify_bot_payment_confirmed_admin()` function, wire into both `confirm_payment()` and `bot_confirm_payment()` as background task
- `frontend/src/pages/booster/EarningsPage.tsx` — Enhanced confirmation feedback, confirmed_at in history
- `backend/tests/test_booster_payments.py` — Additional tests for ownership guard, double confirm, my-payments reflection

**Files to READ (reference only):**
- `backend/app/models/booster_payment.py` — BoosterPayment model, confirm() method
- `backend/app/models/order.py` — OrderBooster, PaymentStatus enum
- `bot/main.py` — Existing webhook handlers (payment-confirmed pattern at line 1408)
- `bot/cogs/recruitment.py` — DynamicItem pattern (reference, not used for this story)

### Testing Requirements

**Extend existing file: `backend/tests/test_booster_payments.py`**

Story 5.2 already has 17 tests covering core flows. Story 5.3 adds these tests:

| Test | What It Validates |
|---|---|
| `test_confirm_ownership_guard` | Booster A cannot confirm booster B's payment (403) |
| `test_confirm_double_rejected` | Second confirmation of same code returns 400 "already confirmed" |
| `test_my_payments_reflects_confirmed` | After confirming, `GET /my-payments` shows payment in `confirmed` list with updated `total_earned` |
| `test_my_payments_pending_before_confirm` | Before confirming, payment appears in `pending` list |
| `test_confirm_cancelled_rejected` | Confirming a cancelled payment returns 400 |

Note: `test_confirm_transitions_and_links`, `test_confirm_wrong_code`, `test_confirm_expired_payment` already exist from 5.2. Do NOT duplicate these. If any need enhancement, modify the existing test.

**Test infrastructure notes:**
- Use existing `booster_client`, `booster2_client`, `admin_client` fixtures
- `booster2_user` fixture for ownership guard test (booster A's code, booster B's client)
- Pre-authenticated clients with JWT via `make_token(discord_id)`
- `base_url="http://localhost"` for httpx ASGITransport

### Previous Story Intelligence

**From Story 5.2 (most recent, same epic):**
- Added payout queue endpoint, bulk initiation, audit logging (3 actions), Discord DM on initiation, OrderBooster linkage on confirmation
- **Critical bug fixed**: `await db.flush()` after `db.add(payment)` before referencing `payment.id` in audit log — SQLAlchemy `default=uuid.uuid4` is Python-side, not applied until flush
- `notify_bot_payment_initiated()` sends webhook but **bot handler is missing** — this is Task 1 of this story
- 17 tests in `test_booster_payments.py` — append to this file, do not create new one
- `BoosterPaysTab.tsx` (admin side) has bulk select/initiate UI — not relevant to booster-facing story
- `payments.ts` API module has `boosterPaymentsApi` with all needed methods

**From Story 5.2 Code Review findings (if any):**
- Duplicate confirm logic in `confirm_payment()` vs `bot_confirm_payment()` — known tech debt, not addressed in 5.3

**From Epic 4 Retrospective:**
- L5 "Mock external dependencies" — Discord webhooks are fire-and-forget background tasks, no mocking needed in integration tests (webhooks fire into void during tests)
- L3 "Service functions do NOT commit" — maintain this pattern

### Git Intelligence Summary

Recent commits (last 5):
```
552e1ce feat: story 5.2 — admin initiate payouts with verification codes
8d2a5b8 feat: story 5.1 — integer basis-point payout calculation with safe display helpers
bee50bc feat: story 4.6 — assembly edge case handling with timeout detection and partial approve
d7806da feat: story 4.5 — real-time group composition with timeout UI controls
f15d8ac feat: story 4.4 — accept/decline invitations with role capacity and enhanced DMs
```

**Key observations for 5.3:**
- Commit pattern: `feat: story X.Y — description`
- 5.2 modified `booster_payments.py`, `audit.py`, `payments.ts`, `BoosterPaysTab.tsx`, created `test_booster_payments.py`
- Bot's `main.py` was NOT modified in 5.2 (confirming the missing webhook handler gap)
- Slash command patterns established in `bot/cogs/admin.py` (defer + followup)
- Webhook handler patterns established in `bot/main.py` (verify key, parse body, send DM, return JSON)

### Cross-Story Context in Epic 5

- **Story 5.4** (Payment lifecycle tracking) will add full state history display — this story just needs current status to work correctly
- **Story 5.5** (Edge cases) handles timeout detection, disputes, double-confirmation — current code already rejects double-confirm and expired codes; 5.5 adds monitoring and dispute workflows
- **Story 5.6** (Complete payout history) adds pagination, search, and summary stats — this story's `my-payments` endpoint is the foundation

### Project Context Reference

See `_bmad-output/project-context.md` for comprehensive rules. Key rules for this story:
- Integer arithmetic for all gold calculations — payout_amount is BigInteger
- `get_settings()` with `lru_cache` for bot_webhook_url, bot_api_key
- `from_attributes=True` on Pydantic response models
- `selectinload()` for relationship eager loading — never lazy load
- Background tasks for webhook calls — fire-and-forget, log failures
- `_utc_now_naive()` for all timestamps
- Production enum values are UPPERCASE
- No `TODO`, `FIXME`, stubs, or placeholder logic
- Tests run against real PostgreSQL via SSH tunnel
- `base_url="http://localhost"` for test client

### Scope Summary

This story completes the booster-side payout confirmation experience with 3 main deliverables:

1. **Bot: Payment initiation DM + `/confirm-payout` command** — Completes the 5.2 gap (missing webhook handler) and adds Discord slash command for boosters to confirm receipt without visiting the website
2. **Admin notification on confirmation** — New `notify_bot_payment_confirmed_admin()` webhook + bot handler so admins know when boosters confirm
3. **Frontend polish** — Enhanced confirmation feedback in EarningsPage.tsx (toast, confirmed_at display)
4. **Integration tests** — 5 new tests for ownership guard, double confirm, my-payments state reflection

No new database tables. No Alembic migration. No new backend endpoints. Extends existing bot, backend webhook calls, and frontend page.

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

No debug issues encountered.

### Completion Notes List

- Task 1: Added `handle_payment_initiated()` webhook handler in `bot/main.py` — gold-themed DM embed with amount, verification code (monospace), orders, admin name, and confirmation instructions. Route registered in `start_webhook_server()`. Completes the 5.2 gap where backend sent webhooks but bot had no handler.
- Task 2: Created new `bot/cogs/payments.py` with `PaymentsCog` and `PaymentsAPIClient`. Chose separate cog over AdminCog because `/confirm-payout` is a booster command, not admin. Slash command defers, calls `bot/confirm` endpoint, displays success/error embeds. Updated `/help` command text.
- Task 3: Added `notify_bot_payment_confirmed_admin()` in `booster_payments.py` — sends webhook to bot with admin_discord_id, booster_name, amount, payment_code, orders_updated. Wired as background task into both `confirm_payment()` (JWT) and `bot_confirm_payment()` (X-Bot-Key). Added `selectinload(BoosterPayment.admin)` to bot endpoint's payment query. Added `BackgroundTasks` dependency to `bot_confirm_payment()`. Bot handler `handle_payout_confirmed_admin()` sends green-themed DM to admin.
- Task 4: Enhanced EarningsPage.tsx — success banner now shows confirmed amount from mutation response with styled green border. Pending payments with `awaiting_confirmation` status get yellow border + pulsing badge + highlighted amount. Payment History shows both date and time for `confirmed_at`.
- Task 5: Added 5 new tests to `test_booster_payments.py` — `test_confirm_ownership_guard` (403 for wrong booster), `test_confirm_double_rejected` (400 already confirmed), `test_my_payments_reflects_confirmed` (confirmed list + total_earned), `test_my_payments_pending_before_confirm` (pending list), `test_confirm_cancelled_rejected` (400 cancelled). Verified 5.2 tests (5.2-5.4) already cover confirm via web, wrong code, and expired. All 22 tests pass.

### Change Log

- 2026-03-04: Story 5.3 implementation complete — bot payment-initiated handler, /confirm-payout slash command, admin notification webhook, EarningsPage enhancements, 5 new integration tests
- 2026-03-07: Code review fixes — added PAYOUT_CONFIRMED audit action + audit log in both confirm endpoints, fixed integer division remainder loss in payout split, removed dead branch in PaymentsAPIClient, timing-safe key comparison in 3 bot webhook handlers

### File List

- `bot/main.py` — Added `handle_payment_initiated()`, `handle_payout_confirmed_admin()` handlers + 3 new routes in `start_webhook_server()`, updated `/help` command text
- `bot/cogs/payments.py` — NEW: `PaymentsCog` with `/confirm-payout` slash command + `PaymentsAPIClient`
- `backend/app/models/audit.py` — Added `PAYOUT_CONFIRMED` audit action (code review fix)
- `backend/app/routers/booster_payments.py` — Added `notify_bot_payment_confirmed_admin()`, wired admin notification into `confirm_payment()` and `bot_confirm_payment()`, added `BackgroundTasks` + `selectinload(BoosterPayment.admin)` to bot endpoint; code review: added audit logging to both confirm endpoints, fixed integer division remainder loss
- `frontend/src/pages/booster/EarningsPage.tsx` — Enhanced confirmation banner with amount, visual distinction for awaiting_confirmation, confirmed_at date+time display
- `backend/tests/test_booster_payments.py` — Added 5 new tests: ownership guard, double confirm, my-payments reflection, pending before confirm, cancelled rejection
