# Epic 8 Retrospective: Quality of Life

Date: 2026-03-06
Epic: 8 — Quality of Life (Future)
Status: Complete (3/3 stories)

## Epic Summary

### Delivery Metrics

| Metric | Value |
|--------|-------|
| Stories Completed | 3/3 (100%) |
| Total Commits | 23 (feat: 10, fix: 9, docs: 2, chore: 2) |
| Lines Added | ~4,844 across 26 files |
| Codebase Scope | Addon (Lua), Bot (Python), Backend (Python) — first cross-codebase epic |
| Code Review Issues Found | 9 (4H, 3M, 2L) in story 8.3 |
| Bug Fixes During Development | 5 (StdUi nil, unlock case, enum migration, PreFill, import routing) |
| New Backend Endpoints | 6 (/bot/characters/*, /bot/orders/{id}/boosters) |
| New Bot Slash Commands | 17 across 5 new cogs |
| New Addon Commands | 12 (/ib verify, unlock, stats, import, pricelist, order, payout, roster, stats export, tradelog export, gold export, version) |
| Alembic Migrations | 2 (021_booster_chars, 022_payment_alt) |
| Backend Tests Added | 14 (test_bot_characters.py) |
| Documentation | SETUP_GUIDE.md (186 lines) |

### Architecture

```
Discord Bot <--API--> Backend <--DB--> PostgreSQL
     |                                     |
     | (encoded strings via clipboard)     | (booster_characters table)
     v                                     |
WoW Addon  <-- Base64+JSON bridge -------->+
  IBMacros (decoder/encoder)
  IBGroupInviter (PreFillNames)
  IBMailSender (PreFillRecipients)
  IBBuyerWhisperer (PreFillTargets)
  IBTradeLog (counter increments)
  Core (verification, stats dashboard)
```

First epic to span all 3 codebases. The clipboard-bridge pattern (bot generates encoded string, user copies, addon decodes) was the key architectural decision — respects WoW's no-HTTP constraint.

### Story Completion

| Story | Title | Key Contribution | Review Issues |
|-------|-------|-----------------|---------------|
| 8.1 | Macro Templates Library | MACRO_TEMPLATES data structure, template selection UI, category browsing | 3 (1H memory leak, 1M scrolling, 1L hardcoded defaults) — fixed by Gemini |
| 8.2 | Discord Bot Integration | 10 features: verification, macro/order/payout/roster/whisper export, stats/trade/gold import, leaderboard, price announcements. Payment alt. Multi-order bulk. | 5 runtime bugs fixed during development (StdUi nil, case sensitivity, enum migration, import routing, PreFill) |
| 8.3 | Advanced Statistics Dashboard | 30-day history, bar chart, per-day table, CSV export, 6 new counters across 4 modules | 9 review issues (4H, 3M, 2L) — all fixed |

## What Went Well

1. **Clipboard bridge architecture was the right call**: The `[PREFIX:1]` + base64(JSON) format is clean, extensible, and decoupled. Adding new formats (order, payout, roster, whisper) was trivial once the pattern was established. 8 wire formats implemented with consistent encoding.

2. **Character verification flow works end-to-end**: The 3-step flow (addon token → Discord verify → addon unlock) was tested in production and works. The unlock code validation catches case-sensitivity issues (slash command lowercases input). Permanent unlock via SavedVariables is correct.

3. **Payment alt design (option C) was elegant**: Single verified character + optional payment alt. Boosters don't need the addon. The `payout_name`/`payout_realm` properties on the model make the payout cog clean — it just reads the property without caring whether it's the main or alt.

4. **Multi-order bulk export adds real value**: `/payout-export WOW-0001,WOW-0002,WOW-0003` with per-booster aggregation and deduplication. This directly maps to the real workflow — paying out multiple orders at once.

5. **Code review caught 9 real issues in story 8.3**: Including 4 HIGH (missing AC-5 date selector, missing X-axis labels, missing bar tooltips, negative gold formatting). The bar chart needed Frames instead of Textures for mouse events — review caught what dev missed.

6. **Settings panel is now comprehensive**: Grew from 3 sections to 5, covering all addon features including Discord integration status and log retention.

## Challenges & Growth Areas

1. **PostgreSQL enum creation in Alembic is fragile with asyncpg**: The `linkedby` enum caused 3 consecutive failed migration attempts. `create_type=False` didn't work as expected with `op.create_table`. Final solution: use `String(10)` column instead of Enum type. Lesson: avoid PostgreSQL ENUMs in Alembic migrations — use String with application-level validation.

2. **StdUi `MultiLineBox:SetText()` crashes when called from outside normal flow**: The `self.stdUi` backreference is nil when widgets are created by `PreFill*` functions calling `Draw*Window()` indirectly. Fix: use `self.widget.editBox:SetText()` instead. This bug appeared 3 times across 3 modules.

3. **Slash command dispatcher lowercases everything**: `string.lower(input)` converts `IBOK-a3f9x2` to `ibok-a3f9x2`. The unlock code regex had to be made case-insensitive. Any future feature passing case-sensitive data through slash commands will hit this.

4. **Story 8.2 scope grew significantly during development**: Original epic spec had 2 acceptance criteria. Final implementation had 39 acceptance criteria, 12 tasks, spanning 3 codebases. The brainstorming session expanded from "Discord bot import" to a full addon-Discord bridge with 10 features + verification + payment alt. Scope was managed well through incremental elicitation but the story is massive.

5. **In-game verification still not formalized**: Epic 7 retro flagged this 3 times. Story 8.2 and 8.3 both have UI components verified by user in-game (screenshots of verify dialog, payout export embed), but the process is ad-hoc. The user tested and reported bugs (StdUi nil, unlock format) which served as the verification.

## Epic 7 Action Item Follow-Through

| Action Item | Status | Evidence |
|------------|--------|---------|
| Enforce in-game verification hard gate | Partial | User tested 8.2 in-game and reported 3 bugs. No formal gate but effective. |
| Document WoW UI object lifecycle rules | Not done | Knowledge is in code (pooling patterns) but no standalone reference doc. |
| Git diff vs File List as mandatory first review step | Done | 8.3 review started with git diff comparison. |
| Complete IBScrollTableViewer extraction | Not done | Not in scope for Epic 8. Carried forward. |
| Research spike: Discord Bot integration | Done | Full implementation far exceeded research scope. |
| Research spike: Charting in WoW UI | Done | Implemented with CreateTexture bars + Frames for tooltips. |

**Score: 3.5/6 completed.** Research spikes became full implementations. In-game verification happened organically through user testing.

## New Patterns Established

| Pattern | Story | Applies To |
|---------|-------|-----------|
| Clipboard bridge: `[PREFIX:1]` + base64(JSON) | 8.2 | Any future addon-Discord data exchange |
| Addon verification: token + unlock code | 8.2 | Character identity proofing without HTTP |
| PreFill pattern: `module:PreFillX(data)` + `editBox:SetText()` | 8.2 | Pre-populating any module from external data |
| Payment alt: optional override on verified character | 8.2 | Any feature needing "default + override" on user data |
| Multi-order aggregation with deduplication | 8.2 | Batch operations on orders |
| 30-day rolling history with daily snapshots | 8.3 | Any metric that needs trend analysis |
| Bar chart with Frames (not Textures) for interactivity | 8.3 | Any in-addon visualization |
| Cross-module counter increment pattern | 8.3 | Centralized stats tracking from independent modules |

## Technical Debt

| Item | Origin | Severity | Notes |
|------|--------|----------|-------|
| IBScrollTableViewer extraction | Epic 6 | Low | IBMailLog + IBTradeLog share pattern but not code |
| WoW UI lifecycle docs | Epic 7 | Low | Knowledge is in code, no reference doc |
| Leaderboard is placeholder | 8.2 | Medium | Shows message but no real aggregation until session reports accumulate |
| Backend session_reports / addon_trade_logs tables | 8.2 story | Medium | Referenced in story but not created — bot posts to audit channel instead |

## Addon Project Completion Assessment

With Epic 8 complete, all 8 epics are done:

| Epic | Name | Stories | Status |
|------|------|---------|--------|
| 0 | Core & Scaffolding | 4 | Done |
| 1 | Macro System | 13 | Done |
| 2 | Group Inviter | 4 | Done |
| 3 | Buyer Whisperer | 3 | Done |
| 4 | Mail Sender | 3 | Done |
| 5 | Mail Log | 2 | Done |
| 6 | Trade Log | 2 | Done |
| 7 | Gold Panel | 1 | Done |
| 8 | Quality of Life | 3 | Done |
| **Total** | | **35 stories** | **All complete** |

The addon is a full-featured product: macro management with sync, group inviting, buyer whispering, mass mail, mail/trade logging, gold panel, macro templates, Discord integration with 10 features, and a statistics dashboard.

## Key Takeaways

1. **Cross-codebase stories need clear architectural decisions upfront**: The encoding bridge, verification flow, and API scope were all decided via elicitation before implementation. This prevented rework.

2. **PostgreSQL ENUMs + Alembic + asyncpg = pain**: Use String columns with app-level validation. Three failed migrations in production is unacceptable.

3. **User testing is the real verification**: MaleSyrup caught 3 bugs that no automated test or review found (StdUi nil, unlock case, import routing). In-game testing is irreplaceable for WoW addons.

4. **Scope expansion is fine when managed incrementally**: Story 8.2 grew from 2 ACs to 39, but each expansion was a deliberate decision with the user. The story was massive but coherent.

5. **The clipboard bridge pattern is production-ready**: 8 wire formats, bi-directional (addon↔bot), handles long strings (file attachments), auto-detects format by prefix. This is the foundation for any future addon-Discord feature.

---

Bob (Scrum Master): "That wraps Epic 8 and the entire addon project, MaleSyrup. 35 stories across 8 epics — from scaffolding to a full Discord-integrated toolkit. The addon is production-ready. Ship it."
