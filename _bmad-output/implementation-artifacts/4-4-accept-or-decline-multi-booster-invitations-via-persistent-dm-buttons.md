# Story 4.4: Accept or Decline Multi-Booster Invitations via Persistent DM Buttons

Status: done
Created: 2026-03-03
Epic: 4 — Multi-Booster Team Assembly
Priority: High (core user interaction — boosters respond to invitations here)

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As a booster,
I want to accept or decline multi-booster invitations via persistent DM buttons,
So that I can respond at my convenience without the buttons expiring.

## Acceptance Criteria

1. **Given** a booster receives a DM invitation with Accept/Decline buttons
   **When** they click "Accept"
   **Then** their slot is filled in the assembly state
   **And** the DM updates to confirm their acceptance with role and team status
   **And** other invited boosters see updated composition if they check

2. **Given** a booster clicks "Decline" on an invitation
   **When** the decline is processed
   **Then** the slot remains open for other boosters
   **And** the DM updates to confirm the decline
   **And** the system can invite replacement boosters

3. **Given** the bot restarts or reconnects
   **When** pending DM buttons exist from before the restart
   **Then** the persistent DM buttons (DynamicItem) remain functional
   **And** boosters can still accept/decline after a bot restart

4. **Given** a booster attempts to accept a slot that has already been filled
   **When** the stale acceptance is processed
   **Then** the system rejects the acceptance with a message that the slot is no longer available
   **And** suggests other available slots if any remain

## Tasks / Subtasks

- [x] Task 1: Enrich backend accept endpoint response with role, team status, and payout (AC: 1)
  - [x] 1.1 Add `role` field to accept response: `ob.role.value` — the booster's assigned role
  - [x] 1.2 Add `filled_slots` count: query `OrderBooster` where order_id matches and status IN (ACCEPTED, ACTIVE) — provides X/Y fill status
  - [x] 1.3 Add `required_boosters` from `order.required_boosters` — the denominator for X/Y
  - [x] 1.4 Add `payout_per_booster` via `calculate_payout_per_booster(order.total_gold, order.required_boosters)` — import from assembly_service
  - [x] 1.5 Add `role_breakdown` via `assembly_service.get_role_breakdown(order, order_boosters)` — requires eager-loading `order_boosters` with `booster` relationship after flush/refresh
  - [x] 1.6 Add `service_name` from `order.service.name` — requires `selectinload(Order.service)` on the order query

- [x] Task 2: Add role capacity check to `accept_invitation()` service method (AC: 4)
  - [x] 2.1 After expiry check and before setting ACCEPTED: load the order (already loaded later for auto_transition — move load earlier)
  - [x] 2.2 If `order.role_template_override` exists: count existing ACCEPTED/ACTIVE boosters for the same role (`OrderBooster.role == order_booster.role, status IN (ACCEPTED, ACTIVE), id != order_booster.id`)
  - [x] 2.3 Compare filled count against `role_template_override[role_key]`; if filled >= required, raise `ValueError(f"Role {role_key} is fully filled ({filled}/{required})")`
  - [x] 2.4 If `role_template_override` is None (flat group): skip role capacity check — total capacity is enforced by `auto_transition_to_ready`

- [x] Task 3: Improve backend error specificity on accept (AC: 4)
  - [x] 3.1 Change the HTTPException detail from generic string `"Cannot accept invitation"` to structured dict: `{"message": str(exc), "order_number": order.order_number}`
  - [x] 3.2 For "fully filled" errors: compute available role slots from `role_template_override` minus filled counts, include as `available_slots: list[dict]` in error detail (each: `{"role": str, "required": int, "filled": int}`)
  - [x] 3.3 Use HTTP 409 Conflict for role-filled and already-processed errors; keep 400 for expired
  - [x] 3.4 Update decline endpoint similarly: return `str(exc)` message instead of generic `"Cannot decline invitation"`

