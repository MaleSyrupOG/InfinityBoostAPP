# Story 4.5: Real-Time Group Composition Status

Status: done
Created: 2026-03-03
Epic: 4 — Multi-Booster Team Assembly
Priority: High (real-time feedback is critical for admin and booster situational awareness during assembly)

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a booster or admin,
I want to see real-time group composition status as slots fill,
So that I can track assembly progress and know when the team is ready.

## Acceptance Criteria

1. **Given** a multi-booster order is in assembly
   **When** a user views the order detail
   **Then** a visual group composition display shows each slot: role required, filled/unfilled status, and assigned booster (if filled)

2. **Given** a slot is filled by a booster accepting an invitation
   **When** the acceptance is processed
   **Then** the composition display updates in real-time via WebSocket
   **And** all connected viewers see the update within seconds

3. **Given** all slots are filled
   **When** the team is complete
   **Then** the composition display shows a "Team Ready" status
   **And** the visual transitions to a completed state

4. **Given** a booster drops from an assembled team (admin removes them)
   **When** the slot is vacated
   **Then** the composition display updates to show the vacant slot
   **And** the assembly process can resume for that slot

## Tasks / Subtasks

- [x] Task 1: Add WebSocket broadcasts to assembly mutation endpoints in `bot.py` (AC: 2, 3)
  - [x] 1.1 In `bot_accept_invitation()` (line 1753): after `db.commit()` (line 1836), add `manager.notify_order_update()` — need to capture `order.customer_id` to local var before commit (same pattern as `approve_assembly`)
  - [x] 1.2 In `bot_decline_invitation()` (line 1866): after `db.commit()` (line 1898), add `manager.notify_order_update()` — load customer_id from Order (already loaded at line 1886)
  - [x] 1.3 In `bot_leave_group()` (line 1907): after `db.commit()` (line 1935), add `manager.notify_order_update()` — customer_id from Order (already loaded at line 1927)
  - [x] 1.4 In `bot_expire_invitation()` (line 2069): after `db.commit()` (line 2103), add `manager.notify_order_update()` — customer_id from Order (already loaded at line 2090)
  - [x] 1.5 In `bot_start_order()` (line 1944): after `db.commit()` (line 1976), add `manager.notify_order_update()` — need to load customer_id from Order (already loaded at line 1958)

- [x] Task 2: Add admin remove-booster endpoint in `admin.py` (AC: 4)
  - [x] 2.1 Add `DELETE /admin/orders/{order_id}/boosters/{booster_id}` endpoint — requires `get_admin_user` dependency
  - [x] 2.2 Load Order with `with_for_update()`, validate order exists and assembly_status is ASSEMBLING or READY
  - [x] 2.3 Call `AssemblyService().remove_booster(db, order, booster_id)` — existing method handles lead check, deletion, and state revert
  - [x] 2.4 Capture WebSocket vars before commit, then `db.commit()`
  - [x] 2.5 Add `manager.notify_order_update()` after commit — send to customer + all admins
  - [x] 2.6 Return `{"message": "Booster removed", "order_number": order.order_number, "assembly_status": order.assembly_status.value}`

- [x] Task 3: Add "Remove Booster" button to admin GroupComposition display (AC: 4)
  - [x] 3.1 Add `removeBooster` mutation to `frontend/src/services/api/orders.ts`: `api.delete(`/admin/orders/${orderId}/boosters/${boosterId}`)` — returns `AxiosResponse`
  - [x] 3.2 In `frontend/src/pages/admin/OrderDetail.tsx`: add a `handleRemoveBooster` callback that calls the mutation, invalidates `['admin-orders']`, `['order']` query keys, and shows toast
  - [x] 3.3 Pass `onRemoveBooster` callback prop to `GroupComposition` — only when `showPayouts=true` (admin view only) AND `assemblyStatus` is `'assembling'` or `'ready'`
  - [x] 3.4 In `GroupComposition.tsx`: add optional `onRemoveBooster?: (boosterId: string) => void` prop; when provided, render a small "X" remove button on filled slots (except lead role)
  - [x] 3.5 Add confirmation dialog before remove — "Remove {username} from this group? The slot will become vacant."

