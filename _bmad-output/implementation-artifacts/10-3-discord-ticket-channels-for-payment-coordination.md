# Story 10.3: Discord Ticket Channels for Payment Coordination — Enhancement

Status: review

## Story

As a system,
I want ticket channels to include payment coordination features,
so that gold transfers between admin and booster are coordinated within the ticket context.

## Context: What Already Exists

The bot has a **comprehensive ticket system** already in production:

**Payment tickets** (customer → admin gold transfer):
- Auto-created on order creation via webhook (`payment-{order_number}`)
- Shows gold amount, verification code, step-by-step payment instructions
- Auto-deleted 60s after admin confirms payment
- Transcript saved before deletion

**Order tickets** (booster work tracking):
- Auto-created after booster wins roll (`order-{order_number}`)
- Shows order details, booster + customer mentions
- Multi-booster group composition via RecruitmentCog
- Auto-deleted 60s after order completion
- Background task monitors confirmed orders every 15s

**Support tickets** (user-created):
- `/ticket` command creates private channel
- `/close-ticket` archives and deletes with transcript

**What's missing** (this story's scope):
1. Booster payout coordination in order tickets (payment code display + confirm button)
2. Inactive ticket archival (config exists but not implemented)
3. Payment status visibility in ticket embeds

## Acceptance Criteria

1. **Given** an order is completed **When** the completion is processed **Then** the customer's access to the order ticket is revoked (they're notified via DM) **And** the ticket transitions to payout phase with only admin + booster(s)
2. **Given** the admin initiates payout **When** the backend fires the webhook **Then** the order ticket displays the payment code and gold amount for the booster with a "Confirm Payment" button
3. **Given** a booster sees the payment code in their order ticket **When** they receive gold and click "Confirm Payment" **Then** the payout is confirmed via backend API **And** the ticket embed updates to show confirmation status
4. **Given** a payment is confirmed in a ticket **When** all payouts for the order are complete **Then** the ticket is archived (channel permissions set to read-only) with a completion summary
5. **Given** a ticket has been inactive for longer than `TICKET_INACTIVE_HOURS` (default 48h) **When** the cleanup task runs **Then** the ticket is flagged for admin review with an embed alert

## Tasks / Subtasks

- [x] Task 1: Transition order ticket to payout phase on completion (AC: #1, #2)
  - [x] 1.1 On order completion webhook, revoke customer read/write permissions from the order ticket channel
  - [x] 1.2 Post "Payout Phase" embed explaining customer access removed
  - [x] 1.3 Enhanced existing `handle_payment_initiated` webhook to post in order ticket with payment code + confirm button
  - [x] 1.4 Finds ticket by channel name `order-{order_number}`
  - [x] 1.5 Posts embed with: payment code, gold amount, booster mention, DynamicItem confirm button
  - [x] 1.6 Also sends DM to booster as before (dual notification)

- [x] Task 2: In-ticket payment confirmation via DynamicItem button (AC: #3)
  - [x] 2.1 Created `PayoutConfirmButton(DynamicItem)` with regex `payout:confirm:{payment_code}` — survives bot restarts
  - [x] 2.2 On click: calls `/booster-payments/bot/confirm` with discord_id + payment_code
  - [x] 2.3 Disables button, posts green "Payout Confirmed" embed with amount and code
  - [x] 2.4 Registered in setup_hook via `add_dynamic_items(PayoutConfirmButton)`

- [x] Task 2.5: Sync confirmation from webapp to Discord (AC: #3)
  - [x] 2.5.1 Enhanced existing `handle_payment_confirmed` webhook to find and update order ticket
  - [x] 2.5.2 Posts confirmation embed in ticket when booster confirms via webapp
  - [x] 2.5.3 Backend already fires webhook regardless of source

- [x] Task 3: Ticket archival on payout completion (AC: #4)
  - [x] 3.1 When `all_payouts_complete` flag is true in webhook, sets ticket to read-only (send_messages=False)
  - [x] 3.2 Posts "Ticket Archived — All Payouts Complete" embed
  - [x] 3.3 Schedules channel deletion after 24h

- [x] Task 4: Inactive ticket cleanup (AC: #5)
  - [x] 4.1 ALREADY EXISTS in utilities.py — background task checks `TICKET_INACTIVE_HOURS` (default 48h)
  - [x] 4.2 Warns at half-time, auto-closes at full time
  - [x] 4.3 No changes needed — already production-ready

## Dev Notes

### Architecture

The payout initiation webhook should be triggered from the backend when an admin initiates a payout via `POST /admin/booster-payments/{id}/initiate` or equivalent. The backend should POST to `BOT_WEBHOOK_URL/webhook/payout-initiated` with:
```json
{
  "order_number": "WOW-ABC123",
  "booster_discord_id": "123456789",
  "payment_code": "PAY-XXXXXX",
  "amount": 50000
}
```

### DynamicItem Pattern for PayoutConfirmButton

Follow the existing `InvitationButton` pattern in `recruitment.py`:
```python
class PayoutConfirmButton(discord.ui.DynamicItem[discord.ui.Button],
                          template=r"payout:confirm:(?P<payment_code>[A-Z0-9\-]+)"):
```

This survives bot restarts since discord.py re-registers DynamicItem patterns in `setup_hook()`.

### Key Files
- `bot/main.py` — webhook handlers, setup_hook for DynamicItem registration
- `bot/cogs/tickets.py` — existing ticket/order flow (1500+ lines)
- `bot/cogs/payments.py` — existing `/confirm-payout` command
- `bot/cogs/orders.py` — order creation ticket flow
- Backend: `backend/app/routers/booster_payments.py` — payout initiation endpoint

### Existing Config
- `TICKET_CATEGORY_ID` — category for order tickets
- `WFPAYMENT_CATEGORY_ID` — category for payment tickets
- `TICKET_INACTIVE_HOURS` — exists in config but unused (default 48h)
- `TRANSCRIPT_CHANNEL_ID` — where transcripts are saved

### Risk Assessment
- **Low risk**: Tasks 1, 4 — additive features, no changes to existing ticket flow
- **Medium risk**: Task 2 — DynamicItem must be registered in setup_hook; test button persistence across restarts
- **Low risk**: Task 3 — archival is permission changes only, not deletion

## Dev Agent Record

### Agent Model Used

### Debug Log References

### Completion Notes List

### File List