- [x] Task 4: Enhance bot accept DM update with role and team status (AC: 1)
  - [x] 4.1 After successful accept: build an enhanced confirmation by modifying the existing embed — change title to `"Accepted — {emoji} {role_display}"`, change color to green
  - [x] 4.2 Add "Team Status" field to embed: `"{filled}/{required} slots filled"` — extracted from enriched accept response
  - [x] 4.3 If `group_ready` is true: add a "Team Ready!" field — `"All slots filled! The lead can now start the boost."`
  - [x] 4.4 If not ready: add "Waiting for {remaining} more booster(s)..." field
  - [x] 4.5 Keep existing footer "You accepted this invitation" — preserve all original embed fields (Service, Character, Region, Role, Payout, Composition) for reference

- [x] Task 5: Enhance bot stale acceptance handling with available slot suggestions (AC: 4)
  - [x] 5.1 When `cog.api.accept_invitation()` returns None: parse order_number from the embed description via regex (`r'order \*\*(.+?)\*\*'`) — the embed was built by `_build_invite_embed` in Story 4.3
  - [x] 5.2 Call `cog.api.get_group(order_number)` to get current group state
  - [x] 5.3 Compute available roles from group data: roles where filled < required (using `role_template_override` from group or counting boosters by role)
  - [x] 5.4 If available roles exist: show "This invitation is no longer valid. Available roles: {roles}. Ask the lead to re-invite you for an available role."
  - [x] 5.5 If no available roles: show "This invitation is no longer valid. All roles are now filled."
  - [x] 5.6 If order_number cannot be parsed or get_group fails: fall back to current generic message "Failed to accept invitation. It may have expired or already been processed."
  - [x] 5.7 Disable buttons with grey color and "Invitation expired or filled" footer

- [x] Task 6: Enhance bot decline DM update (AC: 2)
  - [x] 6.1 After successful decline: change embed title to `"Declined — {role_display}"` where role is parsed from embed title (format: `"Group Invitation — {role}"`)
  - [x] 6.2 Keep existing behavior: disable buttons, red color, footer "You declined this invitation"
  - [x] 6.3 No change to lead booster DM notification or ticket channel message — these work correctly

- [x] Task 7: Write backend tests for enhanced accept/decline endpoints (AC: 1, 4)
  - [x] 7.1 Test accept response includes `role`, `filled_slots`, `required_boosters`, `payout_per_booster`, `role_breakdown`, `service_name`
  - [x] 7.2 Test accept with role already filled returns 409 with structured error detail including `available_slots`
  - [x] 7.3 Test accept with expired invitation returns 400 with specific "expired" message
  - [x] 7.4 Test accept with already-accepted OrderBooster returns 409 with specific message
  - [x] 7.5 Test accept with all roles filled returns 409 with empty `available_slots`
  - [x] 7.6 Test accept without `role_template_override` (flat group) skips role capacity check
  - [x] 7.7 Test decline with already-declined OrderBooster returns 400 with specific message
  - [x] 7.8 Test accept group_ready=true includes team_members and role_breakdown

## Dev Notes

### Existing Infrastructure — DO NOT Rebuild

The accept/decline flow is **fully functional** from v1 Phases 8-10. Story 4.4 enhances the RESPONSE DATA and ERROR HANDLING — do NOT rewrite InvitationButton, InvitationView, or the core accept/decline service logic. The DynamicItem persistence (AC 3) is already implemented and working.

**InvitationButton DynamicItem (`bot/cogs/recruitment.py`, lines 189-339):**
- Regex pattern: `r"invite:(?P<action>accept|decline):(?P<ob_id>[a-f0-9\-]+)"`
- `_handle_accept()`: calls `cog.api.accept_invitation(ob_id)` → disables buttons → sends ephemeral → grants channel access → refreshes group embed
- `_handle_decline()`: calls `cog.api.decline_invitation(ob_id)` → disables buttons → sends ephemeral → notifies lead → refreshes group embed
- **DO NOT MODIFY** the regex pattern, `from_custom_id`, or `callback` method dispatch. Only modify `_handle_accept` and `_handle_decline` internals.

**InvitationView (`bot/cogs/recruitment.py`, lines 342-348):**
- Wraps Accept + Decline buttons with `timeout=None` — DO NOT MODIFY

**`_disable_buttons()` helper (`bot/cogs/recruitment.py`, lines 527-555):**
- Reconstructs all buttons as disabled copies, recolors embed, sets footer
- Edits the original DM message in-place
- **Can be reused** for accept/decline DM updates — modify embed before calling

