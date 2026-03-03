# Story 4.3: DM Invitations with Role and Payout Details

Status: done
Created: 2026-03-03
Epic: 4 — Multi-Booster Team Assembly
Priority: High (enables informed booster decisions, required before accept/decline in 4.4)

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a booster,
I want to receive DM invitations with role, group composition, and payout details for multi-booster orders,
So that I can make an informed decision about joining the team.

## Acceptance Criteria

1. **Given** a multi-booster order needs boosters
   **When** the system identifies eligible boosters based on role and availability
   **Then** Discord DM invitations are sent with: service description, required role, current group composition (X/Y filled), per-booster payout amount, and expected duration

2. **Given** a DM invitation is sent
   **When** the booster receives it
   **Then** the message includes clearly labeled Accept and Decline buttons
   **And** the payout amount is prominently displayed before any action is required

3. **Given** the Discord API rate limits are approached
   **When** invitations are being sent in batch
   **Then** the system respects per-route rate limits and queues remaining invitations
   **And** no 429 errors are triggered

## Tasks / Subtasks

- [x] Task 1: Enhance backend invite endpoint to support role assignments and return enriched data (AC: 1, 2)
  - [x] 1.1 Extend `InviteBoostersBody` in `bot.py` with `roles: dict[str, str] | None = None` — maps discord_id to BoosterRole value string
  - [x] 1.2 Add role validation in invite endpoint: if `roles` provided, validate each value against `BoosterRole` enum (excluding LEAD); if not provided, auto-assign from unfilled `role_template_override` slots
  - [x] 1.3 Pass the resolved role to `assembly_service.invite_booster(db, order, booster_user, role=resolved_role, timeout_minutes=timeout_minutes)` — currently uses default MDPS
  - [x] 1.4 Enhance invite response per-booster dict to include: `role` (string), `payout_per_booster` (int, from `calculate_payout_per_booster(order.total_gold, order.required_boosters)`)
  - [x] 1.5 Add order-level context to invite response: `order_context: { service_name, total_gold, required_boosters, role_breakdown, notes }`
  - [x] 1.6 Compute `role_breakdown` via `assembly_service.get_role_breakdown()` (already exists from Story 4.2) and include as `{ "tank": { "required": 1, "filled": 0 }, ... }`

- [x] Task 2: Add auto-role-assignment logic for when `roles` is not provided (AC: 1)
  - [x] 2.1 In invite endpoint, when `roles` is None and `role_template_override` exists: for each booster, pick the first role from `role_template_override` that has unfilled capacity (required > current_invited_or_accepted count)
  - [x] 2.2 If `role_template_override` is None (flat group, no role requirements): default all to `BoosterRole.MDPS` (existing behavior)
  - [x] 2.3 If no unfilled roles remain: add to errors list with `"error": "No unfilled roles available"` instead of raising 400

- [x] Task 3: Enhance bot DM embed with role, payout, and group composition (AC: 1, 2)
  - [x] 3.1 Update DM embed in `recruitment.py` `/invite` command handler (lines 812-836) to include new fields from enriched API response
  - [x] 3.2 Add "Your Role" field with role name (title-cased) and WoW-themed emoji (e.g., shield for tank, cross for healer, sword for DPS)
  - [x] 3.3 Add "Payout" field with gold amount prominently displayed (e.g., "12,500 gold")
  - [x] 3.4 Add "Group Composition" field showing per-role fill status (e.g., "Tank: 1/1 | Healer: 0/1 | DPS: 1/3")
  - [x] 3.5 Add "Total Order" field showing total gold amount for context
  - [x] 3.6 Update embed color to gold (`0xFFD700`) for WoW thematic consistency
  - [x] 3.7 Use Discord relative timestamp for expiry (`<t:EPOCH:R>` format shows "in 30 minutes" that counts down)

