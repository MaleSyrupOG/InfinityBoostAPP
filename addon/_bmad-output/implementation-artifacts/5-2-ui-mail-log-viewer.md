# Story 5.2: UI Mail Log Viewer

Status: done

## Story

As a user,
I want to search and filter my mail history in a scrollable table,
so that I can quickly find specific transactions and audit gold flows.

## Acceptance Criteria

1. **AC1: Window Creation** — A StdUi window (700x450) titled "|cff00d4ffInfinityBoost|r Mail Log" opens when the user runs `/ib maillog` or clicks Mail Log in the minimap dropdown. The window is draggable, clamped to screen, closeable via ESC, and persists position in `IBTools.db.char.windowPositions.mailLog`.

2. **AC2: Scrollable Table** — A `StdUi:ScrollTable` displays mail log entries with columns: Date (120px, LEFT), From/To (140px, LEFT), Subject (140px, LEFT), Gold (100px, RIGHT), Items (50px, CENTER), Direction (70px, CENTER). Rows are sorted by timestamp descending (newest first) by default.

3. **AC3: Search/Filter Bar** — An EditBox at the top of the window allows free-text search. Typing filters rows where any of From, To, or Subject contains the search string (case-insensitive). Filtering applies with a 300ms debounce to avoid lag on large datasets.

4. **AC4: Character Toggle** — A checkbox or toggle button allows switching between "Current Character" (default) and "All Characters". When "All Characters" is selected, load mail logs from all character profiles in `IBTools.db.sv.char` and merge them, prefixing the From/To column with the character name for disambiguation.

5. **AC5: Column Sorting** — Clicking a column header sorts by that column. Clicking again reverses sort direction. Date column sorts by raw timestamp. Gold column sorts by numeric `goldAmount`. Other columns sort alphabetically.

6. **AC6: Gold Display with Legacy Handling** — Gold amounts display using `IBTools:FormatRawCurrencyColored(copper)`. Legacy entries (those without a `direction` field, written by IBMailSender before Story 5.1) have `goldAmount` stored in gold units — multiply by 10000 before formatting. New entries (with `direction` field) have `goldAmount` already in copper.

7. **AC7: Direction Column Styling** — Direction column shows "Sent" in green (`|cff00ff00`) or "Received" in cyan (`|cff00d4ff`). Legacy entries without `direction` default to "Sent".

8. **AC8: Clear Functions** — Two buttons: "Clear Character Log" clears `IBTools.db.char.mailLog` for the current character. "Clear All" clears mail logs across all character profiles. Both require a confirmation dialog (StaticPopup or StdUi:Confirm) before executing.

9. **AC9: Summary Bar** — A status bar at the bottom displays: "Entries: X | Gold Sent: Yg | Gold Received: Zg" computed from the currently visible (filtered) dataset.

10. **AC10: Date Formatting** — Timestamps display as "YYYY-MM-DD HH:MM" using `date("%Y-%m-%d %H:%M", entry.timestamp)`. Entries without a timestamp show "Unknown".

11. **AC11: Toggle Integration** — `Module:Toggle()` replaces the current "coming soon" stub. Lazy-creates the window on first call. Subsequent calls toggle show/hide. On show, refresh the table data.

## Tasks / Subtasks

- [x] **Task 1: Replace Toggle stub and create window** (AC: 1, 11)
  - [x] 1.1 Remove the `Toggle()` stub that prints "coming soon". Implement lazy-create pattern: if `self.logWindow` doesn't exist, call `self:DrawMailLogWindow()`. Then toggle show/hide.
  - [x] 1.2 Implement `DrawMailLogWindow()`: create `StdUi:Window(UIParent, 700, 450, ...)`, set frame level via `IBTools:GetNextFrameLevel()`, clamp to screen, register in `UISpecialFrames` as `"IBMailLogWindow"`.
  - [x] 1.3 Position persistence: restore from `IBTools.db.char.windowPositions.mailLog`, save on `OnDragStop`. Center if no saved position.

