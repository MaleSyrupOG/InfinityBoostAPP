# Story 10.4: DM Notifications for Status Changes — Hardening & Gap Fill

Status: done

## Story

As a booster, advertiser, or customer,
I want reliable DM notifications for order assignments, status changes, and payment confirmations,
so that I stay informed without constantly checking the web platform.

## Context: What Already Exists

The bot has **20 DM notification flows** covering:
- Order completion (with feedback button), status changes, cancellation
- Booster assignment (roll winner), payout, review received
- Welcome DMs for boosters and advertisers (approval + rejection)
- Multi-booster invitations (with accept/decline DynamicItem buttons)
- Server join welcome, payment auto-cancellation, progress updates

**All major order lifecycle events already trigger DMs.** This story focuses on:
1. **Error handling standardization** — 4 flows silently swallow `discord.Forbidden`, 1 uses catch-all `except Exception: pass`
2. **Add web platform links** — most DMs lack a link to the relevant webapp page
3. **Missing notifications** — booster not notified when customer payment is confirmed

## Acceptance Criteria

1. **Given** an order status changes **When** the transition is processed **Then** relevant parties receive DMs (MOSTLY DONE — verify all transitions covered)
2. **Given** a DM is sent **When** delivered **Then** it includes order ID, new status, relevant details, and a link to the web platform
3. **Given** a user has DMs disabled **When** notification fails **Then** failure is logged (not silently swallowed) and no retry spam occurs
4. **Given** multiple status changes occur rapidly **When** DMs are queued **Then** Discord rate limits respected (ALREADY DONE via recruitment cog retry pattern)

## Tasks / Subtasks

- [x] Task 1: Standardize DM error handling across all flows (AC: #3)
  - [x] 1.1 Fixed tickets.py: booster assigned DM (line 839), customer assigned DM (line 854), booster order ready DM (line 984), customer boost starting DM (line 1001) — all now log on Forbidden
  - [x] 1.2 Fixed tickets.py: progress update `except Exception: pass` → Forbidden + HTTPException logging (line 1633)
  - [x] 1.3 Fixed recruitment.py: invitation expiry DM (line 925) — now logs on Forbidden vs HTTPException separately
  - [x] 1.4 Verified all 20 DM flows now log warnings on Forbidden

- [x] Task 2: Add web platform links to DM embeds (AC: #2)
  - [x] 2.1 Booster payout DM: added [Earnings Dashboard] link
  - [x] 2.2 Booster assigned DM (order ready): added [View on website] /booster/assigned link
  - [x] 2.3 Customer boost starting DM: added [View on website] /lookup?order={order_number} link
  - [x] 2.4 Customer assigned DM (roll winner): added [View on website] /lookup?order={order_number} link
  - [x] 2.5 Customer cancellation DM: added [Order again] /services link
  - [x] 2.6 Booster welcome DM: added [Open Booster Dashboard] link
  - [x] 2.7 Advertiser welcome DM: added [Open Advertiser Dashboard] link

- [x] Task 3: Verify notification gaps (AC: #1)
  - [x] 3.1 Verified: pre-assigned booster already gets "Order Ready to Start!" DM when payment confirmed (tickets.py check_orders_task)
  - [x] 3.2 Verified: reassignment handled via handle_notification webhook (generic status change DM to customer)

## Dev Notes

### Error Handling Standard Pattern
All DM sends should follow:
```python
try:
    await user.send(embed=embed)
except discord.Forbidden:
    logger.warning("[Module] Cannot DM %s - DMs disabled", user_id)
except discord.HTTPException as e:
    logger.error("[Module] Failed to DM %s: %s", user_id, e)
```

### Web Platform Links
Use `Config.FRONTEND_URL` (available in bot config) to build links:
- Order lookup: `{FRONTEND_URL}/lookup?order={order_number}`
- Booster dashboard: `{FRONTEND_URL}/booster/dashboard`
- Booster earnings: `{FRONTEND_URL}/booster/earnings`
- Advertiser dashboard: `{FRONTEND_URL}/advertiser/dashboard`

### Key Files
- `bot/main.py` — webhook DM handlers (14 flows)
- `bot/cogs/tickets.py` — order roll, cancellation, progress DMs (6 flows)
- `bot/cogs/recruitment.py` — invitation DMs (2 flows)
- `bot/cogs/applications.py` — approval/rejection DMs (2 flows)
- `bot/cogs/utilities.py` — welcome, payment deadline DMs (2 flows)

### Current DM Inventory (20 flows)
| # | Flow | Recipient | Error Handling | Has Link |
|---|------|-----------|---------------|----------|
| 1-8 | Webhook handlers (main.py) | Various | All good | 2/8 have links |
| 9-10 | Recruitment invites | Booster | Good + retry | No links |
| 11-16 | Tickets cog | Customer/Booster | 4 silent failures | No links |
| 17-20 | Utilities + Applications | Members | All good | No links |

## Dev Agent Record

### Agent Model Used

### Debug Log References

### Completion Notes List

### File List
