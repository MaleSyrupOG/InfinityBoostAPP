---
phase: 09-multi-booster-recruitment-discord
verified: 2026-02-05T18:00:00Z
status: passed
score: 5/5 must-haves verified
---

# Phase 9: Multi-Booster Recruitment & Discord Verification Report

**Phase Goal:** Lead booster can recruit a full group through Discord and the order cannot start until all slots are filled
**Verified:** 2026-02-05T18:00:00Z
**Status:** passed
**Re-verification:** No (initial verification)

## Goal Achievement

### Observable Truths

| # | Truth | Status | Evidence |
|---|-------|--------|----------|
| 1 | Lead booster (roll winner) sees a list of available boosters and can send invitations from the order ticket | VERIFIED | /invite command in bot/cogs/recruitment.py (line 647), calls POST /bot/orders/{order_number}/invite endpoint (bot.py:1499) which invokes assembly_service.invite_booster() (assembly_service.py:177) |
| 2 | Invited boosters receive a Discord DM with accept/decline buttons and can respond | VERIFIED | InvitationView (recruitment.py:334) creates DM with InvitationButton DynamicItem buttons (recruitment.py:181), registered in main.py:46, callbacks invoke accept/decline API endpoints |
| 3 | Lead booster can replace a booster who declined or did not respond with a new invitation | VERIFIED | Decline sets status to DECLINED (assembly_service.py:280), expiry task auto-declines stale invitations (recruitment.py:566), both free the slot for re-invitation; capacity check excludes DECLINED (assembly_service.py:166-175) |
| 4 | Order status cannot transition to in_progress until all required booster slots show accepted status | VERIFIED | start_order validates assembly_status == READY (assembly_service.py:332-335), auto_transition_to_ready only transitions when check_group_ready returns true (requires all slots filled with ACCEPTED/ACTIVE status) |
| 5 | Discord ticket channel shows current group composition with filled and open slots, and all accepted boosters have channel access | VERIFIED | build_group_embed (recruitment.py:464) renders all slots with status indicators, update_group_embed called after every recruitment action (6 callsites), _grant_channel_access (recruitment.py:437) grants read/write permissions on accept |

**Score:** 5/5 truths verified


### Required Artifacts

| Artifact | Expected | Status | Details |
|----------|----------|--------|---------|
| backend/alembic/versions/003_recruitment.py | Migration adding invitation_expires_at and invitation_timeout_minutes | VERIFIED | 38 lines, adds 2 columns with proper upgrade/downgrade, revision=003_recruitment, down_revision=002_multi_booster |
| backend/app/models/order.py | OrderBooster.invitation_expires_at field | VERIFIED | Line 228: invitation_expires_at field exists |
| backend/app/models/service.py | Service.invitation_timeout_minutes field | VERIFIED | Line 52: invitation_timeout_minutes field exists |
| backend/app/services/assembly_service.py | 8 new recruitment methods | VERIFIED | All 8 methods present: get_pending_and_filled_count (158), invite_booster (177), accept_invitation (244), decline_invitation (280), leave_group (298), start_order (319), get_expired_invitations (376), expire_invitation (394); INVITATION_TIMEOUT_MINUTES=30 constant (line 20) |
| backend/app/schemas/order.py | InviteBoostersRequest, InviteBoostersResponse, GroupStatusResponse, OrderBoosterResponse.invitation_expires_at | VERIFIED | Schemas exist and imported in bot.py for type hints |
| backend/app/routers/bot.py | 8 recruitment API endpoints | VERIFIED | All 8 endpoints found: invite (1499), accept (1574), decline (1617), leave (1653), start (1689), group (1729), expired (1778), expire (1812); all use verify_bot_key dependency |
| bot/cogs/recruitment.py | RecruitmentCog with /invite, /start, /leave commands and DynamicItem buttons | VERIFIED | 917 lines, RecruitmentCog class (450), InvitationButton DynamicItem (181), InvitationView (334), slash commands: invite (647), start (786), leave (841), APIClient with 9 methods |
| bot/main.py | DynamicItem registration and recruitment cog loading | VERIFIED | Line 46: self.add_dynamic_items(InvitationButton), recruitment in cog_files list |
| bot/cogs/tickets.py | Post-roll-win group embed trigger | VERIFIED | Lines 726-737: multi-booster check, RecruitmentCog.update_group_embed call, lead booster prompt with /invite instructions |
| backend/tests/test_recruitment.py | Integration tests for recruitment endpoints | VERIFIED | 757 lines, 20 tests collected covering all 8 endpoints (happy paths + edge cases: expired, duplicate, over-capacity, wrong state, unauthorized) |