- [x] Task 4: Write backend tests for WebSocket broadcasts and remove endpoint (AC: 2, 4)
  - [x] 4.1 Test accept endpoint triggers WebSocket notification (mock `manager.notify_order_update`, verify called with correct order_id and customer_id)
  - [x] 4.2 Test decline endpoint triggers WebSocket notification
  - [x] 4.3 Test leave endpoint triggers WebSocket notification
  - [x] 4.4 Test admin remove-booster returns 200 with correct response and order reverts to ASSEMBLING if was READY
  - [x] 4.5 Test admin remove-booster returns 400 when trying to remove lead
  - [x] 4.6 Test admin remove-booster returns 400 when booster not in order
  - [x] 4.7 Test admin remove-booster returns 400 when order is IN_PROGRESS (cannot remove during active boost)

## Dev Notes

### Existing Infrastructure — DO NOT Rebuild

The visual composition display (AC 1) and "Team Ready" status (AC 3) are **already fully implemented**. Story 4.5 adds WebSocket broadcast coverage and the admin remove-booster capability.

**GroupComposition component (`frontend/src/components/GroupComposition.tsx`, 250 lines) — PRE-SATISFIED:**
- Visual slot grid: filled slots with booster name, role badge, status indicator; empty slots with dashed border and "Waiting for invite..."
- `AssemblyHeader`: progress bar during ASSEMBLING ("Assembling Group: X/Y"), green "Group Ready" badge during READY, blue "In Progress" during IN_PROGRESS, gray "Completed"
- `StatusIndicator`: pulsing yellow (invited), green check (accepted), green dot (active), gray check (completed), red X (declined)
- Role color coding: Lead (yellow), Tank (blue), Healer (green), MDPS (red), RDPS (orange)
- Payout display (admin only via `showPayouts` prop)
- Already rendered on: admin `OrderDetail.tsx` (line 513), booster `OrderDetailPanel.tsx` (line 126), public `OrderLookup.tsx` (line 343)

**WebSocket infrastructure (`backend/app/websocket.py`, 165 lines) — EXISTS:**
- `ConnectionManager` with `notify_order_update(order_data, customer_id, booster_id)`: sends `{"type": "order_update", "data": {...}}` to customer (personal), booster (personal), and all admins (broadcast)
- Frontend `useOrderWebSocket()` hook: on `order_update`, invalidates `['orders']`, `['my-orders']`, `['admin-orders']`, `['admin-stats']`, `['rolling-orders']`, `['tracking']`, `['order-history']`, `['order']`
- React Query auto-refetches invalidated queries — GroupComposition updates automatically when order data is refetched
- Singleton `manager` imported from `app.websocket`

**Assembly service (`backend/app/services/assembly_service.py`) — EXISTS:**
- `remove_booster(db, order, booster_id)` (line 152): deletes OrderBooster, reverts READY→ASSEMBLING if now below capacity, raises ValueError for lead removal or missing booster
- `leave_group(db, order, booster_id)` (line 426): validates order is ASSEMBLING or READY, delegates to `remove_booster()`
- `accept_invitation(db, ob, order)` (line 305): checks INVITED+expiry+capacity, sets ACCEPTED, calls `auto_transition_to_ready()`
- `decline_invitation(db, ob)` (line 385): checks INVITED, sets DECLINED
- `expire_invitation(db, ob)` (line 406): checks INVITED, sets DECLINED (marks as expired)

**Current broadcast gaps — the core of Story 4.5:**

