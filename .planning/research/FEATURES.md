# Feature Landscape: Multi-Booster Order System

**Domain:** WoW boosting platform -- group order management
**Researched:** 2026-02-03
**Confidence:** MEDIUM (codebase analysis HIGH, external patterns MEDIUM, Discord UX patterns MEDIUM)

---

## Current System Analysis

Before defining features, the current data model and flow constraints must be documented because every multi-booster feature is additive to an existing live system.

### Current Order Model (Single Booster)

```
Order
  - booster_id: UUID FK -> users.id (nullable, single booster)
  - roll_winner_id: UUID FK -> users.id (nullable)
  - status: PENDING -> CONFIRMED -> ROLLING -> IN_PROGRESS -> COMPLETED
  - total_gold: BigInteger
  - discord_channel_id: str (one ticket channel per order)
```

**Critical constraint:** `booster_id` is a single FK. The entire payout system, roll system, ticket system, and admin commands assume one booster per order. This is the fundamental schema change required.

### Current Payout Model

```
Booster: 65% of total_gold
Advertiser (if present): 30% of total_gold
Server (no advertiser): 35% of total_gold
Server (with advertiser): 5% of total_gold
```

All payout calculations reference `order.booster_id` (singular) and `order.total_gold`. The `BoosterPayment` model ties one booster to one payment record.

### Current Roll Flow

1. Background task detects `CONFIRMED` orders without `booster_id`
2. Posts embed with Roll button to order channel
3. Boosters click Roll -> backend registers roll (1-100)
4. 10 seconds after first roll, highest roll wins
5. Winner becomes `order.booster_id`, status -> `IN_PROGRESS`
6. Single ticket channel created with winner + customer

### Service Categories Requiring Multiple Boosters

| Category | Team Size | Players Needed | Boosters Needed |
|----------|-----------|----------------|-----------------|
| MYTHIC_PLUS | 5-player dungeon | 5 total | 4 boosters + 1 customer |
| PVP (3v3) | 3-player arena | 3 total | 2 boosters + 1 customer |
| PVP (2v2) | 2-player arena | 2 total | 1 booster + 1 customer |
| RAID | 10-25 players | varies | Out of scope for v1 |
| LEVELING | Solo | 1 | 1 booster (no change) |
| ACHIEVEMENT | Solo/varies | 1 | 1 booster (no change) |

**Implication:** Multi-booster is only needed for specific service configurations. The system must support BOTH single-booster and multi-booster orders simultaneously. The `required_boosters` count should be derivable from service category + options (e.g., PvP bracket).

---

## Table Stakes

Features required for multi-booster to be minimally functional. Missing any of these means the feature cannot ship.

| # | Feature | Why Expected | Complexity | Confidence |
|---|---------|--------------|------------|------------|
| T1 | **OrderBooster junction table** | Cannot assign multiple boosters to one order with a single FK | Medium | HIGH |
| T2 | **Service-level booster count configuration** | System must know how many boosters an order needs (4 for M+, 2 for 3v3, 1 for solo) | Low | HIGH |
| T3 | **Group assembly state machine** | Need to track whether group is forming, ready, or failed -- separate from order status | High | HIGH |
| T4 | **Lead booster designation** | One booster wins roll and recruits others -- the "lead" has accountability for filling the group | Low | HIGH |
| T5 | **Invitation flow (invite/accept/decline)** | Lead must invite specific boosters; invitees must accept or decline | High | HIGH |
| T6 | **Group readiness gate** | Order cannot transition to IN_PROGRESS until all booster slots are filled | Medium | HIGH |
| T7 | **Equal payout split calculation** | `booster_share = (total_gold * 0.65) / num_boosters` for each booster | Medium | HIGH |
| T8 | **Multi-booster ticket channel** | Ticket must include ALL assigned boosters, not just one | Medium | HIGH |
| T9 | **Backward compatibility with single-booster orders** | Solo services (leveling, 2v2, achievements) must continue working unchanged | Medium | HIGH |
| T10 | **Discord notification for all group members** | Each booster in the group must receive DM notifications for assignment, payout, completion | Low | HIGH |

---

## Detailed Feature Specifications

### T1: OrderBooster Junction Table

**Data model change:**