**Backend accept endpoint (`backend/app/routers/bot.py`, lines 1708-1769):**
- `POST /bot/assembly/accept/{order_booster_id}` — locks OrderBooster + Order with FOR UPDATE
- Current response: `order_booster_id, status, group_ready, assembly_status, order_number, team_members`
- Team_members only populated when `group_ready=true`
- **Enrichment happens here**: add role, filled_slots, required_boosters, payout_per_booster, role_breakdown, service_name

**Backend decline endpoint (`backend/app/routers/bot.py`, lines 1772-1806):**
- `POST /bot/assembly/decline/{order_booster_id}` — locks OrderBooster with FOR UPDATE
- Current response: `order_booster_id, status (="declined"), order_number`
- Minimal changes needed — just improve error message specificity

**Assembly service (`backend/app/services/assembly_service.py`):**
- `accept_invitation(db, order_booster)` (lines 328-362): checks INVITED status + expiry, sets ACCEPTED, calls `auto_transition_to_ready`. **Add role capacity check here.**
- `decline_invitation(db, order_booster)` (lines 364-380): checks INVITED status, sets DECLINED
- `get_role_breakdown(order, order_boosters)`: returns `dict[str, RoleBreakdownEntry]` with required/filled/boosters per role. **Reuse in accept response.**
- `calculate_payout_per_booster(total_gold, num_boosters)`: `math.floor((total_gold * 0.65) / num_boosters)`. **Import and call in accept endpoint.**

**Bot API client (`bot/cogs/recruitment.py`):**
- `accept_invitation(order_booster_id)` → `POST /bot/assembly/accept/{ob_id}` — returns `dict | None`
- `decline_invitation(order_booster_id)` → `POST /bot/assembly/decline/{ob_id}` — returns `dict | None`
- `get_group(order_number)` → returns group data with boosters, roles, statuses — **use for stale acceptance available slot lookup**
- **Returns `None` on any HTTP error** (project convention) — bot cannot distinguish error types from return value alone. Use follow-up `get_group()` call for stale acceptance context.

### Key Design Decisions

1. **Enrich the existing accept response, don't add new endpoints** — The accept endpoint already returns useful data. Add role, filled_slots, required_boosters, payout_per_booster, role_breakdown, and service_name to the existing response dict. No new API endpoints.

2. **Role capacity check at accept time** — When `role_template_override` exists, verify the booster's assigned role still has open capacity before allowing accept. This prevents over-filling a role when multiple boosters are invited for the same role simultaneously. Use SELECT COUNT with status IN (ACCEPTED, ACTIVE) and id != current, compared against template requirement.

3. **Structured error details, not generic strings** — Return `{"message": str(exc), "order_number": order.order_number, "available_slots": [...]}` in HTTPException detail instead of `"Cannot accept invitation"`. Use 409 Conflict for role-filled/already-processed, 400 for expired.

4. **Bot parses order_number from embed for stale handling** — Since the API client returns `None` on error (convention), the bot extracts the order_number from the DM embed description (which contains `"order **WOW-NNNN**"`) and makes a follow-up `get_group()` call to determine available slots. This avoids changing the API client convention.

5. **Enhance DM embed in-place, preserve original fields** — On accept: modify the existing embed (change title to "Accepted — Role", add team status field, change color to green). Keep all original fields (Service, Character, Region, Role, Payout, Composition) visible for booster reference. On decline: change title to "Declined — Role", keep red color.

6. **No changes to DynamicItem pattern or button IDs** — The persistent button infrastructure is working. All changes are in `_handle_accept` and `_handle_decline` callback methods only. The regex pattern, custom_id format, `from_custom_id`, and `callback` dispatch remain untouched.

7. **AC 3 (persistence) is already done** — DynamicItem with `timeout=None` and regex pattern matching already survives bot restarts. No implementation needed; just verify during testing. Add a note in completion that this AC was pre-satisfied.

### Architecture Compliance

