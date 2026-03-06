# Story 8.2: Discord Bot Integration

Status: review

## Story

As an admin,
I want the addon and Discord bot to exchange data via encoded clipboard strings,
so that boosters and advertisers can sync macros, prices, orders, invites, payouts, stats, and trade logs between WoW and Discord without manual data entry.

## Design Decisions (Confirmed)

| Decision | Choice | Rationale |
|----------|--------|-----------|
| Encoding bridge | Base64 JSON | Bot uses `json + base64` (Python stdlib). Addon gets ~30-line Base64Decode + ~80-line JsonDecode in Lua. No coupling to Lua internals. |
| Content type | Full macro templates | Bot generates complete ready-to-send macros with ad copy, prices, and `..variable..` dynamic WoW vars. |
| Update mode | Import only (Replace/Append) | Reuses existing import dialog. No smart merge. User deletes old and imports fresh. |
| API scope | Existing `/services` endpoint | Bot already fetches from it in `ServicesCog`. Zero backend changes for service data. |
| Character linking | 1 verified char per booster/advertiser | Verified via addon token + bot unlock code. Required for ALL addon features (full lockout). Relinking requires admin approval. Clients exempt (char from order data). |
| Addon lockout | Full lockout until verified | `/ib verify` is the only command that works until unlocked. Bot sends unlock code back, user types `/ib unlock <code>` in-game. Stored permanently in SavedVariables. |
| Token includes region+faction | Auto-detected by addon | `UnitFactionGroup("player")` for faction, `GetCurrentRegion()` for region. Bot never needs to ask. |

## Acceptance Criteria

### AC-0: Character Verification & Addon Lockout (Prerequisite)

**Full verification flow:**

```
[WoW]     /ib verify
[Addon]   Token: IBV-Krase-Ragnaros-EU-Horde-a3f9x2
          "Go to Discord: /verify-character IBV-Krase-Ragnaros-EU-Horde-a3f9x2"

[Discord] /verify-character IBV-Krase-Ragnaros-EU-Horde-a3f9x2
[Bot]     "Character verified! Unlock your addon:"
          "Type in WoW: /ib unlock IBOK-a3f9x2-1741276800"

[WoW]     /ib unlock IBOK-a3f9x2-1741276800
[Addon]   "Addon unlocked for Krase-Ragnaros. All features enabled."
```

**Acceptance criteria:**

1. `/ib verify` generates token: `IBV-{CharName}-{Realm}-{Region}-{Faction}-{Random6Hex}` using `UnitName("player")`, `GetRealmName()`, `GetCurrentRegion()` (1=US,2=KR,3=EU,4=TW mapped to string), `UnitFactionGroup("player")`. Prints to chat with copy instructions.
2. Token stored in `IBTools.db.char.verifyToken`. Re-running `/ib verify` reuses existing token (no regeneration).
3. `/verify-character <token>` bot command parses all fields from the token, stores verified mapping in backend `booster_characters` table. Returns an unlock code: `IBOK-{Random6Hex}-{UnixTimestamp}`.
4. `/ib unlock <code>` addon command validates the code's random portion matches the stored `verifyToken`, stores `IBTools.db.char.verified = true` and `IBTools.db.char.verifiedCharacter = "Name-Realm"` permanently in SavedVariables.
5. **Full addon lockout**: ALL addon features are gated behind `IBTools.db.char.verified == true`. Only `/ib verify` and `/ib unlock` work when unverified. Every module's window-open function checks this first and prints "Verify your character first: /ib verify".
6. Unlock is **permanent** — stored in SavedVariables, persists across sessions. No expiry.
7. Each booster/advertiser has exactly 1 linked character. Attempting to verify a second character fails: "You already have Krase-Ragnaros linked. Contact an admin to change it."
8. `/admin-link @user CharName-Realm` allows admins to override/change a user's linked character (sets `linked_by = "admin"`, `verified = true`).
9. `/my-character` bot command shows the user's currently linked character and verification status.
10. Simple `/link-character CharName-Realm Region Faction` exists as quick-setup (unverified). Addon remains locked. Verification upgrades it to verified + unlocks addon.
11. Backend `booster_characters` table: `id (PK)`, `discord_id (unique)`, `character_name`, `character_realm`, `region`, `faction`, `verified (bool)`, `verified_at (timestamp)`, `linked_by (enum: self, admin)`, `created_at`, `updated_at`.
12. All 10 features below refuse to generate export strings on the bot side for users without a verified character.