```
NEW TABLE: order_boosters
  - id: UUID PK
  - order_id: UUID FK -> orders.id
  - user_id: UUID FK -> users.id
  - role: ENUM (lead, member)
  - status: ENUM (invited, accepted, declined, removed)
  - invited_at: DateTime
  - responded_at: DateTime (nullable)
  - payout_amount: BigInteger (nullable, calculated when order completes)
  - UNIQUE(order_id, user_id)

MODIFY TABLE: orders
  - KEEP booster_id (for backward compat with single-booster orders, or repurpose as lead_booster_id)
  - ADD: required_boosters: Integer (default 1)
  - ADD: group_status: ENUM (not_applicable, assembling, ready, disbanded)
```

**Migration strategy:** The existing `booster_id` FK on orders should be preserved as `lead_booster_id` (rename via Alembic migration). When `required_boosters = 1`, the system behaves exactly as today. When `required_boosters > 1`, the junction table is the source of truth for who is on the order.

**Why this approach:** A junction table is the standard relational pattern for many-to-many relationships. Storing multiple booster IDs in a JSONB column would break referential integrity, make joins difficult, and prevent proper indexing. The junction table also naturally supports per-booster status tracking (invited/accepted/declined) and per-booster payout records.

**Confidence:** HIGH -- standard relational modeling, no external verification needed.

### T2: Service-Level Booster Count Configuration

**Data model change:**

```
MODIFY TABLE: services
  - ADD: default_boosters_required: Integer (default 1)

MODIFY TABLE: service_options (or add to selected_options logic)
  - Some options may change booster count (e.g., PvP bracket: 2v2 = 1 booster, 3v3 = 2 boosters)
```

**Logic:** When an order is created, `required_boosters` is derived from:
1. Service's `default_boosters_required` (e.g., MYTHIC_PLUS = 4)
2. Option overrides (e.g., PvP bracket selection changes the count)
3. Admin override (admin can manually set booster count for custom orders)

**Confidence:** HIGH -- simple integer column addition, follows existing service option pattern.

### T3: Group Assembly State Machine

The group assembly lifecycle is orthogonal to the order status lifecycle and should be tracked separately.

**States:**

```
NOT_APPLICABLE  -- Single-booster order, no group assembly needed
ASSEMBLING      -- Lead booster won roll, inviting members
READY           -- All slots filled, all members accepted
IN_PROGRESS     -- Group is actively boosting (mirrors order.status)
DISBANDED       -- Group fell apart (too many declines, lead abandoned)
```

**State transitions:**

```
Order confirmed + required_boosters = 1:
  group_status = NOT_APPLICABLE (skip group assembly entirely)

Order confirmed + required_boosters > 1:
  Roll winner assigned as lead -> group_status = ASSEMBLING

ASSEMBLING:
  Lead invites booster -> OrderBooster row created (status=invited)
  Booster accepts -> OrderBooster.status = accepted
  Booster declines -> OrderBooster.status = declined, slot reopened
  All slots filled (all accepted) -> group_status = READY
  Timeout (configurable, e.g., 30 min) without full group -> WARN lead
  Extended timeout (e.g., 2 hours) -> admin notified, option to DISBAND
  Lead explicitly abandons -> group_status = DISBANDED

READY:
  Admin or lead confirms start -> order.status = IN_PROGRESS, group_status = IN_PROGRESS
  Member drops before start -> group_status = ASSEMBLING (slot reopened)

DISBANDED:
  Admin can re-roll the order or manually assign
  Order returns to CONFIRMED status for fresh roll
```

**Key edge cases:**

1. **Lead booster goes AFK during assembly:** Timeout mechanism required. After configurable period (suggest 30 min), send reminder. After extended period (suggest 2 hours), notify admin.
2. **All invited boosters decline:** Lead must be able to invite different boosters. No artificial limit on invite count, only on concurrent pending invites per slot.
3. **Booster accepts then changes mind:** An "accepted" member can be removed by lead or admin. This returns the slot to open.
4. **Lead wants to replace themselves:** Not supported in v1. If lead cannot participate, admin disbands and re-rolls.

**Confidence:** HIGH -- state machine is a well-understood pattern. The specific timeout values will need tuning in production.

### T4: Lead Booster Designation

**Mechanism:** The roll winner becomes the lead. Lead booster responsibilities:
- Recruit other boosters from the server's booster roster
- Coordinate group start time
- Accountable for group completion

**Data representation:** `OrderBooster.role = 'lead'` for one record, `'member'` for the rest.