- [x] **Task 2: Search bar** (AC: 3)
  - [x] 2.1 Create `StdUi:SearchEditBox(window, width, height)` or `StdUi:EditBox(window, width, height, "Search...")` at the top of the window below the title bar.
  - [x] 2.2 Hook `OnTextChanged` with a 300ms debounce (using `C_Timer.NewTimer`) that calls `self:RefreshMailLogTable()` with the search text.

- [x] **Task 3: Character toggle** (AC: 4)
  - [x] 3.1 Create a `StdUi:Checkbox(window, "All Characters")` next to the search bar.
  - [x] 3.2 On toggle, set `self.showAllCharacters = true/false` and call `self:RefreshMailLogTable()`.

- [x] **Task 4: ScrollTable with columns** (AC: 2, 5, 6, 7, 10)
  - [x] 4.1 Define column definitions table with all 6 columns. Use `format` functions for Date (timestamp → formatted string), Gold (copper → `FormatRawCurrencyColored` with legacy detection), Direction (color-coded text).
  - [x] 4.2 Create `StdUi:ScrollTable(window, columns, rowHeight, maxRows)`. Position below search bar, above status bar.
  - [x] 4.3 Enable sorting: set `sortable = true` on sortable columns. Implement custom sort comparators for Date (numeric timestamp) and Gold (numeric goldAmount).

- [x] **Task 5: Data building and filtering** (AC: 2, 3, 4, 6, 7)
  - [x] 5.1 Implement `BuildMailLogData()`: iterate `IBTools.db.char.mailLog`, build row data tables with computed display fields. Handle legacy entries (no `direction` → "sent", goldAmount × 10000 for display).
  - [x] 5.2 If `self.showAllCharacters`, iterate `IBTools.db.sv.char` to merge all character logs. Add character name prefix to From/To for disambiguation.
  - [x] 5.3 Implement search filtering: if search text is non-empty, filter rows where `from`, `to`, or `subject` contains the search string (case-insensitive via `string.lower` + `string.find`).
  - [x] 5.4 Sort by timestamp descending by default.

- [x] **Task 6: Summary status bar** (AC: 9)
  - [x] 6.1 Create a status bar frame at the bottom of the window with a label.
  - [x] 6.2 `UpdateSummaryBar()`: compute entry count, total gold sent, total gold received from the currently displayed (filtered) dataset. Format gold using `FormatRawCurrency`. Update label text.

- [x] **Task 7: Clear buttons** (AC: 8)
  - [x] 7.1 Add "Clear Log" button (bottom-right area). On click, show confirmation via `StaticPopupDialogs` ("Are you sure you want to clear the mail log for this character?"). On accept, wipe `IBTools.db.char.mailLog = {}` and refresh.
  - [x] 7.2 Add "Clear All" button next to "Clear Log". On click, show confirmation ("Are you sure you want to clear ALL character mail logs?"). On accept, iterate `IBTools.db.sv.char` and wipe each character's `mailLog`. Refresh.

- [x] **Task 8: Refresh integration** (AC: 11)
  - [x] 8.1 Implement `RefreshMailLogTable()`: call `BuildMailLogData()` with current search text → `self.logScrollTable:SetData(data)` → `UpdateSummaryBar()`.
  - [x] 8.2 On `Toggle()` show, call `RefreshMailLogTable()` to ensure data is current.

## Dev Notes

### Architecture Constraints

- **ADR-2 (StdUi):** All UI via StdUi. Use `StdUi:Window`, `StdUi:ScrollTable`, `StdUi:EditBox`, `StdUi:Button`, `StdUi:Checkbox`, `StdUi:Label`.
- **ADR-3 (Module-Per-Feature):** All code goes in `modules/IBMailLog.lua`. No new files.
- Window size: 700x450 per architecture spec (Section 4, Window Sizes table).

### Critical: Legacy Gold Amount Handling

Story 5.1 documented a critical data inconsistency:
- **IBMailSender** (Epic 4) writes `goldAmount` in **gold** (e.g., 50000 for 50,000g). These entries have NO `direction` field.
- **IBMailLog** (Story 5.1) writes `goldAmount` in **copper** (e.g., 500000000 for 50,000g). These entries HAVE a `direction` field.

