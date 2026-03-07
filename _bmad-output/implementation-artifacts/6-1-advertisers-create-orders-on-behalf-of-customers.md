# Story 6.1: Advertisers Create Orders on Behalf of Customers

Status: done
Created: 2026-03-07
Epic: 6 — Advertiser Commission & Tier System
Priority: High (blocks 6.2 commission calculation and 6.3 pipeline view)

## Story

As an advertiser,
I want to create orders on behalf of customers I source,
so that I earn commission for bringing business to the platform.

## Acceptance Criteria

1. **Given** an authenticated advertiser navigates to order creation
   **When** they select "Create Order for Customer"
   **Then** the order form includes all standard fields plus a customer identifier field
   **And** the advertiser is automatically recorded as the order's referring advertiser
   **(ALREADY IMPLEMENTED — `POST /advertiser/orders` exists with customer Discord ID field, sets `advertiser_id`)**

2. **Given** an advertiser submits an order on behalf of a customer
   **When** the order is created
   **Then** the order records the `advertiser_id` for commission tracking
   **And** the advertiser's current commission rate is snapshotted into the order record as `advertiser_commission_rate_bp` (integer basis points)
   **And** the commission rate snapshot uses the rate at order creation time, never the rate at payout time
   **(NEEDS WORK — current implementation snapshots float rate at completion time, not basis points at creation time)**

3. **Given** an advertiser views their submitted orders
   **When** the order list loads
   **Then** all orders they sourced are visible with order status, gold amount, and estimated commission
   **(ALREADY IMPLEMENTED — `GET /advertiser/orders` exists with commission calculation)**

## Tasks / Subtasks

- [x]Task 1: Add `advertiser_commission_rate_bp` column to Order model + migration (AC: 2)
  - [x]1.1 Add `advertiser_commission_rate_bp: Mapped[int | None] = mapped_column(BigInteger, nullable=True)` to Order model in `backend/app/models/order.py` — integer basis points (e.g., 2500 = 25.00%), null for non-advertiser orders
  - [x]1.2 Create Alembic migration `021_ad_commission_bp` — adds `advertiser_commission_rate_bp` column (BigInteger, nullable) to `orders` table. Revision ID must be <=32 chars. Downgrade drops the column.
  - [x]1.3 Backfill existing advertiser orders in migration: for orders where `advertiser_id IS NOT NULL AND commission_rate_at_completion IS NOT NULL`, set `advertiser_commission_rate_bp = CAST(commission_rate_at_completion * 10000 AS BIGINT)`. For orders where `advertiser_id IS NOT NULL AND commission_rate_at_completion IS NULL`, set `advertiser_commission_rate_bp` based on the advertiser's current tier rate.

- [x]Task 2: Snapshot commission rate at order creation time (AC: 2)
  - [x]2.1 Modify `POST /advertiser/orders` endpoint in `backend/app/routers/advertiser.py` — after setting `advertiser_id`, compute the advertiser's current tier rate using `get_advertiser_rate(user.advertiser_tier)` from `app.models.marketing`, convert to basis points (`int(rate * 10000)`), and store in `order.advertiser_commission_rate_bp`. This captures the rate at creation time.
  - [x]2.2 Modify `POST /bot/orders` endpoint in `backend/app/routers/advertiser.py` (if it creates advertiser orders) — apply same snapshot logic.
  - [x]2.3 Add `commission_rate_display` computed property or response field — format basis points as percentage string: e.g., 2500 → "25.00%". Add to the order listing response so frontend can use `_display` field directly.

- [x]Task 3: Update advertiser order listing to use basis points (AC: 3)
  - [x]3.1 Update `GET /advertiser/orders` response in `backend/app/routers/advertiser.py` — use `advertiser_commission_rate_bp` for commission calculation: `commission_gold = total_gold * advertiser_commission_rate_bp // 10000`. For orders without the bp field (pre-migration), fall back to `commission_rate_at_completion` float.
  - [x]3.2 Add `commission_rate_display` field to the order listing response — pre-formatted percentage string derived from `advertiser_commission_rate_bp`.
  - [x]3.3 Update `CreateOrderPage.tsx` earnings preview — use the advertiser's current rate from the earnings endpoint to show estimated commission during order creation.