**Discord UX:** Lead gets a special embed in the ticket showing their recruitment panel. Only the lead (and admins) can invite boosters to the group.

**Confidence:** HIGH -- maps directly to how WoW boosting communities operate (lead recruiter model). Verified by WoW community patterns: DAWN Boosting, Boosting Buddies, and similar gold-only communities all use a lead-recruiter model where one organizer fills the group.

### T5: Invitation Flow

**User story:** Lead booster wins roll for a 4-booster M+ order. A recruitment panel appears in the order ticket. Lead clicks "Invite Booster" and selects from online boosters. Selected booster receives a DM with Accept/Decline buttons. If they accept, they are added to the group. If they decline, lead can invite someone else.

**Discord interaction design:**

```
RECRUITMENT PANEL (in order ticket channel):
  Embed showing:
    - Order details (service, character, region, gold)
    - Slots: [Lead: @LeadName] [Slot 2: OPEN] [Slot 3: OPEN] [Slot 4: OPEN]
    - Pending invites: @Booster1 (waiting...)
  Buttons:
    - [Invite Booster] -> Opens select menu of available boosters
    - [Ready to Start] -> Disabled until all slots filled, then confirms group

INVITE DM (sent to invited booster):
  Embed showing:
    - Order details
    - Lead booster name
    - Per-booster earnings: (total_gold * 0.65) / required_boosters
  Buttons:
    - [Accept] -> Adds to group, updates recruitment panel
    - [Decline] -> Frees slot, updates recruitment panel
  Timeout: 5 minutes. If no response, auto-decline.

RECRUITMENT PANEL UPDATES (after each accept/decline):
  Embed edited to show current roster state
  When all slots filled: "Ready to Start" button becomes enabled
```

**Implementation considerations:**

1. **Persistent views required.** The recruitment panel and invite DMs use buttons that must survive bot restarts. Use discord.py `DynamicItem` with custom_id patterns like `group_invite_accept:{order_id}:{user_id}`.
2. **Booster selection.** The "Invite Booster" select menu should show boosters who are:
   - Available (`is_available = True`)
   - Not already in this group
   - Not already invited (pending)
   - Have the BOOSTER role in Discord
3. **Concurrency.** If lead invites Booster A and B simultaneously, both accept -- system must handle race conditions. The junction table UNIQUE constraint on (order_id, user_id) prevents duplicates. If more acceptances come in than open slots, last-write-wins with a friendly "Group is already full" message.
4. **DM failures.** If the bot cannot DM a booster (DMs disabled), the invite fails immediately with feedback to the lead.

**Confidence:** HIGH for the interaction model. MEDIUM for DynamicItem implementation specifics -- discord.py 2.4+ supports this pattern per official examples, but integration testing is needed.

### T6: Group Readiness Gate

**Rule:** `order.status` cannot transition from `ROLLING/CONFIRMED` to `IN_PROGRESS` unless:
- `required_boosters = 1` AND `booster_id` is set (existing behavior), OR
- `required_boosters > 1` AND `group_status = READY` (all slots accepted)

**Enforcement points:**
1. Backend API: `PATCH /bot/orders/{order_number}` must validate group completeness before allowing `status = in_progress`
2. Bot background task: The check_orders_task must not auto-start multi-booster orders until group is ready
3. Admin override: Admin can force-start with partial group (emergency use, logged in audit)

**Confidence:** HIGH -- simple guard condition on an existing state transition.

### T7: Equal Payout Split

**Formula:**

```
For a completed multi-booster order:
  booster_share = floor(total_gold * 0.65 / required_boosters)

  With advertiser:
    booster_share = floor(total_gold * 0.65 / required_boosters)
    advertiser_share = floor(total_gold * 0.30)
    server_share = total_gold - (booster_share * required_boosters) - advertiser_share

  Without advertiser:
    booster_share = floor(total_gold * 0.65 / required_boosters)
    server_share = total_gold - (booster_share * required_boosters)
```

**Data model:** Each `OrderBooster` record gets a `payout_amount` field populated when the order completes. The existing `BoosterPayment` model works as-is -- admin initiates one payment per booster, each for their split share.

**Admin dashboard change:** The "Initiate Payment" flow must generate N payment records (one per booster) instead of 1. Could be a "Pay All Boosters" button that batch-creates payments.