- [x] Task 4: Add batch DM rate limiting (AC: 3)
  - [x] 4.1 Add `asyncio.sleep(0.5)` between DM sends in the `/invite` handler loop to respect Discord's DM rate limit (~5/5s per user, ~10/10s globally)
  - [x] 4.2 Add retry logic: if `discord.HTTPException` with status 429, parse `retry_after` from response and `await asyncio.sleep(retry_after)` before retrying once
  - [x] 4.3 Track total DM attempts/successes/failures and report in summary message

- [x] Task 5: Enhance `/invite` command to accept optional role assignments (AC: 1)
  - [x] 5.1 Update `_MENTION_RE` or add new parsing to support `@user role` syntax (e.g., `/invite @User1 tank @User2 healer @User3 mdps`)
  - [x] 5.2 Parse role assignments from mentions text: after each `<@id>`, check for optional role keyword (tank/healer/mdps/rdps)
  - [x] 5.3 Build `roles` dict from parsed assignments and pass to API call
  - [x] 5.4 If no roles specified in command, pass `roles=None` to API (triggers auto-assignment)
  - [x] 5.5 Update `/invite` help text to show role assignment syntax

- [x] Task 6: Write backend tests for enriched invite endpoint (AC: 1, 2, 3)
  - [x] 6.1 Test invite with explicit role assignments returns correct `role` per booster in response
  - [x] 6.2 Test invite without roles auto-assigns from `role_template_override` unfilled slots
  - [x] 6.3 Test invite without roles and no `role_template_override` defaults to MDPS
  - [x] 6.4 Test invite response includes `payout_per_booster` with correct integer math
  - [x] 6.5 Test invite response includes `order_context` with service_name, total_gold, role_breakdown
  - [x] 6.6 Test invalid role in `roles` dict returns 422
  - [x] 6.7 Test invite when all roles filled returns error per booster
  - [x] 6.8 Test role auto-assignment skips already-filled roles

## Dev Notes

### Existing Infrastructure — DO NOT Rebuild

The multi-booster invitation system is **fully functional** from v1 Phases 8-10 and Stories 4.1-4.2. Story 4.3 is about **enriching the data flow** — adding role, payout, and composition context to the existing invite/DM pipeline. Do NOT create new endpoints or new DynamicItem patterns.

**Assembly Service (`backend/app/services/assembly_service.py`, 512 lines):**
- `invite_booster(db, order, booster, role=BoosterRole.MDPS, timeout_minutes=None)` — **already accepts `role` parameter** but the invite endpoint currently ignores it (always defaults to MDPS). Story 4.3 must pass the correct role through.
- `calculate_payout_per_booster(total_gold, num_boosters)` — `math.floor((total_gold * 0.65) / num_boosters)`. Standalone function, not a class method.
- `get_role_breakdown(order, order_boosters)` — returns `dict[str, RoleBreakdownEntry]` keyed by role name with required/filled counts. **Added in Story 4.2**. Reuse this for composition data in DM.
- Constants: `ASSEMBLY_TIMEOUT_MINUTES = 60`, `INVITATION_TIMEOUT_MINUTES = 30`, `BOOSTER_EARNINGS_RATE = 0.65`

**Backend Invite Endpoint (`backend/app/routers/bot.py`, lines 1542-1615):**
- `POST /bot/orders/{order_number}/invite` — accepts `InviteBoostersBody` with `booster_discord_ids: list[str]`
- Locks order row with `with_for_update()`
- Loops through discord_ids, calls `assembly_service.invite_booster()` for each
- **Current response per booster**: `order_booster_id`, `booster_id`, `discord_id`, `status`, `invitation_expires_at`
- **Missing**: `role`, `payout_per_booster`, order context, group composition