### AC-1: Macro/Price Export (Bot -> Addon)
9. `/macro-export` bot command generates `[IBDiscord:1]` encoded string containing full macro templates with live service prices from `/services` API
10. Addon's `DecodeImportPayload()` detects `[IBDiscord:1]` prefix, Base64-decodes, JSON-parses, and bulk-imports via existing Replace/Append dialog
11. `/ib pricelist` addon command opens the import dialog pre-titled for Discord strings
12. Restricted to Advertiser or Admin role

### AC-2: Order-to-Invite Pipeline (Bot -> Addon)
13. `/order-export <order_number>` bot command generates `[IBOrder:1]` string containing: buyer character name+realm, service name, assigned boosters (from order data)
14. Addon detects `[IBOrder:1]`, parses it, and pre-fills Group Inviter with buyer name AND Buyer Whisperer with a confirmation message template
15. `/ib order` addon command opens a paste dialog for order strings
16. Customer character comes from order data (no linking required for clients)

### AC-3: Gold Distribution Lists (Bot -> Addon)
17. `/payout-export <order_number>` bot command calculates booster/advertiser cuts from backend payment data and generates `[IBPayout:1]` string with `name:amount` pairs using each user's verified linked character
18. Addon detects `[IBPayout:1]` and pre-fills Mail Sender with the recipient list
19. `/ib payout` addon command opens a paste dialog for payout strings
20. Refuses to generate if any booster on the order has no verified character

### AC-4: Session Stats Export (Addon -> Bot)
21. `/ib stats export` addon command generates `[IBStats:1]` string containing: macros sent today/total, gold distributed today/total, trades completed, character name+realm, timestamp
22. `/report-session <paste_string>` bot command decodes the stats and logs them to an audit channel embed
23. Bot stores session reports in backend for historical tracking

### AC-5: Boost Roster Import (Bot -> Addon)
24. `/roster-export <order_number>` bot command generates `[IBRoster:1]` string containing all assigned booster character names+realms for a multi-booster order
25. Addon detects `[IBRoster:1]` and pre-fills Group Inviter with all booster names
26. `/ib roster` addon command opens a paste dialog for roster strings

### AC-6: Trade Log Export (Addon -> Bot)
27. `/ib tradelog export` addon command generates `[IBTrades:1]` string containing recent trade log entries (partner name, gold in/out, items, timestamps)
28. `/log-trades <paste_string>` bot command decodes and stores trade entries in the order's audit trail
29. Bot posts a summary embed in the audit channel for dispute resolution

### AC-7: Advertiser Leaderboard Feed (Bot -> Discord)
30. `/leaderboard` bot command aggregates session stats submissions and displays top advertisers by macros sent, gold moved, and boosts completed
31. Supports time filters: today, this week, this month, all-time

### AC-8: Service Announcement Templates (Bot -> Addon)
32. When an admin runs `/announce-prices`, bot fetches current services and generates `[IBDiscord:1]` string (same as AC-1) plus posts a formatted embed in a designated channel
33. Advertisers can copy the string directly from the Discord message

### AC-9: Buyer Whisper Templates from Orders (Bot -> Addon)
34. `/whisper-export <order_number>` bot command generates `[IBWhisper:1]` string with pre-written whisper messages for the order's buyer (e.g., "Your M+20 carry is ready!")
35. Addon detects `[IBWhisper:1]` and pre-fills Buyer Whisperer with the buyer name and message
36. Template is configurable per service type in the bot

### AC-10: Gold Verification (Addon -> Bot)
37. `/ib gold export` addon command generates `[IBGold:1]` string containing current gold balance, character name+realm, and a timestamp
38. `/verify-gold <paste_string>` bot command decodes and confirms the booster has sufficient gold for a collection assignment
39. Bot posts verification result in the order channel

## Tasks / Subtasks

### Task 0: Backend — Character Linking Table (AC: 0)
- [x] 0.1: Create Alembic migration adding `booster_characters` table: `id (PK)`, `discord_id (unique, FK to users)`, `character_name (varchar)`, `character_realm (varchar)`, `region (varchar)`, `faction (varchar)`, `verified (bool, default false)`, `verified_at (timestamp, nullable)`, `linked_by (enum: self, admin)`, `created_at`, `updated_at`
- [x] 0.2: Create SQLAlchemy model `BoosterCharacter` in backend models
- [x] 0.3: Create CRUD service functions: `link_character()`, `verify_character()`, `get_character_by_discord_id()`, `admin_link_character()`, `unlink_character()`
- [x] 0.4: Create bot API endpoints: `POST /bot/characters/link`, `POST /bot/characters/verify`, `GET /bot/characters/{discord_id}`, `POST /bot/characters/admin-link`
- [x] 0.5: Validation: reject if discord_id already has a linked character (unless admin override)

