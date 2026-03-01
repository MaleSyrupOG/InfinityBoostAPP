# Story 2.5: Admin Confirm Payment and Advance Status

Status: done

## Story

As an admin,
I want to confirm payment receipt and advance the order status,
So that verified orders can proceed to booster assignment.

## Acceptance Criteria

1. **Given** an admin views the payment queue **When** they see an order with payment submitted **Then** the order displays the verification code, gold amount, and submission time.

2. **Given** an admin confirms payment for an order **When** they click "Confirm Payment" **Then** the order status advances from PENDING to CONFIRMED **And** the customer is notified of payment confirmation **And** the action is recorded in the audit log.

3. **Given** an admin rejects a payment **When** they select "Reject" with a reason **Then** the order returns to PENDING with the rejection reason visible to the customer **And** the customer is notified with the rejection reason.

4. **Given** an admin attempts to confirm payment on a non-PENDING order **When** the action is attempted **Then** the system rejects the action with an appropriate error message.

## Tasks / Subtasks

- [x] Task 1: Backend — Add `payment_rejection_reason` column to Order model + migration 015 (AC: #3)
  - [x]1.1: Add `payment_rejection_reason: Mapped[str | None]` column to Order model in `backend/app/models/order.py` (after `payment_submitted_at`)
  - [x]1.2: Create Alembic migration `015_order_payment_rejection_reason.py` adding nullable text column (depends on `014_order_payment_submitted_at`)
  - [x]1.3: Add `payment_rejection_reason: str | None = None` to `OrderResponse` schema in `backend/app/schemas/order.py`
  - [x]1.4: Add `payment_rejection_reason: string | null` to `Order` interface in `frontend/src/services/api/orders.ts`

- [x] Task 2: Backend — Add `PAYMENT_CONFIRMED` and `PAYMENT_REJECTED` to AuditAction enum (AC: #2, #3)
  - [x]2.1: Add `PAYMENT_CONFIRMED = "payment_confirmed"` and `PAYMENT_REJECTED = "payment_rejected"` to `AuditAction` in `backend/app/models/audit.py`

- [x] Task 3: Backend — Create admin confirm-payment endpoint (AC: #2, #4)
  - [x]3.1: Add `POST /admin/orders/{order_id}/confirm-payment` endpoint in `backend/app/routers/admin.py`
  - [x]3.2: Validate: order exists, status is PENDING, payment_submitted_at is set
  - [x]3.3: Reject with 400 if order is not PENDING (AC #4) — message: "Order is not in pending status"
  - [x]3.4: Reject with 400 if payment_submitted_at is null — message: "Payment has not been submitted by customer"
  - [x]3.5: Set `order.gold_paid = order.total_gold`, `order.status = OrderStatus.CONFIRMED`, clear `payment_rejection_reason`
  - [x]3.6: Create `AuditLog` entry with `action=AuditAction.PAYMENT_CONFIRMED`, `resource_type="order"`, `resource_id=order.order_number`, details containing verification_code, gold_amount, admin_username
  - [x]3.7: Fire-and-forget bot webhook `POST /webhook/order-payment-confirmed` with customer_discord_id, order_number, gold_amount
  - [x]3.8: Return `OrderResponse.model_validate(order)`

- [x] Task 4: Backend — Create admin reject-payment endpoint (AC: #3)
  - [x]4.1: Add `POST /admin/orders/{order_id}/reject-payment` endpoint in `backend/app/routers/admin.py`
  - [x]4.2: Add `RejectPaymentRequest` schema with `reason: str` field (required, max 500 chars) in `backend/app/schemas/order.py`
  - [x]4.3: Validate: order exists, status is PENDING, payment_submitted_at is set
  - [x]4.4: Clear `order.payment_submitted_at = None`, set `order.payment_rejection_reason = data.reason`
  - [x]4.5: Order stays PENDING — do NOT change status
  - [x]4.6: Create `AuditLog` entry with `action=AuditAction.PAYMENT_REJECTED`, details containing rejection reason, verification_code
  - [x]4.7: Fire-and-forget bot webhook `POST /webhook/order-payment-rejected` with customer_discord_id, order_number, rejection_reason
  - [x]4.8: Return `OrderResponse.model_validate(order)`

- [x] Task 5: Frontend — Add admin API methods for confirm/reject payment (AC: #2, #3)
  - [x]5.1: Add `confirmPayment(orderId: string)` to `adminApi` in `frontend/src/services/api/admin.ts`
  - [x]5.2: Add `rejectPayment(orderId: string, reason: string)` to `adminApi` in `frontend/src/services/api/admin.ts`

- [x] Task 6: Frontend — Enhance admin OrderDetail with confirm/reject payment actions (AC: #1, #2, #3)
  - [x]6.1: Replace the existing "Confirm Payment" button behavior for orders with `payment_submitted_at` set:
    - Show payment submission info prominently (verification code, gold amount, submission time)
    - Show two action buttons: "Confirm Payment" (green) and "Reject Payment" (red)
  - [x]6.2: "Confirm Payment" click shows a `ConfirmAction` dialog (existing pattern) — "Confirm that gold was received for order {order_number}?"
  - [x]6.3: "Reject Payment" click shows an inline form with a required reason text input + confirm/cancel buttons
  - [x]6.4: Wire both buttons to their respective mutations with `onSuccess` invalidation and toast notifications
  - [x]6.5: Show `payment_rejection_reason` in order details when present (red text indicating previous rejection)
  - [x]6.6: Keep existing "Record Payment" form accessible for orders WITHOUT `payment_submitted_at` (manual flow)

- [x] Task 7: Frontend — Show rejection reason to customer on OrderLookup (AC: #3)
  - [x]7.1: In `frontend/src/pages/OrderLookup.tsx`, when order has `payment_rejection_reason` and `payment_submitted_at` is null:
    - Show rejection reason in a red/warning panel
    - Show "Your payment was rejected: {reason}" message
    - Re-show the "Mark Payment Submitted" button so customer can resubmit after resolving the issue

- [x] Task 8: Backend tests (AC: #1, #2, #3, #4)
  - [x]8.1: `test_confirm_payment_success` — POST /admin/orders/{id}/confirm-payment sets gold_paid, status=CONFIRMED, returns order
  - [x]8.2: `test_confirm_payment_not_pending` — Returns 400 for CONFIRMED/IN_PROGRESS orders (AC #4)
  - [x]8.3: `test_confirm_payment_no_submission` — Returns 400 if payment_submitted_at is null
  - [x]8.4: `test_confirm_payment_not_found` — Returns 404 for invalid order_id
  - [x]8.5: `test_confirm_payment_not_admin` — Returns 403 for non-admin users
  - [x]8.6: `test_confirm_payment_audit_log` — Verifies AuditLog entry created with correct action and details
  - [x]8.7: `test_reject_payment_success` — POST /admin/orders/{id}/reject-payment clears payment_submitted_at, sets rejection reason
  - [x]8.8: `test_reject_payment_reason_required` — Returns 422 if reason is missing
  - [x]8.9: `test_reject_payment_not_pending` — Returns 400 for non-PENDING orders
  - [x]8.10: `test_reject_payment_audit_log` — Verifies AuditLog entry created with rejection reason

- [x] Task 9: Frontend E2E tests (AC: #1, #2, #3)
  - [x]9.1: `admin sees payment submission info on order detail` — OrderDetail shows verification code, gold amount, submission time for orders with payment_submitted_at
  - [x]9.2: `admin confirms payment advances order status` — Click Confirm Payment, confirmation dialog appears, after confirm shows CONFIRMED status
  - [x]9.3: `admin rejects payment with reason` — Click Reject Payment, enter reason, submit, order shows rejection reason
  - [x]9.4: `customer sees rejection reason on order lookup` — OrderLookup shows rejection reason and allows resubmission

## Dev Notes

### Architecture Patterns & Constraints

**Backend patterns to follow:**
- Admin router: `backend/app/routers/admin.py` — all admin-only endpoints use `Depends(get_admin_user)`
- Auth: `get_admin_user` returns `User` with admin role verified, or raises 401/403
- All datetimes: naive UTC via `_utc_now_naive()` — asyncpg rejects tz-aware datetimes
- Audit logging pattern: Create `AuditLog` instance in same transaction as the data change (see `orders.py:449-470`)
- Bot webhook pattern: `async with httpx.AsyncClient()` fire-and-forget in `background_tasks.add_task()` (see `orders.py:104-156`)
- Response model: `OrderResponse.model_validate(order)` with `ConfigDict(from_attributes=True)`
- Enum convention: Python lowercase values, production DB UPPERCASE

**Frontend patterns to follow:**
- Admin mutations: `useMutation` with `onSuccess` → `invalidateAll()` + `addToast()` (see OrderDetail.tsx pattern)
- Confirmation dialogs: Use `ConfirmAction` component (already imported in OrderDetail.tsx)
- Inline forms: Use `useState` toggle + form with submit/cancel (see existing `showPaymentForm` pattern)
- Error display: `addToast({ type: 'error', title, message })` in admin layout
- Query invalidation: Call `invalidateAll()` which hits `['admin-orders']`, `['admin-stats']`, etc.

**Critical constraint — flow separation:**
- Story 2.4 added `payment_submitted_at` (customer action). Story 2.5 adds admin confirm/reject (admin action).
- The existing "Record Payment" form (`showPaymentForm`) records gold transactions manually. The NEW confirm/reject flow is a streamlined one-click action for when the customer has already submitted payment.
- Both flows coexist. The "Record Payment" form remains available for cases where the admin records payment without the customer having used "Mark Payment Submitted."

### Existing Code to Reuse (DO NOT Reinvent)

| What | Where | Usage |
|------|-------|-------|
| Admin router | `backend/app/routers/admin.py` | Add new endpoints (follow `assign_booster` pattern) |
| `get_admin_user` dep | `backend/app/services/auth.py` | Auth for admin endpoints |
| `_utc_now_naive()` | `backend/app/models/order.py:10-16` | Naive UTC timestamps |
| `AuditLog` + `AuditAction` | `backend/app/models/audit.py` | Audit log creation |
| `OrderResponse` schema | `backend/app/schemas/order.py:102-129` | Response model |
| Bot webhook pattern | `backend/app/routers/orders.py:104-156` | `notify_bot_*` fire-and-forget |
| `BOT_WEBHOOK_URL`, `BOT_API_KEY` | `backend/app/routers/admin.py` (import from settings) | Bot webhook auth |
| `ConfirmAction` component | `frontend/src/components/admin/shared` | Confirmation dialogs |
| `useToast` | `frontend/src/components/admin/shared` | Toast notifications |
| `formatDate`, `formatGold` | `frontend/src/utils/admin.ts` | Display formatting |
| `DetailRow` component | `frontend/src/pages/admin/OrderDetail.tsx:90-114` | Inline detail rows |
| `invalidateAll()` | `frontend/src/pages/admin/OrderDetail.tsx:163-167` | Cross-page cache invalidation |
| Existing `showPaymentForm` | `frontend/src/pages/admin/OrderDetail.tsx:129` | Keep existing manual flow |

### New Endpoint Specifications

**POST /admin/orders/{order_id}/confirm-payment**

```python
@router.post("/orders/{order_id}/confirm-payment", response_model=OrderResponse)
async def confirm_order_payment(
    order_id: UUID,
    request: Request,
    background_tasks: BackgroundTasks,
    admin: User = Depends(get_admin_user),
    db: AsyncSession = Depends(get_db),
):
    """Admin confirms gold payment receipt, advancing PENDING → CONFIRMED.

    - Order must exist and be in PENDING status
    - payment_submitted_at must be set (customer has claimed payment)
    - Sets gold_paid = total_gold, status = CONFIRMED
    - Creates audit log entry
    - Notifies customer via Discord bot webhook
    """
```

**POST /admin/orders/{order_id}/reject-payment**

```python
@router.post("/orders/{order_id}/reject-payment", response_model=OrderResponse)
async def reject_order_payment(
    order_id: UUID,
    data: RejectPaymentRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    admin: User = Depends(get_admin_user),
    db: AsyncSession = Depends(get_db),
):
    """Admin rejects customer's payment claim, requiring resubmission.

    - Order must exist and be in PENDING status
    - payment_submitted_at must be set
    - Clears payment_submitted_at, sets payment_rejection_reason
    - Order stays PENDING
    - Creates audit log entry
    - Notifies customer via Discord bot webhook with rejection reason
    """
```

### Migration Strategy (015_order_payment_rejection_reason.py)

Simple nullable text column addition — no backfill needed:

```python
def upgrade():
    op.add_column('orders', sa.Column('payment_rejection_reason', sa.Text(), nullable=True))

def downgrade():
    op.drop_column('orders', 'payment_rejection_reason')
```

Depends on: `014_order_payment_submitted_at`

### Rejection/Resubmission Flow

When a payment is rejected:
1. `payment_submitted_at` is cleared (null)
2. `payment_rejection_reason` is set to admin's reason
3. Customer sees: "Payment Rejected: {reason}" banner on OrderLookup
4. Customer can click "Mark Payment Submitted" again (the button reappears since `payment_submitted_at` is null)
5. On resubmission (Story 2.4 `submit-payment` endpoint), `payment_rejection_reason` should be cleared
6. **Action needed**: Modify `submit_payment` endpoint in orders.py to clear `payment_rejection_reason` when customer resubmits

### Admin UI Changes in OrderDetail

The existing `showPaymentForm` toggle opens the "Record Payment" form (full transaction recording with character, realm, gold amount). Story 2.5 adds a NEW inline panel specifically for orders with `payment_submitted_at`:

**When `order.status === 'pending' && order.payment_submitted_at`:**
- Show a prominent blue info panel: "Customer submitted payment"
  - Verification Code: `PAY-XXXXXX` (gold text, mono font)
  - Gold Amount: `XXXg`
  - Submitted: `Mar 1, 2026 14:30`
- Two buttons: "Confirm Payment" (green, opens ConfirmAction dialog) and "Reject Payment" (red, opens inline reason form)
- The existing "Confirm Payment" button in the header should be replaced with these two buttons when payment_submitted_at is set

**When `order.status === 'pending' && !order.payment_submitted_at`:**
- Keep existing "Confirm Payment" header button → opens Record Payment form (manual flow)

**When `order.payment_rejection_reason` is present:**
- Show in order details: "Previous Rejection: {reason}" in red text

### Customer-Facing UI Changes in OrderLookup

**New state: Payment rejected** (`status === 'pending' && !payment_submitted_at && payment_rejection_reason`):
- Show red warning panel: "Payment Rejected"
- Display: "Your payment was not verified. Reason: {reason}"
- Show payment instructions again
- Show "Mark Payment Submitted" button (allowing resubmission)
- Clear styling: distinct from "not submitted" state (red vs amber)

### Bot Webhook Payload Specifications

**POST /webhook/order-payment-confirmed:**
```json
{
  "customer_discord_id": "123456789",
  "order_number": "WOW-0042",
  "gold_amount": 50000,
  "service_name": "Mythic +15 Key"
}
```

**POST /webhook/order-payment-rejected:**
```json
{
  "customer_discord_id": "123456789",
  "order_number": "WOW-0042",
  "rejection_reason": "Gold was not received on the designated character",
  "gold_amount": 50000
}
```

Note: The bot-side webhook handlers do NOT exist yet. The backend should fire-and-forget these webhooks. If the bot doesn't have the handler, it will return 404 which is caught and logged. This follows the existing pattern (e.g., `notify_bot_order_created`).

### Accessibility Requirements (WCAG 2.1 AA)

- Confirm/Reject buttons: min 44px touch target, clear labels
- ConfirmAction dialog: Already implements `role="alertdialog"` with keyboard handling
- Rejection reason input: `aria-label="Rejection reason"`, `aria-required="true"`
- Status change feedback: Toast notifications (already accessible in admin layout)
- Rejection reason display: Use semantic elements with clear visual distinction (red background, role="alert")

### Project Structure Notes

**New files:**
- `backend/alembic/versions/015_order_payment_rejection_reason.py` — Migration

**Modified files:**
- `backend/app/models/order.py` — Add `payment_rejection_reason` column
- `backend/app/models/audit.py` — Add `PAYMENT_CONFIRMED` and `PAYMENT_REJECTED` to AuditAction
- `backend/app/schemas/order.py` — Add `payment_rejection_reason` to OrderResponse + new `RejectPaymentRequest` schema
- `backend/app/routers/admin.py` — Add confirm-payment and reject-payment endpoints
- `backend/app/routers/orders.py` — Clear `payment_rejection_reason` in submit-payment endpoint
- `frontend/src/services/api/orders.ts` — Add `payment_rejection_reason` to Order interface
- `frontend/src/services/api/admin.ts` — Add `confirmPayment()` and `rejectPayment()` methods
- `frontend/src/pages/admin/OrderDetail.tsx` — Payment submission info panel + confirm/reject actions
- `frontend/src/pages/OrderLookup.tsx` — Show rejection reason + resubmission flow
- `backend/tests/test_orders.py` — 10 new tests for confirm/reject payment
- `frontend/tests/order-creation.spec.ts` — 4 new E2E tests

### References

- [Source: _bmad-output/planning-artifacts/epics.md#Epic-2, Story 2.5 — ACs]
- [Source: _bmad-output/planning-artifacts/architecture.md — Order model, admin patterns, audit logging]
- [Source: backend/app/routers/admin.py:115-161 — assign_booster endpoint pattern (admin endpoint with audit)]
- [Source: backend/app/routers/admin.py:164-261 — record_transaction endpoint (existing payment recording flow)]
- [Source: backend/app/routers/orders.py:501-529 — submit_payment endpoint (Story 2.4, to modify)]
- [Source: backend/app/routers/orders.py:104-156 — Bot webhook notification patterns]
- [Source: backend/app/models/order.py:19-26 — OrderStatus enum (PENDING → CONFIRMED transition)]
- [Source: backend/app/models/order.py:83-217 — Order model (payment_submitted_at at line 158)]
- [Source: backend/app/models/audit.py:13-64 — AuditAction enum + AuditLog model]
- [Source: backend/app/schemas/order.py:102-129 — OrderResponse schema]
- [Source: frontend/src/pages/admin/OrderDetail.tsx — Admin order detail with existing Confirm Payment flow]
- [Source: frontend/src/pages/OrderLookup.tsx — Customer order lookup with payment submission states]
- [Source: frontend/src/components/admin/shared — ConfirmAction, useToast components]
- [Source: _bmad-output/implementation-artifacts/2-4-submit-gold-payment-with-verification.md — Previous story file]

### Previous Story Intelligence (Story 2.4 Learnings)

**Patterns established in Story 2.4 that MUST be maintained:**
- `payment_submitted_at` column at `Order` model line 158 — nullable DateTime
- Submit-payment endpoint uses `_utc_now_naive()` for timestamp
- OrderResponse includes `payment_submitted_at: datetime | None = None`
- OrderLookup has 3-state payment panel (not-submitted, submitted-awaiting, confirmed)
- Admin OrderDetail shows `payment_submitted_at` in blue DetailRow when present
- Inline error display on public pages (ToastProvider only wraps AdminLayout)
- Confirmation dialogs use inline `useState` toggle pattern (OrderLookup) or `ConfirmAction` component (admin)

**Anti-patterns from Story 2.4 code review to AVOID:**
- Wrong route in links (OrderModal had `/orders` instead of `/lookup`)
- Stale state not reset when switching orders (must reset rejection/payment state on new order lookup)
- Empty File List section in story completion

**Key insight from Story 2.4:** The `submit_payment` endpoint currently sets `payment_submitted_at` but does NOT clear `payment_rejection_reason` (because that field doesn't exist yet). When adding the rejection field in Story 2.5, ALSO update `submit_payment` to clear `order.payment_rejection_reason = None` on resubmission.

### Git Intelligence

**Recent commits:**
- `6e583c1` feat: implement story 2.4 — submit gold payment with verification with code review fixes
- `498dacf` feat: implement story 2.3 — generate payment verification codes with code review fixes
- `532322d` feat: implement story 2.2 — save character profiles for reuse with code review fixes
- `906654a` feat: implement story 2.1 — create order with character details with code review fixes

**Commit convention:** `feat: implement story X.Y — short description with code review fixes`

**Key insight:** Story 2.4 is the immediate predecessor. It added `payment_submitted_at`, the customer-facing submit flow, and admin visibility of the submission timestamp. Story 2.5 builds directly on this by adding the admin action (confirm/reject) that was explicitly deferred from Story 2.4 ("Admin confirmation handles the PENDING → CONFIRMED transition" — Story 2.4 dev notes).

## Dev Agent Record

### Agent Model Used
Claude Opus 4.6

### Debug Log References
None — clean implementation, no debugging required.

### Completion Notes List
- All 9 tasks complete (backend model, migration, schemas, endpoints, frontend API, UI, tests)
- TypeScript compiles clean (npx tsc --noEmit)
- Python AST check passes for all modified backend files
- 10 backend tests + 4 frontend E2E tests added
- `submit_payment` endpoint updated to clear `payment_rejection_reason` on resubmission
- ConfirmAction uses variant="warning" (component does not support "success")
- Both admin flows coexist: manual Record Payment (no submission) and streamlined Confirm/Reject (with submission)

### Code Review Fixes Applied
- **[HIGH] Fixed MissingGreenlet bug**: In both `confirm_order_payment` and `reject_order_payment`, relationship values (`order.customer.discord_id`, `order.service.name`) were accessed after `db.commit()`. After commit, SQLAlchemy expires ORM instances and accessing relationships in async context raises MissingGreenlet. Fixed by capturing values into local variables before commit.
- **[MEDIUM] Added missing test**: `test_submit_payment_clears_rejection_reason` added to `TestPaymentSubmission` class verifying that `payment_rejection_reason` is cleared when customer resubmits payment after rejection.
- **[LOW] Fixed reject form state leak**: "Reject Payment" header button now resets `rejectReason` state when toggling form closed.
- **[LOW] Fixed formatting**: Removed excessive whitespace in OrderDetail.tsx Record Payment form section.

### File List
- `backend/app/models/order.py` — Added `payment_rejection_reason` column
- `backend/app/models/audit.py` — Added `PAYMENT_CONFIRMED` and `PAYMENT_REJECTED` to AuditAction
- `backend/app/schemas/order.py` — Added `payment_rejection_reason` to OrderResponse + new `RejectPaymentRequest` schema
- `backend/app/routers/admin.py` — Added confirm-payment and reject-payment endpoints + bot webhook helpers; fixed MissingGreenlet (review)
- `backend/app/routers/orders.py` — Clear `payment_rejection_reason` in submit-payment endpoint on resubmission
- `backend/alembic/versions/015_order_payment_rejection_reason.py` — New migration
- `frontend/src/services/api/orders.ts` — Added `payment_rejection_reason` to Order interface
- `frontend/src/services/api/admin.ts` — Added `confirmPayment()` and `rejectPayment()` methods
- `frontend/src/pages/admin/OrderDetail.tsx` — Payment submission info panel, confirm/reject actions, rejection reason display; fixed form state + formatting (review)
- `frontend/src/pages/OrderLookup.tsx` — Rejection reason banner with resubmission flow
- `backend/tests/test_orders.py` — 10 new tests (TestAdminConfirmPayment class) + 1 test (review: rejection clearing)
- `frontend/tests/admin-payment-confirm.spec.ts` — 4 new E2E tests