**Edge cases:**
- **Rounding:** `floor()` division means server absorbs the remainder (at most `required_boosters - 1` gold). For a 4-booster split of 650,000g booster pool, each gets 162,500g, server absorbs 0g remainder. For odd amounts, server gets the extra gold.
- **Partial group completion:** If one booster leaves mid-run and is replaced, payout goes to the booster who was present for majority of the work. V1 recommendation: admin manually adjusts payouts in this case. Automated partial-credit is a v2 feature.

**Confidence:** HIGH -- arithmetic is straightforward. The admin UX for batch payments needs design but is not complex.

### T8: Multi-Booster Ticket Channel

**Current behavior:** `create_order_ticket()` grants read/write permissions to one booster + customer + admin.

**Required change:** When `required_boosters > 1`, grant permissions to ALL accepted boosters in the group.

**Implementation:**

```python
# In create_order_ticket or update when group changes:
for order_booster in order.order_boosters:
    if order_booster.status == 'accepted':
        member = guild.get_member(int(order_booster.user.discord_id))
        if member:
            overwrites[member] = discord.PermissionOverwrite(
                read_messages=True,
                send_messages=True,
                attach_files=True
            )
```

**Timing:** Ticket channel is NOT created when the lead wins the roll. It is created when group_status transitions to READY (all members accepted). This avoids creating channels for groups that never assemble.

**Dynamic member addition:** If a member is replaced during the assembling phase, channel permissions update accordingly when the group reaches READY.

**Confidence:** HIGH -- direct extension of existing Discord channel permission code.

### T9: Backward Compatibility

**Critical requirement:** Single-booster orders (leveling, 2v2, achievements) must work exactly as they do today.

**Strategy:**
- `required_boosters` defaults to 1 on all existing orders (Alembic migration with default)
- `group_status` defaults to `NOT_APPLICABLE` for existing orders
- When `required_boosters = 1`: existing roll flow, existing ticket creation, existing payout -- no change
- The `booster_id` / `lead_booster_id` FK continues to work for single-booster orders
- All existing API endpoints maintain their contracts; multi-booster data is additive

**Testing requirement:** Regression tests must cover the single-booster happy path end-to-end after multi-booster changes are deployed.

**Confidence:** HIGH -- additive schema changes with defaults preserve existing behavior.

### T10: Discord Notifications for All Group Members

**Current:** Roll winner gets a DM. Customer gets a DM. Admin sees ticket.

**Required for multi-booster:**
- Lead wins roll -> Lead gets DM (existing behavior)
- Each invited booster gets invite DM (new)
- Each accepted booster gets "You're in the group" DM (new)
- When group is READY and order starts -> All boosters get "Order starting" DM (new)
- When order completes -> All boosters get "Order complete" DM with their payout amount (new)
- When order is cancelled -> All boosters get "Order cancelled" DM (new)

**Webhook changes:** The existing webhook handlers (`roll-winner`, `booster-payout`, `order-complete`) need to support sending to multiple booster discord IDs instead of one.

**Confidence:** HIGH -- iterating over a list instead of sending to one user.

---

## Differentiators

Features that are not strictly required for v1 but would significantly improve the experience.

| # | Feature | Value Proposition | Complexity | Phase |
|---|---------|-------------------|------------|-------|
| D1 | **Roster browser with availability/specialties** | Lead can see which boosters are online, what classes they play, their ratings | Medium | v1.1 |
| D2 | **Auto-invite based on booster preferences** | System suggests boosters based on past performance with this service type | High | v2 |
| D3 | **Group chat in ticket before order starts** | Boosters can coordinate timing/strategy while assembling | Low | v1 |
| D4 | **Booster can self-join open group slots** | Instead of lead-only invites, open slots visible to all boosters | Medium | v1.1 |
| D5 | **Per-booster performance tracking in groups** | Track which boosters consistently complete group orders vs. drop mid-run | Medium | v2 |
| D6 | **Weighted payout splits** | Lead gets a slightly higher cut for organizing; configurable per-service | Low | v2 |
| D7 | **Group templates** | Lead can save a preferred group composition and re-invite the same team | Medium | v2 |
| D8 | **Automatic group disband + re-roll on timeout** | If group assembly times out, system automatically re-rolls without admin intervention | Medium | v1.1 |

### D3: Group Chat in Ticket (Recommended for v1)