**Bot RecruitmentCog (`bot/cogs/recruitment.py`, 1004 lines):**
- `/invite` slash command (lines 728-871): parses @mentions, calls API, sends DMs
- DM embed (lines 812-836): **basic embed** with title "Group Invitation", fields: Service, Character, Region. No role, payout, or composition.
- `InvitationButton` DynamicItem (lines 181-331): persistent Accept/Decline buttons via regex pattern `r"invite:(?P<action>accept|decline):(?P<ob_id>[a-f0-9\-]+)"`
- `InvitationView` (lines 334-340): wraps two InvitationButtons, `timeout=None`
- Accept/decline callbacks already fully functional — **DO NOT MODIFY** these
- `build_group_embed()` (lines 464-530): renders group composition in ticket channel — **reference for DM composition display**

**Bot API Client (`bot/cogs/recruitment.py`, lines 20-175):**
- `invite_boosters(order_number, discord_ids)` — calls `POST /bot/orders/{order_number}/invite`
- Currently sends only `{"booster_discord_ids": [...]}`
- Must be updated to also send `roles` dict when provided

**Models (`backend/app/models/order.py`):**
- `OrderBooster` fields: id, order_id, booster_id, role (BoosterRole enum), status, payout_amount, payment_status, invited_at, accepted_at, completed_at, invitation_expires_at
- `BoosterRole` enum values: `lead`, `tank`, `healer`, `mdps`, `rdps`
- `Order` fields: assembly_status, assembly_timeout_at, required_boosters, role_template_override (JSON dict `{"tank": 1, "healer": 1, "mdps": 2}`), total_gold, service_id
- `Order.service` relationship for service name access

**Schemas (`backend/app/schemas/order.py`):**
- `OrderBoosterResponse` — full booster slot response
- `OrderBoosterListResponse` — assembly composition with filled_slots, remaining_slots
- `AssemblyStateResponse` — extended with role_breakdown (from Story 4.2)
- `RoleSlotInfo`, `SlotBoosterInfo` — role breakdown sub-schemas (from Story 4.2)

### Key Design Decisions

1. **Enrich the existing invite endpoint, don't create new ones** — The `POST /bot/orders/{order_number}/invite` endpoint already handles the invitation flow. Add role assignments and enriched response data to the existing endpoint. No new endpoints needed.

2. **Role assignment at invite time** — The `invite_booster()` service method already accepts a `role` parameter. The backend invite endpoint must pass the role through from the request body. If no role is specified per booster, auto-assign from unfilled `role_template_override` slots.

3. **Auto-role-assignment algorithm** — When `roles` dict is not provided:
   - Parse `order.role_template_override` (e.g., `{"tank": 1, "healer": 1, "mdps": 2}`)
   - Query existing OrderBoosters for this order (non-DECLINED/REASSIGNED) to count filled per role
   - For each new invite, assign the first role where `filled < required`
   - If no unfilled role exists, add to errors list
   - If `role_template_override` is NULL, default to MDPS (existing behavior)

4. **Payout is an estimate, not locked** — The payout shown in DM is calculated via `calculate_payout_per_booster(order.total_gold, order.required_boosters)`. Actual payout amounts are locked only when `start_order()` is called (Story 4.2 confirmed this). The DM should label it as "Estimated Payout" to be transparent.

5. **Order context from backend, not separate API call** — Currently the bot makes a separate `get_order(order_number)` call (line 798) to get service name. By including order context in the invite response, we eliminate this extra API call.

6. **Composition data from `get_role_breakdown()`** — Story 4.2 already added `get_role_breakdown()` to AssemblyService. Reuse it in the invite response to provide composition data for the DM embed. Must eager-load `order_boosters.booster` relationship.

7. **DM rate limiting via sleep + retry** — Discord's DM rate limit is roughly 5 DMs per 5 seconds. Adding `asyncio.sleep(0.5)` between sends stays comfortably under the limit. If a 429 is received, parse `retry_after` and wait. No need for a complex queue system — sequential sends with sleep are sufficient for typical batch sizes (1-10 boosters).

8. **Discord timestamp for expiry** — Use `<t:UNIX_EPOCH:R>` format in the embed footer to show a live-updating countdown ("expires in 28 minutes") instead of a static ISO datetime string.

