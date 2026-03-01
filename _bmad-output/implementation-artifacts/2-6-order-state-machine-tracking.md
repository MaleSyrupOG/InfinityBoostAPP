# Story 2.6: Order State Machine Tracking

Status: done

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a system,
I want to track orders through a defined state machine with validated transitions, recorded history, and visual progress,
So that all parties have clear visibility into order progress and invalid state transitions are prevented.

## Acceptance Criteria

1. **Given** an order exists in the system **When** a state transition is triggered **Then** the system validates the transition against the allowed state machine transitions **And** invalid transitions are rejected with an error.

2. **Given** an order transitions between states **When** the transition occurs **Then** a timestamp is recorded for the transition **And** the actor (customer, booster, admin, system) is recorded **And** the previous state is preserved in the order history.

3. **Given** an order is in any state **When** a user views the order **Then** the current state is displayed with a visual progress indicator showing all stages **And** completed stages show their timestamps.

4. **Given** the defined state machine **When** any state transition is attempted **Then** only forward transitions along the defined path are allowed (no backward transitions except admin override).

## Tasks / Subtasks

- [x] Task 1: Backend — Create OrderTransitionHistory model + enums + migration 016 (AC: #2)
  - [x]1.1: Add `ActorType` enum to `backend/app/models/order.py` (values: `customer`, `booster`, `admin`, `system`)
  - [x]1.2: Add `TransitionType` enum to `backend/app/models/order.py` (values: `status`, `step`)
  - [x]1.3: Create `OrderTransitionHistory` model class in `backend/app/models/order.py`
  - [x]1.4: Add `transition_history` relationship to `Order` model
  - [x]1.5: Create Alembic migration `016_transition_history.py` (revision ID: `016_transition_history`, down_revision: `015_payment_reject_reason`)

- [x] Task 2: Backend — Create OrderStateMachine service (AC: #1, #4)
  - [x]2.1: Create `backend/app/services/state_machine.py`
  - [x]2.2: Define `ALLOWED_STATUS_TRANSITIONS` mapping
  - [x]2.3: Define `ALLOWED_STEP_TRANSITIONS` mapping
  - [x]2.4: Implement `validate_status_transition(from_status, to_status, is_override=False)` — raises HTTPException(400) on invalid
  - [x]2.5: Implement `execute_status_transition(db, order, new_status, actor_type, actor_id, reason=None, is_override=False)` — validates + records history + updates order + returns order
  - [x]2.6: Implement `execute_step_transition(db, order, new_step, actor_type, actor_id)` — validates + records history + updates order
  - [x]2.7: Implement `record_transition(db, order_id, transition_type, from_value, to_value, actor_type, actor_id, reason, is_override)` — creates OrderTransitionHistory record
  - [x]2.8: Implement `get_transition_history(db, order_id)` — returns ordered history list

- [x] Task 3: Backend — Integrate state machine into admin endpoints (AC: #1, #2)
  - [x]3.1: `confirm_order_payment` (admin.py:920) — call `execute_status_transition(PENDING→CONFIRMED, actor_type=ADMIN)` instead of manual `order.status = OrderStatus.CONFIRMED`
  - [x]3.2: `assign_booster` (admin.py:117) — call `execute_status_transition(CONFIRMED→IN_PROGRESS, actor_type=ADMIN)` for single-booster
  - [x]3.3: `approve_assembly` (admin.py:797) — call `execute_status_transition` for assembly approval
  - [x]3.4: Add `POST /admin/orders/{order_id}/override-status` endpoint with mandatory `reason` field
  - [x]3.5: Create `OverrideStatusRequest` schema in `backend/app/schemas/order.py`

- [x] Task 4: Backend — Integrate state machine into order endpoints (AC: #1, #2)
  - [x]4.1: `create_order` (orders.py:300) — record initial PENDING transition with `actor_type=CUSTOMER`
  - [x]4.2: `update_order` (orders.py:534) — use `execute_status_transition` for status changes
  - [x]4.3: `complete_order` (orders.py:634) — use `execute_status_transition(IN_PROGRESS→COMPLETED, actor_type=BOOSTER)`
  - [x]4.4: `start_roll` (orders.py:765) — use `execute_status_transition(CONFIRMED→ROLLING, actor_type=ADMIN)`
  - [x]4.5: `end_roll` (orders.py:926) — use `execute_status_transition` for resulting transition
  - [x]4.6: `update_tracking` (customer_experience.py:386) — use `execute_step_transition` for current_step changes

- [x] Task 5: Backend — Add history and override API endpoints (AC: #2, #4)
  - [x]5.1: Add `GET /orders/{order_id}/history` endpoint in `backend/app/routers/orders.py`
  - [x]5.2: Create `OrderTransitionHistoryResponse` schema in `backend/app/schemas/order.py`
  - [x]5.3: Auth: customer (own orders), booster (assigned orders), admin (all orders)
  - [x]5.4: Return list ordered by `created_at` ascending
  - [x]5.5: Add `OVERRIDE_STATUS` to `AuditAction` enum in `backend/app/models/audit.py`

- [x] Task 6: Frontend — Add TypeScript types and API methods (AC: #3)
  - [x]6.1: Add `TransitionType`, `ActorType`, `OrderTransitionHistory` types to `frontend/src/services/api/orders.ts`
  - [x]6.2: Add `getOrderHistory(orderId: string): Promise<OrderTransitionHistory[]>` to orders API
  - [x]6.3: Add `overrideOrderStatus(orderId: string, status: string, reason: string)` to admin API in `frontend/src/services/api/admin.ts`
  - [x]6.4: Export new types and methods through barrel at `frontend/src/services/api.ts`

- [x] Task 7: Frontend — Create OrderProgressTracker component (AC: #3)
  - [x]7.1: Create `frontend/src/components/shared/OrderProgressTracker.tsx`
  - [x]7.2: Show combined progress stages (see Dev Notes for stage mapping)
  - [x]7.3: Each completed stage shows timestamp from transition history
  - [x]7.4: Current stage highlighted with accent color (wow-gold)
  - [x]7.5: Cancelled/terminal state shown with distinct red styling
  - [x]7.6: Responsive: horizontal on desktop (md+), vertical/compact on mobile

- [x] Task 8: Frontend — Integrate progress tracker and add admin override UI (AC: #3, #4)
  - [x]8.1: Replace basic timeline in `OrderDetail.tsx` (lines 38-84) with `OrderProgressTracker`
  - [x]8.2: Add `OrderProgressTracker` to `OrderLookup.tsx` for customer view
  - [x]8.3: Use `useQuery(['order-history', orderId], ...)` to fetch transition history
  - [x]8.4: Add "Override Status" button in OrderDetail for admin (below progress tracker)
  - [x]8.5: Override UI: status dropdown (all OrderStatus values) + required reason textarea + ConfirmAction dialog
  - [x]8.6: Wire override to `adminApi.overrideOrderStatus()` mutation with `onSuccess` invalidation

- [x] Task 9: Backend tests (AC: #1, #2, #3, #4)
  - [x]9.1: `test_valid_status_transition` — PENDING→CONFIRMED via confirm-payment creates history record
  - [x]9.2: `test_invalid_status_transition` — Direct PENDING→COMPLETED returns 400
  - [x]9.3: `test_backward_transition_rejected` — CONFIRMED→PENDING returns 400
  - [x]9.4: `test_admin_override_allows_backward` — Admin can force CONFIRMED→PENDING with reason
  - [x]9.5: `test_admin_override_requires_reason` — Override without reason returns 422
  - [x]9.6: `test_history_endpoint_returns_chain` — Returns complete ordered transition chain
  - [x]9.7: `test_history_records_actor_type` — Customer, booster, admin actors recorded correctly
  - [x]9.8: `test_step_transition_validation` — Invalid step transition (e.g., WAITING→FINAL_STAGE) rejected
  - [x]9.9: `test_step_transition_recorded` — Step changes create history records with transition_type='step'
  - [x]9.10: `test_existing_endpoints_still_work` — confirm-payment, assign-booster, complete still function correctly

- [x] Task 10: Frontend E2E tests (AC: #3, #4)
  - [x]10.1: `progress tracker shows stages with timestamps` — OrderDetail progress tracker renders completed stages
  - [x]10.2: `admin override changes order status` — Admin selects new status, enters reason, confirms override
  - [x]10.3: `customer sees progress stages on order lookup` — OrderLookup shows progress tracker with stage info

## Dev Notes

### Architecture Patterns & Constraints

**Backend patterns to follow:**
- Admin router: `backend/app/routers/admin.py` — all admin-only endpoints use `Depends(get_admin_user)`
- Auth: `get_admin_user`, `get_booster_or_admin`, `get_current_user` dependency injection
- All datetimes: naive UTC via `_utc_now_naive()` — asyncpg rejects tz-aware datetimes
- Audit logging pattern: Create `AuditLog` in same transaction via `log_order_event()` from `backend/app/services/audit_service.py`
- Response model: `OrderResponse.model_validate(order)` with `ConfigDict(from_attributes=True)`
- Enum convention: Python lowercase values, production DB UPPERCASE
- Enum columns: `Enum(MyEnum, name="myenum", create_type=False)` when enum created in migration
- `selectinload()` for relationships in async — never lazy loading
- `await db.flush()` before `db.refresh()` when reading back in-flight changes
- Save IDs to local vars before `session.expire_all()` or `db.commit()` — prevents MissingGreenlet

**Frontend patterns to follow:**
- TanStack React Query for ALL server state: `useQuery`, `useMutation`
- Admin mutations: `useMutation` with `onSuccess` → `invalidateAll()` + `addToast()`
- Confirmation dialogs: Use `ConfirmAction` component (imported in OrderDetail.tsx)
- Tailwind only — no CSS modules, styled-components, or inline styles
- Custom theme tokens: `wow-gold`, `wow-bg`, `wow-card`, `midnight-*`
- Import from barrel `services/api.ts`, never from subdirectories directly
- Props as `interface FooProps`, not inline types

### Critical Discrepancy: Epics vs Actual Architecture

The epics define the state machine as: `PENDING -> CONFIRMED -> ASSIGNED -> PREPARING -> IN_PROGRESS -> FINAL_STAGE -> COMPLETED`

The **actual** architecture uses two separate enums:

**OrderStatus** (high-level order lifecycle):
```
PENDING → CONFIRMED → ROLLING → IN_PROGRESS → COMPLETED / CANCELLED
```

**BoostStep** (granular progress within IN_PROGRESS):
```
WAITING → PREPARING → IN_PROGRESS → FINAL_STAGE → WRAPPING_UP → WAITING_COMPLETION → COMPLETED
```

The visual progress indicator must **combine** both into a unified view that maps to the epics' intent:

| Progress Stage | Maps To | Data Source |
|---|---|---|
| Pending Payment | `OrderStatus.PENDING` | `status == 'pending'` |
| Payment Confirmed | `OrderStatus.CONFIRMED` | `status == 'confirmed'` |
| Finding Booster | `OrderStatus.ROLLING` | `status == 'rolling'` (skip if direct-assign) |
| Booster Assigned | `OrderStatus.IN_PROGRESS` + `BoostStep.WAITING` | `status == 'in_progress'` |
| Preparing | `BoostStep.PREPARING` | `current_step == 'preparing'` |
| In Progress | `BoostStep.IN_PROGRESS` | `current_step == 'in_progress'` |
| Final Stage | `BoostStep.FINAL_STAGE` | `current_step == 'final_stage'` |
| Wrapping Up | `BoostStep.WRAPPING_UP` | `current_step == 'wrapping_up'` |
| Completed | `OrderStatus.COMPLETED` | `status == 'completed'` |

### Allowed State Machine Transitions

**OrderStatus — forward-only (except admin override):**
```python
ALLOWED_STATUS_TRANSITIONS: dict[OrderStatus, list[OrderStatus]] = {
    OrderStatus.PENDING: [OrderStatus.CONFIRMED, OrderStatus.CANCELLED],
    OrderStatus.CONFIRMED: [OrderStatus.ROLLING, OrderStatus.IN_PROGRESS, OrderStatus.CANCELLED],
    OrderStatus.ROLLING: [OrderStatus.CONFIRMED, OrderStatus.IN_PROGRESS],
    OrderStatus.IN_PROGRESS: [OrderStatus.COMPLETED, OrderStatus.CANCELLED],
    OrderStatus.COMPLETED: [],   # Terminal
    OrderStatus.CANCELLED: [],   # Terminal
}
```

Notes on transitions:
- `ROLLING → CONFIRMED` is valid: happens when roll ends with no participants, or multi-booster assembly restarts
- `CONFIRMED → IN_PROGRESS` is valid: direct booster assignment (single-booster orders) or assembly approval
- `CONFIRMED → ROLLING` is valid: admin starts roll for booster selection
- Admin override bypasses all transition validation with mandatory reason

**BoostStep — strictly linear forward-only:**
```python
ALLOWED_STEP_TRANSITIONS: dict[BoostStep | None, list[BoostStep]] = {
    None: [BoostStep.WAITING],
    BoostStep.WAITING: [BoostStep.PREPARING],
    BoostStep.PREPARING: [BoostStep.IN_PROGRESS],
    BoostStep.IN_PROGRESS: [BoostStep.FINAL_STAGE],
    BoostStep.FINAL_STAGE: [BoostStep.WRAPPING_UP],
    BoostStep.WRAPPING_UP: [BoostStep.WAITING_COMPLETION],
    BoostStep.WAITING_COMPLETION: [BoostStep.COMPLETED],
    BoostStep.COMPLETED: [],  # Terminal
}
```

### Existing Code to Reuse (DO NOT Reinvent)

| What | Where | Usage |
|------|-------|-------|
| `_utc_now_naive()` | `backend/app/models/order.py:10-16` | Naive UTC timestamps |
| `OrderStatus` enum | `backend/app/models/order.py:19-26` | Status enum (DO NOT modify values) |
| `BoostStep` enum | `backend/app/models/order.py:40-48` | Step enum (DO NOT modify values) |
| `AuditLog` + `AuditAction` | `backend/app/models/audit.py` | Audit logging for override actions |
| `log_order_event()` | `backend/app/services/audit_service.py:132-150` | Specialized order event logging |
| `OrderResponse` schema | `backend/app/schemas/order.py:119+` | Response model — do NOT add history to this |
| `ConfirmAction` component | `frontend/src/components/admin/shared` | Confirmation dialogs for override |
| `useToast` | `frontend/src/components/admin/shared` | Toast notifications |
| `formatDate` | `frontend/src/utils/admin.ts` | Display formatting for timestamps |
| `invalidateAll()` | `frontend/src/pages/admin/OrderDetail.tsx` | Cross-page cache invalidation |
| `get_admin_user` | `backend/app/services/auth.py` | Admin auth dependency |
| `get_booster_or_admin` | `backend/app/services/auth.py` | Booster/admin auth dependency |
| `get_current_user` | `backend/app/services/auth.py` | General auth dependency |
| Existing timeline component | `frontend/src/pages/admin/OrderDetail.tsx:38-84` | **Replace** with OrderProgressTracker |

### New Model Specification: OrderTransitionHistory

```python
class ActorType(str, enum.Enum):
    CUSTOMER = "customer"
    BOOSTER = "booster"
    ADMIN = "admin"
    SYSTEM = "system"

class TransitionType(str, enum.Enum):
    STATUS = "status"   # OrderStatus change
    STEP = "step"       # BoostStep change

class OrderTransitionHistory(Base):
    __tablename__ = "order_transition_history"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    order_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("orders.id", ondelete="CASCADE"), index=True)
    transition_type: Mapped[TransitionType] = mapped_column(
        Enum(TransitionType, name="transitiontype", create_type=False)
    )
    from_value: Mapped[str | None] = mapped_column(String(50), nullable=True)   # Null for initial creation
    to_value: Mapped[str] = mapped_column(String(50))
    actor_type: Mapped[ActorType] = mapped_column(
        Enum(ActorType, name="actortype", create_type=False)
    )
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True  # Null for system actions
    )
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)   # Required for overrides
    is_override: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utc_now_naive, index=True)

    # Relationships
    order: Mapped["Order"] = relationship("Order", back_populates="transition_history")
    actor: Mapped["User | None"] = relationship("User", foreign_keys=[actor_id])
```

### New Endpoint Specifications

**GET /orders/{order_id}/history**

```python
@router.get("/{order_id}/history", response_model=list[OrderTransitionHistoryResponse])
async def get_order_history(
    order_id: UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Return the complete transition history for an order.

    Auth: Customer can view own orders, booster can view assigned orders, admin can view all.
    Returns transitions ordered by created_at ascending.
    """
```

**POST /admin/orders/{order_id}/override-status**

```python
@router.post("/orders/{order_id}/override-status", response_model=OrderResponse)
async def override_order_status(
    order_id: UUID,
    data: OverrideStatusRequest,
    request: Request,
    admin: User = Depends(get_admin_user),
    db: AsyncSession = Depends(get_db),
):
    """Admin override: force any status transition with mandatory reason.

    - Bypasses normal transition validation
    - Records override in transition history with is_override=True
    - Creates audit log entry with OVERRIDE_STATUS action
    - Cannot set to same status (no-op prevention)
    """
```

### Schema Specifications

**OrderTransitionHistoryResponse:**
```python
class OrderTransitionHistoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    order_id: UUID
    transition_type: TransitionType
    from_value: str | None = None
    to_value: str
    actor_type: ActorType
    actor_id: UUID | None = None
    actor_display_name: str | None = None   # Computed from actor relationship
    reason: str | None = None
    is_override: bool = False
    created_at: datetime
```

**OverrideStatusRequest:**
```python
class OverrideStatusRequest(BaseModel):
    model_config = ConfigDict(strict=True)

    status: OrderStatus
    reason: str

    @field_validator('reason')
    @classmethod
    def validate_reason(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Override reason is required")
        if len(v) > 500:
            raise ValueError("Override reason must be 500 characters or fewer")
        return v
```

### Migration Strategy (016_transition_history.py)

```python
revision = "016_transition_history"
down_revision = "015_payment_reject_reason"

def upgrade():
    # Create enum types
    op.execute("CREATE TYPE actortype AS ENUM ('customer', 'booster', 'admin', 'system')")
    op.execute("CREATE TYPE transitiontype AS ENUM ('status', 'step')")

    # Create table
    op.create_table(
        'order_transition_history',
        sa.Column('id', postgresql.UUID(as_uuid=True), primary_key=True, server_default=sa.text('gen_random_uuid()')),
        sa.Column('order_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('orders.id', ondelete='CASCADE'), nullable=False, index=True),
        sa.Column('transition_type', sa.Enum('status', 'step', name='transitiontype', create_type=False), nullable=False),
        sa.Column('from_value', sa.String(50), nullable=True),
        sa.Column('to_value', sa.String(50), nullable=False),
        sa.Column('actor_type', sa.Enum('customer', 'booster', 'admin', 'system', name='actortype', create_type=False), nullable=False),
        sa.Column('actor_id', postgresql.UUID(as_uuid=True), sa.ForeignKey('users.id'), nullable=True),
        sa.Column('reason', sa.Text(), nullable=True),
        sa.Column('is_override', sa.Boolean(), server_default=sa.text('false'), nullable=False),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('now()'), nullable=False, index=True),
    )

    # Add AuditAction enum value
    op.execute("ALTER TYPE auditaction ADD VALUE IF NOT EXISTS 'override_status'")

def downgrade():
    op.drop_table('order_transition_history')
    op.execute("DROP TYPE IF EXISTS transitiontype")
    op.execute("DROP TYPE IF EXISTS actortype")
    # Note: Cannot remove enum values from PostgreSQL enums
```

### State Machine Integration Strategy

The state machine service is **additive** — it wraps existing transitions, not replaces them. Integration pattern:

```python
# BEFORE (current code in confirm_order_payment):
order.status = OrderStatus.CONFIRMED
order.gold_paid = order.total_gold

# AFTER (with state machine):
from app.services.state_machine import execute_status_transition
await execute_status_transition(
    db=db,
    order=order,
    new_status=OrderStatus.CONFIRMED,
    actor_type=ActorType.ADMIN,
    actor_id=admin.id,
)
order.gold_paid = order.total_gold
```

The `execute_status_transition` function:
1. Validates the transition (raises 400 if invalid)
2. Records the transition in OrderTransitionHistory
3. Sets `order.status = new_status`
4. Updates `started_at` (when transitioning to IN_PROGRESS) or `completed_at` (when transitioning to COMPLETED) — **reuse** existing timestamp logic, do not duplicate

**Critical: Do not move business logic into the state machine.** The state machine handles ONLY:
- Transition validation
- History recording
- Status field update
- Timestamp updates (`started_at`, `completed_at`)

All other business logic (gold_paid, OrderBooster cascades, bot webhooks, affiliate commissions, etc.) remains in the endpoint handlers.

### BoostStep Integration in customer_experience.py

Current code at `customer_experience.py:398`:
```python
order.current_step = BoostStep(data.step)
order.step_updated_at = datetime.now(timezone.utc).replace(tzinfo=None)
```

Replace with:
```python
from app.services.state_machine import execute_step_transition
await execute_step_transition(
    db=db,
    order=order,
    new_step=BoostStep(data.step),
    actor_type=ActorType.BOOSTER,
    actor_id=user.id,
)
```

The `execute_step_transition` function:
1. Validates step transition against `ALLOWED_STEP_TRANSITIONS`
2. Records transition in OrderTransitionHistory with `transition_type='step'`
3. Sets `order.current_step = new_step`
4. Sets `order.step_updated_at = _utc_now_naive()`
5. If step is `in_progress` and `started_at` not set → sets `started_at` (preserve existing logic from line 402-403)

Also integrate into `bot.py:811` — the bot webhook handler for step updates uses the same pattern.

### Frontend OrderProgressTracker Component

The component receives:
- `order`: The order object (has `status`, `current_step`)
- `history`: The transition history array (from `GET /orders/{id}/history`)
- `compact?`: Boolean for compact mode (customer view vs admin view)

**Stage rendering logic:**

```typescript
interface ProgressStage {
  key: string;
  label: string;
  isCompleted: boolean;
  isCurrent: boolean;
  timestamp: string | null;  // ISO datetime from history
}

const STAGES: { key: string; label: string; matchStatus?: string; matchStep?: string }[] = [
  { key: 'pending', label: 'Pending Payment', matchStatus: 'pending' },
  { key: 'confirmed', label: 'Payment Confirmed', matchStatus: 'confirmed' },
  { key: 'rolling', label: 'Finding Booster', matchStatus: 'rolling' },
  { key: 'assigned', label: 'Booster Assigned', matchStep: 'waiting' },
  { key: 'preparing', label: 'Preparing', matchStep: 'preparing' },
  { key: 'active', label: 'In Progress', matchStep: 'in_progress' },
  { key: 'final', label: 'Final Stage', matchStep: 'final_stage' },
  { key: 'wrapping', label: 'Wrapping Up', matchStep: 'wrapping_up' },
  { key: 'completed', label: 'Completed', matchStatus: 'completed' },
];
```

Filtering: Skip 'rolling' stage if order never went through rolling (no `status→rolling` transition in history). This keeps the tracker relevant for directly-assigned orders.

Timestamp extraction: For each stage, find the matching transition in history:
- Status-based stages: Find `transition_type='status'` where `to_value` matches
- Step-based stages: Find `transition_type='step'` where `to_value` matches

### Admin Override UI in OrderDetail

Show "Override Status" button only when:
- User is admin
- Order is NOT in a terminal state (not COMPLETED, not CANCELLED)
- OR force-show for admins (they may need to un-cancel or un-complete in exceptional cases)

Override form:
- Status dropdown: All OrderStatus values except current status
- Reason textarea: Required, max 500 chars, `aria-label="Override reason"`, `aria-required="true"`
- ConfirmAction dialog: "Force change order {order_number} status from {current} to {new}? This action is recorded in the audit log."

### Accessibility Requirements (WCAG 2.1 AA)

- Progress tracker: `role="list"` with `role="listitem"` per stage, `aria-current="step"` on current stage
- Stage timestamps: Use `<time datetime="...">` for screen reader support
- Override form: `aria-label`, `aria-required` on all inputs, keyboard-navigable
- Status change feedback: Toast notifications (already accessible in admin layout)

### Frontend TypeScript Types

Add to `frontend/src/services/api/orders.ts`:

```typescript
type TransitionType = 'status' | 'step';
type ActorType = 'customer' | 'booster' | 'admin' | 'system';

interface OrderTransitionHistory {
  id: string;
  order_id: string;
  transition_type: TransitionType;
  from_value: string | null;
  to_value: string;
  actor_type: ActorType;
  actor_id: string | null;
  actor_display_name: string | null;
  reason: string | null;
  is_override: boolean;
  created_at: string;
}
```

### Project Structure Notes

**New files:**
- `backend/app/services/state_machine.py` — OrderStateMachine service (validation + execution + history)
- `backend/alembic/versions/016_transition_history.py` — Migration for history table + new enums
- `frontend/src/components/shared/OrderProgressTracker.tsx` — Visual progress tracker component

**Modified files:**
- `backend/app/models/order.py` — Add `ActorType`, `TransitionType` enums + `OrderTransitionHistory` model + `transition_history` relationship on Order
- `backend/app/models/audit.py` — Add `OVERRIDE_STATUS` to `AuditAction` enum
- `backend/app/schemas/order.py` — Add `OrderTransitionHistoryResponse`, `OverrideStatusRequest` schemas
- `backend/app/routers/admin.py` — Integrate state machine into `confirm_order_payment`, `assign_booster`, `approve_assembly` + add `override-status` endpoint
- `backend/app/routers/orders.py` — Integrate state machine into `create_order`, `update_order`, `complete_order`, `start_roll`, `end_roll` + add `history` endpoint
- `backend/app/routers/customer_experience.py` — Integrate state machine into `update_tracking` for step changes
- `backend/app/routers/bot.py` — Integrate state machine into bot webhook step update handler (~line 811)
- `frontend/src/services/api/orders.ts` — Add `OrderTransitionHistory` type + `getOrderHistory()` method
- `frontend/src/services/api/admin.ts` — Add `overrideOrderStatus()` method
- `frontend/src/services/api.ts` — Export new types and methods
- `frontend/src/pages/admin/OrderDetail.tsx` — Replace timeline with OrderProgressTracker + add override UI
- `frontend/src/pages/OrderLookup.tsx` — Add OrderProgressTracker component
- `backend/tests/test_orders.py` — 10 new tests for state machine + history + override
- `frontend/tests/order-progress.spec.ts` — 3 new E2E tests

### References

- [Source: _bmad-output/planning-artifacts/epics.md#Story-2.6, lines 883-910 — Story definition and ACs]
- [Source: backend/app/models/order.py:19-48 — OrderStatus and BoostStep enums (current state machine definitions)]
- [Source: backend/app/models/order.py:83-218 — Order model with status tracking fields]
- [Source: backend/app/models/audit.py:13-65 — AuditAction enum + AuditLog model]
- [Source: backend/app/services/audit_service.py:132-150 — log_order_event() specialized helper]
- [Source: backend/app/routers/admin.py:920-996 — confirm_order_payment (PENDING→CONFIRMED transition)]
- [Source: backend/app/routers/admin.py:117-162 — assign_booster (CONFIRMED→IN_PROGRESS transition)]
- [Source: backend/app/routers/admin.py:797-832 — approve_assembly (assembly→IN_PROGRESS transition)]
- [Source: backend/app/routers/orders.py:300-496 — create_order (initial PENDING state)]
- [Source: backend/app/routers/orders.py:534-630 — update_order with ad-hoc status changes]
- [Source: backend/app/routers/orders.py:634-720 — complete_order with cascade logic]
- [Source: backend/app/routers/orders.py:765-810 — start_roll (CONFIRMED→ROLLING)]
- [Source: backend/app/routers/orders.py:926-1050 — end_roll (ROLLING→IN_PROGRESS or ROLLING→CONFIRMED)]
- [Source: backend/app/routers/customer_experience.py:386-455 — update_tracking (BoostStep changes, no validation)]
- [Source: backend/app/routers/bot.py:811 — Bot webhook step update (no validation)]
- [Source: backend/app/schemas/order.py:64-72 — OrderUpdate schema (status field)]
- [Source: backend/app/schemas/order.py:74-88 — RejectPaymentRequest (reason validation pattern to reuse)]
- [Source: frontend/src/pages/admin/OrderDetail.tsx:38-84 — Existing basic timeline (to be replaced)]
- [Source: frontend/src/pages/OrderLookup.tsx:14-21 — statusConfig mapping for customer display]
- [Source: frontend/src/components/admin/shared — ConfirmAction, useToast components]
- [Source: _bmad-output/planning-artifacts/architecture.md — Dual-write pattern, atomic transactions]
- [Source: _bmad-output/project-context.md — Full project rules and anti-patterns]

### Previous Story Intelligence (Story 2.5 Learnings)

**Patterns established in Story 2.5 that MUST be maintained:**
- Admin confirm/reject payment endpoints follow `Depends(get_admin_user)` + `BackgroundTasks` pattern
- Bot webhook fire-and-forget pattern via `background_tasks.add_task()`
- `ConfirmAction` component supports `variant="warning"` (not "success")
- Both admin flows coexist: manual Record Payment and streamlined Confirm/Reject

**Anti-patterns from Story 2.5 code review to AVOID:**
- **MissingGreenlet bug**: Accessing relationship fields after `db.commit()`. Always save relationship values to local vars BEFORE commit.
- **State leak**: Reset form state (e.g., override reason) when toggling forms closed.
- **Empty File List section**: Ensure File List in Dev Agent Record is populated on completion.

**Key insight from Story 2.5:** The `confirm_order_payment` endpoint at admin.py:920 does `order.status = OrderStatus.CONFIRMED` directly. Story 2.6 replaces this with `execute_status_transition()` which validates and records the transition. The business logic around that transition (gold_paid, audit log, bot webhook) stays in the endpoint.

### Git Intelligence

**Recent commits:**
- `9730915` fix: resolve modal scroll issues caused by Lenis smooth scroll library
- `b3fb154` fix: modal scroll not working — flexbox min-height and scroll locking
- `61abb8c` fix: shorten alembic revision ID to fit varchar(32) column
- `e56b96e` feat: implement story 2.5 — admin confirm payment and advance status with code review fixes
- `6e583c1` feat: implement story 2.4 — submit gold payment with verification with code review fixes

**Commit convention:** `feat: implement story X.Y — short description with code review fixes`

**Key insight from alembic fix (61abb8c):** Revision IDs in `alembic_version.version_num` are `varchar(32)`. The new migration must use a revision ID of 32 chars or fewer. Use `016_transition_history` (21 chars).

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

- Edit tool ambiguity: `return response` appeared twice in admin.py; used more unique context string to resolve
- `OrderResponse` schema missing `current_step` field; added `BoostStep` import and `current_step` field to schema
- Frontend `Order` type cast `(order as Record<string, unknown>).current_step` failed TS check; added `current_step` to Order interface instead

### Completion Notes List

- All 10 tasks completed across backend and frontend
- State machine is additive (wraps existing transitions without moving business logic)
- `BoostStep` integration in customer_experience.py and bot.py uses `execute_step_transition`
- Admin override bypasses validation with `is_override=True` flag
- `OrderProgressTracker` component supports compact (admin detail) and full (customer lookup) modes
- `current_step` added to `OrderResponse` schema and frontend `Order` type for proper progress tracking
- 13 backend tests (state_machine.py) covering validation, history, override, steps, and API endpoints
- 5 frontend E2E tests (order-progress-tracker.spec.ts) covering admin progress display, override flow, customer view, and cancelled state

### File List

**New files:**
- `backend/app/services/state_machine.py` — State machine service (validation, execution, history)
- `backend/alembic/versions/016_transition_history.py` — Migration for history table + new enums
- `frontend/src/components/OrderProgressTracker.tsx` — Visual progress tracker component
- `backend/tests/test_state_machine.py` — 13 backend integration tests
- `frontend/tests/order-progress-tracker.spec.ts` — 5 frontend E2E tests

**Modified files:**
- `backend/app/models/order.py` — Added `ActorType`, `TransitionType` enums, `OrderTransitionHistory` model, `transition_history` relationship
- `backend/app/models/audit.py` — Added `OVERRIDE_STATUS` to `AuditAction` enum
- `backend/app/schemas/order.py` — Added `OverrideStatusRequest`, `OrderTransitionHistoryResponse` schemas, `current_step` to `OrderResponse`
- `backend/app/routers/admin.py` — Integrated state machine into confirm_payment, assign_booster, approve_assembly; added override-status endpoint
- `backend/app/routers/orders.py` — Integrated state machine into create_order, update_order, complete_order, start_roll, end_roll; added history endpoint
- `backend/app/routers/customer_experience.py` — Integrated `execute_step_transition` for step changes
- `backend/app/routers/bot.py` — Integrated `execute_step_transition` for bot webhook step updates
- `frontend/src/services/api/orders.ts` — Added `TransitionType`, `ActorType`, `OrderTransitionHistory` types, `getHistory` method, `current_step` to `Order`
- `frontend/src/services/api/admin.ts` — Added `overrideOrderStatus` method
- `frontend/src/services/api.ts` — Updated barrel exports for new types
- `frontend/src/pages/admin/OrderDetail.tsx` — Replaced timeline with `OrderProgressTracker`, added override status form and mutation
- `frontend/src/pages/OrderLookup.tsx` — Replaced progress bar with `OrderProgressTracker`