| Endpoint | WebSocket Broadcast? | Action |
|---|---|---|
| `POST /bot/assembly/accept/{id}` | **NO** | Add `notify_order_update()` |
| `POST /bot/assembly/decline/{id}` | **NO** | Add `notify_order_update()` |
| `POST /bot/assembly/leave/{id}` | **NO** | Add `notify_order_update()` |
| `POST /bot/assembly/expire/{id}` | **NO** | Add `notify_order_update()` |
| `POST /bot/orders/{number}/start` | **NO** | Add `notify_order_update()` |
| `POST /admin/orders/{id}/assembly/approve` | **YES** (line 1244) | No change |
| `DELETE /admin/orders/{id}/boosters/{bid}` | **N/A** | New endpoint — add broadcast |

### Key Design Decisions

1. **Reuse existing `order_update` message type** — The frontend already handles `order_update` by invalidating all order-related React Query keys. Adding this message to assembly endpoints automatically triggers GroupComposition refresh with zero frontend WebSocket code changes.

2. **Fire-and-forget broadcast pattern** — All existing broadcasts use `try/except` with `logger.warning` on failure. Follow the same pattern — WebSocket failure should never prevent the HTTP response from succeeding. Example from `approve_assembly`:
   ```python
   try:
       await manager.notify_order_update(
           {"order_id": ws_order_id, "order_number": ws_order_number},
           ws_customer_id,
           ws_booster_id,
       )
   except Exception:
       logger.warning("WebSocket notification failed for order %s", ws_order_id, exc_info=True)
   ```

3. **Capture IDs to local vars before commit** — After `db.commit()`, accessing SQLAlchemy relationship attributes triggers `MissingGreenlet` in async. Extract `customer_id`, `order_id`, `order_number`, and `booster_id` to local variables before commit. This is a known pattern from Stories 4.1-4.4 and `approve_assembly`.

4. **Admin remove-booster uses DELETE method** — `DELETE /admin/orders/{order_id}/boosters/{booster_id}` follows REST conventions. The service method `remove_booster()` already handles lead protection and state revert.

5. **No new WebSocket message types** — The existing `order_update` type is sufficient. Adding a dedicated `assembly_update` type would require frontend WebSocket handler changes and create unnecessary complexity. The React Query invalidation approach ensures data consistency.

6. **Remove button only on non-lead filled slots** — Lead boosters cannot be removed (service raises ValueError). The UI should not show the remove button for lead-role slots. Only show remove button during ASSEMBLING or READY states.

7. **AC 2 timing: "within seconds" not "<200ms"** — The epics specify <200ms, but the established pattern uses invalidate-then-refetch (WebSocket → React Query invalidation → HTTP refetch → render). This round-trip is typically 200-500ms. This matches all other real-time features in the platform. True push-based <200ms updates would require a fundamentally different architecture not used anywhere else in the codebase.

### Architecture Compliance

**Backend patterns to follow:**
- Router: Add new broadcast code to existing endpoints in `bot.py`; add new endpoint to `admin.py`
- Locking: Use `with_for_update()` on Order for admin remove-booster endpoint (same pattern as other admin mutation endpoints)
- Service: Call `AssemblyService().remove_booster(db, order, booster_id)` — DO NOT duplicate logic
- WebSocket: `manager.notify_order_update(order_data, customer_id, booster_id)` — fire-and-forget with warning log
- Import: `from app.websocket import manager` — already imported in both `bot.py` and `admin.py`
- MissingGreenlet prevention: Capture `str(order.id)`, `order.order_number`, `str(order.customer_id)` to local vars before `db.commit()`
- Auth: `get_admin_user` dependency for admin endpoint, `verify_bot_key` for bot endpoints (already on all existing endpoints)
- Datetime: `_utc_now_naive()` for all timestamps
- Commits: Single `db.commit()` per endpoint, broadcast after commit

**Frontend patterns to follow:**
- API methods: Add to `ordersApi` in `frontend/src/services/api/orders.ts`
- Mutations: Use `useMutation` from TanStack Query with `onSuccess` invalidation
- Confirmation: Use existing confirmation dialog pattern (see order cancel flow in `OrderDetail.tsx`)
- Props: Add optional callback prop to `GroupComposition` — keep component pure/presentational with callbacks
- No new WebSocket handler code — existing `order_update` handler covers all cases

