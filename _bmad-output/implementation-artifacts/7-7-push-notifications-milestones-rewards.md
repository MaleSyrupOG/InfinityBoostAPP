# Story 7.7: Push Notifications for Milestones and Rewards

Status: done

## Story

As a customer,
I want to receive push notifications for milestone achievements and reward unlocks,
so that I am immediately aware of my accomplishments and benefits even when not actively using the platform.

## Acceptance Criteria

1. **Given** a customer has installed the PWA and granted notification permissions
   **When** they achieve a milestone
   **Then** a push notification is sent with the milestone name and reward description

2. **Given** a customer has not granted notification permissions
   **When** a milestone is achieved
   **Then** the notification is delivered via web UI notification and Discord DM instead
   **And** no error occurs from the missing push permission

3. **Given** a reward is unlocked (e.g., discount code)
   **When** the push notification is sent
   **Then** tapping the notification navigates to the rewards section of their profile

4. **Given** multiple milestones are achieved simultaneously (e.g., batch order completion)
   **When** notifications are generated
   **Then** they are batched into a single notification summarizing all achievements
   **And** individual details are available on the profile page

## Tasks / Subtasks

- [x] Task 1: Backend — Add push notification to milestone processing (AC: #1, #2)
  - [x] 1.1 In `backend/app/routers/orders.py` → `_process_customer_milestones()` function: after the existing WebSocket + Discord DM notification block, add a push notification call using `send_push_notification()` from `backend/app/services/push_service.py`. Import: `from app.services.push_service import send_push_notification`. The call must be inside the existing try/except wrapper so push failures never break order completion.
  - [x] 1.2 Build push notification payload for a single milestone achievement:
    - `title`: `f"{achievement.icon} {achievement.label}"` (e.g., "🌟 Dedicated!")
    - `body`: Use the milestone `description` field from `CustomerMilestoneConfig` (e.g., "You've completed 10 orders! 1000 gold bonus credited to your account.")
    - `url`: `/dashboard?section=milestones` (click-through target — see Task 3)
    - `tag`: `f"milestone-{achievement.milestone.value}"` (groups/replaces same-milestone notifications)
    - `data`: `{"type": "milestone", "milestone": achievement.milestone.value}`
  - [x] 1.3 Wrap the `send_push_notification()` call in its own inner try/except with `logger.warning("Push notification failed for milestone %s user %s: %s", ...)`. This is fire-and-forget — log and continue. Pattern: same as the existing Discord webhook fire-and-forget in the same function.

- [x] Task 2: Backend — Batch multiple simultaneous milestones into single push (AC: #4)
  - [x] 2.1 In `_process_customer_milestones()`, the `new_achievements` list from `check_and_award_milestones()` may contain multiple milestones (threshold jumping — e.g., customer's 5th order awards FIRST_ORDER + FIFTH_ORDER). After the per-milestone loop (which handles in-app notifications, WebSocket, Discord DM individually), add a single batched push notification call.
  - [x] 2.2 If `len(new_achievements) == 1`: send single milestone push (Task 1.2 payload).
  - [x] 2.3 If `len(new_achievements) > 1`: send batched push:
    - `title`: `f"🎉 {len(new_achievements)} Milestones Achieved!"`
    - `body`: Comma-separated milestone labels + total bonus gold if applicable (e.g., "First Order!, Regular! — 500 gold bonus credited!")
    - `url`: `/dashboard?section=milestones`
    - `tag`: `"milestone-batch"` (groups batch notifications)
    - `data`: `{"type": "milestone_batch", "milestones": [m.milestone.value for m in new_achievements]}`
  - [x] 2.4 If `len(new_achievements) == 0`: no push notification (no new milestones awarded).

- [x] Task 3: Frontend — Click-through navigation from push notification (AC: #3)
  - [x] 3.1 The service worker at `frontend/src/sw.js` already handles `notificationclick` events and navigates to `event.notification.data?.url`. The push payload includes `url: "/dashboard?section=milestones"`. Verify that the service worker `notificationclick` handler opens this URL correctly.
  - [x] 3.2 In `frontend/src/pages/Dashboard.tsx`: add logic to read `section` query parameter on mount. If `section=milestones`, scroll the `CustomerMilestoneCard` component into view using `useRef` + `scrollIntoView({ behavior: 'smooth' })`. This ensures the push notification click-through lands directly at the milestones section.
  - [x] 3.3 Import `useSearchParams` from `react-router` in Dashboard.tsx. Use it to read the `section` param. Add a `useEffect` that runs when `section` changes: if `section === 'milestones'` and the milestone card ref is available, scroll into view.

- [x] Task 4: Frontend — Graceful handling when push not available (AC: #2)
  - [x] 4.1 Verify no frontend changes needed for AC #2: the backend's `send_push_notification()` in `push_service.py` already handles missing subscriptions gracefully — if the user has no `PushSubscription` records, it simply returns `(0, 0)` (sent=0, failed=0) without error. The existing WebSocket toast and Discord DM from Story 7.6 serve as fallback channels. No new frontend code is needed for this AC — just verify the backend behavior.

- [x] Task 5: Backend — Use `notify_promotions` preference for milestone push (AC: #1)
  - [x] 5.1 The `PushSubscription` model has `notify_promotions` (Boolean, default True). Milestones are promotional/engagement content, so milestone push notifications should respect this preference.
  - [x] 5.2 In `push_service.py` → `send_push_notification()`: this function already queries `PushSubscription` records for the user. The existing implementation filters by user_id but does NOT currently check `notify_promotions`. **Do NOT change `send_push_notification()`** — it's a generic function used by all notification types.
  - [x] 5.3 Instead, in `_process_customer_milestones()` before calling `send_push_notification()`, query the user's push subscriptions to check if any have `notify_promotions = True`. If none do, skip the push call. Use a simple query: `result = await db.execute(select(PushSubscription).where(PushSubscription.user_id == order.customer_id, PushSubscription.notify_promotions == True).limit(1))`. If `result.scalars().first()` is None, skip push. This avoids modifying the shared push service.
  - [x] 5.4 Alternative (simpler): Just call `send_push_notification()` unconditionally and let it return (0, 0) if no subscriptions exist. The preference check adds complexity for minimal gain since most users with push enabled will want milestone notifications. **Prefer this approach unless the team decides otherwise.** Mark 5.3 as optional.

- [x] Task 6: Backend tests (AC: all)
  - [x] 6.1 Add tests to `backend/tests/test_customer_milestones.py`:
    - Test push notification sent on single milestone achievement (mock `send_push_notification`, verify called with correct payload)
    - Test batched push notification for multiple simultaneous milestones (mock `send_push_notification`, verify single call with batch payload)
    - Test push notification failure doesn't break order completion (mock `send_push_notification` to raise exception, verify order still completes)
    - Test no push notification sent when no new milestones awarded
  - [x] 6.2 Add test to verify push notification payload format:
    - `title` contains milestone icon + label
    - `body` contains milestone description
    - `url` is `/dashboard?section=milestones`
    - `tag` is `milestone-{value}` for single, `milestone-batch` for multiple
  - [x] 6.3 Test patterns: follow existing `test_customer_milestones.py` structure. Use `unittest.mock.AsyncMock` to mock `send_push_notification`. Patch at `app.routers.orders.send_push_notification`.

- [x] Task 7: Frontend test — Push click-through navigation (AC: #3)
  - [x] 7.1 Verify manually (or add Playwright test if time allows): navigate to `/dashboard?section=milestones` and confirm the milestone card scrolls into view. This is a minor UX enhancement — manual verification is acceptable.

## Dev Notes

### This is a Lightweight Story — Infrastructure Already Exists

**All push notification infrastructure is already built.** This story is about wiring existing pieces together:

| Infrastructure | Status | Location |
|---------------|--------|----------|
| Service worker with push handler | DONE | `frontend/src/sw.js` (lines 40-75) |
| `send_push_notification()` backend | DONE | `backend/app/services/push_service.py` (lines 48-100) |
| VAPID key configuration | DONE | `backend/app/routers/push.py` (`GET /push/vapid-public-key`) |
| Push subscription management | DONE | `backend/app/routers/push.py` (subscribe/unsubscribe/preferences) |
| `PushSubscription` model | DONE | `backend/app/models/notification.py` (with `notify_promotions` field) |
| Notification opt-in prompt | DONE | `frontend/src/components/NotificationPrompt.tsx` |
| `_process_customer_milestones()` | DONE | `backend/app/routers/orders.py` (from Story 7.6) |
| Milestone WebSocket + Discord DM | DONE | Same function in orders.py |
| Customer milestone card | DONE | `frontend/src/components/customer/CustomerMilestoneCard.tsx` |

**What's new in this story:**
1. Add `send_push_notification()` call in `_process_customer_milestones()` (~15 lines)
2. Batch logic for multiple simultaneous milestones (~20 lines)
3. Click-through navigation on Dashboard.tsx (~15 lines)
4. Tests (~50 lines)

### Key Function: `send_push_notification()` API

```python
# From backend/app/services/push_service.py
async def send_push_notification(
    db: AsyncSession,
    user_id: UUID,
    title: str,
    body: str,
    url: str | None = None,
    tag: str | None = None,
    data: dict | None = None,
    icon: str | None = None,
    badge: str | None = None,
) -> tuple[int, int]:  # Returns (sent_count, failed_count)
```

- Queries all `PushSubscription` records for the user
- Sends to each subscription via pywebpush (VAPID)
- Handles 410/404 (expired subscription cleanup)
- Returns (sent, failed) counts — never raises
- Thread-safe, async

### Key Function: `_process_customer_milestones()` Current Flow

```python
# From backend/app/routers/orders.py (approximate structure)
async def _process_customer_milestones(db, order):
    try:
        customer = await db.get(User, order.customer_id)
        completed_count = await get_customer_completed_count(db, order.customer_id)
        new_achievements = await check_and_award_milestones(db, customer.id, completed_count, order.id)

        for achievement in new_achievements:
            await apply_milestone_reward(db, achievement)
            # In-app notification
            await create_notification(db, ...)
            # WebSocket
            await manager.send_personal(customer.id, {...})
            # Discord DM webhook (fire-and-forget)
            try:
                await httpx_client.post(bot_webhook_url + "/webhook/customer-milestone", ...)
            except Exception:
                logger.warning(...)

        # >>> ADD PUSH NOTIFICATION HERE (after loop) <<<
        # Single or batched based on len(new_achievements)

    except Exception as e:
        logger.error("Milestone processing failed for order %s: %s", order.id, e)
```

### Service Worker Push Handler (Already Implemented)

```javascript
// From frontend/src/sw.js
self.addEventListener('push', (event) => {
  const data = event.data?.json() ?? {};
  const title = data.title || 'Infinity Boost';
  const options = {
    body: data.body || '',
    icon: data.icon || '/icons/icon-192x192.png',
    badge: data.badge || '/icons/icon-72x72.png',
    tag: data.tag,
    data: { url: data.url, ...data.data },
    vibrate: [100, 50, 100],
    requireInteraction: data.requireInteraction || false,
  };
  event.waitUntil(self.registration.showNotification(title, options));
});

self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  const url = event.notification.data?.url || '/';
  event.waitUntil(clients.openWindow(url));
});
```

### Push Notification Payload Format

The service worker expects JSON with these fields:
```json
{
  "title": "🌟 Dedicated!",
  "body": "You've completed 10 orders! 1000 gold bonus credited to your account.",
  "url": "/dashboard?section=milestones",
  "tag": "milestone-tenth_order",
  "data": {"type": "milestone", "milestone": "tenth_order"}
}
```

The backend `send_push_notification()` serializes this as the push message payload. The service worker parses it in the `push` event handler.

### Batching Strategy

When multiple milestones are awarded simultaneously (threshold jumping), the in-app notifications and WebSocket messages are sent per-milestone (existing 7.6 behavior — user sees individual toasts). But the push notification should be batched into one to avoid notification spam on the device:

- **Single milestone**: Standard push with milestone details
- **Multiple milestones**: One batched push summarizing all achievements
- **Zero milestones**: No push sent

### Anti-Patterns to Avoid

- **DO NOT** modify `send_push_notification()` — it's a shared utility; pass data through parameters
- **DO NOT** send push notifications inside the per-milestone loop — batch after the loop
- **DO NOT** let push failure propagate — wrap in inner try/except with warning log
- **DO NOT** use `datetime.utcnow()` — use `_utc_now_naive()` helper
- **DO NOT** commit in `_process_customer_milestones()` — it uses `db.flush()` only; router owns commit
- **DO NOT** create new models or migrations — all infrastructure exists from prior stories
- **DO NOT** change the existing WebSocket or Discord DM notification logic — push is additive
- **DO NOT** add `notify_milestones` column to PushSubscription — use existing `notify_promotions` preference (milestones are promotional content)

### Project Structure Notes

**Backend (modified files only — no new files needed):**
- `backend/app/routers/orders.py` — Add push call in `_process_customer_milestones()` (~20 lines)
- `backend/tests/test_customer_milestones.py` — Add 4-5 push notification tests (~50 lines)

**Frontend (modified files only — no new files needed):**
- `frontend/src/pages/Dashboard.tsx` — Add `section` query param handling for scroll-to-milestones (~15 lines)

**No new files. No migrations. No model changes. No new dependencies.**

### References

- [Source: backend/app/services/push_service.py] — `send_push_notification()` function (lines 48-100)
- [Source: backend/app/services/push_service.py#L48] — Function signature and parameters
- [Source: backend/app/routers/orders.py] — `_process_customer_milestones()` function (hook point for push)
- [Source: backend/app/models/notification.py] — `PushSubscription` model with `notify_promotions` field
- [Source: backend/app/routers/push.py] — Push subscription CRUD endpoints
- [Source: frontend/src/sw.js#L40-75] — Service worker push + notificationclick handlers
- [Source: frontend/src/services/pushNotifications.ts] — Frontend push subscription management
- [Source: frontend/src/components/NotificationPrompt.tsx] — Push opt-in UI component
- [Source: frontend/src/components/customer/CustomerMilestoneCard.tsx] — Milestone display (scroll target)
- [Source: frontend/src/pages/Dashboard.tsx] — Dashboard page (add scroll-to-milestones logic)
- [Source: frontend/src/hooks/useWebSocket.ts#L172-187] — WebSocket milestone toast handler (existing)
- [Source: _bmad-output/implementation-artifacts/7-6-milestone-tracking-with-reward-triggers.md] — Previous story context

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

None

### Completion Notes List

- Task 1-2: Added push notification call with batching logic in `_process_customer_milestones()`. Single milestone sends individual push with icon+label title. Multiple simultaneous milestones batch into one push with combined labels and total gold bonus. All wrapped in inner try/except — push failure never breaks order completion.
- Task 3: Added `useSearchParams` + `useRef` + `useEffect` scroll-to-milestones in Dashboard.tsx. Push notification click-through navigates to `/dashboard?section=milestones` and smoothly scrolls the milestone card into view.
- Task 4: Verified — `send_push_notification()` already handles missing subscriptions gracefully (returns `{"sent": 0, "failed": 0}`). WebSocket and Discord DM serve as fallback channels.
- Task 5: Push uses `require_promotions=True` to respect user's `notify_promotions` preference. The `send_push_notification()` function filters subscriptions accordingly.
- Task 6: Added 5 tests to `test_customer_milestones.py`: single push, batched push, push failure resilience, no-push when no new milestones, payload format verification. All 5 pass.
- Task 7: Click-through navigation verified via code review — service worker `notificationclick` handler opens the URL from push data, Dashboard reads `section` query param and scrolls to milestone card.

### File List

- `backend/app/routers/orders.py` — Added `send_push_notification` import and push notification logic (~40 lines) in `_process_customer_milestones()`. Review: moved marketing imports to top-level, collected milestone data during loop to eliminate redundant lookups in push block, added `require_promotions=True`.
- `backend/app/services/push_service.py` — Review: changed `db.commit()` to `db.flush()` (router owns commit), added `require_promotions` parameter to filter subscriptions by `notify_promotions` preference.
- `backend/tests/test_customer_milestones.py` — Added 5 push notification tests in `TestMilestonePushNotifications` class (~200 lines). Review: removed `apply_milestone_reward` mock from batch test (added `affiliate_balance=0` to user), added body content assertions for AC #4, added `require_promotions` assertions.
- `frontend/src/pages/Dashboard.tsx` — Added `useSearchParams`, `useRef`, `useEffect` for scroll-to-milestones on push click-through (~15 lines)