**Backend patterns to follow:**
- Router: Modify existing accept/decline endpoints in `bot.py`, no new endpoints
- Locking: Existing `with_for_update()` on OrderBooster + Order (no change)
- Eager load: Add `selectinload(Order.service)` on order query for service_name
- Eager load: Add `selectinload(Order.order_boosters).selectinload(OrderBooster.booster)` for role_breakdown (do this AFTER commit, in a separate query, since FOR UPDATE conflicts with joinedload)
- Service: Add role capacity check in `accept_invitation()` before status change
- Service: Call `get_role_breakdown()` for composition data — must load order_boosters separately from the locked query
- Import: `from app.services.assembly_service import calculate_payout_per_booster` — standalone function
- Auth: Existing `verify_bot_key` dependency (no change)
- Integer math: `calculate_payout_per_booster()` uses `math.floor()` — do NOT recalculate manually
- Commits: Existing commit location (no change)
- Datetime: `_utc_now_naive()` for all timestamps (no change)
- Error response: `HTTPException(detail=dict(...))` — FastAPI serializes dicts as JSON

**Bot patterns to follow:**
- Cog: Modify `_handle_accept` and `_handle_decline` in `InvitationButton` class
- API client: No changes — returns `None` on error, `dict` on success
- Embeds: Modify existing embed in-place (title, color, add fields) then call `_disable_buttons` or equivalent
- DynamicItem: DO NOT MODIFY regex, custom_id, or from_custom_id
- Error handling: Catch `discord.Forbidden` and `discord.HTTPException` (existing)
- Parse order_number from embed using `re.search(r'order \*\*(.+?)\*\*', desc)`

**Critical: FOR UPDATE + joinedload incompatible** — The accept endpoint locks the Order row with `with_for_update()`. To get role_breakdown, load order_boosters with their booster relationship in a SEPARATE query AFTER the commit (role_breakdown is for response data, not business logic). Pattern:
```python
await db.commit()
# Now load fresh data for response (no lock needed)
order_boosters_result = await db.execute(
    select(OrderBooster)
    .options(selectinload(OrderBooster.booster))
    .where(OrderBooster.order_id == order.id)
)
order_boosters = order_boosters_result.scalars().all()
role_breakdown = assembly_service.get_role_breakdown(order, order_boosters)
```

### Library & Framework Requirements

| Technology | Version | Usage in This Story |
|---|---|---|
| FastAPI | 0.128.0 | Enhanced accept/decline response, structured error detail |
| SQLAlchemy | 2.0.46 | OrderBooster count query for role capacity, selectinload for role_breakdown |
| discord.py | 2.6.4 | Enhanced embed editing on accept/decline callbacks |
| pytest | latest | 8 new tests for enriched accept/decline endpoints |
| httpx | latest | AsyncClient test fixtures |

### File Structure Requirements

**Files to CREATE:**
- None — all changes go in existing files

**Files to MODIFY:**
- `backend/app/services/assembly_service.py` — Add role capacity check in `accept_invitation()`: count ACCEPTED/ACTIVE boosters per role vs `role_template_override`, raise ValueError if fully filled
- `backend/app/routers/bot.py` — Enrich accept endpoint response (add role, filled_slots, required_boosters, payout_per_booster, role_breakdown, service_name); improve error HTTPException detail from generic string to structured dict with message, order_number, available_slots; add service eager load; add post-commit role_breakdown query; update decline error detail
- `bot/cogs/recruitment.py` — Enhance `_handle_accept()` to modify embed with role and team status from enriched response; enhance `_handle_decline()` to update title; add stale-acceptance handler with order_number parsing from embed and available-slot lookup via `get_group()`; add `_parse_order_from_embed()` and `_get_available_roles()` helper functions
- `backend/tests/test_multi_booster.py` — Add `TestAcceptDeclineEnhanced` class with 8 tests

**Files to READ (reference only):**
- `backend/app/services/assembly_service.py` — `accept_invitation()`, `decline_invitation()`, `get_role_breakdown()`, `calculate_payout_per_booster()`, `auto_transition_to_ready()`
- `backend/app/models/order.py` — Order, OrderBooster, BoosterRole, OrderBoosterStatus, AssemblyStatus enums
- `bot/cogs/recruitment.py` lines 527-555 — `_disable_buttons()` for embed editing pattern
- `bot/cogs/recruitment.py` lines 437-524 — `_build_invite_embed()` for embed description format (order_number regex target)
- `bot/cogs/recruitment.py` lines 606-672 — `build_group_embed()` for group data structure reference