Detection logic for display:
```lua
local function NormalizeGoldToCopper(entry)
    if entry.direction then
        -- New format: goldAmount is already in copper
        return entry.goldAmount or 0
    else
        -- Legacy IBMailSender format: goldAmount is in gold, convert to copper
        return (entry.goldAmount or 0) * 10000
    end
end
```

### Backward Compatibility for Entry Fields

All reads from `mailLog` entries must use nil-safe access (established in Story 5.1):
- `entry.direction or "sent"`
- `entry.from or entry.character or "Unknown"`
- `entry.to or "Unknown"`
- `entry.subject or ""`
- `entry.itemsAttached or 0`
- `entry.timestamp or 0`

### All Characters Mode

To access all character logs, iterate `IBTools.db.sv.char`:
```lua
for profileKey, charData in pairs(IBTools.db.sv.char or {}) do
    local charMailLog = charData.mailLog
    if charMailLog then
        for i = 1, #charMailLog do
            -- Add entries with profileKey for disambiguation
        end
    end
end
```

The `profileKey` format is typically `"CharName - RealmName"`. Use this as the character identifier when merging.

### StdUi Patterns to Follow (from existing modules)

**Window creation** (from IBGroupInviter, IBMailSender):
```lua
local StdUi = LibStub("StdUi")
local window = StdUi:Window(UIParent, 700, 450, "|cff00d4ffInfinityBoost|r Mail Log")
window:SetFrameLevel(IBTools:GetNextFrameLevel())
window:SetClampedToScreen(true)
_G["IBMailLogWindow"] = window
tinsert(UISpecialFrames, "IBMailLogWindow")
-- Position restore/save pattern (see IBGroupInviter lines 495-516)
```

**ScrollTable** (from IBMacros):
```lua
local columns = {
    { name = "Date", index = "dateStr", width = 120, align = "LEFT" },
    -- ... more columns
}
local scrollTable = StdUi:ScrollTable(window, columns, rowHeight, maxRows)
scrollTable:SetPoint("TOPLEFT", window, "TOPLEFT", 10, yOffset)
scrollTable:SetPoint("TOPRIGHT", window, "TOPRIGHT", -10, yOffset)
```

**Color functions** (from IBMacros, IBGroupInviter):
```lua
{
    name = "Direction",
    index = "directionText",
    width = 70,
    align = "CENTER",
    color = function(st, value, rowData, columnData)
        return rowData._dirColor
    end,
}
```

**Button layout** (LEFT anchor chain pattern from all modules):
```lua
local clearBtn = StdUi:Button(window, 100, btnHeight, "Clear Log")
clearBtn:SetPoint("BOTTOMRIGHT", window, "BOTTOMRIGHT", -120, 10)
local clearAllBtn = StdUi:Button(window, 80, btnHeight, "Clear All")
clearAllBtn:SetPoint("RIGHT", clearBtn, "LEFT", -btnSpacing, 0)
```

**Confirmation dialog** (WoW StaticPopup pattern):
```lua
StaticPopupDialogs["IB_CONFIRM_CLEAR_MAILLOG"] = {
    text = "Clear mail log for this character?",
    button1 = "Yes",
    button2 = "No",
    OnAccept = function()
        IBTools.db.char.mailLog = {}
        Module:RefreshMailLogTable()
    end,
    timeout = 0,
    whileDead = true,
    hideOnEscape = true,
}
StaticPopup_Show("IB_CONFIRM_CLEAR_MAILLOG")
```

### Search Debounce Pattern

Use the same debounce pattern as IBMailLog's inbox update (C_Timer.NewTimer):
```lua
if self.searchTimer then
    self.searchTimer:Cancel()
    self.searchTimer = nil
end
self.searchTimer = C_Timer.NewTimer(0.3, function()
    Module.searchTimer = nil
    Module:RefreshMailLogTable()
end)
```

### Existing Currency Formatters

Available on `IBTools` (defined in `InfinityBoostTools.lua`):
- `IBTools:FormatRawCurrency(copper)` → "Xg Ys Zc" (plain text)
- `IBTools:FormatRawCurrencyColored(copper)` → "|cffffd700Xg|r |cffc0c0c0Ys|r |cffb87333Zc|r" (color-coded)