9. **Do NOT modify InvitationButton or accept/decline callbacks** — The persistent DynamicItem buttons and their callbacks are working correctly. Story 4.3 only enriches the DM embed content, not the button interaction flow.

### Architecture Compliance

**Backend patterns to follow:**
- Router: Modify existing endpoint in `bot.py`, not new endpoint
- Schema: Extend `InviteBoostersBody` with `roles` field in `bot.py` (local schema, not in `schemas/order.py`)
- Service: Call existing `invite_booster(role=resolved_role)` and `calculate_payout_per_booster()`
- Service: Call existing `get_role_breakdown()` from `AssemblyService` for composition data
- Auth: Existing `verify_bot_key` dependency (no change)
- Locking: Existing `with_for_update()` on Order row (no change)
- Eager load: `selectinload(Order.order_boosters).selectinload(OrderBooster.booster)` needed for role breakdown
- Datetime: `_utc_now_naive()` for all timestamps
- Commits: Existing commit at end of endpoint (no change)
- Integer math: `calculate_payout_per_booster()` uses `math.floor()` — do NOT use float division

**Bot patterns to follow:**
- Cog: Modify existing `/invite` command in `recruitment.py`
- API client: Update `invite_boosters()` to accept optional `roles` dict
- Embeds: Follow existing `build_group_embed()` pattern for composition display
- DynamicItem: DO NOT MODIFY `InvitationButton` or `InvitationView`
- Error handling: Catch `discord.Forbidden` and `discord.HTTPException`, report in summary
- Async: Use `await asyncio.sleep()` for rate limiting, never `time.sleep()`

### Library & Framework Requirements

| Technology | Version | Usage in This Story |
|---|---|---|
| FastAPI | 0.128.0 | Modify invite endpoint, dependency injection |
| Pydantic | 2.12.5 | Extend `InviteBoostersBody` schema with `roles` field |
| SQLAlchemy | 2.0.46 | OrderBooster queries, selectinload for role breakdown |
| discord.py | 2.6.4 | Enhanced embed with new fields, rate-limited DM sends |
| aiohttp | 3.11.11 | Bot API client (shared session, no changes needed) |
| pytest | latest | Async integration tests for invite endpoint |
| httpx | latest | AsyncClient test fixtures |

### File Structure Requirements

**Files to CREATE:**
- None — all changes go in existing files

**Files to MODIFY:**
- `backend/app/routers/bot.py` — Extend `InviteBoostersBody` with `roles` field; enhance invite endpoint to pass role, calculate payout, include order context and role breakdown in response; add auto-role-assignment logic
- `bot/cogs/recruitment.py` — Update `invite_boosters()` API client method to pass `roles`; enhance `/invite` command to parse role assignments from mentions text; build enriched DM embed with role, payout, composition, and Discord timestamps; add `asyncio.sleep(0.5)` between DM sends with 429 retry logic
- `backend/tests/test_multi_booster.py` — Add `TestEnrichedInviteEndpoint` class with 8 tests

**Files to READ (reference only):**
- `backend/app/services/assembly_service.py` — `invite_booster()` signature, `calculate_payout_per_booster()`, `get_role_breakdown()`, constants
- `backend/app/models/order.py` — Order, OrderBooster, BoosterRole, OrderBoosterStatus enums
- `backend/app/schemas/order.py` — `RoleSlotInfo`, `AssemblyStateResponse` for reference
- `bot/cogs/recruitment.py` lines 464-530 — `build_group_embed()` for composition display pattern reference

### Testing Requirements

**Add tests to `backend/tests/test_multi_booster.py`** (new `TestEnrichedInviteEndpoint` class):