### Library & Framework Requirements

| Technology | Version | Usage in This Story |
|---|---|---|
| FastAPI | 0.128.0 | New admin DELETE endpoint, WebSocket broadcast calls |
| SQLAlchemy | 2.0.46 | `with_for_update()` on Order for remove-booster |
| React | 19.2.4 | Optional `onRemoveBooster` callback prop, confirmation dialog |
| TanStack Query | v5 | `useMutation` for remove booster, query invalidation |
| pytest | latest | 7 new tests for broadcasts and remove endpoint |
| httpx | latest | AsyncClient test fixtures |
| unittest.mock | stdlib | `AsyncMock` for `manager.notify_order_update` verification |

### File Structure Requirements

**Files to CREATE:**
- None — all changes go in existing files

**Files to MODIFY:**
- `backend/app/routers/bot.py` — Add `manager.notify_order_update()` to 5 assembly endpoints: `bot_accept_invitation`, `bot_decline_invitation`, `bot_leave_group`, `bot_expire_invitation`, `bot_start_order`. Each needs: capture IDs before commit → fire-and-forget broadcast after commit.
- `backend/app/routers/admin.py` — Add `DELETE /admin/orders/{order_id}/boosters/{booster_id}` endpoint with FOR UPDATE locking, service call, commit, and WebSocket broadcast.
- `frontend/src/services/api/orders.ts` — Add `removeBooster(orderId, boosterId)` method to `ordersApi`.
- `frontend/src/components/GroupComposition.tsx` — Add optional `onRemoveBooster` prop; render small remove button on non-lead filled slots when prop is provided.
- `frontend/src/pages/admin/OrderDetail.tsx` — Add `handleRemoveBooster` mutation callback; pass `onRemoveBooster` to `GroupComposition` when order is in ASSEMBLING or READY state.
- `backend/tests/test_multi_booster.py` — Add `TestWebSocketBroadcasts` class (3 tests for broadcast verification) and `TestAdminRemoveBooster` class (4 tests for remove endpoint).

**Files to READ (reference only):**
- `backend/app/websocket.py` — `ConnectionManager.notify_order_update()` signature and import pattern
- `backend/app/services/assembly_service.py` — `remove_booster()` and `leave_group()` method signatures
- `backend/app/routers/admin.py` lines 1187-1255 — `approve_assembly` endpoint as broadcast pattern reference
- `frontend/src/hooks/useWebSocket.ts` — Verify `order_update` handler invalidates all relevant query keys (NO changes needed)
- `frontend/src/pages/admin/OrderDetail.tsx` — Existing mutation and confirmation dialog patterns

### Testing Requirements

**Add tests to `backend/tests/test_multi_booster.py`:**

**`TestWebSocketBroadcasts` class (3 tests):**

| Test | What It Validates |
|---|---|
| `test_accept_broadcasts_order_update` | Mock `manager.notify_order_update`, accept an invitation, verify mock called with correct `order_id` and `customer_id` |
| `test_decline_broadcasts_order_update` | Mock `manager.notify_order_update`, decline an invitation, verify mock called |
| `test_leave_broadcasts_order_update` | Mock `manager.notify_order_update`, booster leaves group, verify mock called |

**`TestAdminRemoveBooster` class (4 tests):**

| Test | What It Validates |
|---|---|
| `test_remove_booster_success` | DELETE endpoint returns 200, booster removed from order, assembly reverts to ASSEMBLING if was READY |
| `test_remove_lead_returns_400` | Removing lead booster returns 400 with "Cannot remove lead booster" |
| `test_remove_missing_booster_returns_400` | Removing booster not in order returns 400 |
| `test_remove_during_in_progress_returns_400` | Removing booster from IN_PROGRESS order returns 400 |

**Test infrastructure notes:**
- Use `unittest.mock.AsyncMock` to mock `manager.notify_order_update` for broadcast tests
- Use `unittest.mock.patch("app.routers.bot.manager")` to inject the mock
- For admin remove tests: create multi-booster order, invite+accept boosters, then test remove
- Use existing admin auth fixtures (JWT token with admin role)
- Use existing `_bot_post()` helper from Story 4.4 tests for bot endpoint calls
- Pre-existing test failures in `test_recruitment.py` are unrelated — ignore