### Testing Requirements

**Add tests to `backend/tests/test_multi_booster.py`** (new `TestAcceptDeclineEnhanced` class):

| Test | What It Validates |
|---|---|
| `test_accept_enriched_response` | Accept returns `role`, `filled_slots`, `required_boosters`, `payout_per_booster`, `role_breakdown`, `service_name` — verify each field has correct value |
| `test_accept_role_filled_returns_409` | When role is fully filled by other ACCEPTED boosters, returns 409 with structured detail including `available_slots` list |
| `test_accept_expired_returns_400` | Expired invitation returns 400 with detail containing "expired" message and `order_number` |
| `test_accept_already_accepted_returns_409` | OrderBooster already in ACCEPTED status returns 409 with specific message |
| `test_accept_all_roles_filled_empty_available` | When ALL template roles are filled, 409 response has `available_slots: []` |
| `test_accept_flat_group_no_capacity_check` | Order without `role_template_override` allows accept regardless of how many are already accepted (capacity governed by auto_transition_to_ready) |
| `test_decline_already_declined_returns_400` | Declining an already-declined invitation returns 400 with specific message |
| `test_accept_group_ready_includes_role_breakdown` | When accept triggers group_ready=true, response includes `team_members`, `role_breakdown`, and `filled_slots == required_boosters` |

**Test infrastructure notes:**
- Use existing `bot_client` fixture (or create one with `X-Bot-Key` header)
- Create multi-booster order with `role_template_override` via admin endpoint
- Invite multiple boosters, accept one to fill a role, then test second accept for same role
- For expired test: use `_utc_now_naive() - timedelta(hours=1)` to set `invitation_expires_at` in past via direct DB update
- Assert status code FIRST, then JSON body structure
- Pre-existing test failures in `test_recruitment.py` (20 failures) are unrelated — ignore

### Previous Story Intelligence

**From Story 4.3 Completion Notes (critical learnings):**

1. **`_build_invite_embed()` helper exists** — Creates gold-colored DM embed with role, payout, composition, and Discord timestamp. The embed description contains `"invited to join order **{order_number}**"` — use this regex pattern to extract order_number for stale acceptance handling.
2. **`_parse_mentions_with_roles()` exists** — Parses `/invite @user role` syntax. Not directly relevant to accept/decline but shows the role keyword constants are defined: `_VALID_ROLE_KEYWORDS`, `_ROLE_EMOJI`.
3. **`_ROLE_EMOJI` constant exists** — Maps role names to emojis (shield, cross, sword, bullseye). Reuse for the enhanced accept/decline DM update.
4. **Composition increments per DM** — Story 4.3 increments `role_breakdown[role]["filled"]` after each DM send. This means the composition shown in each booster's DM may be slightly different. When a booster accepts, the team status should reflect the ACTUAL current state from the backend response, not the snapshot from invite time.
5. **Rate limiting between DMs** — 0.5s sleep between sends. Not relevant to accept/decline (single interaction).

**From Story 4.2 Completion Notes:**

1. **`get_role_breakdown()` returns TypedDicts** — `RoleBreakdownEntry` with `required: int, filled: int, boosters: list[RoleBreakdownBooster]`. Use this in the enriched accept response.
2. **`team_members` in bot accept response** — Already returned when `group_ready=true`. Story 4.4 ensures this continues working and adds role_breakdown alongside it.
3. **RBAC filtering** — Non-admins can't see other boosters' discord_id/payout. For bot endpoints (verified via `X-Bot-Key`), no filtering is needed.

**From Epic 3 Retrospective:**

- **L1 — SQL aggregation mandatory**: Use `func.count()` for the role capacity check, not Python `len()`.
- **L2 — "Extend, don't recreate"**: Modify existing accept/decline endpoints and callback handlers, don't create new ones.
- **L9 — Validator consistency**: Error detail format must be consistent between accept and decline endpoints.

### Git Intelligence Summary