| Test | What It Validates |
|---|---|
| `test_invite_with_explicit_roles` | POST /bot/orders/{order_number}/invite with `roles` dict assigns correct role per booster, response includes `role` field |
| `test_invite_auto_assigns_roles_from_template` | Invite without `roles` auto-assigns from `role_template_override` unfilled slots |
| `test_invite_auto_assign_defaults_to_mdps_no_template` | Without `role_template_override`, defaults to MDPS (backward compatible) |
| `test_invite_response_includes_payout` | Response includes `payout_per_booster` with correct integer math: `floor((total_gold * 0.65) / required_boosters)` |
| `test_invite_response_includes_order_context` | Response includes `order_context` with service_name, total_gold, required_boosters, role_breakdown |
| `test_invite_invalid_role_rejected` | `roles` dict with invalid role value (e.g., "wizard") returns 422 |
| `test_invite_no_unfilled_roles_returns_error` | When all template roles are filled, additional invites return per-booster error |
| `test_invite_auto_assign_skips_filled_roles` | Auto-assignment skips roles that are already filled by existing INVITED/ACCEPTED boosters |

**Test infrastructure notes:**
- Use existing `admin_client` (or `bot_client` if available) fixture
- Create multi-booster order with `role_template_override` via `POST /admin/orders`
- Follow pattern: assert status code first, then JSON body
- The invite endpoint uses `verify_bot_key` — tests must include `X-Bot-Key` header. Check conftest.py for `bot_client` fixture. If it doesn't exist, create a helper that adds the header.
- Use `_utc_now_naive()` if asserting timestamps
- Pre-existing test failures in `test_recruitment.py` (20 failures) are unrelated — ignore them

### Previous Story Intelligence

**From Story 4.2 Completion Notes (critical learnings):**

1. **`get_role_breakdown()` method exists** — Added in Story 4.2 to `AssemblyService`. Returns `dict[str, RoleBreakdownEntry]` with `required`, `filled`, and `boosters` list per role. Reuse this for composition data in invite response.
2. **Response filtering is role-aware** — Story 4.2 added RBAC filtering where non-admins can't see other boosters' discord_id/payout. For the invite response (bot-only endpoint), no filtering needed — bot has full access via `X-Bot-Key`.
3. **`team_members` in bot accept response** — Story 4.2 added `team_members` list to bot accept response when `group_ready=true`. This means the bot already knows which boosters to DM when the team is ready. Story 4.3 enriches the INITIAL invite DM, not the "team ready" notification.
4. **TypedDicts for type safety** — Story 4.2 added `RoleBreakdownBooster` and `RoleBreakdownEntry` TypedDicts. Use these for type-safe role breakdown in invite response.
5. **Code review lesson: consistent team_members** — Bot accept response always includes `team_members` (empty list when not ready). Follow this pattern: always include `order_context` in invite response (with empty/default values if somehow missing).

**From Story 4.1 Completion Notes:**

1. **`customer_id=admin.id` for admin orders** — Admin-created orders set admin as customer. No impact on invitations.
2. **Payout preview is read-only** — `payout_per_booster` in response is computed, not stored. Same pattern for invite response payout.
3. **`useBoosterEarningsRate()` hook** — Frontend hook for payout display. Not relevant to DM content (bot-only), but keep in mind for consistency if payout rate ever changes.
4. **Verification code uniqueness retry** — Not relevant to this story but shows the pattern for handling edge cases.

**From Epic 3 Retrospective:**
- **L1 — SQL aggregation mandatory**: Use `get_role_breakdown()` which does SQL-level counting, not Python `len()`.
- **L2 — "Extend, don't recreate"**: Modify the existing invite endpoint and DM builder, don't create new ones.
- **L9 — Validator consistency**: New `roles` field validator in `InviteBoostersBody` must validate against `BoosterRole` enum values.

### Git Intelligence Summary

Recent commits (last 5):
```
02f07f3 feat: story 4.2 — track assembly state with role breakdown and RBAC
cb6da04 fix: associate admin-created orders with customer Discord user
5476ce2 feat: story 4.1 — admin create multi-booster orders
2168906 fix: initialize current_step to WAITING when order enters IN_PROGRESS
6c01d0c fix: show assembling orders on booster MyOrders page and stats bar
```