### Previous Story Intelligence

**From Story 4.4 (critical patterns for broadcasts):**

1. **MissingGreenlet after commit** — Story 4.4 Dev Notes document capturing `service_name = order.service.name` before the try block. Same principle applies: capture `customer_id`, `booster_id`, etc. before `db.commit()`.

2. **`_compute_available_slots(db, order)` helper exists** — Added in Story 4.4 at `bot.py`. Available for reference but not directly needed for broadcasts.

3. **`RoleCapacityError` / `InvalidStateError` exception subclasses** — Added in Story 4.4. Accept endpoint uses typed exception handling. Do not regress when adding broadcast code after the try/except blocks.

4. **`_disable_buttons()` pattern** — Bot-side DM button management. Not relevant to WebSocket broadcasts but confirms the bot handles its own DM updates independently of WebSocket.

**From Story 4.2 (assembly state machine):**

1. **`remove_booster()` reverts READY→ASSEMBLING** — When a booster is removed and the group drops below `required_boosters`, the service automatically reverts `assembly_status` to `ASSEMBLING`. The WebSocket broadcast will propagate this state change.

2. **`check_group_ready()` counts ACCEPTED+ACTIVE** — Only these statuses count toward the fill count. INVITED, DECLINED, REASSIGNED do not.

**From Epic 3 Retrospective:**

- **L2 — "Extend, don't recreate"**: Add broadcasts to existing endpoints, don't create new broadcast endpoints.
- **L5 — Mock external dependencies in tests**: Use `unittest.mock` for WebSocket manager, not actual WebSocket connections.

### Git Intelligence Summary

Recent commits (last 5):
```
f15d8ac feat: story 4.4 — accept/decline invitations with role capacity and enhanced DMs
2646919 feat: story 4.3 — DM invitations with role, payout, and duration details
02f07f3 feat: story 4.2 — track assembly state with role breakdown and RBAC
cb6da04 fix: associate admin-created orders with customer Discord user
5476ce2 feat: story 4.1 — admin create multi-booster orders
```

**Key observations for 4.5:**
- All 4 previous stories in Epic 4 follow the pattern: backend service → router → bot cog → tests → commit.
- `f15d8ac` (Story 4.4) added the `_compute_available_slots()` helper and typed exceptions — these must not be regressed.
- `approve_assembly` endpoint (added in Story 4.1, `admin.py` line 1187) is the ONLY assembly endpoint with a WebSocket broadcast. Copy its pattern exactly for the other 5 endpoints.
- The `manager` import already exists in both `bot.py` (line 14: `from app.websocket import manager`) and `admin.py` (line 14: `from app.websocket import manager`) — no new imports needed.

### Project Context Reference

See `_bmad-output/project-context.md` for comprehensive rules. Key rules for this story:
- `_utc_now_naive()` for all datetimes (asyncpg rejects tz-aware)
- `expire_on_commit=False` on sessions
- `selectinload()` for relationships (never lazy-load in async)
- `FOR UPDATE + joinedload incompatible` — use separate queries
- `flush()` before `refresh()` when reading back in-memory changes
- Production enums are UPPERCASE
- `from_attributes=True` on Pydantic response models
- Integer arithmetic for all gold calculations
- Bot API calls return `None` on error, never raise
- No `TODO`, `FIXME`, stubs, or placeholder logic

### Detailed Implementation Reference

**WebSocket broadcast pattern (copy from `approve_assembly` at `admin.py` line 1234):**
```python
# Save IDs before commit to avoid MissingGreenlet on lazy-load
ws_order_id = str(order.id)
ws_order_number = order.order_number
ws_customer_id = str(order.customer_id)
ws_booster_id = str(order.booster_id) if order.booster_id else None

await db.commit()

# Fire-and-forget WebSocket notification
try:
    await manager.notify_order_update(
        {"order_id": ws_order_id, "order_number": ws_order_number},
        ws_customer_id,
        ws_booster_id,
    )
except Exception:
    logger.warning("WebSocket notification failed for order %s", ws_order_id, exc_info=True)
```

