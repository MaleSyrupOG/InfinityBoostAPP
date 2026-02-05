# Phase 9: Multi-Booster Recruitment & Discord - Research

**Researched:** 2026-02-05
**Domain:** Discord bot interactions (slash commands, DM buttons, persistent views), FastAPI recruitment endpoints, assembly state machine integration
**Confidence:** HIGH

## Summary

Phase 9 builds the recruitment interaction layer on top of the Phase 8 data model. The lead booster (roll winner) recruits additional boosters via Discord slash commands. Invited boosters accept/decline via DM buttons. The order cannot transition to IN_PROGRESS until all slots are filled and the lead confirms `/start`.

The implementation requires three coordinated layers: (1) backend API endpoints for invite/accept/decline/leave/start operations, (2) a new Discord bot cog with slash commands and DynamicItem-based DM buttons that survive bot restarts, and (3) an auto-updating group embed in the ticket channel. The existing codebase already has the OrderBooster model, AssemblyService state machine, and dual-write pattern from Phase 8 -- this phase wires them to Discord interactions.

**Primary recommendation:** Use discord.py 2.6.4's `DynamicItem[discord.ui.Button]` for invitation accept/decline buttons in DMs (survives bot restarts without database-stored message IDs). Backend API endpoints handle all state mutations; the bot is a thin interaction layer that calls the API and manages Discord presentation.

## Standard Stack

### Core (already in codebase)

| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| discord.py | 2.6.4 | Discord bot framework | Already in use; DynamicItem available since 2.4.0 |
| FastAPI | 0.128.x | Backend API | Already in use; new recruitment endpoints follow existing patterns |
| SQLAlchemy 2.0 | 2.0.46 | ORM for OrderBooster model | Phase 8 model already exists |
| aiohttp | 3.11.11 | Bot HTTP client to backend | Shared session via BackendAPIClient |

### Supporting (already in codebase)

| Library | Version | Purpose | When to Use |
|---------|---------|---------|-------------|
| discord.ext.tasks | Built-in | Background task loops | Invitation expiry checker, assembly timeout checker |
| discord.app_commands | Built-in | Slash command framework | `/invite`, `/start`, `/leave` commands |
| Pydantic v2 | 2.12.x | Request/response schemas | New endpoint schemas |

### No New Dependencies Required

All functionality is achievable with the existing stack. No new pip packages needed.

## Architecture Patterns

### Recommended File Structure

```
bot/
  cogs/
    recruitment.py          # New cog: /invite, /start, /leave, DM buttons, group embed, background tasks

backend/
  app/
    routers/
      bot.py                # Extend with recruitment endpoints (invite, accept, decline, leave, start, group-status)
    services/
      assembly_service.py   # Extend with invite_booster(), accept_invitation(), decline_invitation(), leave_group(), start_order()
    models/
      order.py              # Add invitation_expires_at to OrderBooster, invitation_timeout_minutes to Service
```

### Pattern 1: Thin Bot / Fat Backend

**What:** The bot cog handles Discord presentation (embeds, buttons, channel permissions). All state mutations go through backend API calls. The AssemblyService is the single source of truth for state transitions.

**When to use:** Every command and button interaction.

**Why:** This is the existing pattern in the codebase (see `tickets.py` `OrderRollView` which calls `self.api.end_roll()`, `self.api.roll_on_order()`, etc.). The bot never writes directly to the database.

**Example flow for `/invite @user1 @user2`:**
```
1. Bot validates users have booster role locally (Discord role check)
2. Bot calls POST /bot/orders/{order_number}/invite with discord_ids
3. Backend validates: order exists, assembly_status==ASSEMBLING, open slots available, users are registered boosters
4. Backend creates OrderBooster records with status=INVITED, sets invitation_expires_at
5. Backend returns invite details
6. Bot sends DM to each invited user with Accept/Decline DynamicItem buttons
7. Bot posts notification in ticket channel
8. Bot updates group embed
```

### Pattern 2: DynamicItem for DM Buttons