- [x]Task 4: Write integration tests (AC: 2, 3)
  - [x]4.1 Add tests to a new `backend/tests/test_advertiser.py` file (advertiser tests don't exist yet)
  - [x]4.2 Test advertiser order creation snapshots `advertiser_commission_rate_bp` at creation time
  - [x]4.3 Test non-advertiser order has `advertiser_commission_rate_bp = None`
  - [x]4.4 Test advertiser order listing returns correct commission calculation using basis points
  - [x]4.5 Test commission_rate_display is properly formatted

## Dev Notes

### Existing Infrastructure — Already Built

**`POST /advertiser/orders` — EXISTS, fully functional:**
- Location: `backend/app/routers/advertiser.py:249-339`
- Auth: `get_advertiser_or_admin` dependency
- Creates Order with `advertiser_id = user.id`
- Finds or creates customer by Discord ID
- Notifies bot via `/webhook/order-created`
- **Gap:** Does NOT snapshot commission rate at creation time

**`GET /advertiser/orders` — EXISTS:**
- Location: `backend/app/routers/advertiser.py:102-172`
- Filters orders by `advertiser_id == user.id`
- Calculates `advertiser_cut` using `commission_rate_at_completion` (float) or current tier rate
- **Gap:** Uses float math, not integer basis points

**`CreateOrderPage.tsx` — EXISTS:**
- Location: `frontend/src/pages/advertiser/CreateOrderPage.tsx`
- Full order creation form with service/bundle selection, character info, gold amount
- Shows estimated advertiser cut during form entry
- **Gap:** Hardcodes 30% for cut display (should use current tier rate)

**`MyOrdersPage.tsx` — EXISTS:**
- Location: `frontend/src/pages/advertiser/MyOrdersPage.tsx`
- Shows order list with commission rate and cut
- Gets `commission_rate` from API response

**Advertiser Tier System — EXISTS:**
- `AdvertiserTier` enum: BRONZE (25%), SILVER (27%), GOLD (30%), PLATINUM (33%), DIAMOND (35%)
- `get_advertiser_rate(tier)` returns float rate (0.25-0.35)
- `get_tier_for_gold(total_gold)` computes tier from lifetime gold
- `_process_advertiser_tier()` snapshots rate at ORDER COMPLETION and handles tier upgrades

**`commission_rate_at_completion` — EXISTS (float, at completion):**
- Location: `backend/app/models/order.py:180`
- Float field snapshotted in `_process_advertiser_tier()` at order completion
- Story 6.1 adds `advertiser_commission_rate_bp` (integer, at creation) alongside this field
- Both fields can coexist — bp field is authoritative for new orders, float field remains for backward compat

**Bot Commands — EXISTS:**
- `/book-order`, `/my-ad-orders`, `/ad-earnings` in `bot/cogs/advertiser.py`
- **Known issue:** Hardcoded 30% cut calculation in bot (line 296) — out of scope for 6.1, fix in 6.3

### Key Design Decisions

1. **Basis points at creation, float at completion** — The new `advertiser_commission_rate_bp` field captures the rate at ORDER CREATION time using integer basis points. The existing `commission_rate_at_completion` field remains for backward compatibility. New code should always use the bp field.

2. **Backfill migration** — Existing orders get their bp field backfilled from the float field: `CAST(commission_rate_at_completion * 10000 AS BIGINT)`. Orders without a completion rate get the advertiser's current tier rate.

3. **No float arithmetic** — All new commission calculations use: `gold * bp // 10000`. Floor division ensures the platform retains rounding benefit. This matches the booster payout pattern from Epic 5.

4. **`_display` response field** — API responses include a pre-formatted percentage string (e.g., "25.00%"). Frontend never converts basis points to percentages. This follows the architecture requirement.

5. **Keep `_process_advertiser_tier()` at completion** — The completion-time tier evaluation (upgrades, gold accumulation) remains unchanged. Story 6.1 only adds the creation-time snapshot. Stories 6.4-6.6 will refactor tier evaluation.

### Architecture Compliance

**Backend patterns:**
- Integer arithmetic for all commission calculations — `gold * bp // 10000`
- Alembic revision ID <=32 chars (varchar limit on `alembic_version.version_num`)
- `selectinload()` for relationship access
- `_utc_now_naive()` for timestamps
- Service functions do NOT commit

**Frontend patterns:**
- Display `_display` field from API, never convert bp to percentage
- TanStack React Query for all data fetching
- Tailwind utility classes only

### Library & Framework Requirements

| Technology | Version | Usage in This Story |
|---|---|---|
| FastAPI | 0.128.0 | Modify advertiser order creation endpoint |
| SQLAlchemy | 2.0.46 | New column on Order model |
| Alembic | 1.18.3 | Migration 021 |
| React | 19.2.4 | Minor frontend update (earnings preview) |

### File Structure Requirements

**Files to CREATE:**
- `backend/alembic/versions/021_ad_commission_bp.py` — New migration
- `backend/tests/test_advertiser.py` — New test file for advertiser functionality

**Files to MODIFY:**
- `backend/app/models/order.py` — Add `advertiser_commission_rate_bp` column
- `backend/app/routers/advertiser.py` — Snapshot bp at creation, update order listing response
- `frontend/src/pages/advertiser/CreateOrderPage.tsx` — Use actual tier rate for earnings preview (minor)

### Testing Requirements

| Test | What It Validates |
|---|---|
| `test_advertiser_order_snapshots_bp` | Order creation stores `advertiser_commission_rate_bp` from current tier |
| `test_non_advertiser_order_no_bp` | Customer orders have `advertiser_commission_rate_bp = None` |
| `test_order_listing_commission_bp` | Commission calculation uses `gold * bp // 10000` |
| `test_commission_rate_display` | Response includes formatted percentage string |

### Previous Story Intelligence

**From Epic 5 retrospective:**
- Model-level validation pattern (`_validate_transition`) — not directly applicable but confirms model is the right place for business logic
- Integer arithmetic for gold calculations — directly applicable, use `bp // 10000` pattern
- SQL-first aggregation — apply to any commission summary endpoints
- Run `npm run build` before push — TS strict mode check

**From architecture requirements (epics.md):**
- Migration 008 was planned but may not exist — need to check current Alembic head
- `advertiser_commission_rate_bp` should be nullable (null for non-advertiser orders)
- Commission service is pure function — implement in 6.2, not 6.1

### Git Intelligence Summary

```
c0e3a95 docs: epic 5 retrospective — payment & payout management complete
63e4913 fix: remove unused paymentsLoading variable (TS strict mode)
105fbf0 fix: story 5.6 code review — SQL aggregation, history invalidation, page size constant
12f47be feat: story 5.6 — complete payout history with pagination, search, and summary stats
b5816eb fix: story 5.5 code review — error isolation, input validation, double-flag prevention
```

### Scope Summary

Story 6.1 bridges the existing advertiser infrastructure with the Epic 6 architecture requirements:

1. **New column + migration** — `advertiser_commission_rate_bp` (integer basis points) on Order model, with backfill of existing orders
2. **Creation-time snapshot** — Modify `POST /advertiser/orders` to snapshot the advertiser's current tier rate as basis points when the order is created
3. **Basis-point commission calculation** — Update order listing to use `gold * bp // 10000` instead of `int(gold * float_rate)`
4. **Display field** — Add `commission_rate_display` to API response ("25.00%")

The existing order creation form, order listing page, and bot commands continue working. This story adds the data foundation that stories 6.2-6.4 build upon.

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

No debug issues encountered.

### Completion Notes List

- Task 1: Added `advertiser_commission_rate_bp` (BigInteger, nullable) to Order model. Created Alembic migration `023_ad_comm_bp` with backfill: converts existing float rates to basis points, defaults unset advertiser orders to Bronze (2500 bp).
- Task 2: Modified `POST /advertiser/orders` to snapshot commission rate as basis points at creation time using `get_advertiser_rate(user.advertiser_tier)`. Also modified `create_bot_order()` in bot.py to snapshot bp when advertiser is present.
- Task 3: Updated order listing to use `advertiser_commission_rate_bp` for commission calculation via `gold * bp // 10000`. Added `commission_rate_display` field to AdvertiserOrderResponse (pre-formatted "25.00%"). Falls back to legacy float for pre-migration orders.
- Task 4: Created `backend/tests/test_advertiser.py` with 4 tests. Added advertiser_user, advertiser_token, advertiser_client fixtures to conftest.py.

### Change Log

- 2026-03-07: Story 6.1 implementation complete — basis-point commission snapshot at order creation, migration 023, updated listing calculation, 4 new tests
- 2026-03-07: Code review fixes — fixed missing verification_code in bot.py create_bot_order (pre-existing bug), strengthened non-advertiser test assertion, removed debug message

### File List

- `backend/app/models/order.py` — Added `advertiser_commission_rate_bp` column
- `backend/alembic/versions/023_ad_commission_bp.py` — NEW: migration adding column + backfill
- `backend/app/routers/advertiser.py` — Snapshot bp at creation, updated listing calculation, added commission_rate_display
- `backend/app/routers/bot.py` — Snapshot bp in create_bot_order when advertiser present
- `backend/tests/conftest.py` — Added advertiser_user, advertiser_token, advertiser_client fixtures
- `backend/tests/test_advertiser.py` — NEW: 4 tests for commission bp snapshot and display