**Key observations:**
- `02f07f3` (Story 4.2) added `get_role_breakdown()` and `AssemblyStateResponse` — this is the foundation for the composition data in Story 4.3's DM embed.
- `cb6da04` fixed customer association for admin orders — `order.customer_id` can now be a real customer Discord user, useful if we want to display customer info in the DM.
- `5476ce2` (Story 4.1) added the `POST /admin/orders` endpoint that creates multi-booster orders — test setup will use this endpoint.
- `6c01d0c` made assembling orders visible on booster MyOrders page — boosters already see multi-booster orders in their dashboard.
- Code review fixes in 4.2 used TypedDicts for type-safe return values — follow this pattern for any new dict-returning helpers.

### Project Context Reference

See `_bmad-output/project-context.md` for comprehensive rules. Key rules for this story:
- `_utc_now_naive()` for all datetimes (asyncpg rejects tz-aware)
- `expire_on_commit=False` on sessions
- `selectinload()` for relationships (never lazy-load in async)
- Production enums are UPPERCASE
- `from_attributes=True` on Pydantic response models
- Integer arithmetic for all gold calculations (`math.floor`, no floats)
- `FOR UPDATE + joinedload incompatible` — use separate queries
- `flush()` before `refresh()` when reading back in-memory changes
- No `TODO`, `FIXME`, stubs, or placeholder logic
- Bot API calls return `None` on error, never raise
- `DynamicItem` for buttons that survive restarts (regex template pattern)
- `aiohttp.ClientTimeout(total=15)` for bot API calls
- All slash commands: `defer()` first, then `followup.send()`

### Detailed Implementation Reference

**Current DM embed code to modify** (`bot/cogs/recruitment.py` lines 812-836):
```python
embed = discord.Embed(
    title="Group Invitation",
    description=f"You have been invited to join order **{order_number}**.",
    color=discord.Color.blue(),
)
if order_info:
    embed.add_field(name="Service", value=order_info.get("service_name", "N/A"), inline=True)
    embed.add_field(name="Character", value=f"{order_info.get('character_name', '?')}-{order_info.get('character_realm', '?')}", inline=True)
    embed.add_field(name="Region", value=order_info.get("region", "?").upper(), inline=True)
expires_at = inv.get("invitation_expires_at", "")
if expires_at:
    embed.set_footer(text=f"This invitation expires at {expires_at}")
```

**Target DM embed structure:**
```
Title: "Group Invitation — Tank"
Description: "You have been invited to join order WOW-0042."
Color: Gold (#FFD700)

Fields:
  Service: "M+ 10 Timed"                     (inline)
  Character: "MyDude-Area 52"                 (inline)
  Region: "US"                                (inline)
  Your Role: "🛡️ Tank"                        (inline)
  Estimated Payout: "12,500 gold"             (inline)
  Total Order Value: "100,000 gold"           (inline)
  Group Composition: "Tank: 0/1 | Healer: 0/1 | DPS: 1/3"  (not inline, full width)

Footer: "Expires <t:1709500000:R>"  ← Live countdown
```

**Current `invite_boosters()` API client method** (`bot/cogs/recruitment.py` lines ~70-90):
```python
async def invite_boosters(self, order_number: str, discord_ids: list[str]) -> dict | None:
    # Must update to: invite_boosters(self, order_number, discord_ids, roles=None)
```

**Current `/invite` command text parsing** (lines 728+):
- Uses `_MENTION_RE = r"<@!?(\d+)>"` to extract discord IDs from mentions
- Current: `/invite @user1 @user2 @user3` → `["123", "456", "789"]`
- New: `/invite @user1 tank @user2 healer @user3 mdps` → `discord_ids=["123","456","789"]`, `roles={"123":"tank","456":"healer","789":"mdps"}`
- Parsing approach: split text by mention regex, check token after each mention for role keyword

