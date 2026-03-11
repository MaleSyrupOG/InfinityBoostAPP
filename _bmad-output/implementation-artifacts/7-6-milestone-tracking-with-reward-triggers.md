# Story 7.6: Milestone Tracking with Reward Triggers

Status: done

## Story

As a system,
I want to track customer milestones based on order count thresholds and trigger rewards,
so that customers receive recognition and incentives at key engagement points.

## Acceptance Criteria

1. **Given** milestone thresholds are configured (e.g., 5th order, 10th order, 25th order)
   **When** a customer completes an order that crosses a threshold
   **Then** the milestone achievement is recorded
   **And** the associated reward is triggered (discount code, bonus, or recognition)

2. **Given** a milestone is achieved
   **When** the reward is triggered
   **Then** the customer is notified via both web notification and Discord DM
   **And** the reward is automatically applied to their account

3. **Given** a customer has achieved multiple milestones
   **When** they view their profile
   **Then** all achieved milestones are displayed with dates and rewards received

4. **Given** a milestone configuration is updated
   **When** new thresholds are set
   **Then** customers who already passed the new thresholds are not retroactively awarded unless explicitly configured

## Tasks / Subtasks

- [x] Task 1: Backend — Milestone models, enums, and migration (AC: #1, #4)
  - [x] 1.1 Add `CustomerMilestone` enum to `backend/app/models/marketing.py` with values: `FIRST_ORDER`, `FIFTH_ORDER`, `TENTH_ORDER`, `TWENTY_FIFTH_ORDER`, `FIFTIETH_ORDER`, `HUNDREDTH_ORDER`. Convention: UPPERCASE values with snake_case names (e.g., `FIRST_ORDER = "first_order"`).
  - [x] 1.2 Add `CUSTOMER_MILESTONES` dict to `backend/app/models/marketing.py` — keyed by `CustomerMilestone`, each entry has: `label` (str), `order_threshold` (int), `reward_type` (str: "recognition" | "bonus_gold" | "discount_code"), `reward_value` (int — gold amount or discount percentage, 0 for recognition-only), `description` (str — customer-facing message), `icon` (str — emoji for display). Milestones: 1st (recognition), 5th (500g bonus), 10th (1000g bonus), 25th (2500g bonus), 50th (5000g bonus), 100th (10000g bonus).
  - [x] 1.3 Add `CustomerMilestoneConfig` model to `backend/app/models/marketing.py` — DB table `customer_milestone_configs`. Fields: `id` (UUID PK), `milestone` (CustomerMilestone enum, unique), `label` (String(50)), `order_threshold` (Integer, NOT NULL), `reward_type` (String(20): "recognition", "bonus_gold", "discount_code"), `reward_value` (Integer, default 0), `description` (Text), `icon` (String(10)), `is_active` (Boolean, default True), `retroactive` (Boolean, default False — AC #4), `created_at`, `updated_at`. Index on `(milestone, is_active)`.
  - [x] 1.4 Add `CustomerMilestoneAchievement` model to `backend/app/models/marketing.py` — DB table `customer_milestone_achievements`. Fields: `id` (UUID PK), `user_id` (FK → users.id, NOT NULL), `milestone` (CustomerMilestone enum, NOT NULL), `order_id` (FK → orders.id, nullable — the order that triggered it), `reward_type` (String(20)), `reward_value` (Integer), `reward_applied` (Boolean, default False — tracks if bonus gold was credited), `achieved_at` (DateTime, NOT NULL). Unique constraint on `(user_id, milestone)` — each milestone achieved once. Index on `user_id`.
  - [x] 1.5 Add `MILESTONE_ACHIEVED = "milestone_achieved"` to `AuditAction` enum in `backend/app/models/audit.py`.
  - [x] 1.6 Add `MILESTONE_ACHIEVED = "milestone_achieved"` to `NotificationType` enum in `backend/app/models/notification.py`.
  - [x] 1.7 Create Alembic migration `030_customer_milestones` (22 chars, within 32-char limit). `depends_on = "029_loyalty_discount"`. Creates: `customermilestone` enum type, `customer_milestone_configs` table, `customer_milestone_achievements` table. Adds `MILESTONE_ACHIEVED` to `auditaction` and `notificationtype` enums. Seeds default milestone configs from `CUSTOMER_MILESTONES` dict. Downgrade drops tables, removes enum values, drops enum type.

- [x] Task 2: Backend — Milestone service (AC: #1, #2, #4)
  - [x] 2.1 Create `backend/app/services/customer_milestone_service.py` with the following functions:
  - [x] 2.2 `get_active_milestone_configs(db) -> list[CustomerMilestoneConfig]` — returns all active configs ordered by `order_threshold` ascending.
  - [x] 2.3 `get_customer_achievements(db, user_id) -> list[CustomerMilestoneAchievement]` — returns all achievements for a customer, ordered by `achieved_at` descending.
  - [x] 2.4 `check_and_award_milestones(db, user_id, completed_count, order_id) -> list[CustomerMilestoneAchievement]` — Core function. For each active milestone config where `order_threshold <= completed_count`: check if `CustomerMilestoneAchievement` already exists for `(user_id, milestone)`. If not, create achievement record, create AuditLog entry with action `MILESTONE_ACHIEVED` and details `{milestone, threshold, reward_type, reward_value}`. Return list of newly achieved milestones (can be multiple if customer jumps thresholds). Uses `db.flush()` only.
  - [x] 2.5 `apply_milestone_reward(db, achievement) -> None` — For `reward_type == "bonus_gold"`: add `reward_value` to `User.affiliate_balance` (this is the existing gold-credit field). Set `achievement.reward_applied = True`. For `reward_type == "recognition"`: set `reward_applied = True` (no gold action). For `reward_type == "discount_code"`: defer to future implementation, set `reward_applied = True`. Uses `db.flush()` only.
  - [x] 2.6 `validate_milestone_configs(configs) -> None` — Validates `order_threshold` is monotonically increasing across milestones sorted by threshold. Raises ValueError if invalid. Reuse pattern from `validate_loyalty_configs()`.

- [x] Task 3: Backend — Integrate milestone check into order completion flow (AC: #1, #2)
  - [x] 3.1 Add `_process_customer_milestones(db, order)` function in `backend/app/routers/orders.py` — similar pattern to `_process_customer_loyalty_tier()` (lines 129-183). Wrapped in try/except so order completion never fails. Steps: (1) Load customer, (2) Get completed order count via `get_customer_completed_count(db, order.customer_id)`, (3) Call `check_and_award_milestones()`, (4) For each new achievement, call `apply_milestone_reward()`, (5) Send notifications.
  - [x] 3.2 Call `_process_customer_milestones(db, order)` in both order completion paths: after `_process_customer_loyalty_tier()` at line ~1441 and line ~1579 in `orders.py`. The completed count is already available from the tier evaluation — consider passing it to avoid a duplicate DB query.
  - [x] 3.3 For notifications: (a) Create in-app `Notification` record with type `MILESTONE_ACHIEVED`, (b) Send WebSocket message via `manager.send_personal()` with type `"milestone"`, (c) Send Discord DM via bot webhook `POST /webhook/customer-milestone` with payload: `discord_id`, `discord_username`, `milestone_label`, `reward_type`, `reward_value`, `description`, `icon`.

- [x] Task 4: Backend — Customer milestone endpoints (AC: #3)
  - [x] 4.1 Add `GET /customer/milestones` to `backend/app/routers/customer.py` — returns `CustomerMilestonesResponse` with: `achievements` (list of achieved milestones with dates and rewards), `available_milestones` (list of all milestones with progress — achieved/not-achieved, orders remaining), `completed_orders` (total count). Authenticated customers only.
  - [x] 4.2 Response schema `CustomerMilestonesResponse` defined inline in customer.py. Sub-schemas: `MilestoneAchievementResponse` (milestone name, label, icon, reward_type, reward_value, reward_applied, achieved_at, order_number), `MilestoneProgressResponse` (milestone name, label, icon, order_threshold, reward_type, reward_value, description, is_achieved, achieved_at or None, orders_remaining).
  - [x] 4.3 The endpoint joins `CustomerMilestoneConfig` (active configs) with `CustomerMilestoneAchievement` (left join on user_id + milestone) to build the combined progress view. SQL-first — one query, not N+1.

- [x] Task 5: Backend — Admin milestone config endpoints (AC: #4)
  - [x] 5.1 Add `GET /admin/milestone-configs` to `backend/app/routers/admin.py` — returns all milestone configs (active and inactive). Admin-only.
  - [x] 5.2 Add `PUT /admin/milestone-configs/{milestone}` to `backend/app/routers/admin.py` — updates milestone config fields (label, order_threshold, reward_type, reward_value, description, icon, is_active, retroactive). Validates monotonicity. Records audit log. Admin-only.
  - [x] 5.3 When `retroactive = True` on a config update: after saving, run a batch query to find all customers with `completed_orders >= order_threshold` who do NOT have an achievement record for this milestone. Create achievement records and apply rewards for each. Log each as `MILESTONE_ACHIEVED` with trigger "retroactive_award". This is an async background operation (fire-and-forget) to avoid blocking the admin request.

- [x] Task 6: Frontend — Milestone display on customer profile (AC: #3)
  - [x] 6.1 Add `getCustomerMilestones()` to `frontend/src/services/api/customer.ts` — `GET /customer/milestones`. Add `CustomerMilestonesResponse`, `MilestoneAchievement`, `MilestoneProgress` interfaces.
  - [x] 6.2 Create `frontend/src/components/customer/CustomerMilestoneCard.tsx` — displays milestone progress grid. Each milestone shows: icon, label, progress bar (orders_remaining / threshold), achieved badge with date, reward info. Follows the TierCard pattern. Use `role="region"` with aria-label. Progress bars use `role="meter"`.
  - [x] 6.3 Integrate `CustomerMilestoneCard` into the customer Dashboard page (below `CustomerTierCard`). Use TanStack Query with key `['customer-milestones']`, `staleTime: 60 * 1000` (1 min).
  - [x] 6.4 Milestone celebration toast: when a WebSocket message with `type: "milestone"` is received, show a Sonner toast with the milestone icon, label, and reward description. Use wow-gold color accent for bonus gold rewards, green for recognition.

- [x] Task 7: Frontend — Admin milestone config tab (AC: #4)
  - [x] 7.1 Add `MilestonesTab` component to admin dashboard — uses existing `DataTable` + `SlidePanel` pattern. Lists all milestone configs with: milestone name, threshold, reward type, reward value, active status. Edit via SlidePanel form.
  - [x] 7.2 Add admin API methods: `getAdminMilestoneConfigs()`, `updateAdminMilestoneConfig()` to `frontend/src/services/api/admin.ts`.
  - [x] 7.3 Add "Milestones" tab to admin dashboard nav — place after "Loyalty Tiers" in the marketing/customer section.

- [x] Task 8: Backend tests (AC: all)
  - [x] 8.1 Create `backend/tests/test_customer_milestones.py` with tests:
    - Test `check_and_award_milestones()` awards first milestone on 1st order
    - Test `check_and_award_milestones()` awards multiple milestones when jumping thresholds (e.g., customer's 5th order awards both FIRST_ORDER and FIFTH_ORDER if first was missed)
    - Test milestone not re-awarded (unique constraint on user_id + milestone)
    - Test `apply_milestone_reward()` with `bonus_gold` adds to `User.affiliate_balance`
    - Test `apply_milestone_reward()` with `recognition` sets `reward_applied = True` without gold change
    - Test `GET /customer/milestones` returns correct progress and achievements
    - Test `GET /customer/milestones` returns 401 for unauthenticated
    - Test milestone notification created on achievement
    - Test audit log created on milestone achievement
    - Test admin `PUT /admin/milestone-configs/{milestone}` updates config
    - Test admin endpoint validates monotonicity (rejects invalid thresholds)
    - Test retroactive award when config updated with `retroactive = True`
    - Test inactive milestone configs are skipped during evaluation
    - Test order completion triggers milestone check (integration test)
    - Test milestone check failure doesn't break order completion (resilience)

## Dev Notes

### Architecture: Milestone Pattern Follows Loyalty Tier Pattern

The milestone system mirrors the customer loyalty tier system from Stories 7.4-7.5:
- **Config table** in DB (like `CustomerLoyaltyTierConfig`) allows admin to adjust thresholds without code changes
- **Achievement table** (like `CustomerTierHistory`) records when milestones are reached
- **Hook in order completion** (like `_process_customer_loyalty_tier()`) triggers evaluation
- **Try/except wrapper** ensures milestone processing never fails order completion
- **Service layer** with `db.flush()` only — caller owns commit
- **Notification via existing channels** — in-app + WebSocket + Discord DM webhook

### Reward Mechanism: Reuse `affiliate_balance`

For `bonus_gold` rewards, credit the gold to `User.affiliate_balance`. This field already exists and is deducted during order creation (see Story 7.5, lines ~1109-1135 in orders.py). This means milestone bonus gold is automatically applied as a credit on the customer's next order — no new payment/credit infrastructure needed.

**Important**: `affiliate_balance` is currently used for affiliate referral credits. Adding milestone bonus gold to the same field is intentional — it's a general-purpose gold credit. The order creation flow already deducts from this balance regardless of source.

### Completed Order Count: Avoid Duplicate Query

`_process_customer_loyalty_tier()` already calls `evaluate_customer_loyalty()` which internally calls `get_customer_completed_count()`. To avoid querying the completed count twice:

**Option A (recommended)**: Extract the completed count in the order completion handler and pass it to both `_process_customer_loyalty_tier()` and `_process_customer_milestones()`. This requires a small refactor of `_process_customer_loyalty_tier()` to accept an optional `completed_count` parameter.

**Option B**: Accept the duplicate query (it's a COUNT query, very fast). Simpler implementation but less clean.

Choose Option A if touching `_process_customer_loyalty_tier()` is low-risk; otherwise Option B.

### Migration: `030_customer_milestones`

**Revision ID:** `030_customer_milestones` (24 chars, within 32-char limit)
**Depends on:** `029_loyalty_discount`

```python
# Creates:
# 1. customermilestone enum type (first_order, fifth_order, tenth_order, twenty_fifth_order, fiftieth_order, hundredth_order)
# 2. customer_milestone_configs table (with seed data)
# 3. customer_milestone_achievements table (with unique constraint on user_id + milestone)
# 4. Adds MILESTONE_ACHIEVED to auditaction enum
# 5. Adds MILESTONE_ACHIEVED to notificationtype enum

# Seed data from CUSTOMER_MILESTONES dict:
op.bulk_insert(milestone_configs_table, [
    {"id": uuid4(), "milestone": "first_order", "label": "First Order!", "order_threshold": 1, "reward_type": "recognition", "reward_value": 0, "description": "Welcome to Infinity Boost!", "icon": "🎉", "is_active": True, "retroactive": False, ...},
    {"id": uuid4(), "milestone": "fifth_order", "label": "Regular!", "order_threshold": 5, "reward_type": "bonus_gold", "reward_value": 500, ...},
    {"id": uuid4(), "milestone": "tenth_order", "label": "Dedicated!", "order_threshold": 10, "reward_type": "bonus_gold", "reward_value": 1000, ...},
    {"id": uuid4(), "milestone": "twenty_fifth_order", "label": "Loyal!", "order_threshold": 25, "reward_type": "bonus_gold", "reward_value": 2500, ...},
    {"id": uuid4(), "milestone": "fiftieth_order", "label": "Champion!", "order_threshold": 50, "reward_type": "bonus_gold", "reward_value": 5000, ...},
    {"id": uuid4(), "milestone": "hundredth_order", "label": "Legend!", "order_threshold": 100, "reward_type": "bonus_gold", "reward_value": 10000, ...},
])
```

**Enum additions** — use `op.execute("ALTER TYPE auditaction ADD VALUE 'milestone_achieved'")` pattern. Same for `notificationtype`.

**Important**: Include `created_at` and `updated_at` in seed inserts (see commit `1ebbaa4` lesson — migration seeds must include timestamp columns).

### Discord Bot Webhook

Add a new webhook endpoint in the bot: `POST /webhook/customer-milestone`. The bot should:
1. Send a DM embed to the customer with milestone icon, label, description, and reward info
2. Use the same pattern as `POST /webhook/customer-tier-upgrade` (fire-and-forget from backend)

If the bot doesn't have a handler for this webhook yet, the backend should still POST to it — the bot team can add the handler later. The backend sends the notification fire-and-forget (try/except, log warning on failure).

### WebSocket Message Format

```json
{
  "type": "milestone",
  "data": {
    "milestone": "fifth_order",
    "label": "Regular!",
    "icon": "🎉",
    "reward_type": "bonus_gold",
    "reward_value": 500,
    "description": "You've completed 5 orders! 500 gold bonus credited to your account."
  }
}
```

### Frontend Integration Points

- **CustomerMilestoneCard**: New component, follows `CustomerTierCard` pattern. Place below tier card on Dashboard. Grid of milestone items — each shows icon + label + progress bar + achieved date (or "X orders to go").
- **Toast on achievement**: Listen for WebSocket `type: "milestone"` messages. Show Sonner toast with wow-gold accent.
- **Admin MilestonesTab**: Follow existing admin tab pattern (DataTable + SlidePanel). List configs, edit via slide panel. Add toggle for `retroactive` with warning tooltip.

### Existing Infrastructure to Reuse

| What | Where | How |
|------|-------|-----|
| Completed order count | `customer_tier_service.get_customer_completed_count()` | Reuse directly |
| Notification creation | `notification_service.create_notification()` | Call with `MILESTONE_ACHIEVED` type |
| WebSocket broadcast | `websocket.manager.send_personal()` | Send `type: "milestone"` message |
| Discord DM webhook | `POST /webhook/customer-tier-upgrade` pattern | Create `/webhook/customer-milestone` |
| Audit logging | `audit_service.log_audit_event()` | Call with `MILESTONE_ACHIEVED` action |
| Gold credit | `User.affiliate_balance` | Add bonus gold to this field |
| Admin DataTable | Existing admin tab pattern | Reuse for MilestonesTab |
| TanStack Query | Existing customer API pattern | Add `['customer-milestones']` query |

### Anti-Patterns to Avoid

- **DO NOT** create a separate gold/credit system — reuse `User.affiliate_balance` for bonus gold
- **DO NOT** use float arithmetic for gold calculations — integer only
- **DO NOT** commit in service functions — use `db.flush()` only; router owns commit
- **DO NOT** use `datetime.utcnow()` — use `_utc_now_naive()` helper
- **DO NOT** forget to include `created_at`/`updated_at` in migration seed inserts
- **DO NOT** let milestone processing failure break order completion — always wrap in try/except
- **DO NOT** retroactively award milestones by default — `retroactive` field defaults to False (AC #4)
- **DO NOT** send notifications for retroactive awards in bulk — only on order completion trigger
- **DO NOT** create separate schema files — inline schemas in router files (existing pattern)
- **DO NOT** forget the unique constraint on `(user_id, milestone)` — prevents double-awarding
- **DO NOT** use `datetime.now(timezone.utc)` — asyncpg requires naive UTC datetimes
- **DO NOT** forget to `await db.flush()` before referencing auto-generated UUIDs in audit log entries

### Key Patterns from Story 7.5

- **Alembic revision ID limit:** <=32 chars
- **asyncpg datetime:** All datetimes naive UTC via `_utc_now_naive()`
- **Service functions MUST NOT commit:** Use `db.flush()` only
- **SQL-first aggregation:** Use DB queries, never load all rows
- **Inline schemas in router files:** No separate schema files for simple responses
- **Flush before referencing auto-generated IDs:** `await db.flush()` after `db.add()`
- **Enum normalization:** Handle both string and enum values
- **ORM @property for Pydantic:** `from_attributes=True` picks up @property getters

### Project Structure Notes

**Backend (new files):**
- `backend/alembic/versions/030_customer_milestones.py` — Migration
- `backend/app/services/customer_milestone_service.py` — Milestone evaluation + award logic
- `backend/tests/test_customer_milestones.py` — Tests

**Backend (modified files):**
- `backend/app/models/marketing.py` — Add `CustomerMilestone` enum, `CUSTOMER_MILESTONES` dict, `CustomerMilestoneConfig` model, `CustomerMilestoneAchievement` model
- `backend/app/models/audit.py` — Add `MILESTONE_ACHIEVED` to `AuditAction`
- `backend/app/models/notification.py` — Add `MILESTONE_ACHIEVED` to `NotificationType`
- `backend/app/routers/orders.py` — Add `_process_customer_milestones()`, call in both completion paths
- `backend/app/routers/customer.py` — Add `GET /customer/milestones` endpoint
- `backend/app/routers/admin.py` — Add milestone config CRUD endpoints

**Frontend (new files):**
- `frontend/src/components/customer/CustomerMilestoneCard.tsx` — Milestone progress display

**Frontend (modified files):**
- `frontend/src/services/api/customer.ts` — Add milestone types + `getCustomerMilestones()`
- `frontend/src/services/api/admin.ts` — Add milestone config admin methods
- `frontend/src/pages/Dashboard.tsx` — Integrate `CustomerMilestoneCard`
- Admin dashboard — Add MilestonesTab

### References

- [Source: backend/app/models/marketing.py#L110-158] — CustomerLoyaltyTier enum and CUSTOMER_LOYALTY_TIERS dict (pattern for CustomerMilestone)
- [Source: backend/app/models/marketing.py#L253-278] — CustomerLoyaltyTierConfig model (pattern for CustomerMilestoneConfig)
- [Source: backend/app/models/marketing.py#L280-324] — CustomerTierHistory model (pattern for CustomerMilestoneAchievement)
- [Source: backend/app/services/customer_tier_service.py] — Tier service (pattern for milestone service)
- [Source: backend/app/routers/orders.py#L129-183] — `_process_customer_loyalty_tier()` (exact pattern to follow for `_process_customer_milestones()`)
- [Source: backend/app/routers/orders.py#L1441] — First completion path hook point (after tier processing)
- [Source: backend/app/routers/orders.py#L1579] — Second completion path hook point (after tier processing)
- [Source: backend/app/routers/customer.py#L394-490] — Customer tier endpoints (pattern for milestone endpoints)
- [Source: backend/app/models/audit.py#L13-93] — AuditAction enum (add MILESTONE_ACHIEVED)
- [Source: backend/app/models/notification.py#L10-22] — NotificationType enum (add MILESTONE_ACHIEVED)
- [Source: backend/app/services/notification_service.py] — Notification service (reuse for milestone notifications)
- [Source: backend/app/websocket.py] — WebSocket manager (send_personal for milestone toasts)
- [Source: backend/app/services/audit_service.py] — Audit service (reuse log_audit_event)
- [Source: backend/tests/test_customer_loyalty.py] — Test patterns to follow
- [Source: frontend/src/components/customer/CustomerTierCard.tsx] — Frontend tier card (pattern for MilestoneCard)
- [Source: _bmad-output/implementation-artifacts/7-5-automatic-discounts-for-returning-customers.md] — Previous story learnings

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

None

### Completion Notes List

- Task 1: Added CustomerMilestone enum (6 values), CUSTOMER_MILESTONES dict, CustomerMilestoneConfig model (with retroactive flag, composite index), CustomerMilestoneAchievement model (with unique constraint on user_id+milestone). Added MILESTONE_ACHIEVED to AuditAction and NotificationType enums. Created 030_customer_milestones migration with seed data.
- Task 2: Created customer_milestone_service.py with get_active_milestone_configs, get_customer_achievements, check_and_award_milestones (handles threshold jumping, dedup, audit logging), apply_milestone_reward (bonus_gold adds to affiliate_balance), validate_milestone_configs. All use db.flush() only.
- Task 3: Added _process_customer_milestones() in orders.py with try/except wrapper. Hooks into both order completion paths. Sends in-app notification, WebSocket message (type: "milestone"), and Discord bot webhook (fire-and-forget).
- Task 4: Added GET /customer/milestones endpoint with SQL-first left join query. Inline schemas: MilestoneAchievementResponse, MilestoneProgressResponse, CustomerMilestonesResponse.
- Task 5: Added GET /admin/milestone-configs and PUT /admin/milestone-configs/{milestone} endpoints. Update validates monotonicity. Retroactive award runs as background task via BackgroundTasks.
- Task 6: Created CustomerMilestoneCard.tsx with progress grid, meter role, TanStack Query. Integrated into Dashboard below CustomerTierCard. Added milestone celebration toast in useWebSocket.ts.
- Task 7: Created MilestonesTab.tsx with table + SlidePanel edit form. Added admin API methods. Added "Milestones" tab to AdminDashboard after "Reviews".
- Task 8: Created test_customer_milestones.py with 14 test cases covering service layer, API endpoints, auth, monotonicity validation, retroactive awards, and inactive config skipping.
- TypeScript compiles clean (tsc --noEmit). Frontend production build passes (npm run build). Python model/service imports verified.

### File List

**New files:**
- backend/alembic/versions/030_customer_milestones.py
- backend/app/services/customer_milestone_service.py
- backend/tests/test_customer_milestones.py
- frontend/src/components/customer/CustomerMilestoneCard.tsx
- frontend/src/pages/admin/tabs/MilestonesTab.tsx

**Modified files:**
- backend/app/models/marketing.py (CustomerMilestone enum, CUSTOMER_MILESTONES dict, CustomerMilestoneConfig, CustomerMilestoneAchievement)
- backend/app/models/audit.py (MILESTONE_ACHIEVED)
- backend/app/models/notification.py (MILESTONE_ACHIEVED)
- backend/app/routers/orders.py (_process_customer_milestones + hooks)
- backend/app/routers/customer.py (GET /customer/milestones)
- backend/app/routers/admin.py (GET/PUT /admin/milestone-configs)
- frontend/src/services/api/customer.ts (milestone types + getMilestones)
- frontend/src/services/api/admin.ts (MilestoneConfig types + API methods)
- frontend/src/services/api.ts (barrel re-exports)
- frontend/src/pages/Dashboard.tsx (CustomerMilestoneCard integration)
- frontend/src/pages/AdminDashboard.tsx (MilestonesTab)
- frontend/src/hooks/useWebSocket.ts (milestone toast handler)
- _bmad-output/implementation-artifacts/sprint-status.yaml (status update)