Even before the order starts, the lead and accepted members should be able to communicate. Create the ticket channel when the lead wins the roll (not when group is READY), but restrict the "Start Order" action until the group is complete. This lets boosters coordinate schedules, discuss strategy, and reduces the time from "group assembled" to "order starts."

**Cost:** Low -- just create the channel earlier in the flow and update permissions as members accept.

---

## Anti-Features

Features to explicitly NOT build. Common mistakes in this domain.

| Anti-Feature | Why Avoid | What to Do Instead |
|--------------|-----------|-------------------|
| **Complex weighted splits in v1** | Adds configuration complexity, disputes over fairness, admin overhead | Equal split. If a lead premium is desired, make it a v2 configurable percentage. |
| **Booster auction/bidding for group spots** | Undermines community trust, creates perverse incentives, slows group assembly | Invitation model only. Lead chooses, boosters accept/decline. |
| **Automatic booster matching/assignment** | Removes human judgment about group composition, risky for service quality | Lead recruits manually. System provides roster info, human decides. |
| **Partial payout for incomplete groups** | Extremely complex to determine who did "how much" of the work | Admin handles edge cases manually. Automated partial credit is a v2 feature at earliest. |
| **Multiple concurrent group assemblies per order** | Race conditions, confusing UX, wasted booster invitations | One group assembly at a time. If it fails, disband and start fresh. |
| **Booster-initiated group formation** | Booster starts group before order exists; mismatch between supply and demand | Order-driven: order exists first, then group forms around it. |
| **Raid support in multi-booster v1** | 10-25 player groups are qualitatively different (guild coordination, multiple roles); scope explosion | Raids remain admin-coordinated. Multi-booster v1 covers only dungeon (4) and arena (2-3). |
| **Real-time voice channel management** | Discord voice channel auto-creation adds complexity; boosters manage this themselves | Text channel ticket only. Boosters create their own voice channel or use existing ones. |

---

## Feature Dependencies

```
T2 (Service booster count)
  |
  v
T1 (OrderBooster junction table) <--- T9 (Backward compat: migration defaults)
  |
  +---> T3 (Group state machine)
  |       |
  |       +---> T4 (Lead designation)
  |       |       |
  |       |       +---> T5 (Invitation flow)
  |       |               |
  |       |               +---> T6 (Readiness gate)
  |       |                       |
  |       |                       +---> T8 (Multi-booster ticket)
  |       |                       |
  |       |                       +---> T10 (Notifications)
  |       |
  |       +---> D8 (Auto-disband on timeout)
  |
  +---> T7 (Payout split)
  |
  +---> D1 (Roster browser)
```

**Critical path:** T2 -> T1 -> T3 -> T4 -> T5 -> T6 -> T8 (ticket channel) + T7 (payout)

**Parallelizable:** T7 (payout calculations) can be developed in parallel with T5 (invitation flow) since they touch different code paths.

---

## Data Model Change Summary

### New Table: `order_boosters`

| Column | Type | Constraints | Purpose |
|--------|------|-------------|---------|
| id | UUID | PK | Primary key |
| order_id | UUID | FK orders.id, NOT NULL, INDEX | Which order |
| user_id | UUID | FK users.id, NOT NULL, INDEX | Which booster |
| role | ENUM(lead, member) | NOT NULL | Lead vs. recruited member |
| status | ENUM(invited, accepted, declined, removed) | NOT NULL, DEFAULT invited | Invitation state |
| invited_at | DateTime | NOT NULL, DEFAULT now() | When invited |
| responded_at | DateTime | NULLABLE | When accepted/declined |
| payout_amount | BigInteger | NULLABLE | Calculated on order completion |
| invited_by_id | UUID | FK users.id, NULLABLE | Who sent the invite (lead or admin) |
| UNIQUE | | (order_id, user_id) | Prevent duplicate assignments |

### Modified Table: `orders`

| Column | Change | Purpose |
|--------|--------|---------|
| booster_id | RENAME to lead_booster_id (or keep as-is with documentation) | Clarify it refers to lead for multi-booster |
| required_boosters | ADD Integer DEFAULT 1 | How many boosters this order needs |
| group_status | ADD ENUM(not_applicable, assembling, ready, in_progress, disbanded) DEFAULT not_applicable | Group assembly state |
| group_assembly_started_at | ADD DateTime NULLABLE | When lead started recruiting |
| group_assembly_deadline | ADD DateTime NULLABLE | When assembly times out |