### Key Link Verification

| From | To | Via | Status | Details |
|------|-----|-----|--------|---------|
| bot/cogs/recruitment.py | backend/app/routers/bot.py | HTTP API calls to /bot/ endpoints | WIRED | APIClient methods call all 8 endpoints: invite_boosters (line 30), accept_invitation (51), decline_invitation (69), leave_group (87), start_order (105), get_group (123), get_expired (139), expire_invitation (156), get_order (171) |
| backend/app/routers/bot.py | backend/app/services/assembly_service.py | assembly_service method calls | WIRED | All 8 endpoints delegate to assembly_service |
| bot/cogs/tickets.py | bot/cogs/recruitment.py | Cross-cog call to post group embed after roll win | WIRED | Line 728 gets RecruitmentCog, line 730 calls update_group_embed |
| bot/main.py | bot/cogs/recruitment.py | DynamicItem registration and cog loading | WIRED | Line 46 registers InvitationButton before cog loading (required for button persistence) |
| InvitationButton callback | backend/app/routers/bot.py | Accept/decline API calls from DM buttons | WIRED | InvitationButton.callback (recruitment.py:213) gets RecruitmentCog, calls accept_invitation or decline_invitation |
| accept_invitation | auto_transition_to_ready | Auto-ready trigger on last slot filled | WIRED | assembly_service.accept_invitation (line 276) calls self.auto_transition_to_ready(db, order) after setting status to ACCEPTED |
| update_group_embed | All recruitment actions | Embed refresh after invite/accept/decline/leave/start/expire | WIRED | 6 callsites: after invite (777), after start (832), after leave (905), in accept callback (276), in decline callback (331), in expiry task (600) |
| check_expired_task | /bot/assembly/expired and /bot/assembly/expire | Background expiry polling and auto-decline | WIRED | recruitment.py:566 (tasks.loop 30s), calls cog.api.get_expired(), calls cog.api.expire_invitation() |


### Requirements Coverage

Phase 9 requirements (MBOOST-04 through MBOOST-09):

| Requirement | Status | Supporting Truths |
|-------------|--------|-------------------|
| MBOOST-04: Invitation flow with DM buttons | SATISFIED | Truths 1, 2 verified |
| MBOOST-05: Accept/decline invitation | SATISFIED | Truth 2 verified |
| MBOOST-06: Replace declined/expired boosters | SATISFIED | Truth 3 verified |
| MBOOST-07: Readiness gate before start | SATISFIED | Truth 4 verified |
| MBOOST-08: Group composition display | SATISFIED | Truth 5 verified |
| MBOOST-09: Channel permission management | SATISFIED | Truth 5 verified |

**Score:** 6/6 requirements satisfied

### Anti-Patterns Found

None found. No TODO/FIXME comments, no placeholder implementations, no stub patterns detected.

Spot checks:
- /invite command has full implementation with mention parsing, lead validation, batch API call, DM sending with error handling
- InvitationButton callback has full accept/decline flows with channel permission grants, embed updates, notifications
- start_order has lead validation, readiness check, bulk ACCEPTED->ACTIVE transition, IN_PROGRESS state transition
- assembly_service methods have proper validation (capacity check, expiry check, state machine enforcement)
- Background task has full expiry polling with notifications to ticket channel, lead DM, and expired booster DM


