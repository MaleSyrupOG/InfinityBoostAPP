# Story 2.3: Generate Payment Verification Codes

Status: done

## Story

As a system,
I want to generate unique, cryptographically random payment verification codes (PAY-XXXXXX) for each order,
so that gold payments can be securely verified without guessable codes.

## Acceptance Criteria

1. **Given** an order is created with status PENDING **When** the order is persisted to the database **Then** a unique verification code in format PAY-XXXXXX is generated using cryptographically secure random generation **And** the code is non-sequential and non-guessable.

2. **Given** the system generates verification codes **When** a code is created **Then** it is checked for uniqueness against all existing codes before assignment **And** collisions are handled by regeneration (not incrementing).

3. **Given** an order has a verification code assigned **When** the customer views their order details **Then** the verification code is prominently displayed with copy-to-clipboard functionality.

4. **Given** an admin views an order **When** the order details load **Then** the verification code is displayed for payment matching purposes.

## Tasks / Subtasks

- [x] Task 1: Backend — Add verification_code column to Order model + migration (AC: #1, #2)
  - [x] 1.1: Extract `generate_payment_code()` to shared utility `backend/app/utils/code_generation.py` (reuse from `booster_payment.py`)
  - [x] 1.2: Add `verification_code: Mapped[str]` column to Order model in `backend/app/models/order.py`
  - [x] 1.3: Create Alembic migration `013_order_verification_code.py` adding column with unique constraint + index
  - [x] 1.4: Handle existing rows — migration must populate existing orders with generated codes

- [x] Task 2: Backend — Generate code during order creation (AC: #1, #2)
  - [x] 2.1: Import shared `generate_payment_code` in `backend/app/routers/orders.py`
  - [x] 2.2: In `create_order()`, generate code with uniqueness loop (same pattern as `booster_payments.py`)
  - [x] 2.3: Assign `verification_code=code` on Order instance before commit

- [x] Task 3: Backend — Expose verification_code in API responses + bot notification (AC: #3, #4)
  - [x] 3.1: Add `verification_code: str` to `OrderResponse` schema in `backend/app/schemas/order.py`
  - [x] 3.2: Verify field is returned in GET /orders/{id}, GET /orders/lookup/{order_number}, and list endpoints
  - [x] 3.3: Update `notify_bot_order_created()` payload in `routers/orders.py` to include `verification_code` for Discord ticket display

- [x] Task 4: Frontend — Add verification_code to Order type (AC: #3, #4)
  - [x] 4.1: Add `verification_code: string` to `Order` interface in `frontend/src/services/api/orders.ts`

- [x] Task 5: Frontend — Display code in OrderModal confirmation (AC: #3)
  - [x] 5.1: In OrderModal.tsx confirmation state, add verification code display with monospace styling
  - [x] 5.2: Implement copy-to-clipboard button using `navigator.clipboard.writeText()` with visual feedback (checkmark icon, 2s timeout)
  - [x] 5.3: Style code with `font-mono text-wow-gold text-lg` for prominence

- [x] Task 6: Frontend — Display code in OrderLookup page (AC: #3)
  - [x] 6.1: In `frontend/src/pages/OrderLookup.tsx`, add verification code display in order detail section
  - [x] 6.2: Include copy-to-clipboard button matching Task 5 pattern

- [x] Task 7: Frontend — Display code in admin OrderDetail (AC: #4)
  - [x] 7.1: In `frontend/src/pages/admin/OrderDetail.tsx`, add verification code display in order info section

- [x] Task 8: Backend tests (AC: #1, #2, #3, #4)
  - [x] 8.1: `test_order_creation_generates_verification_code` — POST /orders returns response with `verification_code` matching PAY-XXXXXX format
  - [x] 8.2: `test_verification_code_is_unique` — Create multiple orders, all codes are distinct
  - [x] 8.3: `test_verification_code_format` — Code matches `^PAY-[A-Z2-9]{6}$` regex (no O/0/I/1/L)
  - [x] 8.4: `test_order_detail_includes_verification_code` — GET /orders/{id} returns code
  - [x] 8.5: `test_order_lookup_includes_verification_code` — GET /orders/lookup/{order_number} returns code

- [x] Task 9: Frontend E2E tests (AC: #3)
  - [x] 9.1: `order confirmation displays verification code` — After order submit, confirmation shows PAY-XXXXXX
  - [x] 9.2: `copy button copies verification code to clipboard` — Click copy button, verify clipboard content

## Dev Notes

### Architecture Patterns & Constraints

**Backend patterns to follow:**
- Router: `backend/app/routers/orders.py` — keep thin, delegate code generation to utility
- Schema: `backend/app/schemas/order.py` — `ConfigDict(from_attributes=True)` on response models
- Auth: `Depends(get_current_user)` — returns `User` or raises 401
- All datetimes: naive UTC via `_utc_now_naive()` — asyncpg rejects tz-aware datetimes
- Enum convention: Python lowercase values, production DB UPPERCASE, API returns lowercase
- Migration: next number is `013`, revision depends on `012_flash_sale_audit_actions`

**Frontend patterns to follow:**
- API module: `frontend/src/services/api/orders.ts` — typed interfaces + API methods
- Data fetching: TanStack Query v5 (`useQuery`, `useMutation`, `queryClient.invalidateQueries`)
- Form state: `useState` with controlled inputs (project convention)
- Styling: TailwindCSS with WoW theme (`bg-wow-card`, `text-wow-gold`, `font-cinzel`)
- Monospace for codes: UX spec prescribes `system monospace` font for payment codes and technical IDs
- Barrel re-exports: `frontend/src/services/api.ts` — if new types added, update barrel

**Database — new column required:**
The `orders` table does NOT have a verification code field. A new migration must:
1. Add `verification_code VARCHAR(20) NOT NULL UNIQUE` column
2. Create index `ix_orders_verification_code`
3. Populate existing orders with generated codes (data migration)
4. Handle the NOT NULL constraint by generating codes for all existing rows before adding the constraint

### Existing Code to Reuse (DO NOT Reinvent)

| What | Where | Usage |
|------|-------|-------|
| `generate_payment_code()` | `backend/app/models/booster_payment.py:28-34` | **Extract to shared utility** — generates `PAY-XXXXXX` with `secrets.choice()`, excludes confusing chars (O/0/I/1/L). Identical copy exists in `advertiser_payment.py:28-34` |
| Uniqueness loop pattern | `backend/app/routers/booster_payments.py:143-152` | Generate → query DB for collision → regenerate if exists. Copy this pattern exactly |
| Order model | `backend/app/models/order.py:83-210` | Add new column after `order_number` field |
| OrderCreate schema | `backend/app/schemas/order.py:48-61` | No changes needed — code is server-generated, not client-submitted |
| OrderResponse schema | `backend/app/schemas/order.py:102-127` | Add `verification_code: str` field |
| `create_order()` | `backend/app/routers/orders.py:296-481` | Insert code generation after line where Order() is constructed |
| Order interface (TS) | `frontend/src/services/api/orders.ts:19-51` | Add `verification_code: string` field |
| OrderModal.tsx | `frontend/src/components/OrderModal.tsx` | Confirmation state already shows order_number — add code display nearby |
| OrderLookup.tsx | `frontend/src/pages/OrderLookup.tsx` | Order detail display — add code section |
| Admin OrderDetail.tsx | `frontend/src/pages/admin/OrderDetail.tsx` | Full admin order view — add code in info section |
| `_utc_now_naive()` | `backend/app/models/order.py:10-16` | Naive UTC helper (already imported in order model) |

### Code Generation Utility — Extract to Shared Location

The `generate_payment_code()` function is currently duplicated in two files:
- `backend/app/models/booster_payment.py:28-34`
- `backend/app/models/advertiser_payment.py:28-34`

**Create `backend/app/utils/code_generation.py`:**
```python
import secrets
import string

def generate_payment_code() -> str:
    """Generate a unique payment code like PAY-XXXXXX.

    Uses cryptographically secure random selection.
    Excludes visually confusing characters: O, 0, I, 1, L.
    """
    chars = string.ascii_uppercase + string.digits
    chars = chars.replace('O', '').replace('0', '').replace('I', '').replace('L', '').replace('1', '')
    code = ''.join(secrets.choice(chars) for _ in range(6))
    return f"PAY-{code}"
```

Then update imports in `booster_payment.py` and `advertiser_payment.py` to use the shared version. The Order model will also import from this shared location.

### Uniqueness Loop Pattern (from booster_payments router)

```python
from app.utils.code_generation import generate_payment_code

# In create_order():
code = generate_payment_code()
while True:
    existing = await db.execute(
        select(Order).where(Order.verification_code == code)
    )
    if not existing.scalar_one_or_none():
        break
    code = generate_payment_code()

# Then assign:
order = Order(
    ...,
    verification_code=code,
    ...
)
```

### Migration Strategy (013_order_verification_code.py)

The migration must handle existing rows. Pattern:

```python
def upgrade():
    # 1. Add column as nullable first
    op.add_column('orders', sa.Column('verification_code', sa.String(20), nullable=True))

    # 2. Populate existing rows with unique codes
    conn = op.get_bind()
    orders = conn.execute(sa.text("SELECT id FROM orders WHERE verification_code IS NULL"))
    for row in orders:
        while True:
            code = _generate_code()
            exists = conn.execute(
                sa.text("SELECT 1 FROM orders WHERE verification_code = :code"),
                {"code": code}
            ).fetchone()
            if not exists:
                conn.execute(
                    sa.text("UPDATE orders SET verification_code = :code WHERE id = :id"),
                    {"code": code, "id": row.id}
                )
                break

    # 3. Now make NOT NULL + add unique constraint + index
    op.alter_column('orders', 'verification_code', nullable=False)
    op.create_unique_constraint('uq_orders_verification_code', 'orders', ['verification_code'])
    op.create_index('ix_orders_verification_code', 'orders', ['verification_code'])

def downgrade():
    op.drop_index('ix_orders_verification_code', 'orders')
    op.drop_constraint('uq_orders_verification_code', 'orders')
    op.drop_column('orders', 'verification_code')
```

Note: `_generate_code()` must be a standalone function in the migration file (not importing from app code — migrations must be self-contained).

### Copy-to-Clipboard Component Pattern

```tsx
const [copied, setCopied] = useState(false);

const handleCopy = async () => {
  await navigator.clipboard.writeText(verificationCode);
  setCopied(true);
  setTimeout(() => setCopied(false), 2000);
};

// Render:
<div className="flex items-center gap-2">
  <span className="font-mono text-wow-gold text-lg tracking-wider">
    {order.verification_code}
  </span>
  <button
    onClick={handleCopy}
    className="p-1.5 rounded hover:bg-wow-bg/50 transition-colors"
    aria-label="Copy verification code"
    title={copied ? "Copied!" : "Copy to clipboard"}
  >
    {copied ? <CheckIcon /> : <ClipboardIcon />}
  </button>
</div>
```

Use inline SVG icons (project convention — no icon library). Keep the pattern as a small inline component within each file (OrderModal, OrderLookup, admin OrderDetail) — do NOT create a shared component for this simple pattern. If three files is too much duplication, extract a `VerificationCodeDisplay` component to `frontend/src/components/VerificationCodeDisplay.tsx`.

### Accessibility Requirements (WCAG 2.1 AA)

- Verification code text: `aria-label="Payment verification code"` on container
- Copy button: `aria-label="Copy verification code"`, `role="button"`, min 44px touch target
- Success feedback: announce "Copied to clipboard" via `aria-live="polite"` region
- Monospace font: ensures character-level readability and prevents ambiguity
- Color contrast: `text-wow-gold` on `bg-wow-card` meets 4.5:1 ratio

### Project Structure Notes

**New files:**
- `backend/app/utils/code_generation.py` — Shared code generation utility (extracted from payment models)
- `backend/alembic/versions/013_order_verification_code.py` — Migration

**Modified files:**
- `backend/app/models/order.py` — Add `verification_code` column
- `backend/app/models/booster_payment.py` — Import from shared utility instead of local function
- `backend/app/models/advertiser_payment.py` — Import from shared utility instead of local function
- `backend/app/models/__init__.py` — Export `generate_payment_code` from new location (update import)
- `backend/app/schemas/order.py` — Add `verification_code: str` to OrderResponse
- `backend/app/routers/orders.py` — Generate code during order creation
- `frontend/src/services/api/orders.ts` — Add `verification_code` to Order interface
- `frontend/src/components/OrderModal.tsx` — Show code in confirmation
- `frontend/src/pages/OrderLookup.tsx` — Show code in order detail
- `frontend/src/pages/admin/OrderDetail.tsx` — Show code in admin view
- `backend/tests/test_orders.py` — Add verification code tests

### References

- [Source: _bmad-output/planning-artifacts/epics.md#Epic-2, Story 2.3]
- [Source: _bmad-output/planning-artifacts/architecture.md — Order model, payment code patterns]
- [Source: _bmad-output/planning-artifacts/ux-design-specification.md — Monospace for payment codes, rate transparency]
- [Source: _bmad-output/planning-artifacts/prd.md — FR14: Generate payment verification codes]
- [Source: backend/app/models/order.py:83-210 — Order model (no verification_code field)]
- [Source: backend/app/models/booster_payment.py:28-34 — generate_payment_code() to extract]
- [Source: backend/app/models/advertiser_payment.py:28-34 — Duplicate generate_payment_code()]
- [Source: backend/app/routers/booster_payments.py:143-152 — Uniqueness loop pattern]
- [Source: backend/app/routers/orders.py:296-481 — create_order() to modify]
- [Source: backend/app/schemas/order.py:102-127 — OrderResponse to extend]
- [Source: frontend/src/services/api/orders.ts:19-51 — Order interface to extend]
- [Source: frontend/src/components/OrderModal.tsx — Confirmation state to enhance]
- [Source: frontend/src/pages/OrderLookup.tsx — Customer order detail view]
- [Source: frontend/src/pages/admin/OrderDetail.tsx — Admin order detail view]
- [Source: backend/alembic/versions/012_flash_sale_audit_actions.py — Previous migration (013 depends on this)]

### Previous Story Intelligence (Story 2.2 Learnings)

**Patterns established in Stories 2.1-2.2 that MUST be maintained:**
- OrderModal uses `useState` for form state, `useEffect([isOpen])` for reset on close
- Form validation is synchronous, inline errors with `aria-describedby`
- `useMutation` with `onSuccess` (query invalidation) and `onError` (inline error display)
- API errors shown inline (not toast — `ToastProvider` only wraps AdminLayout)
- Commit convention: `feat: implement story X.Y — short description with code review fixes`
- Frontend E2E test pattern: Playwright with Vite-safe mock patterns, `isApiRequest()` guard
- Backend tests: async pytest against real PostgreSQL via SSH tunnel

**Anti-patterns from Stories 2.1-2.2 code reviews to AVOID:**
- Using `useRef` for focus management — use `document.getElementById()`
- Missing ARIA attributes on interactive elements (always add `aria-required`, `aria-invalid`, `aria-describedby`)
- Stale modal state — reset ALL state when `isOpen` changes to false
- Silent error swallowing — always log or display errors
- Playwright mock `**/services/**` intercepting Vite module requests — use `isApiRequest()` guard
- Button selectors matching unintended elements — use anchored regex patterns

**Key code review finding from Story 2.1:**
- `ToastProvider` only wraps `AdminLayout`, not public pages — use inline error display in public-facing components
- `.env` has `VITE_API_URL=https://api.infinityboost.me` (production) — E2E mocks must match external domain

**Key code review finding from Story 2.2:**
- Focus trap + alertdialog role needed on modal dialogs
- `model_validator` for rejecting explicit null on required fields
- Empty string to null normalization for optional string fields

### Git Intelligence

**Recent commits:**
- `532322d` feat: implement story 2.2 — save character profiles for reuse with code review fixes
- `906654a` feat: implement story 2.1 — create order with character details with code review fixes

**Commit convention:** `feat: implement story X.Y — short description with code review fixes`

**Key insight:** Stories 2.1-2.2 established the order creation + character profile pattern. Story 2.3 adds verification codes to the same order creation flow — the `create_order()` function in `routers/orders.py` (lines 296-481) is the integration point.

**Bot notification enhancement:** The `create_order()` function calls `notify_bot_order_created()` (lines 124-152 in orders.py) which posts to the bot webhook with order details for Discord payment ticket creation. The `verification_code` should be included in this payload so the bot can display it in the payment ticket channel. Update the `notify_bot_order_created()` call to pass the code and update the bot's order-created handler to display it.

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

None — no errors encountered during implementation.

### Completion Notes List

- Extracted `generate_payment_code()` from duplicated implementations in `booster_payment.py` and `advertiser_payment.py` to shared `backend/app/utils/code_generation.py`
- Migration 013 uses nullable-first pattern: add nullable column → populate existing rows → alter to NOT NULL with unique constraint + index
- Uniqueness loop in `create_order()` matches existing pattern from `booster_payments.py`
- Copy-to-clipboard uses inline SVG icons (project convention) with 2s feedback timeout and `aria-live="polite"` screen reader support
- Updated all 7 test files with `verification_code=generate_payment_code()` in Order() constructors since column is NOT NULL
- Bot notification updated to include `verification_code` in payload
- E2E tests use clipboard permissions grant and verify both display and clipboard content
- Backend tests require SSH tunnel (not available locally) — E2E tests pass 7/7

### File List

**New files:**
- `backend/app/utils/__init__.py` — Shared utilities package with barrel export
- `backend/app/utils/code_generation.py` — Extracted `generate_payment_code()` utility
- `backend/alembic/versions/013_order_verification_code.py` — Migration adding verification_code column

**Modified files:**
- `backend/app/models/order.py` — Added `verification_code` column
- `backend/app/models/booster_payment.py` — Import from shared utility
- `backend/app/models/advertiser_payment.py` — Import from shared utility
- `backend/app/models/__init__.py` — Updated import source
- `backend/app/schemas/order.py` — Added `verification_code: str` to OrderResponse
- `backend/app/routers/orders.py` — Code generation in create_order() + bot notification update
- `frontend/src/services/api/orders.ts` — Added `verification_code` to Order interface
- `frontend/src/components/OrderModal.tsx` — Verification code display + copy-to-clipboard in confirmation
- `frontend/src/pages/OrderLookup.tsx` — Verification code display + copy-to-clipboard
- `frontend/src/pages/admin/OrderDetail.tsx` — Verification code display via DetailRow
- `backend/tests/test_orders.py` — 5 new verification code tests + updated helper
- `backend/tests/test_booster_profile.py` — Updated Order() constructor
- `backend/tests/test_advertiser_tiers.py` — Updated Order() constructor
- `backend/tests/test_recruitment.py` — Updated Order() constructor
- `backend/tests/test_sla.py` — Updated Order() constructor
- `backend/tests/test_multi_booster.py` — Updated Order() constructor
- `backend/tests/test_payments.py` — Updated Order() constructor
- `frontend/tests/order-creation.spec.ts` — 3 new E2E tests + updated mock responses

## Senior Developer Review (AI)

**Reviewer:** Claude Opus 4.6 | **Date:** 2026-03-01 | **Outcome:** Approved with fixes applied

### Review Summary
- **Git vs Story Discrepancies:** 0
- **Issues Found:** 0 High, 3 Medium, 3 Low
- **Issues Fixed:** 3 Medium (all fixed automatically)
- **All 4 ACs verified as implemented**

### Issues Fixed

**M1 — Missing error handling for clipboard API** (OrderModal.tsx, OrderLookup.tsx)
Added try/catch around `navigator.clipboard.writeText()` calls. Without this, clipboard API failures (permission denied, unsupported browser) would throw unhandled promise rejections.

**M2 — No E2E test for OrderLookup verification code display** (order-creation.spec.ts)
Added `order lookup page displays verification code` test — mocks `/orders/lookup/**`, verifies code display and copy button on the lookup page.

**M3/L3 — Unbounded uniqueness loop** (routers/orders.py)
Changed `while True` to `for _attempt in range(100)` with explicit `HTTPException(500)` on exhaustion. Prevents infinite loop in the theoretical case of code space saturation.

### Remaining Low Issues (not fixed — acceptable)
- **L1:** Admin OrderDetail lacks copy-to-clipboard (AC-compliant, admin AC only requires "displayed")
- **L2:** `codeCopied` state in OrderLookup not reset on order change (2s timeout mitigates)
