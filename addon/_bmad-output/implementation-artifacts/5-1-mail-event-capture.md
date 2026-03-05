# Story 5.1: Mail Event Capture

Status: done

## Story

As a user,
I want all mail automatically logged when I open my mailbox or send gold,
so that I have an auditable history of all gold transactions via mail.

## Acceptance Criteria

1. **AC1: Event Registration** — IBMailLog module registers for `MAIL_SHOW`, `MAIL_INBOX_UPDATE`, and `MAIL_SEND_SUCCESS` WoW events on enable, and unregisters on disable.
2. **AC2: Inbox Capture** — When `MAIL_SHOW` fires (player opens mailbox), scan all inbox items and log each one that has not already been logged (deduplicate by a composite key of sender + subject + timestamp + gold amount). Each entry records: `{timestamp, from, to, subject, goldAmount, itemsAttached, character, realm, direction="received"}`.
3. **AC3: Inbox Update Capture** — When `MAIL_INBOX_UPDATE` fires (new mail arrives while mailbox is open), re-scan inbox and log any new entries not already present.
4. **AC4: Sent Mail Capture** — When `MAIL_SEND_SUCCESS` fires, log the sent mail. Note: IBMailSender already writes sent entries via `Module:LogMail(entry)` to `IBTools.db.char.mailLog`. IBMailLog must NOT duplicate these entries. Strategy: IBMailLog listens for `MAIL_SEND_SUCCESS` and checks if an entry was already written by IBMailSender (by checking the last entry's timestamp within a 2-second window and matching the target name). If no matching entry exists, IBMailLog writes its own sent entry.
5. **AC5: Storage Schema** — All entries stored in `IBTools.db.char.mailLog` (per-character). Each entry follows the schema: `{timestamp=number, from=string, to=string, subject=string, goldAmount=number(copper), itemsAttached=number, character=string, realm=string, direction=string("sent"|"received")}`.
6. **AC6: Retention Policy** — Enforce a maximum of 1000 entries (configurable via `IBTools.db.char.mailLogMaxEntries` with default 1000). When exceeding the limit, remove oldest entries first. Retention is enforced after each batch of new entries is added.
7. **AC7: Backward Compatibility** — Existing entries in `mailLog` written by IBMailSender (which lack `direction`, `from`, `itemsAttached` fields) must be handled gracefully. Do not crash or corrupt when reading old-format entries. When displaying, treat entries without `direction` as `"sent"`, entries without `from` as the character name.
8. **AC8: Module Lifecycle** — The module loads silently (print load message consistent with other modules). Toggle function opens the Mail Log viewer window (stub for Story 5.2 — just print a "coming soon" message for now).

## Tasks / Subtasks

- [x] **Task 1: Module scaffolding and lifecycle** (AC: 1, 8)
  - [x] 1.1 Replace the stub in `modules/IBMailLog.lua` with full module structure: `OnInitialize`, `OnEnable` (register events), `OnDisable` (unregister events, cancel timers), `Toggle` (stub for 5.2).
  - [x] 1.2 Add `mailLogMaxEntries` to AceDB defaults in `InfinityBoostTools.lua` under `char` with default value 1000.

- [x] **Task 2: Inbox scanning on MAIL_SHOW** (AC: 2, 5, 6)
  - [x] 2.1 Implement `OnMailShow()` handler. Use `GetInboxNumItems()` to get inbox count.
  - [x] 2.2 For each inbox item, call `GetInboxHeaderInfo(index)` to extract: packageIcon, stationeryIcon, sender, subject, money, CODAmount, daysLeft, quantity, wasRead, wasReturned, textCreated, canReply, isGM, itemTextCreated.
  - [x] 2.3 Build a log entry from the inbox data: `{timestamp=time(), from=sender, to=UnitName("player"), subject=subject, goldAmount=money, itemsAttached=quantity or 0, character=UnitName("player"), realm=GetRealmName(), direction="received"}`.
  - [x] 2.4 Implement deduplication: before adding, check if an entry with the same `from`, `subject`, `goldAmount`, and a `timestamp` within 86400 seconds (1 day) already exists. This prevents re-logging the same mail on repeated mailbox opens.
  - [x] 2.5 Add new entries to `IBTools.db.char.mailLog` and enforce retention limit.

- [x] **Task 3: Inbox update handling** (AC: 3)
  - [x] 3.1 Implement `OnMailInboxUpdate()` handler. Re-scan inbox using same logic as Task 2. Deduplication prevents duplicates.
  - [x] 3.2 Add a short debounce (0.5s via `C_Timer.After`) to avoid processing rapid-fire `MAIL_INBOX_UPDATE` events.

- [x] **Task 4: Sent mail capture with dedup** (AC: 4, 5)
  - [x] 4.1 Implement `OnMailSendSuccess()` handler. Check if IBMailSender already logged this send by scanning the last 5 entries for one with `direction=="sent"` or `direction==nil` and `timestamp` within 2 seconds of `time()`.
  - [x] 4.2 If no matching entry found, construct a sent entry: `{timestamp=time(), from=UnitName("player"), to=pendingRecipient, subject=pendingSubject, goldAmount=pendingMoney, itemsAttached=0, character=UnitName("player"), realm=GetRealmName(), direction="sent"}`.
  - [x] 4.3 Track pending mail data by hooking `SendMail` to capture recipient/subject/money before the event fires. Use `hooksecurefunc("SendMail", ...)` to store the pending data.

- [x] **Task 5: Retention enforcement** (AC: 6)
  - [x] 5.1 Implement `EnforceRetention()` that trims `IBTools.db.char.mailLog` to the configured max entries, removing oldest first.
  - [x] 5.2 Call `EnforceRetention()` after each batch insert (end of `OnMailShow`, `OnMailInboxUpdate`, and `OnMailSendSuccess`).

- [x] **Task 6: Backward compatibility verification** (AC: 7)
  - [x] 6.1 All code that reads from `mailLog` must use nil-safe access: `entry.direction or "sent"`, `entry.from or entry.character or "Unknown"`, `entry.itemsAttached or 0`.

## Dev Notes

### Architecture Constraints

- **ADR-2 (StdUi):** No UI in this story — UI is Story 5.2.
- **ADR-3 (Module-Per-Feature):** IBMailLog is its own module in `modules/IBMailLog.lua` with mixin `AceEvent-3.0`.
- **ADR-8 (Dual SavedVariables):** Mail log uses main AceDB (`InfinityBoostToolsDB`), not IBMacrosDB.

### Critical: IBMailSender Compatibility

IBMailSender (`modules/IBMailSender.lua`) already has a `LogMail(entry)` method (line 111-130) that writes entries to `IBTools.db.char.mailLog` in this format:

```lua
{
    timestamp = time(),
    to = entry.fullName,
    subject = "Payout",
    goldAmount = entry.amount,  -- NOTE: This is in GOLD, not copper!
    character = UnitName("player"),
    realm = GetRealmName()
}
```

**Critical difference:** IBMailSender stores `goldAmount` as gold (the parsed amount from name:amount input), NOT as copper. The WoW API `GetInboxHeaderInfo` returns `money` in **copper**. This inconsistency must be handled:
- New entries from inbox scanning store `goldAmount` in **copper** (raw from API).
- The `direction` field distinguishes old IBMailSender entries (no direction = "sent", goldAmount in gold) from new entries (direction present, goldAmount in copper for received).
- Story 5.2 UI will need to handle this when displaying. For now, document this clearly.

**Alternative approach (recommended):** Normalize by adding a `goldUnit` field: `"copper"` for new entries, absent for legacy entries (assumed gold). Or simply convert IBMailSender entries when detected (multiply by 10000). Decision: use copper for all NEW entries, and in Story 5.2 UI, detect legacy entries by absence of `direction` field and multiply their `goldAmount` by 10000 for display.

### WoW API Reference

```lua
-- Mail inbox (requires mailbox open)
GetInboxNumItems()                    -- Returns: numItems, totalItems
GetInboxHeaderInfo(index)             -- Returns: packageIcon, stationeryIcon, sender, subject, money, CODAmount, daysLeft, quantity, wasRead, wasReturned, textCreated, canReply, isGM, itemTextCreated
GetInboxItemLink(mailIndex, itemIndex)-- Returns: itemLink (for items attached)
GetInboxNumItems()                    -- Call after MAIL_INBOX_UPDATE

-- Hooking sent mail
hooksecurefunc("SendMail", function(recipient, subject, body) ... end)
-- Money set separately via SetSendMailMoney(copper) before SendMail

-- Events
MAIL_SHOW             -- Fires when mailbox is opened
MAIL_INBOX_UPDATE     -- Fires when inbox contents change
MAIL_SEND_SUCCESS     -- Fires when outgoing mail succeeds
MAIL_CLOSED           -- Fires when mailbox is closed
```

### Existing Patterns to Follow

- Module registration: `IBTools:NewModule("IBMailLog", "AceEvent-3.0")` (already in stub)
- Event registration in `OnEnable`: `self:RegisterEvent("EVENT_NAME", "HandlerMethod")`
- Print on load: `print(cs .. " [Mail Log] loaded.")`
- Access DB: `IBTools.db.char.mailLog`
- Currency utilities: `IBTools:FormatRawCurrency(copper)` and `IBTools:FormatRawCurrency Colored(copper)` available on core

### Project Structure Notes

- **File to create/edit:** `addon/InfinityBoostTools/modules/IBMailLog.lua` (replace stub)
- **File to edit:** `addon/InfinityBoostTools/InfinityBoostTools.lua` (add `mailLogMaxEntries` to defaults)
- No new files needed. No .toc changes needed (IBMailLog.lua already listed).

### References

- [Source: _bmad-output/planning-artifacts/epics.md#EPIC-5 Story 5.1]
- [Source: _bmad-output/planning-artifacts/architecture.md#Section 5 Event Subscriptions]
- [Source: _bmad-output/planning-artifacts/prd.md#FR-MAILLOG-1, FR-MAILLOG-2]
- [Source: InfinityBoostTools/modules/IBMailSender.lua#LogMail lines 111-130]
- [Source: InfinityBoostTools/InfinityBoostTools.lua#AceDB defaults lines 22-63]

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

N/A — no debugging required; clean implementation from spec.

### Completion Notes List

- Replaced IBMailLog stub with full 191-line module implementing all 8 ACs
- OnInitialize hooks SendMail via hooksecurefunc to capture pending send data (recipient, subject, money in copper)
- OnEnable registers MAIL_SHOW, MAIL_INBOX_UPDATE, MAIL_SEND_SUCCESS; OnDisable unregisters all + cancels debounce timer
- ScanInbox() shared by MAIL_SHOW and MAIL_INBOX_UPDATE — iterates GetInboxNumItems(), builds entries with full schema, deduplicates via composite key (from + subject + goldAmount + direction) within 86400s window
- MAIL_INBOX_UPDATE uses C_Timer.NewTimer(0.5) debounce to coalesce rapid-fire events
- OnMailSendSuccess checks last 5 log entries within 2s window for IBMailSender dedup; only writes own entry if no match found
- All new entries store goldAmount in copper (raw from WoW API). Legacy IBMailSender entries store goldAmount in gold — Story 5.2 UI will detect by absence of `direction` field and multiply by 10000
- EnforceRetention() trims log to mailLogMaxEntries (configurable, default 1000) after every batch
- Backward compatibility: all reads use nil-safe access (direction or "sent", timestamp or 0, from or "")
- Toggle() prints "coming soon" message — UI deferred to Story 5.2
- Added mailLogMaxEntries = 1000 to AceDB char defaults in InfinityBoostTools.lua

### Change Log

- 2026-03-05: Story 5.1 implemented — full mail event capture with inbox scanning, sent mail dedup, retention, backward compat
- 2026-03-05: Code review fixes (6 issues) — AC4 recipient matching, MAIL_CLOSED/MAIL_FAILED handlers, O(n) retention, mailIndex dedup disambiguation

### File List

- addon/InfinityBoostTools/modules/IBMailLog.lua (replaced stub — full implementation)
- addon/InfinityBoostTools/InfinityBoostTools.lua (added mailLogMaxEntries to AceDB char defaults)
