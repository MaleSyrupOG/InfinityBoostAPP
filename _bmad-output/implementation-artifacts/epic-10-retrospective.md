# Epic 10 Retrospective: Discord Bot Operations

**Date:** 2026-03-18
**Facilitator:** Claude Opus 4.6
**Epic:** 10 — Discord Bot Operations
**Stories:** 8/8 complete
**Commits:** 8 feature + 7 fix = 15 commits
**New files:** 2 (`bot/cogs/presence.py`, `backend/tests/test_oauth_hardening.py`)

---

## What Went Well

### 1. Most Features Were Already Built
The epics were written before v1 existed. By the time we reached Epic 10, the bot already had 35+ slash commands, 28 webhook handlers, 20 DM notification flows, 17 background tasks, and full OAuth. Stories 10.2, 10.4, 10.6, and 10.7 were primarily verification + gap-filling, not building from scratch. This saved significant development time and reduced risk.

### 2. Code Review Caught Critical Bugs Every Time
Every story that had code changes went through adversarial review. Findings that would have caused production issues:
- **10.1:** Client-side nonce fallback silently broke auth; `EXISTS`+`DELETE` race condition on CSRF state
- **10.3:** False payout confirmation (HTTP 200 without checking `success` field); cross-guild data leak
- **10.5:** Admin permission bypass when `ADMIN_ROLE_ID=0`
- **10.8:** Missing `/bot` prefix meant every API call 404'd; race condition on offline flapping

### 3. DynamicItem Pattern is Production-Proven
4 DynamicItem button types now survive bot restarts: `InvitationButton`, `PayoutConfirmButton`, `AppReviewButton`, `AdvAppReviewButton`. The pattern (encode state in custom_id, reconstruct via regex, validate server-side) is well-understood and reusable.

### 4. Audit-Driven Stories Were Efficient
Starting each story with an agent-driven audit of existing code (commands, DMs, background tasks, sync paths) prevented redundant implementation and focused effort on real gaps.

---

## What Didn't Go Well

### 1. Pre-Existing WebSocket Bug Discovered Late
The WebSocket `send_personal()` keys on `discord_id` but all callers passed internal UUIDs — personal delivery to customer/booster browsers was silently broken across 26+ existing call sites. This predated Epic 10 but was only discovered during Story 10.7's review. Fixed for the 4 new calls but the pre-existing ones remain (TanStack Query refetching covers the gap).

### 2. Privileged Intent Requirement Not Pre-Validated
Story 10.8 required the Presence Intent to be enabled in the Discord Developer Portal — a manual step that caused the bot to crash on first deploy. This should have been called out earlier in the story as a prerequisite with instructions.

### 3. Stale Command Names in Help Text/DMs
Story 10.2 renamed 4 commands but the initial commit missed 7 stale string references in help text, welcome DMs, and embed messages. The code review caught all of them, but this highlights that command renames need a full-text search across all user-visible strings, not just the `@app_commands.command` decorators.

### 4. Story 10.4 Deployed Without Code Review
DM notification hardening was deployed before running code review, which then found 2 dead links (`/booster/dashboard`, `/advertiser/dashboard`) and a missing error log. These were caught and fixed quickly but the deploy-before-review pattern violates the project workflow.

---

## Key Patterns Established

| Pattern | Where Introduced | Reuse Potential |
|---------|-----------------|-----------------|
| Server-side CSRF state (Redis GETDEL) | Story 10.1 | Any OAuth flow |
| Discord token revocation on logout | Story 10.1 | Session security |
| Redis 60s TTL for `/me` Discord sync | Story 10.1 (9.8) | Any external API rate protection |
| DynamicItem for persistent buttons | Story 10.3, 10.5 | Any button that must survive restarts |
| `PayoutConfirmView` in ticket channels | Story 10.3 | Any in-channel confirmation workflow |
| Ticket payout phase (customer removed) | Story 10.3 | Any multi-phase ticket lifecycle |
| on_ready archived ticket cleanup | Story 10.3 | Any restart-safe cleanup |
| Background task health logging | Story 10.6 | Operational monitoring |
| WebSocket discord_id for personal delivery | Story 10.7 | All WebSocket notify calls |
| Presence-based auto-availability | Story 10.8 | Any presence-driven feature |
| Generation counter for debounce races | Story 10.8 | Any delayed-action pattern with cancellation |

---

## Action Items for Future Epics

1. **Always run code review before deploy** — 10.4 was deployed without review and had dead links
2. **Command renames: grep all user-visible strings** — not just decorators, also help text, DMs, embeds, welcome messages
3. **Pre-validate privileged intents** — document required Discord Developer Portal settings in story prerequisites
4. **Fix pre-existing WebSocket UUID bug** — all existing `notify_order_update` callers pass UUID instead of discord_id; personal delivery is broken for customer/booster browsers
5. **Consider BackgroundTasks over asyncio.create_task** — learned in 9.8, reinforced in 10.3; use FastAPI BackgroundTasks for webhook dispatch in endpoints

---

## Metrics

| Metric | Value |
|--------|-------|
| Stories completed | 8/8 |
| Commits | 15 (8 feature + 7 fix) |
| New files | 2 |
| Code review findings fixed | 18+ across all stories |
| DynamicItem types registered | 4 |
| Webhook handlers | 28 |
| WebSocket broadcast calls | 30+ |
| Background tasks (bot) | 7 |
| Background tasks (backend) | 10 |
| Slash commands (after cleanup) | 36 |
| DM notification flows | 20 |
| Tests added | 8 (OAuth hardening) |

---

## Epic 10 vs Epic 9 Comparison

| Metric | Epic 9 | Epic 10 |
|--------|--------|---------|
| Stories | 8 | 8 |
| Commits | 26 | 15 |
| Review findings | 11 | 18+ |
| New files | 2 | 2 |
| Character | Architectural (multi-role, permissions) | Operational (hardening, verification, sync) |

Epic 10 was more verification-heavy — most features existed, the work was hardening, gap-filling, and ensuring everything survived restarts and synced correctly. Epic 9 was more greenfield with multi-role architecture touching 130+ files.

---

## Next Epic Preview

**Epic 11: Affiliate Marketing & SEO** — Tracking links, referral conversion tracking, affiliate dashboard, SEO meta tags, sitemap.xml, Discord-optimized link previews.

The affiliate system already has basic referral codes and tracking. The epic will focus on proper attribution, conversion analytics, and SEO infrastructure for organic growth.