**For bot.py assembly endpoints, adapt the pattern:**
- `bot_accept_invitation`: `order` is loaded at line 1777. Capture `ws_customer_id = str(order.customer_id)` before commit at line 1836. The booster_id is `str(ob.booster_id)`. Add broadcast between line 1836 (`await db.commit()`) and line 1838 (post-commit query).
- `bot_decline_invitation`: `order` loaded at line 1886. Capture IDs, add broadcast after line 1898 (`await db.commit()`).
- `bot_leave_group`: `order` loaded at line 1927. Capture IDs, add broadcast after line 1935 (`await db.commit()`).
- `bot_expire_invitation`: `order` loaded at line 2090. Capture IDs, add broadcast after line 2103 (`await db.commit()`).
- `bot_start_order`: `order` loaded at line 1958. Capture IDs, add broadcast after line 1976 (`await db.commit()`).

**Admin remove-booster endpoint:**
```python
@router.delete("/orders/{order_id}/boosters/{booster_id}")
async def admin_remove_booster(
    order_id: UUID,
    booster_id: UUID,
    admin: User = Depends(get_admin_user),
    db: AsyncSession = Depends(get_db),
):
    """Remove a booster from a multi-booster order during assembly."""
    result = await db.execute(
        select(Order).where(Order.id == order_id).with_for_update()
    )
    order = result.scalar_one_or_none()
    if not order:
        raise HTTPException(status_code=404, detail="Order not found")

    if order.assembly_status not in (AssemblyStatus.ASSEMBLING, AssemblyStatus.READY):
        raise HTTPException(
            status_code=400,
            detail="Cannot remove boosters after order has started",
        )

    service = AssemblyService()
    try:
        await service.remove_booster(db, order, booster_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    ws_order_id = str(order.id)
    ws_order_number = order.order_number
    ws_customer_id = str(order.customer_id)

    await db.commit()

    try:
        await manager.notify_order_update(
            {"order_id": ws_order_id, "order_number": ws_order_number},
            ws_customer_id,
        )
    except Exception:
        logger.warning("WebSocket notification failed for order %s", ws_order_id, exc_info=True)

    return {
        "message": "Booster removed",
        "order_number": order.order_number,
        "assembly_status": order.assembly_status.value if order.assembly_status else None,
    }
```

**Frontend remove button in GroupComposition:**
```tsx
// In GroupCompositionProps:
onRemoveBooster?: (boosterId: string) => void

// In FilledSlot, add remove button:
{onRemoveBooster && booster && booster.role?.toLowerCase() !== 'lead' && (
  <button
    onClick={() => onRemoveBooster(booster.id)}
    className="text-red-400 hover:text-red-300 text-xs"
    title="Remove from group"
  >
    <svg className="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
      <path strokeLinecap="round" strokeLinejoin="round" d="M6 18L18 6M6 6l12 12" />
    </svg>
  </button>
)}
```

**Frontend API method:**
```typescript
// In ordersApi:
removeBooster: (orderId: string, boosterId: string) =>
  api.delete(`/admin/orders/${orderId}/boosters/${boosterId}`),
```

**Admin OrderDetail mutation:**
```tsx
const removeBoosterMutation = useMutation({
  mutationFn: ({ orderId, boosterId }: { orderId: string; boosterId: string }) =>
    ordersApi.removeBooster(orderId, boosterId),
  onSuccess: () => {
    queryClient.invalidateQueries({ queryKey: ['admin-orders'] })
    queryClient.invalidateQueries({ queryKey: ['order', orderId] })
    // Show success toast
  },
})

const handleRemoveBooster = (boosterId: string) => {
  if (window.confirm('Remove this booster from the group? The slot will become vacant.')) {
    removeBoosterMutation.mutate({ orderId: order.id, boosterId })
  }
}
```