Recent commits (last 5):
```
2646919 feat: story 4.3 — DM invitations with role, payout, and duration details
02f07f3 feat: story 4.2 — track assembly state with role breakdown and RBAC
cb6da04 fix: associate admin-created orders with customer Discord user
5476ce2 feat: story 4.1 — admin create multi-booster orders
2168906 fix: initialize current_step to WAITING when order enters IN_PROGRESS
```

**Key observations for 4.4:**
- `2646919` (Story 4.3) added `_build_invite_embed()` with `_ROLE_EMOJI` — reuse emoji mapping for accept/decline DM updates.
- `2646919` added `_parse_mentions_with_roles()` — reference for role constant names.
- `02f07f3` (Story 4.2) added `get_role_breakdown()` — reuse for accept response and stale-acceptance available slot computation.
- `02f07f3` added `team_members` to accept response — already present, ensure it survives the response enrichment.
- The `_disable_buttons()` helper at lines 527-555 has been stable across stories — safe to reuse, modify embed before calling.

### Project Context Reference

See `_bmad-output/project-context.md` for comprehensive rules. Key rules for this story:
- `_utc_now_naive()` for all datetimes (asyncpg rejects tz-aware)
- `expire_on_commit=False` on sessions
- `selectinload()` for relationships (never lazy-load in async)
- `FOR UPDATE + joinedload incompatible` — use separate queries (critical for role_breakdown loading in accept endpoint)
- `flush()` before `refresh()` when reading back in-memory changes
- Production enums are UPPERCASE
- `from_attributes=True` on Pydantic response models
- Integer arithmetic for all gold calculations (`math.floor`, no floats)
- Bot API calls return `None` on error, never raise
- No `TODO`, `FIXME`, stubs, or placeholder logic

### Detailed Implementation Reference

**Current accept response (to be enriched):**
```python
return {
    "order_booster_id": str(ob.id),
    "status": ob.status.value,
    "group_ready": ready,
    "assembly_status": order.assembly_status.value if order.assembly_status else None,
    "order_number": order.order_number,
    "team_members": team_members,
}
```

**Target accept response:**
```python
return {
    "order_booster_id": str(ob.id),
    "status": ob.status.value,
    "group_ready": ready,
    "assembly_status": order.assembly_status.value if order.assembly_status else None,
    "order_number": order.order_number,
    "team_members": team_members,
    # New fields for Story 4.4:
    "role": ob.role.value,
    "filled_slots": filled_slots,        # int: count of ACCEPTED/ACTIVE
    "required_boosters": order.required_boosters,  # int
    "payout_per_booster": calculate_payout_per_booster(order.total_gold, order.required_boosters),
    "service_name": order.service.name if order.service else "N/A",
    "role_breakdown": role_breakdown,     # dict from get_role_breakdown()
}
```

**Current error handling (to be improved):**
```python
except ValueError as exc:
    logger.warning("Accept invitation %s failed: %s", order_booster_id, exc)
    raise HTTPException(status_code=400, detail="Cannot accept invitation")
```

**Target error handling:**
```python
except ValueError as exc:
    error_msg = str(exc)
    logger.warning("Accept invitation %s failed: %s", order_booster_id, error_msg)

    detail = {"message": error_msg, "order_number": order.order_number}
    status_code = 400

    if "fully filled" in error_msg:
        status_code = 409
        # Compute available slots from template vs filled
        available = await _compute_available_slots(db, order)
        detail["available_slots"] = available
    elif "Cannot accept" in error_msg:
        status_code = 409  # Already processed

    raise HTTPException(status_code=status_code, detail=detail)
```

**Role capacity check in assembly_service (new logic):**
```python
# In accept_invitation(), after expiry check:
order_result = await db.execute(
    select(Order).where(Order.id == order_booster.order_id)
)
order = order_result.scalar_one()

if order.role_template_override:
    role_key = order_booster.role.value
    required_for_role = order.role_template_override.get(role_key, 0)

    filled_result = await db.execute(
        select(func.count()).select_from(OrderBooster).where(
            OrderBooster.order_id == order.id,
            OrderBooster.role == order_booster.role,
            OrderBooster.id != order_booster.id,
            OrderBooster.status.in_([
                OrderBoosterStatus.ACCEPTED,
                OrderBoosterStatus.ACTIVE,
            ]),
        )
    )
    filled_for_role = filled_result.scalar() or 0

    if filled_for_role >= required_for_role:
        raise ValueError(
            f"Role {role_key} is fully filled ({filled_for_role}/{required_for_role})"
        )
```