**What:** Use `discord.ui.DynamicItem[discord.ui.Button]` with regex template patterns for accept/decline buttons sent in DMs. Buttons encode the order_booster_id in the custom_id and survive bot restarts.

**When to use:** Any button that must work after bot restart and doesn't require view state.

**Template pattern:**
```python
class AcceptInviteButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"invite:accept:(?P<order_booster_id>[0-9a-f-]+)"
):
    def __init__(self, order_booster_id: str):
        super().__init__(
            discord.ui.Button(
                label="Accept",
                style=discord.ButtonStyle.success,
                custom_id=f"invite:accept:{order_booster_id}",
                emoji="\u2705",
            )
        )
        self.order_booster_id = order_booster_id

    @classmethod
    async def from_custom_id(cls, interaction, item, match, /):
        return cls(match["order_booster_id"])

    async def callback(self, interaction):
        # Call backend API to accept
        # Update DM message to show choice
        # Notify ticket channel
        ...
```

**Registration in setup_hook (main.py):**
```python
self.add_dynamic_items(AcceptInviteButton, DeclineInviteButton)
```

**Critical detail:** DynamicItems must be registered in `setup_hook()` in `main.py`, NOT in the cog. The cog can define the classes, but `bot.add_dynamic_items()` must be called during setup. The cog module must be imported before registration so the classes are available.

### Pattern 3: Auto-Updating Group Embed