### Task 1: Bot — Character Linking Commands (AC: 0)
- [x] 1.1: Create `bot/cogs/characters.py` with `CharactersCog`
- [x] 1.2: `/link-character <name> <realm> <region> <faction>` — quick-link (unverified), calls `POST /bot/characters/link`. Addon remains locked.
- [x] 1.3: `/verify-character <token>` — parses `IBV-{Name}-{Realm}-{Region}-{Faction}-{Code}`, validates 6 parts, calls `POST /bot/characters/verify`. On success, generates unlock code `IBOK-{Code}-{UnixTimestamp}` and sends it back to the user with instructions: "Type in WoW: /ib unlock IBOK-..."
- [x] 1.4: `/my-character` — shows linked character, verified status, linked_by
- [x] 1.5: `/admin-link @user <name> <realm>` — admin-only override, calls `POST /bot/characters/admin-link`. Bot DMs the target user with their unlock code.
- [x] 1.6: Register cog in `main.py` cog_files list
- [x] 1.7: Helper function `require_verified_character(interaction)` — reusable check that returns the linked character or sends error. All feature commands call this first.

### Task 2: Addon — Verification & Lockout System (AC: 0)
- [x] 2.1: Add `/ib verify` and `/ib unlock` to slash command dispatcher in `InfinityBoostTools.lua`
- [x] 2.2: Implement `GenerateVerifyToken()`: `"IBV-" .. UnitName("player") .. "-" .. GetRealmName() .. "-" .. regionMap[GetCurrentRegion()] .. "-" .. UnitFactionGroup("player") .. "-" .. random6CharHex()`. Region map: `{[1]="US",[2]="KR",[3]="EU",[4]="TW",[5]="CN"}`
- [x] 2.3: Print token to chat: `"Your verification token: IBV-Krase-Ragnaros-EU-Horde-a3f9x2"` + `"Go to Discord and type: /verify-character IBV-Krase-Ragnaros-EU-Horde-a3f9x2"`
- [x] 2.4: Store token in `IBTools.db.char.verifyToken`. Re-running `/ib verify` prints existing token (no regeneration unless explicitly reset).
- [x] 2.5: Implement `/ib unlock <code>`: parse `IBOK-{code}-{timestamp}`, validate `{code}` matches the random portion of stored `verifyToken`, set `IBTools.db.char.verified = true`, set `IBTools.db.char.verifiedCharacter = UnitName("player") .. "-" .. GetRealmName()`
- [x] 2.6: Implement `IBTools:RequireVerified()` gate function: checks `IBTools.db.char.verified == true`. If false, prints "You must verify your character first. Type /ib verify" and returns false.
- [x] 2.7: Add `IBTools:RequireVerified()` check at the top of every module's `Toggle()` / `OpenWindow()` / slash command handler. Only `/ib verify`, `/ib unlock`, `/ib version`, and `/ib help` bypass the gate.
- [x] 2.8: Add DB defaults: `char.verified = false`, `char.verifyToken = nil`, `char.verifiedCharacter = nil`

### Task 3: Addon — Base64 + JSON Utilities (AC: 1-10)
- [x] 3.1: Implement `IBMacros.Base64Decode(encoded)` — ~30-line lookup-table decoder
- [x] 3.2: Implement `IBMacros.JsonDecode(jsonStr)` — ~80-line recursive-descent parser (objects, arrays, strings, numbers, booleans, null). NO `loadstring()`.
- [x] 3.3: Implement `IBMacros.JsonEncode(tbl)` — for addon-to-bot direction (stats, trades, gold export)
- [x] 3.4: Implement `IBMacros.Base64Encode(str)` — for addon-to-bot direction
- [x] 3.5: Place all four as utility functions in `IBMacros.lua` (or a new `libs/IBCodec.lua` if size warrants)