**Bot stale acceptance handler pattern:**
```python
async def _handle_accept(self, interaction, cog):
    result = await cog.api.accept_invitation(self.order_booster_id)
    if not result:
        # Stale/failed acceptance — try to provide helpful info
        order_number = _parse_order_from_embed(interaction.message)
        msg = "Failed to accept invitation. It may have expired or already been processed."

        if order_number:
            group = await cog.api.get_group(order_number)
            if group:
                available = _get_available_roles(group)
                if available:
                    roles_str = ", ".join(available)
                    msg = (
                        "This invitation is no longer valid. "
                        f"Available roles: {roles_str}. "
                        "Ask the lead to re-invite you."
                    )
                else:
                    msg = "This invitation is no longer valid. All roles are now filled."

        await _disable_buttons(
            interaction, discord.Color.dark_grey(), "Invitation no longer valid"
        )
        await interaction.followup.send(msg, ephemeral=True)
        return

    # Success — build enhanced DM update
    # ... (modify embed title, add team status field, etc.)
```

**Bot enhanced accept DM embed update:**
```python
# After successful accept:
role = result.get("role", "unknown")
role_display = role.upper() if role in ("mdps", "rdps") else role.title()
emoji = _ROLE_EMOJI.get(role, "\u2694\ufe0f")
filled = result.get("filled_slots", "?")
required = result.get("required_boosters", "?")

# Modify the existing embed (preserves original fields)
embed = interaction.message.embeds[0] if interaction.message and interaction.message.embeds else None
if embed:
    embed.title = f"Accepted \u2014 {emoji} {role_display}"
    embed.color = discord.Color.green()

    # Add team status field
    if result.get("group_ready"):
        embed.add_field(
            name="Team Status",
            value=f"\U0001f389 All {required} slots filled! Team ready.",
            inline=False,
        )
    else:
        remaining = required - filled if isinstance(required, int) and isinstance(filled, int) else "?"
        embed.add_field(
            name="Team Status",
            value=f"{filled}/{required} slots filled. Waiting for {remaining} more...",
            inline=False,
        )

    embed.set_footer(text="You accepted this invitation")

# Disable buttons and apply updated embed
# ... (use _disable_buttons pattern or manual button reconstruction)
```

**Helper to parse order_number from DM embed:**
```python
def _parse_order_from_embed(message: discord.Message | None) -> str | None:
    """Extract order number from the invite embed description."""
    if not message or not message.embeds:
        return None
    desc = message.embeds[0].description or ""
    match = re.search(r"order \*\*(.+?)\*\*", desc)
    return match.group(1) if match else None
```

**Helper to compute available roles from group data:**
```python
def _get_available_roles(group: dict) -> list[str]:
    """Determine which roles still have open slots from group data."""
    role_template = group.get("role_template_override")
    if not role_template:
        # Flat group — check total capacity
        filled = group.get("filled_slots", 0)
        required = group.get("required_boosters", 0)
        if filled < required:
            return ["Any role"]
        return []

    # Count filled per role from booster list
    filled_per_role: dict[str, int] = {}
    for b in group.get("boosters", []):
        status = b.get("status", "")
        if status in ("ACCEPTED", "ACTIVE", "INVITED"):
            role = b.get("role", "").lower()
            filled_per_role[role] = filled_per_role.get(role, 0) + 1

    available: list[str] = []
    for role, required in role_template.items():
        filled = filled_per_role.get(role, 0)
        if filled < required:
            display = role.upper() if role in ("mdps", "rdps") else role.title()
            available.append(f"{display} ({filled}/{required})")

    return available
```

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

- MissingGreenlet on `order.service.name` after `db.refresh(order)` — selectinload relationship invalidated by refresh(). Fixed by capturing service_name to local var before try block.

### Completion Notes List