### Pre-Satisfied Acceptance Criteria

- **AC 1 (visual display)**: Fully implemented by `GroupComposition.tsx` component. No changes needed.
- **AC 3 ("Team Ready" status)**: Fully implemented by `AssemblyHeader` in `GroupComposition.tsx`. The green "Group Ready" badge renders when `assemblyStatus === 'ready'`. No changes needed.

### Scope Summary

This story's implementation is focused on two things:
1. **Backend**: Add WebSocket `order_update` broadcasts to 5 existing assembly endpoints + 1 new admin remove-booster endpoint
2. **Frontend**: Add admin remove-booster button and API integration (GroupComposition + OrderDetail + API method)

The visual composition display and "Team Ready" status are pre-satisfied infrastructure from v1 Phase 10.

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

None — clean implementation with no debug issues.

### Completion Notes List

- Task 1: Added fire-and-forget WebSocket `order_update` broadcasts to all 5 assembly bot endpoints (`accept`, `decline`, `leave`, `expire`, `start`). Each captures `order_id`, `order_number`, `customer_id`, and `booster_id` to local vars before `db.commit()` to prevent MissingGreenlet. Follows the exact pattern from `approve_assembly` in admin.py.
- Task 2: Added `DELETE /admin/orders/{order_id}/boosters/{booster_id}` endpoint with `FOR UPDATE` locking, assembly state validation (ASSEMBLING or READY only), delegated to `AssemblyService.remove_booster()`, and fire-and-forget WebSocket broadcast. Returns 400 for lead removal, missing booster, or in-progress orders.
- Task 3: Added `removeBooster` API method to `adminApi`, `removeBoosterMutation` with TanStack Query in admin OrderDetail, `onRemoveBooster` optional callback prop on GroupComposition with small "X" button on non-lead filled slots, and a ConfirmAction confirmation dialog.
- Task 4: Added 9 new tests — 5 for WebSocket broadcast verification (accept, decline, leave, expire, start) using `unittest.mock.AsyncMock` and `patch("app.routers.bot.manager")`, and 4 for admin remove-booster endpoint (success with READY→ASSEMBLING revert, lead rejection 400, missing booster 400, in-progress rejection 400). All 9 pass.

### Change Log

- 2026-03-03: Story 4.5 implemented — WebSocket broadcasts added to 5 assembly endpoints, admin remove-booster endpoint with frontend integration, 7 new tests (all pass)
- 2026-03-03: Code review fixes — moved `removeBooster` from `ordersApi` to `adminApi` (M1), fixed task 4.6 description 404→400 (M2), improved error message for non-assembly orders (M3), added missing expire+start broadcast tests (H1), extracted shared `_create_test_booster` helper (L1). Test count 7→9.

### File List

- `backend/app/routers/bot.py` — Modified: added WebSocket `notify_order_update()` broadcasts to `bot_accept_invitation`, `bot_decline_invitation`, `bot_leave_group`, `bot_expire_invitation`, `bot_start_order`
- `backend/app/routers/admin.py` — Modified: added `DELETE /admin/orders/{order_id}/boosters/{booster_id}` endpoint (`admin_remove_booster`), improved error message for non-assembly orders
- `frontend/src/services/api/admin.ts` — Modified: added `removeBooster(orderId, boosterId)` method to `adminApi`
- `frontend/src/components/GroupComposition.tsx` — Modified: added `onRemoveBooster` optional prop, remove button on non-lead filled slots
- `frontend/src/pages/admin/OrderDetail.tsx` — Modified: added `removeBoosterMutation` (using `adminApi`), `removeBoosterTarget` state, `onRemoveBooster` callback to GroupComposition, ConfirmAction dialog
- `backend/tests/test_multi_booster.py` — Modified: added `TestWebSocketBroadcasts` class (5 tests), `TestAdminRemoveBooster` class (4 tests), shared `_create_test_booster` helper