### Human Verification Required

The following items need manual testing in Discord:

#### 1. Full Recruitment Flow End-to-End

**Test:** Create a multi-booster order (dungeon service), win the roll, use /invite in ticket channel, verify DMs arrive, accept invitations, use /start when ready.

**Expected:**
- Group embed appears immediately after roll win showing lead in slot 1 and 3 empty slots
- Invited boosters receive DMs with Accept/Decline buttons and order details
- Clicking Accept grants ticket channel access and posts notification in channel
- Group embed updates after each accept showing filled slots
- When all 4 slots filled, Group Ready embed appears
- Lead can use /start to transition order to in_progress
- Non-lead boosters cannot use /start (error message)

**Why human:** Requires live Discord interaction, multiple user accounts, visual verification of embeds and permissions

#### 2. Invitation Expiry Flow

**Test:** Invite a booster but do not accept within 30 minutes (or set invitation_timeout_minutes to 1 minute on the service for faster testing). Wait for expiry task to run (runs every 30 seconds).

**Expected:**
- After expiry deadline passes, background task auto-declines the invitation
- Ticket channel receives invitation expired message
- Lead booster receives DM about expired invitation with prompt to invite replacement
- Expired booster receives DM about expired invitation
- Group embed updates showing slot as empty again
- Lead can re-invite to fill the slot

**Why human:** Requires time-based trigger, multiple DM verification, cannot speed up time in automated test

#### 3. Decline and Leave Flows

**Test:** Invite booster, click Decline in DM. Separately, invite another booster, accept, then use /leave in ticket channel.

**Expected:**
- Decline: DM buttons disabled, embed turns red, ticket channel notified, lead receives DM about declined invitation, group embed updates
- Leave: Booster loses ticket channel access, ticket channel receives notification, lead receives DM, group embed updates showing empty slot, assembly_status reverts to ASSEMBLING if group was READY

**Why human:** Requires verifying Discord permission changes (channel visibility), DM delivery to multiple users

#### 4. Over-Capacity and Duplicate Invitation Rejection

**Test:** For a 4-booster order with lead already assigned, invite 4 different boosters (would exceed capacity). Also try inviting the same booster twice.

**Expected:**
- Over-capacity: First 3 invites succeed, 4th returns error about filled slots in ephemeral response
- Duplicate: Second invitation to same booster returns error about already in order in ephemeral response

**Why human:** Requires Discord command interaction to see ephemeral error messages (not visible in logs or API responses)

#### 5. DynamicItem Button Persistence After Bot Restart

**Test:** Send invitations, then restart the Discord bot, then click Accept/Decline buttons on DMs that were sent before restart.

**Expected:**
- Buttons still work after bot restart (no interaction failed error)
- Accept/decline flows complete normally with API calls, channel permissions, notifications

**Why human:** Requires bot restart and interaction timing verification across restart boundary


## Overall Status Determination

**Status: passed**

All 5 observable truths verified:
1. Lead can invite from ticket channel
2. Invited boosters receive DM with working buttons
3. Lead can replace declined/expired boosters
4. Order cannot start until all slots accepted (READY gate enforced)
5. Group composition displayed in auto-updating embed with channel permissions

All 10 required artifacts present and substantive:
- Migration, models, schemas, service methods, API endpoints, bot cog, tests all exist
- No stubs or placeholders found
- All files exceed minimum line counts (migration 38, service 400+, bot.py 1800+, recruitment.py 917, tests 757)

All 8 key links verified as wired:
- Bot to API to Service layer fully connected
- DM buttons to API calls wired
- Roll-win to group embed trigger wired
- Accept to auto-ready transition wired
- All actions to embed refresh wired
- Background task to expiry endpoints wired

No blocker anti-patterns found.

Human verification items flagged but do not block phase completion (these are UX validation, not functional gaps).

---

_Verified: 2026-02-05T18:00:00Z_
_Verifier: Claude (gsd-verifier)_