**Auto-role-assignment SQL query pattern:**
```sql
-- Count existing boosters per role (non-declined/reassigned)
SELECT role, COUNT(*) as filled
FROM order_boosters
WHERE order_id = :order_id AND status NOT IN ('declined', 'reassigned')
GROUP BY role
```
Then compare against `role_template_override` to find unfilled slots.

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

None — clean implementation with zero debug cycles.

### Completion Notes List

1. **Backend invite endpoint enriched** (`bot.py`): Extended `InviteBoostersBody` with optional `roles: dict[str, str]` field. Added role validation against `BoosterRole` enum (rejects LEAD and invalid values with 422). Enhanced response with per-booster `role` and `payout_per_booster` fields. Added `order_context` dict with service_name, total_gold, required_boosters, role_breakdown, notes, character_name, character_realm, region, estimated_minutes. Eliminates the bot's separate `get_order()` API call.

2. **Auto-role-assignment** (`bot.py`): When `roles` is not provided and `role_template_override` exists, the endpoint auto-assigns boosters to the first unfilled template slot (counts INVITED/ACCEPTED/ACTIVE as occupying slots, correctly excludes DECLINED/REASSIGNED). Falls back to MDPS when no template exists. Returns per-booster error when all template roles are filled.

3. **Enriched DM embed** (`recruitment.py`): New `_build_invite_embed()` helper creates gold-colored embed with title including role name, WoW-themed role emoji (shield/cross/sword/bullseye), estimated payout with comma formatting, total order value, expected duration (from service config), group composition showing per-role fill status. Discord relative timestamp (`<t:EPOCH:R>`) for live expiry countdown placed in description (not footer, where timestamps don't render). Composition updates incrementally per DM in batch sends.

4. **Batch DM rate limiting** (`recruitment.py`): Added `asyncio.sleep(0.5)` between DM sends to stay under Discord's ~5/5s DM rate limit. 429 retry: parses `retry_after` from HTTPException and retries once. DM summary now reports success/failure counts.

5. **Role parsing in /invite command** (`recruitment.py`): New `_parse_mentions_with_roles()` function supports `@user1 tank @user2 healer @user3 mdps` syntax. Parses role keywords after each mention. When no roles specified, passes `None` to trigger backend auto-assignment. Updated command description and help text.

6. **9 integration tests** (`test_multi_booster.py`): `TestEnrichedInviteEndpoint` class covers: explicit roles, auto-assignment from template, MDPS default without template, payout integer math verification, order_context structure (including notes and estimated_minutes), LEAD role rejection, invalid role 422, filled roles error, and skip-filled auto-assignment. All 9 pass.

### Change Log

- 2026-03-03: Story 4.3 implementation — enriched invite endpoint with role assignments, payout, order context, enhanced DM embed, rate limiting, role parsing, 8 tests
- 2026-03-03: Code review fixes — added expected duration (AC 1), fixed REASSIGNED exclusion in auto-assignment (H2), added LEAD role rejection test (M1), moved datetime to module import (M2), asserted notes/estimated_minutes in test (L1), incremental composition per DM (L2), removed redundant roles check (L3)

### File List

- `backend/app/routers/bot.py` — Modified: Extended InviteBoostersBody with roles field, enriched invite endpoint with role validation, auto-assignment (DECLINED/REASSIGNED excluded), payout calculation, order_context response with estimated_minutes, added calculate_payout_per_booster import
- `bot/cogs/recruitment.py` — Modified: Added asyncio/datetime imports, updated APIClient.invite_boosters() to accept roles, added _VALID_ROLE_KEYWORDS/_ROLE_EMOJI constants, added _parse_mentions_with_roles() and _build_invite_embed() helpers (with expected duration field), rewrote /invite command handler with role parsing, enriched DMs with incremental composition, rate limiting with 429 retry
- `backend/tests/test_multi_booster.py` — Modified: Added User/UserRole/calculate_payout_per_booster imports, added TestEnrichedInviteEndpoint class with 9 tests (including LEAD rejection)
