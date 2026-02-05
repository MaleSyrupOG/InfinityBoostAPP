---
phase: "09"
plan: "03"
subsystem: discord-bot
tags: [discord.py, DynamicItem, slash-commands, recruitment, multi-booster]

dependency-graph:
  requires: ["09-02"]
  provides: ["recruitment-cog", "invitation-dm-buttons", "invite-start-leave-commands"]
  affects: ["09-04", "09-05"]

tech-stack:
  added: []
  patterns: ["DynamicItem for persistent DM buttons", "cog-local APIClient thin wrapper"]

key-files:
  created:
    - bot/cogs/recruitment.py
  modified:
    - bot/main.py

decisions:
  - id: "09-03-D1"
    description: "Production enum values are UPPERCASE -- lead check uses b.get('role') == 'LEAD' not 'lead'"
  - id: "09-03-D2"
    description: "InvitationButton regex uses [a-f0-9\\-]+ for UUID matching in custom_id template"
  - id: "09-03-D3"
    description: "DynamicItem registered in setup_hook BEFORE cog loading to ensure button callbacks work on restart"
  - id: "09-03-D4"
    description: "Channel permission revocation on /leave uses overwrite=None to fully remove the override"
  - id: "09-03-D5"
    description: "Helper functions extracted as module-level for reuse: resolve_order_number, _is_admin, _find_lead_in_group, _grant_channel_access"

metrics:
  duration: "~3 min"
  completed: "2026-02-05"
---

# Phase 9 Plan 3: Discord Recruitment Cog Summary

RecruitmentCog with /invite, /start, /leave slash commands and DynamicItem-based DM accept/decline buttons

## What Was Done

### Task 1: RecruitmentCog with slash commands and API client (f394929)

Created `bot/cogs/recruitment.py` with:

- **APIClient**: 9 methods matching Plan 02 backend endpoints (invite_boosters, accept_invitation, decline_invitation, leave_group, start_order, get_group, get_expired, expire_invitation, get_order)
- **InvitationButton**: DynamicItem[discord.ui.Button] with regex template `invite:(?P<action>accept|decline):(?P<ob_id>[a-f0-9\-]+)` for persistent DM buttons
- **InvitationView**: Wraps accept + decline buttons for DM delivery
- **/invite**: Parses mentions via regex, validates lead/admin, calls batch invite API, sends DMs with InvitationView, reports per-booster results
- **/start**: Validates lead identity, calls start_order API, posts announcement embed in ticket channel
- **/leave**: Finds caller in group, calls leave_group API, revokes channel permissions, notifies channel and DMs lead
- **Helper functions**: resolve_order_number (channel name to WOW-NNNN), _is_admin, _find_caller_in_group, _find_lead_in_group, _disable_buttons, _grant_channel_access

### Task 2: DynamicItem registration and cog loading (b4a20f2)

Updated `bot/main.py`:

- Registered InvitationButton DynamicItem in setup_hook BEFORE cog loading
- Added "recruitment" as 8th cog in cog_files list

## Button Interaction Flow

1. Lead uses `/invite @user1 @user2` in ticket channel
2. Backend creates OrderBooster records with INVITED status
3. Bot sends DM to each invited booster with Accept/Decline buttons
4. Booster clicks Accept -> DynamicItem callback -> API call -> channel access granted -> channel notified
5. Booster clicks Decline -> DynamicItem callback -> API call -> channel notified -> lead DM'd
6. When all slots filled (group_ready=true), "Group Ready" embed posted
7. Lead uses `/start` -> order transitions to IN_PROGRESS

## Deviations from Plan

None -- plan executed exactly as written.

## Decisions Made

| ID | Decision | Rationale |
|----|----------|-----------|
| 09-03-D1 | UPPERCASE enum values in role checks | Production enum values are UPPERCASE (documented in MEMORY.md) |
| 09-03-D2 | UUID regex `[a-f0-9\-]+` in DynamicItem template | Matches standard UUID format with hyphens |
| 09-03-D3 | DynamicItem registered before cog loading | Required so button callbacks work immediately on restart |
| 09-03-D4 | `overwrite=None` for channel permission revocation | Fully removes the permission override rather than setting deny |
| 09-03-D5 | Module-level helper functions | Reusable across cog methods and DynamicItem callback |

## Next Phase Readiness

Plan 09-04 (expiry background task and group status embeds) can proceed. The recruitment cog provides the APIClient methods for expire_invitation and get_expired needed by the expiry task.

## Commits

| Hash | Message |
|------|---------|
| f394929 | feat(09-03): recruitment cog with slash commands and API client |
| b4a20f2 | feat(09-03): register DynamicItem and load recruitment cog in main.py |