### Modified Table: `services`

| Column | Change | Purpose |
|--------|--------|---------|
| default_boosters_required | ADD Integer DEFAULT 1 | Default booster count for this service type |

### No Changes Required

- `booster_payments` -- Works as-is. Admin creates one payment per booster.
- `advertiser_payments` -- No change. Advertiser share is order-level, not booster-level.
- `transactions` -- No change. Payment tracking remains order-level.
- `order_rolls` -- No change. Roll determines lead booster only.

---

## Discord UX Patterns

### Pattern 1: Recruitment Panel (Persistent View in Ticket Channel)

```
+----------------------------------------------------------+
| ORDER WOW-0042 -- GROUP ASSEMBLY                         |
|                                                          |
| Service: Mythic+15 Key                                   |
| Region: EU | Gold: 600,000g                              |
| Per-Booster Earnings: 97,500g (65% / 4)                  |
|                                                          |
| ROSTER:                                                  |
| [1] Lead: @LeadBooster (accepted)                        |
| [2] @InvitedBooster1 (pending...)                        |
| [3] OPEN                                                 |
| [4] OPEN                                                 |
|                                                          |
| Status: ASSEMBLING (2/4 boosters)                        |
+----------------------------------------------------------+
| [Invite Booster]  [Disband Group]  [Ready to Start]      |
+----------------------------------------------------------+
```

- "Invite Booster" opens a select menu populated from available booster roster
- "Disband Group" cancels assembly (lead or admin only)
- "Ready to Start" disabled until all slots show "accepted"

### Pattern 2: Invite DM (Sent to Invited Booster)

```
+----------------------------------------------------------+
| GROUP INVITATION -- WOW-0042                             |
|                                                          |
| @LeadBooster is assembling a group and wants you to join!|
|                                                          |
| Service: Mythic+15 Key                                   |
| Region: EU                                               |
| Your Earnings: 97,500g                                   |
| Current Roster: 2/4 filled                               |
|                                                          |
| You have 5 minutes to respond.                           |
+----------------------------------------------------------+
| [Accept]  [Decline]                                      |
+----------------------------------------------------------+
```

- Accept adds booster to group, updates recruitment panel
- Decline frees slot, notifies lead
- 5-minute timeout auto-declines
- Buttons use DynamicItem with custom_id: `group_accept:{order_id}:{user_id}`

### Pattern 3: Completed Group Panel

```
+----------------------------------------------------------+
| ORDER WOW-0042 -- GROUP READY                            |
|                                                          |
| All boosters assembled! Ready to start.                  |
|                                                          |
| ROSTER:                                                  |
| [1] Lead: @LeadBooster                                   |
| [2] @Booster2                                            |
| [3] @Booster3                                            |
| [4] @Booster4                                            |
|                                                          |
| Per-Booster Earnings: 97,500g                            |
+----------------------------------------------------------+
| [Start Order]  [Replace Member]                          |
+----------------------------------------------------------+
```

---

## Backend API Changes Required

### New Endpoints

| Method | Path | Purpose |
|--------|------|---------|
| POST | `/bot/orders/{order_number}/group/invite` | Lead invites a booster to the group |
| POST | `/bot/orders/{order_number}/group/respond` | Booster accepts or declines invitation |
| POST | `/bot/orders/{order_number}/group/remove` | Lead or admin removes a booster from group |
| GET | `/bot/orders/{order_number}/group` | Get current group roster and status |
| POST | `/bot/orders/{order_number}/group/disband` | Disband the group (returns order to confirmed for re-roll) |
| POST | `/bot/orders/{order_number}/group/start` | Lead confirms group is ready, transitions order to in_progress |
| GET | `/bot/boosters/available` | List available boosters for invitation (filtered by not-in-group, is_available) |

### Modified Endpoints

| Method | Path | Change |
|--------|------|--------|
| PATCH | `/bot/orders/{order_number}` | Add validation: cannot set status=in_progress if group not ready |
| POST | `/bot/orders/{order_number}/end-roll` | For multi-booster: winner becomes lead, group_status=assembling |
| GET | `/bot/orders/{order_number}` | Response includes group roster, group_status, required_boosters |
| POST | `/bot/orders` | Include required_boosters from service config |

### Modified Webhooks

