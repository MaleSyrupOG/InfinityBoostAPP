# Story 7.5: Automatic Discounts for Returning Customers

Status: done

## Story

As a customer,
I want to receive automatic discounts based on my loyalty tier,
so that my continued patronage is rewarded with better pricing.

## Acceptance Criteria

1. **Given** a customer with an active loyalty tier places an order
   **When** the order total is calculated
   **Then** the loyalty discount is automatically applied based on their tier rate
   **And** the original price and discounted price are both displayed

2. **Given** a customer views a service listing
   **When** they are authenticated with a loyalty tier
   **Then** the discounted price is shown alongside the standard price
   **And** a label indicates the discount is from their loyalty tier

3. **Given** a customer's loyalty tier changes after they start an order but before submission
   **When** they submit the order
   **Then** the discount applied is based on their tier at submission time

4. **Given** a loyalty discount is applied
   **When** the order is created
   **Then** the discount amount and tier are recorded on the order for audit purposes

## Tasks / Subtasks

- [x] Task 1: Backend — Add loyalty discount snapshot fields to Order model + migration (AC: #4)
  - [x] 1.1 Add `loyalty_discount_percentage` column to Order model in `backend/app/models/order.py` — `Mapped[int | None] = mapped_column(Integer, nullable=True)`. This is the discount percentage snapshotted at order creation (e.g., 5 for 5%). Use simple integer, not basis points — customer discounts are whole percentages per Story 7.4 design.
  - [x] 1.2 Add `loyalty_tier_at_creation` column to Order model — `Mapped[str | None] = mapped_column(String(20), nullable=True)`. Stores the customer's tier name at order creation for audit trail.
  - [x] 1.3 Add `loyalty_discount_gold` column to Order model — `Mapped[int | None] = mapped_column(BigInteger, nullable=True)`. Stores the actual gold amount discounted (for display and audit). Calculated as `original_gold * discount_percentage // 100`.
  - [x] 1.4 Create Alembic migration `029_loyalty_discount` — adds three nullable columns to `orders` table. **Revision ID must be <=32 chars.** `depends_on = "028_customer_loyalty"`. Nullable columns = no backfill needed.

- [x] Task 2: Backend — Apply loyalty discount in order creation flow (AC: #1, #3, #4)
  - [x] 2.1 In `backend/app/routers/orders.py` `create_order()`, after the affiliate balance discount block (lines ~1109-1135) and before Order object creation (line ~1157), add loyalty discount logic:
    1. Load customer's `customer_loyalty_tier` from user object (already loaded as `user`)
    2. Query `CustomerLoyaltyTierConfig` for the matching tier's `discount_percentage`
    3. If `discount_percentage > 0`: calculate `loyalty_discount_gold = total_gold * discount_percentage // 100`
    4. Subtract: `total_gold -= loyalty_discount_gold`
    5. Set snapshot fields on the Order object: `loyalty_discount_percentage`, `loyalty_tier_at_creation`, `loyalty_discount_gold`
  - [x] 2.2 **Order of discount application**: Affiliate balance first (reduces `total_gold`), then loyalty discount on the remaining amount. This means loyalty discount applies to the post-affiliate-balance price.
  - [x] 2.3 Ensure `total_gold` never goes below 0 — add `total_gold = max(total_gold, 0)` guard after all discounts.
  - [x] 2.4 Include loyalty discount info in the order creation audit log entry (add to existing `details` dict).

- [x] Task 3: Backend — Expose discount info in order response schemas (AC: #1, #4)
  - [x] 3.1 Add `loyalty_discount_percentage`, `loyalty_tier_at_creation`, `loyalty_discount_gold` fields to `OrderResponse` in `backend/app/schemas/order.py` (all `int | None` / `str | None`, default `None`).
  - [x] 3.2 Add `loyalty_discount_display` computed property to OrderResponse — returns human-readable string like "5% Gold tier discount (-2,500g)" or `None` if no discount. **Frontend never computes this.**

- [x] Task 4: Backend — Customer discount preview endpoint (AC: #2)
  - [x] 4.1 Add `GET /customer/discount-preview` to `backend/app/routers/customer.py` — returns `CustomerDiscountPreviewResponse` with: `tier` (current tier name), `tier_display` (formatted name), `discount_percentage` (integer), `color` (tier color). This is a lightweight endpoint for the frontend to show discount info on listings.
  - [x] 4.2 Schema `CustomerDiscountPreviewResponse` defined inline in customer.py (existing pattern). Fields: `tier: str`, `tier_display: str`, `discount_percentage: int`, `color: str`.
  - [x] 4.3 Unauthenticated requests return 401. Customers with BRONZE tier (0% discount) still get a response — frontend decides whether to display.

- [x] Task 5: Frontend — Show discount on service listings (AC: #2)
  - [x] 5.1 Add `getDiscountPreview()` method to `frontend/src/services/api/customer.ts` — `GET /customer/discount-preview`. Add `CustomerDiscountPreview` interface.
  - [x] 5.2 In service listing pages (`frontend/src/pages/Services.tsx` or equivalent), if user is authenticated and has discount > 0, show discounted price alongside original price. Use a small badge/label: "Gold -5%". Show original price with strikethrough and discounted price.
  - [x] 5.3 Use TanStack Query with key `['customer-discount-preview']`, `staleTime: 5 * 60 * 1000` (5 min — discount rarely changes). Only fetch if user is authenticated.
  - [x] 5.4 On service detail pages, show same discount display with more detail: "Your Gold tier saves you X gold on this service".

- [x] Task 6: Frontend — Show discount in order creation flow (AC: #1)
  - [x] 6.1 In the order creation page(s), show discount breakdown before submission: "Service price: X gold", "Loyalty discount (5%): -Y gold", "You pay: Z gold".
  - [x] 6.2 If affiliate balance is also used, show full breakdown: service price, affiliate credit, loyalty discount, final price.
  - [x] 6.3 After order creation, the order detail/confirmation should show `loyalty_discount_display` from the API response.

- [x] Task 7: Frontend — Show discount info in order history (AC: #4)
  - [x] 7.1 In order detail view, if `loyalty_discount_gold` is present, show "Loyalty discount: -X gold (Y% Z tier)" in the price breakdown section.
  - [x] 7.2 In order history list, optionally show a small badge on orders that had loyalty discounts applied.

- [x] Task 8: Backend tests (AC: all)
  - [x] 8.1 Add tests to `backend/tests/test_customer_loyalty.py` (extend existing file):
    - Test order creation with BRONZE tier (0% discount) — `loyalty_discount_gold` should be `None` or 0
    - Test order creation with SILVER tier (3% discount) — verify correct calculation
    - Test order creation with GOLD tier (5% discount) — verify `total_gold` reduced correctly
    - Test order creation with DIAMOND tier (12% discount) — verify max discount
    - Test discount + affiliate balance stacking — affiliate first, then loyalty discount on remainder
    - Test `total_gold` never goes below 0
    - Test `loyalty_discount_percentage`, `loyalty_tier_at_creation`, `loyalty_discount_gold` all snapshotted on order
    - Test `GET /customer/discount-preview` returns correct tier info
    - Test `GET /customer/discount-preview` returns 401 for unauthenticated
    - Test order response includes discount fields
  - [x] 8.2 Verify existing order creation tests still pass (no regression from discount logic on orders without loyalty tier)

## Dev Notes

### Architecture: Discount Snapshot Pattern

Follow the **advertiser commission snapshot pattern** (D5 from architecture doc): capture the customer's discount rate at order creation time, store it on the order record, and use the snapshot for all future display/calculations. Never re-read the customer's current tier to determine historical discount.

**Key difference from advertiser commission:** Advertiser commission uses basis points (2500 = 25.00%) because commission rates can be fractional. Customer loyalty discounts are whole percentages (3, 5, 8, 12) stored as plain integers — no basis points needed.

### Discount Calculation

```python
# In create_order() — after affiliate balance deduction:
loyalty_discount_percentage = 0
loyalty_tier_at_creation = None
loyalty_discount_gold = None

if user.customer_loyalty_tier:
    tier_config = await db.execute(
        select(CustomerLoyaltyTierConfig)
        .where(CustomerLoyaltyTierConfig.tier_level == user.customer_loyalty_tier)
        .where(CustomerLoyaltyTierConfig.is_active == True)
    )
    config = tier_config.scalar_one_or_none()
    if config and config.discount_percentage > 0:
        loyalty_discount_percentage = config.discount_percentage
        loyalty_tier_at_creation = user.customer_loyalty_tier.value if hasattr(user.customer_loyalty_tier, 'value') else str(user.customer_loyalty_tier)
        loyalty_discount_gold = total_gold * loyalty_discount_percentage // 100
        total_gold -= loyalty_discount_gold
        total_gold = max(total_gold, 0)
```

**Integer arithmetic only.** Floor division. Platform retains rounding benefit.

### Discount Stacking Order

1. Base price from service/bundle
2. Flash sale discount (already applied to service price in DB)
3. Affiliate balance deduction (reduces `total_gold` by affiliate credit amount)
4. Loyalty tier discount (percentage of remaining `total_gold` after affiliate credit)

The loyalty discount applies to the **post-affiliate-balance amount**, not the original price. This prevents a scenario where affiliate + loyalty exceeds 100% of the original price.

### Existing Order Creation Flow Integration Point

In `backend/app/routers/orders.py` `create_order()`:
- Lines ~1027-1094: Bundle/service price calculation
- Lines ~1109-1135: Affiliate balance discount (EXISTING)
- **INSERT LOYALTY DISCOUNT HERE** (new, lines ~1136-1155)
- Lines ~1157-1173: Order object creation — add new snapshot fields here
- Lines ~1189-1211: Audit log — add discount info to details dict

### Existing Fields on Order Model

```python
# Already exists (order.py):
total_gold: Mapped[int] = mapped_column(BigInteger)  # Final price after ALL discounts
affiliate_balance_used: Mapped[int | None] = mapped_column(BigInteger, nullable=True)

# NEW fields to add:
loyalty_discount_percentage: Mapped[int | None] = mapped_column(Integer, nullable=True)
loyalty_tier_at_creation: Mapped[str | None] = mapped_column(String(20), nullable=True)
loyalty_discount_gold: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
```

### Migration: `029_loyalty_discount`

**Revision ID:** `029_loyalty_discount` (21 chars, within 32-char limit)
**Depends on:** `028_customer_loyalty`

Simple migration — three nullable columns, no data backfill:
```python
op.add_column('orders', sa.Column('loyalty_discount_percentage', sa.Integer(), nullable=True))
op.add_column('orders', sa.Column('loyalty_tier_at_creation', sa.String(20), nullable=True))
op.add_column('orders', sa.Column('loyalty_discount_gold', sa.BigInteger(), nullable=True))
```

### Frontend: Discount Display on Service Listings

The discount preview endpoint is lightweight — one DB query for tier config. Cache aggressively on frontend (5 min stale time). Only show discount badge if `discount_percentage > 0`. For BRONZE (0%) — no visual indicator.

**Discounted price display pattern:**
```tsx
{discount > 0 && (
  <div>
    <span className="line-through text-gray-500">{formatGold(originalPrice)}</span>
    <span className="text-green-400 font-bold ml-2">{formatGold(discountedPrice)}</span>
    <span className="text-xs text-green-400 ml-1">-{discount}% {tierName}</span>
  </div>
)}
```

Calculate discounted price client-side for display only: `discountedPrice = originalPrice - Math.floor(originalPrice * discount / 100)`. The actual discount is always calculated server-side during order creation.

### Frontend: Order Creation Discount Breakdown

Show a price breakdown summary before the submit button:
```
Service: 50,000g
Affiliate credit: -5,000g
Gold tier discount (5%): -2,250g
Total: 42,750g
```

This is display-only — the actual final price comes from the server response after order creation.

### Anti-Patterns to Avoid

- **DO NOT** use float for discount math — integer arithmetic only (`total_gold * percentage // 100`)
- **DO NOT** read customer's current tier at display time for historical orders — use `loyalty_tier_at_creation` snapshot
- **DO NOT** apply discount before affiliate balance — affiliate first, then percentage discount on remainder
- **DO NOT** create a separate discount service — the logic is 10 lines in the order creation endpoint, no abstraction needed
- **DO NOT** add a `use_loyalty_discount` opt-in flag — discount is always automatic (unlike affiliate balance which is opt-in)
- **DO NOT** make discount_percentage a basis-point field — customer discounts are whole percentages (3, 5, 8, 12), not fractional
- **DO NOT** forget to handle `None`/BRONZE tier (0% discount = no discount applied, snapshot fields can be None)
- **DO NOT** create `backend/app/schemas/customer_discount.py` — schemas go inline in existing router files
- **DO NOT** use `datetime.utcnow()` — use `_utc_now_naive()` helper
- **DO NOT** commit in service functions — use `db.flush()` only; router owns commit
- **DO NOT** forget to normalize the tier enum before comparison: `CustomerLoyaltyTier(raw_value) if isinstance(raw_value, str) else raw_value`

### Key Patterns from Story 7.4

- **Alembic revision ID limit:** <=32 chars
- **asyncpg datetime:** All datetimes naive UTC via `_utc_now_naive()`
- **Service functions MUST NOT commit:** Use `db.flush()` only
- **SQL-first aggregation:** Use DB queries, never load all rows
- **Inline schemas in router files:** No separate schema files for simple responses
- **Flush before referencing auto-generated IDs:** `await db.flush()` after `db.add()`
- **Enum normalization:** Handle both string and enum values

### Existing Infrastructure (from Story 7.4)

- `CustomerLoyaltyTier` enum: BRONZE, SILVER, GOLD, PLATINUM, DIAMOND
- `CustomerLoyaltyTierConfig` table: has `discount_percentage` (0, 3, 5, 8, 12)
- `User.customer_loyalty_tier` column: current tier for each customer
- `GET /customer/tier` endpoint: returns `current_discount` field
- `CustomerTierCard` component: already displays discount percentage
- `customer_tier_service.py`: tier evaluation and assignment

### Project Structure Notes

**Backend (new files):**
- `backend/alembic/versions/029_loyalty_discount.py` — Migration (3 columns)

**Backend (modified files):**
- `backend/app/models/order.py` — Add 3 discount snapshot columns
- `backend/app/routers/orders.py` — Add discount logic in `create_order()` (~15 lines)
- `backend/app/routers/customer.py` — Add `GET /customer/discount-preview` endpoint + schema
- `backend/app/schemas/order.py` — Add discount fields to `OrderResponse`
- `backend/tests/test_customer_loyalty.py` — Add ~10 discount-related tests

**Frontend (modified files):**
- `frontend/src/services/api/customer.ts` — Add `CustomerDiscountPreview` type + `getDiscountPreview()` method
- `frontend/src/pages/Services.tsx` (or equivalent service listing) — Show discounted prices
- Service detail page — Show discount info
- Order creation page — Show discount breakdown
- Order detail view — Show discount in price breakdown

### References

- [Source: backend/app/models/order.py#L129-197] — Order model price/discount fields (total_gold, affiliate_balance_used, advertiser_commission_rate_bp)
- [Source: backend/app/routers/orders.py#L1109-1135] — Affiliate balance discount logic (pattern to follow for placement)
- [Source: backend/app/routers/orders.py#L1157-1173] — Order object creation (add snapshot fields here)
- [Source: backend/app/models/marketing.py#L110-158] — CustomerLoyaltyTier enum and CUSTOMER_LOYALTY_TIERS dict
- [Source: backend/app/models/marketing.py#L253-278] — CustomerLoyaltyTierConfig model (has discount_percentage)
- [Source: backend/app/services/customer_tier_service.py] — Tier evaluation service (reference for tier normalization)
- [Source: backend/app/routers/customer.py#L389-453] — GET /customer/tier endpoint (pattern for discount-preview)
- [Source: backend/app/schemas/order.py#L234-273] — OrderResponse schema (extend with discount fields)
- [Source: backend/tests/test_customer_loyalty.py] — Existing tests to extend
- [Source: _bmad-output/planning-artifacts/architecture.md#D5] — Commission rate snapshot pattern (model for discount snapshot)
- [Source: _bmad-output/implementation-artifacts/7-4-customer-loyalty-tiers.md] — Previous story (full loyalty tier infrastructure)

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

- Fixed test order numbers from non-standard format (LT-C-xxx, EVAL-xxx) to WOW-XXXX format to avoid breaking `generate_order_number` SQL query
- Fixed test user `role` field from string to `UserRole.CUSTOMER` enum to avoid `AttributeError: 'str' object has no attribute 'value'` in audit log code

### Completion Notes List

- Backend: 3 nullable columns added to Order model + Alembic migration 029
- Backend: Loyalty discount logic inserted in create_order() after affiliate balance, before Order creation
- Backend: Discount snapshot pattern follows advertiser commission pattern (D5)
- Backend: `loyalty_discount_display` ORM @property for Pydantic from_attributes pickup
- Backend: GET /customer/discount-preview endpoint with inline schema
- Backend: 9 new tests (25 total in file), all passing
- Frontend: CustomerDiscountPreview interface + getDiscountPreview() API method
- Frontend: Services.tsx shows loyalty price with tier badge on all 3 ServiceCard render paths
- Frontend: ServiceDetail.tsx shows detailed "Your X tier saves you Y gold" message
- Frontend: BundleDetail.tsx shows loyalty discount info below bundle savings
- Frontend: OrderModal shows full price breakdown (affiliate + loyalty), loyalty-only breakdown, and loyalty_discount_display on confirmation
- Frontend: OrderLookup shows loyalty_discount_display in order detail price section
- Frontend: Dashboard order list shows small loyalty discount badge
- Frontend: Order interface updated with all discount fields
- Frontend build passes (TypeScript + Vite production build)

### Senior Developer Review (AI)

**Reviewer:** MaleSyrup on 2026-03-11
**Outcome:** Approved with fixes applied

**Issues found and fixed:**
- H1: Added missing SILVER tier (3%) test — `test_silver_tier_3_percent_discount`
- H2: Added missing affiliate+loyalty stacking test — `test_discount_plus_affiliate_balance_stacking`
- M1: Replaced weak arithmetic-only `test_total_gold_never_below_zero` with real API integration test using affiliate balance to push remaining amount near zero
- M2: Added `BundleCard.tsx` to File List (was modified but not documented)
- L1: Added guard in `orders.py` `create_order()` to skip loyalty snapshot when calculated gold discount rounds to 0 (prevents partial records on tiny orders)

### File List

**Backend (new):**
- backend/alembic/versions/029_loyalty_discount.py

**Backend (modified):**
- backend/app/models/order.py
- backend/app/routers/orders.py
- backend/app/routers/customer.py
- backend/app/schemas/order.py
- backend/tests/test_customer_loyalty.py

**Frontend (modified):**
- frontend/src/services/api/customer.ts
- frontend/src/services/api/orders.ts
- frontend/src/pages/Services.tsx
- frontend/src/pages/ServiceDetail.tsx
- frontend/src/pages/BundleDetail.tsx
- frontend/src/pages/OrderLookup.tsx
- frontend/src/pages/Dashboard.tsx
- frontend/src/components/ServiceCard.tsx
- frontend/src/components/BundleCard.tsx
- frontend/src/components/OrderModal.tsx