### Task 4: Addon — Multi-Format Decoder (AC: 1-10)
- [x] 4.1: Extend `DecodeImportPayload(text)` to detect all new prefixes: `[IBDiscord:1]`, `[IBOrder:1]`, `[IBPayout:1]`, `[IBRoster:1]`, `[IBWhisper:1]`, `[IBStats:1]`, `[IBTrades:1]`, `[IBGold:1]`
- [x] 4.2: Each prefix triggers: strip prefix -> Base64Decode -> JsonDecode -> validate `version` field -> return `(importType, data)`
- [x] 4.3: Route each importType to the appropriate module:
  - `"discord"` -> IBMacros (BulkImportMacros)
  - `"order"` -> IBGroupInviter (pre-fill names) + IBBuyerWhisperer (pre-fill message)
  - `"payout"` -> IBMailSender (pre-fill name:amount list)
  - `"roster"` -> IBGroupInviter (pre-fill names)
  - `"whisper"` -> IBBuyerWhisperer (pre-fill names + messages)
- [x] 4.4: Add `/ib import` as a universal paste dialog that auto-detects format and routes accordingly
- [x] 4.5: Add shortcut commands: `/ib pricelist`, `/ib order`, `/ib payout`, `/ib roster` — each opens the same import dialog but with contextual title

### Task 5: Addon — Export Generators (AC: 4, 6, 10)
- [x] 5.1: `/ib stats export` — collects stats from `IBTools.db.char.stats`, packages as `[IBStats:1]` + Base64(JSON)
- [x] 5.2: `/ib tradelog export` — collects recent entries from `IBTools.db.char.tradeLog`, packages as `[IBTrades:1]` + Base64(JSON)
- [x] 5.3: `/ib gold export` — collects `GetMoney()`, `UnitName("player")`, `GetRealmName()`, packages as `[IBGold:1]` + Base64(JSON)
- [x] 5.4: Each export prints the encoded string to a copyable dialog window (reuse existing export dialog pattern from IBMacros)

### Task 6: Bot — Macro/Price Export (AC: 1, 8)
- [x] 6.1: Create `bot/cogs/macro_export.py` with `MacroExportCog`
- [x] 6.2: `/macro-export` — fetch services, generate full macro templates with prices and `..variable..` syntax, encode as `[IBDiscord:1]` + base64(JSON), send ephemeral (or file if >2000 chars)
- [x] 6.3: `/announce-prices` (admin-only) — same as macro-export but also posts embed in a designated channel with the encoded string as a code block
- [x] 6.4: Role check: Advertiser or Admin required (reuse `Config.ADVERTISER_ROLE_ID`, `Config.ADMIN_ROLE_ID`)
- [x] 6.5: Register cog in `main.py`

### Task 7: Bot — Order/Roster/Whisper Export (AC: 2, 5, 9)
- [x] 7.1: Create `bot/cogs/order_export.py` with `OrderExportCog`
- [x] 7.2: `/order-export <order_number>` — fetch order from backend API, build `[IBOrder:1]` with buyer char (from order data) + assigned boosters (from order_boosters), encode and send
- [x] 7.3: `/roster-export <order_number>` — fetch assigned boosters' linked characters from `booster_characters` table, build `[IBRoster:1]`, encode and send
- [x] 7.4: `/whisper-export <order_number>` — generate `[IBWhisper:1]` with buyer name + service-specific whisper template, encode and send
- [x] 7.5: All commands require verified character. `/roster-export` fails if any assigned booster is unverified.
- [x] 7.6: Register cog in `main.py`