- **Task 2**: Added role capacity check in `accept_invitation()` — uses `func.count()` on ACCEPTED/ACTIVE OrderBoosters per role vs `role_template_override`. Skips check for flat groups (no template).
- **Task 1**: Enriched accept response with 6 new fields: `role`, `filled_slots`, `required_boosters`, `payout_per_booster`, `service_name`, `role_breakdown`. Post-commit query for role_breakdown avoids FOR UPDATE + joinedload conflict.
- **Task 3**: Accept errors now return structured dict: `{"message": str, "order_number": str, "available_slots": list}`. 409 Conflict for role-filled and already-processed. 400 for expired. Decline errors also return structured dict.
- **Task 4**: Accept DM embed updated in-place: title changed to "Accepted — {emoji} {Role}", color green, Team Status field added showing filled/required slots or "Team Ready!" if group complete. Original embed fields preserved.
- **Task 5**: Stale acceptance handler: parses order_number from embed description via regex, calls `get_group()`, computes available roles, shows specific message. Buttons disabled with grey color and "Invitation expired or filled" footer.
- **Task 6**: Decline DM embed title changed to "Declined — {Role}" by parsing role from original title format "Group Invitation — {Role}".
- **Task 7**: 8 tests in `TestAcceptDeclineEnhanced` class — all passing. Tests cover enriched response, role-filled 409, expired 400, already-accepted 409, all-roles-filled empty available, flat group skip, decline already-declined, and group_ready with role_breakdown.
- **AC 3 (persistence)**: Pre-satisfied from v1 DynamicItem implementation. No changes needed.
- **Helper functions added**: `_parse_order_from_embed()` and `_get_available_roles()` in recruitment.py. `_compute_available_slots()` in bot.py.

### Senior Developer Review (AI)

**Reviewer:** MaleSyrup (Claude Opus 4.6)
**Date:** 2026-03-03
**Outcome:** Approved with fixes applied

**Findings (5 MEDIUM, 3 LOW):**

| ID | Severity | Issue | Fix Applied |
|----|----------|-------|-------------|
| M1 | MEDIUM | `_get_available_roles` per-role logic was dead code: group endpoint missing `role_template_override`, status case mismatch (UPPERCASE vs lowercase) | Added field to group response, fixed case comparison |
| M2 | MEDIUM | Accept handler duplicated `_disable_buttons()` button reconstruction logic | Replaced with `_disable_buttons()` call |
| M3 | MEDIUM | String matching (`"fully filled" in error_msg`) for error classification — fragile | Added `RoleCapacityError`/`InvalidStateError` exception subclasses |
| M4 | MEDIUM | Decline failure left buttons active — user could click repeatedly with no effect | Added `_disable_buttons()` call on decline failure path |
| M5 | MEDIUM | Double Order loading — router and service both queried same row | Added optional `order` param to `accept_invitation()`, router passes pre-loaded order |
| L1 | LOW | `_get_available_roles` excludes INVITED status (deviates from spec) | Kept as-is — implementation is better than spec (shows truly available, not pending) |
| L2 | LOW | No `response_model` on accept/decline bot endpoints | Not fixed — all 15+ bot endpoints lack response_model; fixing 2 creates inconsistency. Broader tech debt. |
| L3 | LOW | Test helpers duplicated httpx client setup | Extracted shared `_bot_post()` method |

### Change Log

- 2026-03-03: Story 4.4 implementation — enriched accept/decline responses, role capacity checks, enhanced bot DM updates, 8 new tests
- 2026-03-03: Code review fixes — exception subclasses (M3), order pass-through (M5), group endpoint `role_template_override` (M1), status case fix (M1), button dedup (M2), decline button disable (M4), test dedup (L3)

### File List

- `backend/app/services/assembly_service.py` — Modified: added `RoleCapacityError`/`InvalidStateError` exception subclasses, role capacity check in `accept_invitation()`, optional `order` parameter
- `backend/app/routers/bot.py` — Modified: enriched accept response (6 new fields), typed exception handling (409/400), `_compute_available_slots()` helper, `role_template_override` in group response, order pass-through to service
- `bot/cogs/recruitment.py` — Modified: `_handle_accept()` uses `_disable_buttons()`, `_handle_decline()` disables buttons on failure, `_get_available_roles()` case-insensitive status check
- `backend/tests/test_multi_booster.py` — Modified: added `TestAcceptDeclineEnhanced` class with 8 tests, extracted `_bot_post()` shared helper