Both handle nil/negative gracefully. Use `FormatRawCurrencyColored` for the table Gold column and `FormatRawCurrency` for the summary bar.

### Project Structure Notes

- **File to edit:** `addon/InfinityBoostTools/modules/IBMailLog.lua` — add all UI code after existing event handling code
- **No new files needed.** No .toc changes. No changes to `InfinityBoostTools.lua`.
- The `windowPositions.mailLog` key will be auto-created by AceDB when first written (it's a subtable of `windowPositions = {}` already in defaults).

### References

- [Source: _bmad-output/planning-artifacts/epics.md#EPIC-5 Story 5.2]
- [Source: _bmad-output/planning-artifacts/architecture.md#Section 4 UI Architecture — Mail Log 700x450]
- [Source: _bmad-output/planning-artifacts/architecture.md#Section 5 Event Subscriptions — IBMailLog]
- [Source: _bmad-output/planning-artifacts/prd.md#FR-MAILLOG-3, FR-MAILLOG-4, FR-MAILLOG-5]
- [Source: _bmad-output/implementation-artifacts/5-1-mail-event-capture.md — legacy gold handling, backward compat]
- [Source: InfinityBoostTools/modules/IBMailLog.lua — current implementation from Story 5.1]
- [Source: InfinityBoostTools/modules/IBMacros.lua — ScrollTable, Window, Toggle patterns]
- [Source: InfinityBoostTools/modules/IBGroupInviter.lua — Window position persistence, status colors]
- [Source: InfinityBoostTools/modules/IBMailSender.lua — format functions, button layout]
- [Source: InfinityBoostTools/InfinityBoostTools.lua — FormatRawCurrency, FormatRawCurrencyColored, AceDB defaults]

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

None — clean implementation, no debug issues encountered.

### Completion Notes List

- Replaced Toggle() "coming soon" stub with lazy-create window pattern (lines 56-68)
- Implemented DrawMailLogWindow() with 700x450 StdUi:Window, ESC-closeable via UISpecialFrames, position persistence via OnDragStop (lines 290-451)
- Search bar with EditBox + 300ms C_Timer debounce + manual placeholder label (lines 320-346)
- "All Characters" checkbox merges logs from IBTools.db.sv.char with [profileKey] prefix (lines 348-356, 523-536)
- 6-column ScrollTable: Date/From-To/Subject/Gold/Items/Direction with custom sort comparators for Date (timestamp) and Gold (copper amount) (lines 361-430)
- NormalizeGoldToCopper() handles legacy IBMailSender entries (gold units * 10000) vs new entries (copper) via direction field presence (lines 242-248)
- Direction column: green "Sent" / cyan "Received" with color function; legacy entries default to "sent" (lines 498-506)
- Summary bar at bottom: entry count, gold sent, gold received computed from filtered dataset using FormatRawCurrency (lines 560-579)
- Clear Log + Clear All buttons with StaticPopupDialogs confirmation before wiping (lines 254-284, 437-449)
- RefreshMailLogTable() chains BuildMailLogData → SetData → UpdateSummaryBar; called on Toggle show (lines 586-591)
- All nil-safe field access per Story 5.1 backward compatibility requirements

### Change Log

- 2026-03-05: Story 5.2 implemented — UI Mail Log Viewer with search, filtering, all-characters mode, legacy gold handling, clear functions, and summary bar.
- 2026-03-05: Code review fixes (Claude Opus 4.6) — C1-C3: Fixed ScrollTable sort functions (wrong key `sort`→`compareSort`, row index→`GetRow()`, `st.sortDirection`→`st.columns[sortBy].sort`). M1: Removed redundant inline color codes from direction text. M2: Renamed `self`→`frame` in OnDragStop. M3: Shortened All Characters prefix to char name only. L1: Reduced From/To and Subject columns from 140→130px.

### File List

- addon/InfinityBoostTools/modules/IBMailLog.lua (modified — added ~370 lines of UI code after existing event handlers)
