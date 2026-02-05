# Phase 9: Multi-Booster Recruitment & Discord - Context

**Gathered:** 2026-02-05
**Status:** Ready for planning

<domain>
## Phase Boundary

Lead booster recruits a full group through Discord slash commands and DM buttons. Invited boosters accept/decline via DM. Order cannot transition to in_progress until all required slots are filled and the lead confirms /start. This phase delivers the recruitment interaction layer on top of the Phase 8 data model. Payout calculations and admin dashboard display are Phase 10.

</domain>

<decisions>
## Implementation Decisions

### Recruitment flow
- Lead booster manually mentions Discord users to invite (no auto-generated eligibility list)
- Bot validates that mentioned users are registered boosters before sending invitations
- Invitations triggered via `/invite @user1 @user2 ...` slash command in the order's ticket channel
- Batch invites supported: up to remaining open slots in one command
- Strict slot limit: cannot invite more boosters than open slots
- Lead booster auto-fills one slot (the lead slot) upon winning the roll; recruits for remaining (N-1) slots
- Both lead boosters (via Discord) and admins (via Discord or dashboard) can invite boosters

### Invitation lifecycle
- Invited booster receives a Discord DM with: order type, service name, customer realm/faction, and Accept/Decline buttons
- Invitations expire after a configurable timeout per service type (stored on service model)
- On expiry: invitation auto-declines, lead gets notified in ticket channel
- Buttons disabled immediately after booster responds; DM message updated to show their choice
- Accepted boosters get ticket channel access immediately (not deferred to full assembly)
- Booster can leave group via `/leave` command; slot reopens, lead notified
- When a booster declines or invitation expires: notification in ticket channel AND DM to lead booster

### Ticket channel UX
- Single auto-updating embed message showing all group slots (posted immediately after roll win)
- Each slot shows: Discord @username, role (Lead/Member), status (Accepted/Invited/Empty)
- Progress counter in embed footer: "2/4 slots filled"
- Customer can see the group assembly embed (visible in ticket channel)
- Booster Discord names shown to customer (no anonymization)
- Boosters who leave via `/leave` lose ticket channel access immediately
- Only admins can force-remove (kick) an accepted booster; lead cannot kick

### Readiness gate & edge cases
- When all slots filled, bot announces in ticket but lead must confirm with `/start` command before order transitions to IN_PROGRESS
- If a booster leaves after group was full but before `/start`: assembly drops back to ASSEMBLING state, lead finds replacement
- Once order is IN_PROGRESS, `/leave` is disabled; only admin can intervene
- Configurable assembly timeout: if group not assembled within threshold, admin gets alerted and order flagged
- Single-booster orders (required_boosters=1) use the same unified flow: roll winner auto-fills the only slot, still requires `/start`

### Command design
- All new commands are Discord slash commands: `/invite`, `/start`, `/leave`
- No text-prefix fallback; slash commands with autocomplete and validation

### Claude's Discretion
- Exact embed color scheme and formatting
- Slash command parameter validation error messages
- Assembly timeout default value and storage mechanism
- How admin invite works (separate slash command vs web dashboard API)
- DM message embed styling and layout
- Expiry check mechanism (background task interval vs on-demand check)

</decisions>

<specifics>
## Specific Ideas

- Group embed should appear immediately after roll win showing lead in slot 1 and empty remaining slots, prompting the lead to start inviting
- DM buttons use discord.py DynamicItem pattern (noted in Phase 8 blockers as available in discord.py 2.6.4)
- `/start` posts a simple announcement in the ticket: "Boost started!" -- no DM blast to members
- Invitation DM should show enough order context (type, service, realm) for the booster to make an informed decision without visiting the website

</specifics>

<deferred>
## Deferred Ideas

None -- discussion stayed within phase scope

</deferred>

---

*Phase: 09-multi-booster-recruitment-discord*
*Context gathered: 2026-02-05*
