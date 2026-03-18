# Story 10.5: Persistent DM Buttons for Multi-Booster Workflows — Verification & View Hardening

Status: done

## Story

As a booster,
I want persistent DM buttons that survive bot restarts for multi-booster acceptance workflows,
so that I can respond to team invitations at my convenience.

## Context: What Already Exists

**Multi-booster DM buttons are FULLY IMPLEMENTED and persistent:**
- `InvitationButton` (DynamicItem) in `recruitment.py` — accept/decline with regex template, survives restarts, validates stale state, client-side auth guard
- `PayoutConfirmButton` (DynamicItem) in `main.py` — confirm payout receipt, survives restarts, server-side validation
- Both registered in `setup_hook()` via `add_dynamic_items()`

**All 3 ACs are already satisfied.** This story verifies them and converts the most critical non-persistent Views to DynamicItems.

**Broken-on-restart Views (5 total):**
| View | Impact | Priority |
|------|--------|----------|
| `ApplicationReviewView` | Admin can't approve boosters after restart | HIGH |
| `AdvertiserApplicationReviewView` | Admin can't approve advertisers after restart | HIGH |
| `TicketControlView` | Close/add-user buttons dead after restart | MEDIUM |
| `OrderRollView` | Roll buttons dead + local state lost | LOW (rolls are time-limited) |
| `CreateOrderView` | Browse/custom buttons dead after restart | LOW |

## Acceptance Criteria

1. **Given** a booster receives a multi-booster invitation via DM **When** the message includes Accept/Decline buttons **Then** buttons use DynamicItem pattern (ALREADY DONE — verify)
2. **Given** the bot restarts **When** a booster clicks a previously sent button **Then** interaction is processed correctly (ALREADY DONE — verify)
3. **Given** the underlying order state has changed **When** the booster clicks an action button **Then** system validates current state and shows clear message (ALREADY DONE — verify)
4. **Given** an admin had pending application review buttons **When** the bot restarts **Then** approve/deny buttons still work

## Tasks / Subtasks

- [x] Task 1: Verify existing DynamicItem persistence (AC: #1, #2, #3)
  - [x] 1.1 Verified InvitationButton registered in setup_hook, custom_id format correct, from_custom_id reconstructs
  - [x] 1.2 Verified PayoutConfirmButton registered in setup_hook, same pattern
  - [x] 1.3 Verified InvitationButton stale state handling — shows "invitation expired" with available roles fallback

- [x] Task 2: Convert ApplicationReviewView to DynamicItem (AC: #4)
  - [x] 2.1 Created `AppReviewButton(DynamicItem)` with template `app:review:{action}:{app_id}`
  - [x] 2.2 Encodes application_id + action (approve/deny) in custom_id
  - [x] 2.3 On callback: gets API from ApplicationsCog, validates admin perms, shows ReviewNotesModal
  - [x] 2.4 Registered in setup_hook via add_dynamic_items(AppReviewButton)
  - [x] 2.5 ApplicationReviewView now wraps two DynamicItem buttons

- [x] Task 3: Convert AdvertiserApplicationReviewView to DynamicItem (AC: #4)
  - [x] 3.1 Created `AdvAppReviewButton(DynamicItem)` with template `advapp:review:{action}:{app_id}`
  - [x] 3.2 Gets API from AdvertiserApplicationsCog, same admin permission check
  - [x] 3.3 Registered in setup_hook via add_dynamic_items(AdvAppReviewButton)

## Dev Notes

### What NOT to Convert
- `OrderRollView` — rolls are time-limited (10s timer). Lost state on restart is acceptable since rolls expire quickly. Converting to DynamicItem adds complexity for minimal gain.
- `CreateOrderView` — link-style buttons that open modals. The View is re-created on bot startup when help messages are posted.
- `TicketControlView` — medium priority but complex (3 buttons with cog references). Defer to a future story.
- `FeedbackView` — uses URL link buttons which survive restarts natively (no callback needed).

### DynamicItem Pattern Reference
Follow the InvitationButton pattern:
```python
class MyButton(discord.ui.DynamicItem[discord.ui.Button],
               template=r"prefix:(?P<action>\w+):(?P<id>[a-f0-9\-]+)"):
    # Encode all state in custom_id
    # from_custom_id reconstructs from regex match
    # callback validates server-side before acting
```

### Key Files
- `bot/main.py` — setup_hook registration, PayoutConfirmButton
- `bot/cogs/recruitment.py` — InvitationButton (the gold standard pattern)
- `bot/cogs/applications.py` — ApplicationReviewView + AdvertiserApplicationReviewView (to convert)

## Dev Agent Record

### Agent Model Used

### Debug Log References

### Completion Notes List

### File List