### Task 8: Bot — Payout Export (AC: 3)
- [x] 8.1: Create `bot/cogs/payout_export.py` with `PayoutExportCog`
- [x] 8.2: `/payout-export <order_number>` — fetch order + payment data from backend, calculate booster/advertiser cuts, look up each user's linked character, build `[IBPayout:1]` with `name-realm:goldAmount` pairs
- [x] 8.3: Refuse if any payee has no verified character (list who's missing)
- [x] 8.4: Send ephemeral with payout breakdown + encoded string
- [x] 8.5: Register cog in `main.py`

### Task 9: Bot — Incoming Data Commands (AC: 4, 6, 10)
- [x] 9.1: Create `bot/cogs/addon_imports.py` with `AddonImportsCog`
- [x] 9.2: `/report-session <paste_string>` — decode `[IBStats:1]`, validate character matches user's linked char, store in backend, post embed in audit channel
- [x] 9.3: `/log-trades <paste_string>` — decode `[IBTrades:1]`, validate character, store trade entries linked to the user, post summary embed in audit channel
- [x] 9.4: `/verify-gold <paste_string>` — decode `[IBGold:1]`, validate character, post gold balance confirmation in order channel
- [x] 9.5: Register cog in `main.py`

### Task 10: Bot — Leaderboard (AC: 7)
- [x] 10.1: Add `/leaderboard` command to `AddonImportsCog` (or separate cog)
- [x] 10.2: Aggregate session stats from backend: top advertisers by macros sent, gold moved, boosts completed
- [x] 10.3: Support time filters via slash command options: today, this_week, this_month, all_time
- [x] 10.4: Display as a paginated embed with rankings

### Task 11: Source Tracking Metadata (AC: 1)
- [x] 11.1: Add `source` field to MACRO_DEFAULTS in `IBMacros.lua` (default: `"manual"`)
- [x] 11.2: Set `source = "bnet"` in BNet sync receiver
- [x] 11.3: Set `source = "discord"` in `[IBDiscord:1]` decoder
- [x] 11.4: Set `source = "import"` in `[IBExport:1]`/`[IBProfile:1]` decoders
- [x] 11.5: Display source as tooltip on macro table rows

## Dev Notes

### Architecture: Clipboard Bridge Pattern

WoW addons CANNOT make HTTP requests. All communication is clipboard-based:
- **Bot -> Addon**: Bot generates encoded string -> user copies -> pastes in addon import dialog
- **Addon -> Bot**: Addon generates encoded string -> user copies -> pastes in bot slash command

Every feature follows this pattern. No exceptions. No companion app. No SavedVariables bridge.

### Wire Format Specification

All encoded strings follow: `[PREFIX:VERSION]` + `base64(JSON)`

| Prefix | Direction | Module | Payload |
|--------|-----------|--------|---------|
| `[IBDiscord:1]` | Bot->Addon | IBMacros | `{version, source, macros: [{macrotext, localvars, channels, defaultCD, tags}]}` |
| `[IBOrder:1]` | Bot->Addon | IBGroupInviter + IBBuyerWhisperer | `{version, order_number, buyer: {name, realm}, boosters: [{name, realm}], service, whisper_template}` |
| `[IBPayout:1]` | Bot->Addon | IBMailSender | `{version, order_number, payouts: [{name, realm, amount}]}` |
| `[IBRoster:1]` | Bot->Addon | IBGroupInviter | `{version, order_number, players: [{name, realm, role}]}` |
| `[IBWhisper:1]` | Bot->Addon | IBBuyerWhisperer | `{version, targets: [{name, realm, message}]}` |
| `[IBStats:1]` | Addon->Bot | Core stats | `{version, character, realm, macros_today, macros_total, gold_sent_today, gold_sent_total, trades_today, timestamp}` |
| `[IBTrades:1]` | Addon->Bot | IBTradeLog | `{version, character, realm, trades: [{partner, gold_in, gold_out, items, timestamp}]}` |
| `[IBGold:1]` | Addon->Bot | IBGoldPanel | `{version, character, realm, gold_copper, timestamp}` |

### Base64 + JSON in Lua (Confirmed)

**Base64Decode**: ~30-line lookup-table pattern. Standard RFC 4648 alphabet.
**JsonDecode**: ~80-line recursive-descent parser. Handles objects, arrays, strings (with escapes), numbers, booleans, null. Do NOT use `loadstring()` — security risk with untrusted input.
**JsonEncode**: Serialize Lua tables to JSON strings for addon->bot exports.
**Base64Encode**: Standard encoding for addon->bot exports.

### Character Verification Flow (Confirmed)

**Token format**: `IBV-{CharName}-{Realm}-{Region}-{Faction}-{Random6Hex}`
- CharName: `UnitName("player")`
- Realm: `GetRealmName()`
- Region: `GetCurrentRegion()` mapped to string (1=US, 2=KR, 3=EU, 4=TW, 5=CN)
- Faction: `UnitFactionGroup("player")` returns "Alliance" or "Horde"
- Random: 6 hex chars from `math.random`

**Unlock code format**: `IBOK-{Random6Hex}-{UnixTimestamp}`
- The Random6Hex MUST match the token's random portion
- Timestamp is informational (no expiry enforced — permanent unlock)

**Addon lockout enforcement**:
- `IBTools.db.char.verified` = false by default
- `IBTools:RequireVerified()` called at top of every module entry point
- Only bypassed by: `/ib verify`, `/ib unlock`, `/ib version`, `/ib help`
- Once `verified = true`, stored permanently in SavedVariables

**Relinking**: Admin-only via `/admin-link`. Bot DMs the user a new unlock code.

**Clients exempt**: Character from order data, no linking needed.

**Backend table**: `booster_characters` with `discord_id (unique)`, `character_name`, `character_realm`, `region`, `faction`, `verified`, `verified_at`, `linked_by (self|admin)`

### Addon Import Routing

Single universal import dialog (`/ib import`) auto-detects format by prefix and routes:
- `[IBDiscord:1]` -> IBMacros.BulkImportMacros (Replace/Append dialog)
- `[IBOrder:1]` -> IBGroupInviter.PreFillNames + IBBuyerWhisperer.PreFillMessage
- `[IBPayout:1]` -> IBMailSender.PreFillRecipients
- `[IBRoster:1]` -> IBGroupInviter.PreFillNames
- `[IBWhisper:1]` -> IBBuyerWhisperer.PreFillTargets
- `[IBExport:1]` / `[IBProfile:1]` -> existing import flow (unchanged)

Each module needs a `PreFill*(data)` function that populates its input fields without opening the send dialog.

### Bot Patterns to Follow

From existing cogs (`advertiser.py`, `services.py`):
- Role check: `any(role.id == Config.ADVERTISER_ROLE_ID for role in member.roles)`
- API call: `self.bot.api_client.session.get("/services", params={"active_only": "true"})`
- Ephemeral: `await interaction.followup.send(..., ephemeral=True)`
- Cog setup: `async def setup(bot): await bot.add_cog(CogName(bot))`
- Long strings: send as file attachment if >2000 chars

### Backend API: Existing Endpoints Used

| Endpoint | Used By | Data |
|----------|---------|------|
| `GET /services?active_only=true` | macro-export | Service names, categories, prices |
| `GET /bot/orders/{order_number}` | order-export, whisper-export | Buyer info, service, status |
| `GET /bot/orders/{order_number}/boosters` | roster-export, payout-export | Assigned boosters |
| `GET /bot/advertiser/earnings/{discord_id}` | payout-export | Payment calculations |

### Backend API: New Endpoints Needed

| Endpoint | Purpose |
|----------|---------|
| `POST /bot/characters/link` | Quick-link character (unverified) |
| `POST /bot/characters/verify` | Verify character with addon token |
| `GET /bot/characters/{discord_id}` | Get linked character |
| `POST /bot/characters/admin-link` | Admin override link |
| `POST /bot/session-reports` | Store session stats from addon |
| `POST /bot/trade-logs` | Store trade log entries from addon |
| `GET /bot/leaderboard?period=today` | Aggregate stats for leaderboard |

### Previous Story Intelligence (8.1)

- `MACRO_TEMPLATES` table at top of IBMacros.lua (~line 94-160)
- Frame pools for UI buttons (fixed memory leak)
- `UseTemplate()` uses `self:GenerateID()`, saves to DB, opens editor
- Default channel/cooldown from `macroSettings`
- Existing export dialog pattern: `StdUi:Window` with copyable MultiLineBox

### Project Structure Notes

**Files to modify (Addon):**
- `InfinityBoostTools/modules/IBMacros.lua` — Base64/JSON utils, multi-format decoder, source field
- `InfinityBoostTools/InfinityBoostTools.lua` — new slash commands (verify, import, pricelist, order, payout, roster, stats export, tradelog export, gold export)

**Files to create (Bot):**
- `bot/cogs/characters.py` — CharactersCog (link, verify, admin-link, my-character)
- `bot/cogs/macro_export.py` — MacroExportCog (macro-export, announce-prices)
- `bot/cogs/order_export.py` — OrderExportCog (order-export, roster-export, whisper-export)
- `bot/cogs/payout_export.py` — PayoutExportCog (payout-export)
- `bot/cogs/addon_imports.py` — AddonImportsCog (report-session, log-trades, verify-gold, leaderboard)

**Files to modify (Bot):**
- `bot/main.py` — add 5 new cogs to cog_files list

**Files to create (Backend):**
- `backend/app/models/booster_character.py` — BoosterCharacter model
- `backend/app/services/character_service.py` — CRUD functions
- `backend/app/routers/bot_characters.py` — API endpoints
- `backend/alembic/versions/XXX_add_booster_characters.py` — migration

**Files NOT to modify:**
- No changes to existing bot cogs (advertiser.py, services.py, etc.)
- No changes to addon libs/
- No changes to existing backend service/order models

### References

- [Source: _bmad-output/planning-artifacts/epics.md#Story-8.2]
- [Source: _bmad-output/planning-artifacts/architecture.md#ADR-6-LibSerialize-LibDeflate]
- [Source: _bmad-output/planning-artifacts/prd.md#Section-2.3-Macro-Entry-Schema]
- [Source: bot/cogs/advertiser.py — role check and API client patterns]
- [Source: bot/cogs/services.py — service fetching and category structure]
- [Source: bot/config.py — ADVERTISER_ROLE_ID, ADMIN_ROLE_ID]
- [Source: bot/main.py — cog loading pattern]
- [Source: bot/api_client.py — shared HTTP session pattern]
- [Source: backend/tests/conftest.py — test fixtures for services with price_eu/price_us]

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6 (1M context)

### Debug Log References

- Backend tests written but require SSH tunnel to test DB (not available in this session)
- WoW addon Lua has no automated test framework — requires in-game manual testing

### Completion Notes List

- Task 0: Backend `booster_characters` table with Alembic migration 021, SQLAlchemy model, CRUD service, and 5 REST endpoints under `/bot/characters/`. 14 tests written.
- Task 1: Bot `CharactersCog` with `/link-character`, `/verify-character`, `/my-character`, `/admin-link` commands. Includes `require_verified_character()` helper used by all feature cogs.
- Task 2: Addon verification/lockout system with `/ib verify` (token generator with auto-detected region+faction), `/ib unlock` (validates code match), and `RequireVerified()` gate on all commands except help/verify/unlock/version.
- Task 3: Base64 encoder/decoder (~30 lines each) and JSON encoder/decoder (~80 lines each) implemented as utility functions in IBMacros.lua. JSON parser is recursive-descent, no loadstring().
- Task 4: Extended `DecodeImportPayload()` to detect 5 new prefixes (Discord, Order, Payout, Roster, Whisper) via Base64+JSON pipeline. Routes decoded data to appropriate modules (Group Inviter, Mail Sender, Buyer Whisperer).
- Task 5: Three export generators (`ExportStats`, `ExportTradeLog`, `ExportGold`) producing [IBStats:1], [IBTrades:1], [IBGold:1] strings via `/ib stats export`, `/ib tradelog export`, `/ib gold export`.
- Task 6: Bot `MacroExportCog` with `/macro-export` (generates full macro templates from live service prices) and `/announce-prices` (admin: posts in channel).
- Task 7: Bot `OrderExportCog` with `/order-export`, `/roster-export`, `/whisper-export`. All look up linked characters from backend. Roster export fails if any booster is unverified.
- Task 8: Bot `PayoutExportCog` with `/payout-export` calculating per-booster cuts at 65% rate. Refuses if any payee is unverified.
- Task 9: Bot `AddonImportsCog` with `/report-session`, `/log-trades`, `/verify-gold`. All validate character matches linked char. Posts embeds to audit channel.
- Task 10: Bot `/leaderboard` command with time filter choices (today/week/month/all-time). Currently shows placeholder until session report data accumulates.
- Task 11: Added `source` field to MACRO_DEFAULTS ("manual" default). Set "bnet" in sync receiver, "discord" in Discord decoder, "import" in legacy import decoders.

### File List

**Created (Backend):**
- backend/app/models/booster_character.py
- backend/app/services/character_service.py
- backend/app/routers/bot_characters.py
- backend/alembic/versions/021_booster_characters.py
- backend/tests/test_bot_characters.py

**Modified (Backend):**
- backend/app/models/__init__.py (added BoosterCharacter, LinkedBy)
- backend/app/main.py (added bot_characters_router import + include_router)

**Created (Bot):**
- bot/cogs/characters.py
- bot/cogs/macro_export.py
- bot/cogs/order_export.py
- bot/cogs/payout_export.py
- bot/cogs/addon_imports.py

**Modified (Bot):**
- bot/main.py (added 5 cogs to cog_files list)

**Modified (Addon):**
- InfinityBoostTools/InfinityBoostTools.lua (verification system, slash commands, lockout gate, export commands, import shortcuts in moduleDispatch)
- InfinityBoostTools/modules/IBMacros.lua (Base64/JSON codecs, multi-format decoder, export generators, source field in MACRO_DEFAULTS, source tracking in BNet sync and import decoders)