| Webhook | Change |
|---------|--------|
| `roll-winner` | Include required_boosters in payload so bot knows to show recruitment panel |
| `booster-payout` | Send to multiple booster discord IDs |
| `order-complete` | Include all booster IDs for notification |

---

## MVP Recommendation

For the multi-booster MVP (v1), prioritize in this order:

### Phase 1: Data Foundation
1. **T1:** OrderBooster junction table + migration
2. **T2:** Service booster count configuration
3. **T9:** Backward compatibility validation (ensure single-booster still works)

### Phase 2: Group Assembly Core
4. **T3:** Group assembly state machine
5. **T4:** Lead booster designation (extend roll winner flow)
6. **T6:** Group readiness gate (backend validation)

### Phase 3: Discord Interaction
7. **T5:** Invitation flow (recruitment panel + invite DMs)
8. **T8:** Multi-booster ticket channel
9. **T10:** Multi-booster notifications

### Phase 4: Payouts
10. **T7:** Equal payout split calculation + admin batch payment UX

### Defer to Post-MVP
- **D1** (Roster browser): Nice but lead can @ boosters in Discord for now
- **D2** (Auto-invite): Requires performance data accumulation first
- **D4** (Self-join): Changes the interaction model significantly; evaluate after v1 usage
- **D5** (Per-booster tracking): Needs data from completed group orders first
- **D6** (Weighted splits): Equal split covers 90% of cases
- **D7** (Group templates): Needs usage patterns first
- **D8** (Auto-disband): Manual admin intervention is acceptable for v1

### Include in MVP
- **D3** (Group chat in ticket): Low cost, high value. Create ticket channel when lead wins roll, not when group is ready. Lets boosters coordinate during assembly.

---

## Edge Cases and Failure Modes

| Scenario | Expected Behavior | Priority |
|----------|-------------------|----------|
| Lead booster goes offline during assembly | Timeout warning at 30min, admin alert at 2hr | HIGH |
| All invited boosters decline | Lead must keep inviting. No limit on invite attempts. | HIGH |
| Booster accepts then goes offline before start | Lead or admin can remove, slot reopens | HIGH |
| Lead wants to drop out of own group | Admin must disband and re-roll (v1). Self-replacement is v2. | MEDIUM |
| Two boosters accept simultaneously for last slot | UNIQUE constraint prevents double-insert; second gets "group full" | HIGH |
| Order cancelled while group assembling | All group members notified, all invites cancelled | HIGH |
| Bot restarts during group assembly | Persistent views with DynamicItem survive restart. Group state in DB. | HIGH |
| Booster invited to two groups simultaneously | Allowed. Booster can participate in multiple concurrent orders. | MEDIUM |
| Customer modifies order during group assembly | Reject modification. Order is locked once group assembly starts. | MEDIUM |

---

## Sources

- **Codebase analysis:** Direct reading of `backend/app/models/order.py`, `backend/app/models/user.py`, `backend/app/models/service.py`, `backend/app/models/booster_payment.py`, `bot/cogs/tickets.py`, `bot/cogs/orders.py`, `bot/cogs/admin.py`, `backend/app/services/order_service.py`, `backend/app/routers/bot.py` -- HIGH confidence
- **WoW boosting community patterns:** DAWN Boosting (dawn-boosting.com), Boosting Buddies (WoW Forums), Overgear (overgear.com), BoostRoyal (boostroyal.com) -- MEDIUM confidence (web search, community knowledge; confirms lead-recruiter model and equal-split patterns are industry standard)
- **Discord.py persistent views:** [Official discord.py persistent view example](https://github.com/Rapptz/discord.py/blob/master/examples/views/persistent.py), [DynamicItem tutorial](https://gist.github.com/thegamecracks/0f9ab7ad3982e65ff4aa429acb39cc4e) -- MEDIUM confidence (official examples, not yet verified against discord.py version in this project)
- **Group assembly state machine:** Standard software engineering pattern (finite state machine for participant coordination) -- HIGH confidence
- **Payout split calculations:** Derived from existing `order_service.py` booster_cut=0.65 logic in codebase -- HIGH confidence
- **PROJECT.md:** `.planning/PROJECT.md` confirms lead-booster recruitment model, equal payout split, raids out of scope for v1 -- HIGH confidence (project decision documentation)

---

*Feature research: 2026-02-03*