**What:** A single embed message in the ticket channel showing all group slots. Updated whenever a booster accepts, declines, leaves, or an invitation expires. The embed message ID is stored (either in-memory or via the order's discord_channel_id + search).

**Structure:**
```
[Group Assembly - WOW-0042]
Service: Mythic+ 15 Key
Required: 4 boosters

[Lead]    @LeadBooster    - Accepted
[Member]  @Booster2       - Accepted
[Member]  @Booster3       - Invited (expires in 23m)
[Member]  Empty           - Open slot

Progress: 2/4 slots filled
```

**Implementation:** Store the embed message ID on a dict in the cog (keyed by order_number). On bot restart, the embed can be re-fetched from the ticket channel by searching for bot messages with the specific embed title pattern.

### Pattern 4: Slash Command Parameter Design for `/invite`

**What:** Discord slash commands do NOT support variadic user parameters. The `/invite` command must use a string parameter where the lead types user mentions.

**Why:** This is a Discord platform limitation (confirmed: discord/discord-api-docs#2331, #3286). Variadic args for slash commands are not supported.

**Implementation:**
```python
@app_commands.command(name="invite", description="Invite boosters to your order")
@app_commands.describe(
    order_number="The order number (e.g., WOW-0042)",
    users="Mention the boosters to invite (e.g., @user1 @user2)"
)
async def invite_boosters(
    self,
    interaction: discord.Interaction,
    order_number: str,
    users: str
):
    # Parse mentions from the string: <@123456789>
    # Extract user IDs via regex: r'<@!?(\d+)>'
    ...
```

**Alternative considered:** Multiple separate `user1: discord.Member`, `user2: discord.Member | None`, etc. parameters. Rejected because: (a) ugly UX with many optional params, (b) context says "batch invites up to remaining open slots" which could be variable, (c) string parsing is simpler and matches the `/invite @user1 @user2` UX from the context document.

**Better alternative: Use the channel context.** Since `/invite` is used in the ticket channel, the order_number can be resolved from the channel name (e.g., `order-wow-0042`). This eliminates the `order_number` parameter and simplifies UX. The lead just types `/invite @user1 @user2`.

### Pattern 5: Background Task for Invitation Expiry

**What:** A `tasks.loop` that runs every 30-60 seconds, queries the backend for expired invitations, and auto-declines them.

**Existing pattern in codebase:** `check_orders_task` in `tickets.py` runs every 15 seconds. `check_cancellations_task` runs every 20 seconds. Follow the same pattern.

```python
@tasks.loop(seconds=30)
async def check_invitation_expiry(self):
    """Check for expired invitations and auto-decline them."""
    result = await self.api.get_expired_invitations()
    for invitation in result:
        await self.api.decline_invitation(invitation["id"], reason="expired")
        # Notify lead in ticket channel
        # Update group embed
```

**Alternative:** On-demand expiry check (check expiry only when someone interacts). Rejected because: expired invitations should notify the lead promptly, not only when another interaction occurs.

### Anti-Patterns to Avoid

- **Bot writing directly to database:** The bot has no database session. All state changes go through the backend API. (The bot has asyncpg/sqlalchemy in requirements.txt but the database.py file is unused -- all calls go through api_client.)
- **Storing DM message IDs in database for persistence:** Use DynamicItem instead. The custom_id contains all needed state. No need to track message IDs.
- **Using `View(timeout=None)` for DM buttons:** This only works while the bot process is alive. DynamicItem survives restarts.
- **Parsing user mentions with split():** Use regex `r'<@!?(\d+)>'` to reliably extract Discord user IDs from mention strings.
- **Granting channel access to booster role:** The ticket already grants access to the booster Discord role. For multi-booster recruitment, individual booster permission overwrites are needed (the context says "Accepted boosters get ticket channel access immediately" and "Boosters who leave via /leave lose ticket channel access immediately"). Use `channel.set_permissions(member, read_messages=True/None)`.

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| Persistent DM buttons | Custom message ID tracking + `add_view()` on restart | `DynamicItem[discord.ui.Button]` | Encodes state in custom_id, auto-dispatches via regex, no DB storage needed |
| State machine transitions | Ad-hoc status checks in bot code | `AssemblyService.transition_assembly()` | Already built in Phase 8; enforces valid transitions centrally |
| Booster validation | Discord role check only | Backend validates User.role via API | A user might have Discord role but not be registered in the system |
| Slot counting | Count in bot memory | `AssemblyService.get_filled_slots()` / `check_group_ready()` | Already built; single source of truth in database |
| Invitation timeout scheduling | Per-invite asyncio.sleep() | Background `tasks.loop` + `invitation_expires_at` column | Survives bot restart; simpler; follows existing codebase pattern |

## Common Pitfalls

### Pitfall 1: Discord Slash Command Variadic Parameters

**What goes wrong:** Trying to accept multiple `discord.Member` parameters for batch invites.
**Why it happens:** Discord API does not support variadic slash command parameters.
**How to avoid:** Accept a string parameter and parse mentions with regex `r'<@!?(\d+)>'`.
**Warning signs:** Seeing "slash commands don't support greedy/variadic" in Discord docs.

### Pitfall 2: DM Button Interactions After Bot Restart

**What goes wrong:** Buttons stop working after bot restarts because `View` instances are lost from memory.
**Why it happens:** Standard `discord.ui.View` with `timeout=None` is only persistent while the bot process runs. The view object is garbage collected on restart.
**How to avoid:** Use `DynamicItem` which uses regex pattern matching on custom_id -- no view instance needed.
**Warning signs:** Buttons showing "This interaction failed" after a bot restart.

### Pitfall 3: Race Condition on Concurrent Accept/Decline

**What goes wrong:** Two button clicks arrive simultaneously; both succeed or cause duplicate state changes.
**Why it happens:** No locking on the OrderBooster record.
**How to avoid:** Backend endpoint should use `SELECT ... FOR UPDATE` or check-and-set pattern. The first accept/decline sets the status; subsequent calls on the same OrderBooster return an error ("already responded").
**Warning signs:** OrderBooster status flickering or duplicate notifications.

### Pitfall 4: Channel Permission Overwrites Accumulation

**What goes wrong:** Granting per-user permissions on ticket channels accumulates overwrites as boosters join/leave.
**Why it happens:** `channel.set_permissions(member, overwrite=None)` is needed to remove, not `read_messages=False`.
**How to avoid:** When a booster leaves, call `channel.set_permissions(member, overwrite=None)` to remove the overwrite entirely, rather than setting `read_messages=False` which creates a deny overwrite.
**Warning signs:** Channel permissions list growing with stale entries.

### Pitfall 5: Naive Datetime for invitation_expires_at

**What goes wrong:** asyncpg rejects timezone-aware datetimes for TIMESTAMP WITHOUT TIME ZONE columns.
**Why it happens:** Using `datetime.now(timezone.utc)` instead of `_utc_now_naive()`.
**How to avoid:** Use the existing `_utc_now_naive()` helper from `app.models.order`. This is documented in project MEMORY.md as a lesson learned.
**Warning signs:** `asyncpg.InvalidDatetimeFormatError`.

### Pitfall 6: Embed Message Edits Hitting Discord Rate Limits

**What goes wrong:** Rapid embed updates (multiple accepts in quick succession) trigger Discord rate limits.
**Why it happens:** Each accept/decline immediately edits the group embed.
**How to avoid:** Debounce embed updates. After modifying state, schedule an embed refresh with a short delay (1-2 seconds). If another update arrives before the refresh fires, reset the timer. This batches rapid updates into a single edit.
**Warning signs:** 429 Too Many Requests from Discord, or embed updates lagging.

### Pitfall 7: Order Number Resolution from Channel

**What goes wrong:** `/invite` command requires the order number, but the lead is already in the ticket channel.
**Why it happens:** Not using the channel context.
**How to avoid:** Resolve the order number from the channel name (format: `order-wow-XXXX`). If the command is not used in a ticket channel, require the order_number parameter. Make order_number optional with channel-based fallback.
**Warning signs:** Lead having to type the order number they can already see.

## Code Examples

### DynamicItem Accept/Decline Buttons (discord.py 2.6.4)

```python
# Source: discord.py official examples/views/persistent.py + documentation
import re
import discord

class AcceptInviteButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"invite:accept:(?P<ob_id>[0-9a-f-]+)"
):
    """Persistent accept button for booster invitations sent via DM."""

    def __init__(self, order_booster_id: str) -> None:
        super().__init__(
            discord.ui.Button(
                label="Accept",
                style=discord.ButtonStyle.success,
                custom_id=f"invite:accept:{order_booster_id}",
            )
        )
        self.order_booster_id = order_booster_id

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Button,
        match: re.Match[str],
        /,
    ):
        return cls(match["ob_id"])

    async def callback(self, interaction: discord.Interaction) -> None:
        # Call backend to accept
        bot = interaction.client
        result = await bot.api_client.session.post(
            f"/bot/assembly/accept/{self.order_booster_id}",
            headers={"X-Bot-Key": bot.api_client.bot_api_key},
        )
        # ... handle response, update DM embed, notify ticket channel
```

### Slash Command with Mention Parsing

```python
# Source: discord.py app_commands documentation
import re

MENTION_RE = re.compile(r"<@!?(\d+)>")

@app_commands.command(name="invite", description="Invite boosters to this order")
@app_commands.describe(users="Mention boosters to invite (e.g., @user1 @user2)")
async def invite_boosters(
    self,
    interaction: discord.Interaction,
    users: str,
):
    await interaction.response.defer(ephemeral=True)

    # Parse mentions
    user_ids = MENTION_RE.findall(users)
    if not user_ids:
        await interaction.followup.send("Please mention at least one user.", ephemeral=True)
        return

    # Resolve order from channel name
    order_number = self._resolve_order_from_channel(interaction.channel)
    if not order_number:
        await interaction.followup.send("Use this command in an order ticket channel.", ephemeral=True)
        return

    # Validate all mentioned users are guild members with booster role
    valid_members = []
    for uid in user_ids:
        member = interaction.guild.get_member(int(uid))
        if member and any(r.id == Config.BOOSTER_ROLE_ID for r in member.roles):
            valid_members.append(member)

    # Call backend API
    result = await self.api.invite_boosters(
        order_number=order_number,
        discord_ids=[str(m.id) for m in valid_members],
    )
    # ... handle result, send DMs, update embed
```

### Channel Permission Grant/Revoke

```python
# Source: discord.py documentation - channel.set_permissions()
# Grant access when booster accepts
await channel.set_permissions(
    member,
    read_messages=True,
    send_messages=True,
    attach_files=True,
)

# Revoke access when booster leaves (remove overwrite entirely)
await channel.set_permissions(member, overwrite=None)
```

### Group Assembly Embed

```python
# Source: existing codebase embed patterns (orders.py, tickets.py)
def build_group_embed(order_data: dict, boosters: list[dict]) -> discord.Embed:
    """Build the auto-updating group assembly embed."""
    embed = discord.Embed(
        title=f"Group Assembly - {order_data['order_number']}",
        color=discord.Color.blue(),
    )
    embed.add_field(name="Service", value=order_data["service_name"], inline=True)
    embed.add_field(
        name="Required",
        value=f"{order_data['required_boosters']} boosters",
        inline=True,
    )

    # Slot list
    slot_lines = []
    filled = 0
    for b in boosters:
        status_icon = {"accepted": "\u2705", "active": "\u2705", "invited": "\u23f3", "declined": "\u274c"}.get(b["status"], "\u2753")
        role_label = b["role"].capitalize()
        slot_lines.append(f"{status_icon} **[{role_label}]** <@{b['discord_id']}> - {b['status'].capitalize()}")
        if b["status"] in ("accepted", "active"):
            filled += 1

    # Add empty slots
    remaining = order_data["required_boosters"] - len(boosters)
    for _ in range(remaining):
        slot_lines.append("\u2b1c **[Open]** Empty slot")

    embed.add_field(name="Group Slots", value="\n".join(slot_lines) or "No slots", inline=False)
    embed.set_footer(text=f"{filled}/{order_data['required_boosters']} slots filled")

    return embed
```

### Backend API Endpoint Pattern (invite)

```python
# Source: existing bot.py router patterns
class InviteRequest(BaseModel):
    model_config = ConfigDict(strict=True)
    discord_ids: list[str]
    inviter_discord_id: str

@router.post("/orders/{order_number}/invite")
async def invite_boosters(
    order_number: str,
    data: InviteRequest,
    db: AsyncSession = Depends(get_db),
    _: bool = Depends(verify_bot_key),
):
    """Invite boosters to a multi-booster order."""
    # 1. Get order, validate assembly_status == ASSEMBLING
    # 2. Count open slots, validate len(discord_ids) <= remaining
    # 3. For each discord_id: validate user exists and is booster
    # 4. Create OrderBooster with status=INVITED, set invitation_expires_at
    # 5. Return list of created invitations with expiry times
```

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| `View(timeout=None)` + `add_view()` on restart | `DynamicItem` with regex template | discord.py 2.4.0 (2024) | No need to store message IDs; buttons auto-dispatch |
| Text prefix commands (`!invite`) | Slash commands (`/invite`) | discord.py 2.0 (2022) | Better UX, parameter validation, autocomplete |
| Multiple `user: Member` params | Single string param + mention parsing | Discord platform limitation | Only way to support variable-count user mentions |

## Model Changes Required

### OrderBooster: Add `invitation_expires_at`

```python
# In app/models/order.py - OrderBooster class
invitation_expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
```

This allows the backend to compute expiry per-invitation. The expiry duration comes from the Service model or a default constant.

### Service: Add `invitation_timeout_minutes`

```python
# In app/models/service.py - Service class
invitation_timeout_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
```

Per-service configurable timeout. Falls back to a default constant (e.g., 30 minutes) when NULL.

### Alembic Migration

A new migration adding these two columns. Both nullable with no server_default needed (new columns, not backfill-sensitive).

## API Endpoints Needed

| Method | Path | Purpose | Who Calls |
|--------|------|---------|-----------|
| POST | `/bot/orders/{order_number}/invite` | Create invitations for boosters | Bot `/invite` command |
| POST | `/bot/assembly/accept/{order_booster_id}` | Accept an invitation | Bot DM button |
| POST | `/bot/assembly/decline/{order_booster_id}` | Decline an invitation | Bot DM button |
| POST | `/bot/assembly/leave/{order_booster_id}` | Leave an accepted group | Bot `/leave` command |
| POST | `/bot/orders/{order_number}/start` | Lead confirms start | Bot `/start` command |
| GET | `/bot/orders/{order_number}/group` | Get current group composition | Bot for embed updates |
| GET | `/bot/assembly/expired` | Get expired invitations | Bot background task |
| POST | `/bot/assembly/expire/{order_booster_id}` | Auto-decline expired invitation | Bot background task |

## Open Questions

1. **Admin invite mechanism (Claude's Discretion)**
   - What we know: Both lead boosters and admins can invite. Admins can use Discord or dashboard.
   - Recommendation: Admins use the same `/invite` command in the ticket channel (they have access). For dashboard, defer to Phase 10 or add a simple admin endpoint that mirrors the bot invite flow. Keep it simple for Phase 9: Discord-only invites for both lead and admin.

2. **Assembly timeout default value (Claude's Discretion)**
   - What we know: `ASSEMBLY_TIMEOUT_MINUTES = 60` already exists in assembly_service.py.
   - Recommendation: Keep 60 minutes as assembly timeout. For invitation timeout, use 30 minutes as default (configurable per-service via `invitation_timeout_minutes`).

3. **Expiry check mechanism (Claude's Discretion)**
   - What we know: Codebase already uses `tasks.loop` for background polling (15s for orders, 20s for cancellations).
   - Recommendation: Use `tasks.loop(seconds=30)` for invitation expiry. On-demand check is insufficient because expired invitations need to notify the lead promptly. The backend handles the actual expiry logic; the bot just polls and acts on results.

4. **Embed message tracking across bot restarts**
   - What we know: The group embed message ID must be known to edit it.
   - What's unclear: Whether to store it in the backend (via `discord_channel_id` field repurposed or new field) or re-discover via channel history search.
   - Recommendation: Store a `group_embed_message_id` in the Order model (new nullable column) or as part of the bot's in-memory cache that re-discovers on demand. The simpler approach: when the bot needs to update the embed but doesn't have the message ID cached, search the ticket channel for the bot's message with the embed title pattern. This avoids a migration for a single Discord message ID.

## Sources

### Primary (HIGH confidence)
- **Codebase analysis** - Read all relevant files: `bot/main.py`, `bot/cogs/orders.py`, `bot/cogs/tickets.py`, `bot/api_client.py`, `bot/config.py`, `backend/app/models/order.py`, `backend/app/models/service.py`, `backend/app/models/user.py`, `backend/app/services/assembly_service.py`, `backend/app/routers/bot.py`, `backend/app/routers/admin.py`, `backend/tests/conftest.py`, `backend/tests/test_multi_booster.py`
- [discord.py persistent views example](https://github.com/Rapptz/discord.py/blob/master/examples/views/persistent.py) - DynamicItem class definition, template pattern, registration
- [discord.py DynamicItem tutorial](http://blog.thegamecracks.xyz/discord.py/persistent_views.html) - Pattern matching, from_custom_id, callback, reconstruction
- [discord.py tasks documentation](https://discordpy.readthedocs.io/en/stable/ext/tasks/index.html) - Background task loop patterns

### Secondary (MEDIUM confidence)
- [Discord API variadic arguments discussion](https://github.com/discord/discord-api-docs/discussions/3286) - Confirms no variadic slash command params
- [discord.py DynamicItem release discussion](https://github.com/Rapptz/discord.py/discussions/9700) - Available since 2.4.0
- [discord.py channel permissions](https://github.com/Rapptz/discord.py/issues/1622) - set_permissions() usage

### Tertiary (LOW confidence)
- None -- all findings verified against codebase or official sources.

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH - all libraries already in codebase, versions pinned
- Architecture: HIGH - patterns directly observed in existing codebase (thin bot/fat backend, DynamicItem from official docs)
- Pitfalls: HIGH - most derived from codebase analysis and discord.py documentation; datetime pitfall from project MEMORY.md
- Model changes: HIGH - extend existing Phase 8 models with nullable columns
- API design: HIGH - follows exact patterns from existing bot.py router

**Research date:** 2026-02-05
**Valid until:** 2026-03-07 (30 days -- stable domain, no fast-moving dependencies)
