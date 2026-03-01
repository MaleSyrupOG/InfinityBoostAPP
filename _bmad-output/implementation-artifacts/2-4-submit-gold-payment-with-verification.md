# Story 2.4: Submit Gold Payment with Verification

Status: done

## Story

As a customer,
I want to submit gold payment and reference my verification code,
So that the admin can match my payment to my order.

## Acceptance Criteria

1. **Given** a customer has a pending order with a verification code **When** they navigate to the payment instructions **Then** clear instructions are displayed for how to submit gold in-game referencing the PAY-XXXXXX code.

2. **Given** a customer has submitted gold payment in-game **When** they return to the platform **Then** they can mark their order as "Payment Submitted" to notify admins **And** the order remains in PENDING status until admin confirmation.

3. **Given** a customer marks payment as submitted **When** the notification is sent **Then** the order appears in the admin payment queue with the verification code and submission timestamp.

## Tasks / Subtasks

- [x] Task 1: Backend — Add `payment_submitted_at` column to Order model + migration 014 (AC: #2, #3)
  - [x] 1.1: Add `payment_submitted_at: Mapped[datetime | None]` column to Order model in `backend/app/models/order.py`
  - [x] 1.2: Create Alembic migration `014_order_payment_submitted_at.py` adding nullable timestamp column
  - [x] 1.3: Add `payment_submitted_at: datetime | None` to `OrderResponse` schema in `backend/app/schemas/order.py`

- [x] Task 2: Backend — Create customer-facing payment submission endpoint (AC: #2, #3)
  - [x] 2.1: Add `POST /orders/{order_id}/submit-payment` endpoint in `backend/app/routers/orders.py`
  - [x] 2.2: Validate: order exists, belongs to current user, status is PENDING, not already submitted
  - [x] 2.3: Set `payment_submitted_at = _utc_now_naive()`, keep status as PENDING (per AC)
  - [x] 2.4: Optionally notify bot via webhook that payment was submitted (for Discord ticket update)

- [x] Task 3: Frontend — Add `payment_submitted_at` to Order interface + API method (AC: #2)
  - [x] 3.1: Add `payment_submitted_at: string | null` to `Order` interface in `frontend/src/services/api/orders.ts`
  - [x] 3.2: Add `submitPayment(orderId: string): Promise<Order>` method to `ordersApi`

- [x] Task 4: Frontend — Enhance OrderModal confirmation with payment instructions (AC: #1)
  - [x] 4.1: Replace generic "Next Steps" section in OrderModal.tsx (lines 461-475) with clear, step-by-step payment instructions referencing the verification code
  - [x] 4.2: Show designated trade character info (from service or static config) and gold amount

- [x] Task 5: Frontend — Enhance OrderLookup with payment instructions + submission button (AC: #1, #2)
  - [x] 5.1: Replace generic "Contact us on Discord for details" message (lines 355-363) with structured payment instructions panel
  - [x] 5.2: Add "Mark Payment Submitted" button for PENDING orders where `payment_submitted_at` is null
  - [x] 5.3: Show "Payment Submitted — Awaiting Admin Confirmation" state when `payment_submitted_at` is set but status is still PENDING
  - [x] 5.4: Add confirmation dialog before marking payment as submitted (prevents accidental clicks)

- [x] Task 6: Frontend — Admin payment queue visibility (AC: #3)
  - [x] 6.1: In admin OrderDetail.tsx, display `payment_submitted_at` timestamp when present (in the order info section)
  - [x] 6.2: Ensure admin order list can identify orders where payment was submitted (existing filters or visual indicator)

- [x] Task 7: Backend tests (AC: #1, #2, #3)
  - [x] 7.1: `test_submit_payment_success` — POST /orders/{id}/submit-payment sets payment_submitted_at, returns updated order
  - [x] 7.2: `test_submit_payment_not_owner` — Rejects submission for orders belonging to other users (403)
  - [x] 7.3: `test_submit_payment_already_submitted` — Rejects double-submission with appropriate error (409)
  - [x] 7.4: `test_submit_payment_non_pending` — Rejects submission on CONFIRMED/COMPLETED orders (400)
  - [x] 7.5: `test_submit_payment_order_not_found` — Returns 404 for invalid order_id
  - [x] 7.6: `test_payment_submitted_at_in_response` — GET /orders/{id} includes payment_submitted_at field

- [x] Task 8: Frontend E2E tests (AC: #1, #2)
  - [x] 8.1: `payment instructions displayed for pending order` — OrderLookup shows payment instructions with verification code for PENDING orders
  - [x] 8.2: `mark payment submitted button updates UI` — Click "Mark Payment Submitted", confirmation dialog appears, after confirm shows "Awaiting Admin Confirmation" state
  - [x] 8.3: `already submitted order shows submitted state` — OrderLookup for order with payment_submitted_at shows submitted status, no submit button

## Dev Notes

### Architecture Patterns & Constraints

**Backend patterns to follow:**
- Router: `backend/app/routers/orders.py` — keep thin, delegate business logic inline (no separate service file needed for this simple operation)
- Schema: `backend/app/schemas/order.py` — `ConfigDict(from_attributes=True)` on response models
- Auth: `Depends(get_current_user)` — returns `User` or raises 401
- All datetimes: naive UTC via `_utc_now_naive()` — asyncpg rejects tz-aware datetimes
- Enum convention: Python lowercase values, production DB UPPERCASE, API returns lowercase
- Migration: next number is `014`, revision depends on `013_order_verification_code`

**Frontend patterns to follow:**
- API module: `frontend/src/services/api/orders.ts` — typed interfaces + API methods
- Data fetching: TanStack Query v5 (`useQuery`, `useMutation`, `queryClient.invalidateQueries`)
- Form state: `useState` with controlled inputs (project convention)
- Styling: TailwindCSS with WoW theme (`bg-wow-card`, `text-wow-gold`, `font-cinzel`)
- Error display: Inline error messages on public pages (ToastProvider only wraps AdminLayout)
- Barrel re-exports: `frontend/src/services/api.ts` — update if new types added

**Critical constraint — order stays PENDING:**
The AC explicitly states "the order remains in PENDING status until admin confirmation." The submit-payment endpoint must NOT change `order.status`. It only sets `payment_submitted_at`. Admin confirmation (Story 2.5) handles the PENDING → CONFIRMED transition.

### Existing Code to Reuse (DO NOT Reinvent)

| What | Where | Usage |
|------|-------|-------|
| Order model | `backend/app/models/order.py:83-214` | Add new `payment_submitted_at` column |
| `_utc_now_naive()` | `backend/app/models/order.py:10-16` | Naive UTC helper for timestamp |
| OrderResponse schema | `backend/app/schemas/order.py:102-129` | Add `payment_submitted_at: datetime \| None` |
| `get_current_user` | `backend/app/routers/auth.py` | Auth dependency for endpoint |
| Order lookup endpoint | `backend/app/routers/orders.py:273-297` | Pattern for customer-facing order operations |
| `notify_bot_order_created()` | `backend/app/routers/orders.py:125-156` | Pattern for bot webhook notification |
| OrderLookup "Awaiting Payment" | `frontend/src/pages/OrderLookup.tsx:355-363` | Replace with enhanced payment instructions |
| OrderModal "Next Steps" | `frontend/src/components/OrderModal.tsx:461-475` | Replace with payment instructions |
| Admin OrderDetail info section | `frontend/src/pages/admin/OrderDetail.tsx:550-600` | Add payment_submitted_at display |
| `ordersApi` methods | `frontend/src/services/api/orders.ts:76-93` | Pattern for new API method |
| Copy-to-clipboard pattern | `frontend/src/pages/OrderLookup.tsx:230-264` | Already exists for verification code display |

### New Endpoint Specification

```python
@router.post("/orders/{order_id}/submit-payment", response_model=OrderResponse)
async def submit_payment(
    order_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Mark an order's gold payment as submitted by the customer.

    - Order must exist and belong to current_user
    - Order must be in PENDING status
    - Order must not already have payment_submitted_at set
    - Sets payment_submitted_at = now, keeps status PENDING
    """
    order = await db.get(Order, order_id)
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")
    if order.customer_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized")
    if order.status != OrderStatus.PENDING:
        raise HTTPException(status_code=400, detail="Order is not in pending status")
    if order.payment_submitted_at is not None:
        raise HTTPException(status_code=409, detail="Payment already marked as submitted")

    order.payment_submitted_at = _utc_now_naive()
    await db.commit()
    await db.refresh(order)

    # Optional: notify bot for Discord ticket update
    # await notify_bot_payment_submitted(order)

    return order
```

### Migration Strategy (014_order_payment_submitted_at.py)

Simple nullable column addition — no backfill needed (existing orders haven't submitted payment):

```python
def upgrade():
    op.add_column('orders', sa.Column('payment_submitted_at', sa.DateTime(), nullable=True))

def downgrade():
    op.drop_column('orders', 'payment_submitted_at')
```

Depends on: `013_order_verification_code`

### Payment Instructions Content (AC #1)

The payment instructions panel in OrderLookup.tsx and OrderModal.tsx should display:

```
How to Pay:
1. Open World of Warcraft and log into your character
2. Trade [total_gold - gold_paid]g to our designated character
3. Include your verification code PAY-XXXXXX in the trade note (or whisper it)
4. Return here and click "Mark Payment Submitted"
5. An admin will verify and confirm your payment

Your Verification Code: PAY-XXXXXX [Copy]
Amount Due: XXXg
```

The designated trade character info comes from Discord coordination (the bot creates a payment ticket channel). The web UI instructs the user to check their Discord payment ticket for the specific character to trade to.

### UI States in OrderLookup for PENDING Orders

There are three distinct states to handle:

1. **Not submitted** (`status === 'pending' && !payment_submitted_at`):
   - Show payment instructions panel (AC #1)
   - Show "Mark Payment Submitted" button
   - Yellow/amber warning styling

2. **Submitted, awaiting confirmation** (`status === 'pending' && payment_submitted_at`):
   - Show "Payment Submitted" confirmation message
   - Show timestamp: "Submitted at [formatted time]"
   - Show "Awaiting admin confirmation" message
   - No submit button (already submitted)
   - Blue/info styling

3. **Confirmed** (`status === 'confirmed'` or later):
   - Show "Payment Confirmed" success message
   - Green/success styling
   - This state is handled by Story 2.5

### Admin Payment Queue (AC #3)

For AC #3, the admin needs to see orders where payment has been submitted. In the existing admin OrderDetail.tsx:
- Add a `DetailRow` for `payment_submitted_at` when present (e.g., "Payment Submitted: Mar 1, 2026 14:30")
- The existing admin order list already shows PENDING orders — admins can see which have `payment_submitted_at` set

A dedicated "payment queue" filtered view is Story 2.5 scope. For 2.4, the requirement is that the order "appears in the admin payment queue with the verification code and submission timestamp" — this is satisfied by the admin being able to see the timestamp on the order detail page.

### Confirmation Dialog Pattern

Before marking payment as submitted, show a confirmation dialog. Use the existing project pattern (no external dialog library):

```tsx
const [showConfirm, setShowConfirm] = useState(false);

// Render inline confirmation:
{showConfirm && (
  <div className="bg-yellow-500/10 border border-yellow-500/50 rounded p-4 mt-3">
    <p className="text-yellow-300 mb-3">
      Are you sure you've completed the gold trade in-game?
    </p>
    <div className="flex gap-3">
      <button onClick={handleSubmitPayment} className="...">
        Yes, I've Paid
      </button>
      <button onClick={() => setShowConfirm(false)} className="...">
        Cancel
      </button>
    </div>
  </div>
)}
```

### Accessibility Requirements (WCAG 2.1 AA)

- "Mark Payment Submitted" button: `aria-label="Mark payment as submitted"`, min 44px touch target
- Confirmation dialog: `role="alertdialog"`, `aria-describedby` pointing to confirmation text
- Payment instructions: Structured with headings and ordered list for screen readers
- Status change feedback: `aria-live="polite"` region for "Payment submitted successfully" message
- Submitted timestamp: Use `<time>` element with `datetime` attribute

### Project Structure Notes

**New files:**
- `backend/alembic/versions/014_order_payment_submitted_at.py` — Migration

**Modified files:**
- `backend/app/models/order.py` — Add `payment_submitted_at` column
- `backend/app/schemas/order.py` — Add `payment_submitted_at` to OrderResponse
- `backend/app/routers/orders.py` — Add `POST /orders/{order_id}/submit-payment` endpoint
- `frontend/src/services/api/orders.ts` — Add `payment_submitted_at` to Order interface + `submitPayment()` method
- `frontend/src/components/OrderModal.tsx` — Enhanced payment instructions in confirmation state
- `frontend/src/pages/OrderLookup.tsx` — Payment instructions panel + submission button + submitted state
- `frontend/src/pages/admin/OrderDetail.tsx` — Display `payment_submitted_at` timestamp
- `backend/tests/test_orders.py` — 6 new payment submission tests
- `frontend/tests/order-creation.spec.ts` — 3 new E2E tests

### References

- [Source: _bmad-output/planning-artifacts/epics.md#Epic-2, Story 2.4]
- [Source: _bmad-output/planning-artifacts/prd.md — FR15: Customers can submit gold payment and reference their verification code]
- [Source: _bmad-output/planning-artifacts/architecture.md — Order model, payment patterns]
- [Source: backend/app/models/order.py:83-214 — Order model (no payment_submitted_at field)]
- [Source: backend/app/routers/orders.py:273-297 — Order lookup endpoint pattern]
- [Source: backend/app/routers/orders.py:125-156 — Bot webhook notification pattern]
- [Source: backend/app/routers/bot.py:636-720 — Existing payment recording (admin-only, via /bot/transactions)]
- [Source: backend/app/schemas/order.py:102-129 — OrderResponse to extend]
- [Source: frontend/src/services/api/orders.ts:19-52 — Order interface to extend]
- [Source: frontend/src/pages/OrderLookup.tsx:355-363 — "Awaiting Payment" section to enhance]
- [Source: frontend/src/components/OrderModal.tsx:461-475 — "Next Steps" section to enhance]
- [Source: frontend/src/pages/admin/OrderDetail.tsx:550-600 — Admin order info section]
- [Source: backend/alembic/versions/013_order_verification_code.py — Previous migration (014 depends on this)]

### Previous Story Intelligence (Story 2.3 Learnings)

**Patterns established in Stories 2.1-2.3 that MUST be maintained:**
- OrderModal uses `useState` for form state, `useEffect([isOpen])` for reset on close
- Inline errors (not toast — ToastProvider only wraps AdminLayout)
- `useMutation` with `onSuccess` (query invalidation) and `onError` (inline error display)
- Copy-to-clipboard wrapped in try/catch (code review fix from 2.3)
- Bounded loops with explicit failure (code review fix from 2.3)
- Backend tests: async pytest against real PostgreSQL via SSH tunnel
- Frontend E2E: Playwright with `isApiRequest()` guard for mock routes
- Commit convention: `feat: implement story X.Y — short description with code review fixes`

**Anti-patterns from Stories 2.1-2.3 code reviews to AVOID:**
- Silent clipboard API failures — always wrap in try/catch
- Unbounded loops — use `for _attempt in range(N)` with fallback
- Missing ARIA attributes on interactive elements
- Stale modal state — reset ALL state when `isOpen` changes
- Playwright mock `**/services/**` intercepting Vite module requests — use `isApiRequest()` guard
- Button selectors matching unintended elements — use anchored regex patterns

### Git Intelligence

**Recent commits:**
- `498dacf` feat: implement story 2.3 — generate payment verification codes with code review fixes
- `532322d` feat: implement story 2.2 — save character profiles for reuse with code review fixes
- `906654a` feat: implement story 2.1 — create order with character details with code review fixes

**Commit convention:** `feat: implement story X.Y — short description with code review fixes`

**Key insight:** Story 2.3 added the verification code infrastructure that Story 2.4 builds upon. The `verification_code` column, display components, and copy-to-clipboard functionality are all in place. Story 2.4 adds the customer action of marking payment as submitted and the admin visibility of that action.

## Dev Agent Record

### Agent Model Used
claude-opus-4-6

### Debug Log References
None — clean implementation, no debug cycles needed.

### Completion Notes List
- Backend: Added `payment_submitted_at` column, migration 014, schema field, and `POST /submit-payment` endpoint
- Frontend: Enhanced OrderModal with payment instructions, OrderLookup with 3-state payment panel + confirmation dialog, admin OrderDetail with timestamp display
- Tests: 6 backend tests (success, not-owner, already-submitted, non-pending, not-found, response-field), 3 E2E tests (instructions displayed, submit flow, already-submitted state)
- Code review fixes: Corrected OrderModal link from `/orders` to `/lookup`, reset stale payment state on new order lookup

### File List
- `backend/app/models/order.py` — Added `payment_submitted_at: Mapped[datetime | None]` column
- `backend/app/schemas/order.py` — Added `payment_submitted_at: datetime | None = None` to OrderResponse
- `backend/app/routers/orders.py` — Added `POST /{order_id}/submit-payment` endpoint
- `backend/alembic/versions/014_order_payment_submitted_at.py` — New migration for nullable timestamp column
- `backend/tests/test_orders.py` — 6 new tests in TestPaymentSubmission class
- `frontend/src/services/api/orders.ts` — Added `payment_submitted_at` to Order interface + `submitPayment` API method
- `frontend/src/components/OrderModal.tsx` — Replaced "Next Steps" with structured payment instructions
- `frontend/src/pages/OrderLookup.tsx` — 3-state payment panel (instructions + submit button, confirmation dialog, submitted state)
- `frontend/src/pages/admin/OrderDetail.tsx` — Added `payment_submitted_at` DetailRow with blue highlight
- `frontend/tests/order-creation.spec.ts` — 3 new E2E tests for payment submission flow
