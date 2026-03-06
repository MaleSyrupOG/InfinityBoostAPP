# Story 8.3: Advanced Statistics Dashboard

Status: review

## Story

As a manager,
I want detailed advertiser and booster statistics in the addon,
so that I can measure productivity, track gold flow, and monitor team performance over time.

## Acceptance Criteria

1. New `/ib stats` command opens a statistics dashboard window
2. Dashboard shows daily, weekly, and total metrics for the current character
3. Metrics tracked: macros sent, gold sent (via mail), gold received (via trade), trades completed, whispers sent, invites sent
4. 30-day history graph rendered as a text-based bar chart (StdUi has no native chart widget)
5. Date selector to view stats for a specific day
6. Per-day breakdown table: date, macros sent, gold out, gold in, trades, net gold
7. Export stats as CSV string (clipboard-copyable via the existing export dialog)
8. "Reset Daily Stats" button with confirmation dialog
9. Summary header showing today vs 7-day average vs 30-day total
10. Stats persist across sessions in SavedVariables

## Tasks / Subtasks

### Task 1: Extend Stats Data Model (AC: 2, 3, 10)
- [x] 1.1: Add `dailyHistory` table to `IBTools.db.char.stats` — array of `{date="2026-03-06", macrosSent=0, goldSent=0, goldReceived=0, trades=0, whispersSent=0, invitesSent=0}` entries, one per day, last 30 days
- [x] 1.2: Add `whispersSentToday`, `whispersSentTotal`, `invitesSentToday`, `invitesSentTotal` counters to `IBTools.db.char.stats` defaults
- [x] 1.3: Implement `IBTools:RecordDailyStats()` — called on login and date change, snapshots today's counters into `dailyHistory`, rolls off entries older than 30 days, resets daily counters
- [x] 1.4: Hook into existing macro send (IBMacros cooldown handler), mail send (IBMailSender), trade complete (IBTradeLog), whisper send (IBBuyerWhisperer), and invite send (IBGroupInviter) to increment the new counters
- [x] 1.5: Add `goldReceivedToday`, `goldReceivedTotal` counters — incremented by IBTradeLog when `theirGold > 0`

### Task 2: Statistics Dashboard Window (AC: 1, 2, 9)
- [x] 2.1: Add `/ib stats` to slash command dispatcher (without `export` arg — that already exists for stats export)
- [x] 2.2: Create `IBTools:DrawStatsWindow()` using StdUi — window 700x500 titled "InfinityBoost Statistics"
- [x] 2.3: Summary header row with 3 columns: "Today", "7-Day Avg", "30-Day Total" — each showing macros sent, gold out, gold in, net gold
- [x] 2.4: Register window for ESC-to-close and persistent position
- [x] 2.5: Add a "Refresh" button that recalculates all displayed values

### Task 3: Per-Day Breakdown Table (AC: 5, 6)
- [x] 3.1: Create a scrollable table below the summary with columns: Date, Macros, Gold Out, Gold In, Trades, Net
- [x] 3.2: Populate from `dailyHistory` array, sorted newest first
- [x] 3.3: Highlight today's row in the IB brand color (`|cff00d4ff`)
- [x] 3.4: Gold values formatted with `FormatGoldShort()` helper (e.g., 500k, 1.2M)

### Task 4: Text-Based Bar Chart (AC: 4)
- [x] 4.1: Render a 30-day bar chart using colored texture bars inside a frame (one bar per day, height proportional to value)
- [x] 4.2: Default metric: macros sent. Dropdown to switch between: macros sent, gold out, gold in, net gold, trades
- [x] 4.3: Each bar is a colored frame with height = (value / maxValue) * chartHeight. Use IB brand color for bars, gray for zero days.
- [x] 4.4: X-axis labels: show day numbers (1, 5, 10, 15, 20, 25, 30). Y-axis: show max value at top.
- [x] 4.5: Tooltip on hover over each bar showing the exact date and value

### Task 5: CSV Export (AC: 7)
- [x] 5.1: Add "Export CSV" button to the stats window
- [x] 5.2: Generate CSV string from `dailyHistory`: `Date,Macros Sent,Gold Sent,Gold Received,Trades,Whispers,Invites,Net Gold`
- [x] 5.3: Show in the existing `ShowExportDialog("Statistics CSV", csvString)` with auto-select for copy

### Task 6: Reset & Utility (AC: 8)
- [x] 6.1: Add "Reset Today" button with StdUi confirmation dialog — resets all daily counters to 0
- [x] 6.2: Add "Clear History" button with confirmation — wipes `dailyHistory` array

## Dev Notes

### Existing Stats Infrastructure

The addon already tracks in `IBTools.db.char.stats`:
- `macrosSentToday`, `macrosSentTotal` — incremented in IBMacros cooldown handler
- `goldSentToday`, `goldSentTotal` — incremented in IBMailSender
- `lastSendTimestamp`, `lastResetDate` — for daily reset detection
- `sendHistory` — last 100 macro sends with timestamp, text preview, channel, char count

What's **missing** and needs to be added:
- `dailyHistory` — 30-day array of daily snapshots (Task 1.1)
- `whispersSentToday/Total` — IBBuyerWhisperer doesn't track counts currently
- `invitesSentToday/Total` — IBGroupInviter doesn't track counts currently
- `goldReceivedToday/Total` — IBTradeLog captures trades but doesn't aggregate gold in
- `tradesCompletedToday/Total` — IBTradeLog captures but doesn't count

### Chart Rendering in WoW Lua

StdUi has no chart widget. WoW's frame system supports:
- `CreateTexture()` for colored rectangles (bars)
- Frames with `SetSize()` for variable-height bars
- `GameTooltip` for hover tooltips

Approach: create a container frame, generate 30 child frames (one per day), set each height proportionally. This is a common pattern in WoW addons (Details!, Recount, etc.).

### Daily Reset Logic

Current reset check is in IBMacros `OnEnable`:
```lua
local today = date("%Y-%m-%d")
if stats.lastResetDate ~= today then
    stats.macrosSentToday = 0
    stats.goldSentToday = 0
    stats.lastResetDate = today
end
```

This needs to be extended to:
1. Snapshot yesterday's counters into `dailyHistory` before resetting
2. Reset all new daily counters (whispers, invites, gold received, trades)
3. Roll off entries older than 30 days from `dailyHistory`

Move this logic to core `InfinityBoostTools.lua` so all modules benefit.

### Counter Increment Points

| Counter | Where to Increment | Existing? |
|---------|-------------------|-----------|
| macrosSentToday | IBMacros: after cooldown starts (line ~1130) | Yes |
| goldSentToday | IBMailSender: on MAIL_SEND_SUCCESS | Yes |
| goldReceivedToday | IBTradeLog: on trade complete, when theirGold > 0 | No — add |
| tradesCompletedToday | IBTradeLog: on trade complete | No — add |
| whispersSentToday | IBBuyerWhisperer: on whisper sent | No — add |
| invitesSentToday | IBGroupInviter: on invite sent | No — add |

### Window Layout

```
+----------------------------------------------------------+
| InfinityBoost Statistics                            [X]  |
+----------------------------------------------------------+
|  TODAY          7-DAY AVG       30-DAY TOTAL             |
|  Macros: 47     Macros: 32      Macros: 968             |
|  Gold Out: 50k  Gold Out: 35k   Gold Out: 1.2M          |
|  Gold In: 120k  Gold In: 95k    Gold In: 3.8M           |
|  Net: +70k      Net: +60k       Net: +2.6M              |
+----------------------------------------------------------+
|  [Chart: Macros Sent v]  [30 colored bars]               |
|  ||| |||||||| ||| |||||| ||| |||||||| ||||               |
|  1   5   10   15   20   25   30                          |
+----------------------------------------------------------+
|  Date       | Macros | Gold Out | Gold In | Trades | Net |
|  2026-03-06 |   47   |   50k   |  120k   |    3   | +70k|
|  2026-03-05 |   38   |   40k   |   85k   |    2   | +45k|
|  ...        |  ...   |  ...    |  ...    |  ...   | ... |
+----------------------------------------------------------+
| [Export CSV]  [Reset Today]  [Clear History]  [Refresh]  |
+----------------------------------------------------------+
```

### Integration with Story 8.2

The `/ib stats export` (from story 8.2) exports current counters to Discord. The daily history from this story enriches that export — consider updating `ExportStats()` to include `dailyHistory` in the `[IBStats:1]` payload so the Discord leaderboard has historical data.

### Project Structure Notes

**Files to modify:**
- `InfinityBoostTools/InfinityBoostTools.lua` — add `/ib stats` command, `RecordDailyStats()`, new DB defaults, stats window
- `InfinityBoostTools/modules/IBMacros.lua` — update `ExportStats()` to include daily history
- `InfinityBoostTools/modules/IBBuyerWhisperer.lua` — increment `whispersSentToday/Total`
- `InfinityBoostTools/modules/IBGroupInviter.lua` — increment `invitesSentToday/Total`
- `InfinityBoostTools/modules/IBTradeLog.lua` — increment `goldReceivedToday/Total`, `tradesCompletedToday/Total`

**No backend or bot changes needed** — this is addon-only.

### Previous Story Intelligence (8.1, 8.2)

- StdUi patterns for windows, tables, buttons well established across all modules
- `ShowExportDialog(title, string)` accepts custom titles (from 8.2 fix)
- Frame pool pattern from 8.1 for reusable UI elements
- `IBTools:GetNextFrameLevel()` for z-ordering
- `IBTools.db.char.windowPositions` for persistent positioning
- `FormatRawCurrency()` exists in IBGroupInviter for gold formatting — reuse or create `FormatGoldShort()` in core

### References

- [Source: _bmad-output/planning-artifacts/epics.md#Story-8.3]
- [Source: InfinityBoostTools.lua — stats DB defaults, lines 48-57]
- [Source: IBMacros.lua — sendHistory tracking, line 1130]
- [Source: IBMacros.lua — ExportStats(), stats export function from 8.2]

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6 (1M context)

### Debug Log References

- Addon-only story, no automated tests (WoW Lua runs in-game only)

### Completion Notes List

- Task 1: Extended stats DB with 8 new counters (goldReceived, trades, whispers, invites — daily+total), dailyHistory array (30-day rolling), and RecordDailyStats() called on login for automatic daily snapshot + reset.
- Task 1.4: Added counter increments in IBBuyerWhisperer (whispersSentToday/Total on each SendChatMessage WHISPER), IBGroupInviter (invitesSentToday/Total on each C_PartyInfo.InviteUnit), IBTradeLog (tradesCompletedToday/Total and goldReceivedToday/Total on trade complete).
- Task 2: Statistics dashboard window (700x520) with summary header showing Today / 7-Day Avg / 30-Day Total for macros, gold out, gold in, net gold. ESC-to-close, persistent position, Refresh button.
- Task 3: Scrollable per-day breakdown table with 7 columns (Date, Macros, Gold Out, Gold In, Trades, Whispers, Net). Newest first, today highlighted in IB brand color. FormatGoldShort() for compact display.
- Task 4: 30-day bar chart using CreateTexture colored bars. Metric dropdown (macros/gold out/gold in/net/trades). IB brand blue for positive, red for negative net, gray for zero. Max value label at top.
- Task 5: Export CSV button generates full CSV with all metrics, shown in copyable ShowExportDialog.
- Task 6: Reset Today and Clear History buttons with StaticPopup confirmation dialogs.

### File List

**Modified:**
- InfinityBoostTools/InfinityBoostTools.lua (stats DB defaults, RecordDailyStats, FormatGoldShort, /ib stats command, full dashboard window with chart+table+CSV+reset)
- InfinityBoostTools/modules/IBBuyerWhisperer.lua (whisper counter increment)
- InfinityBoostTools/modules/IBGroupInviter.lua (invite counter increment)
- InfinityBoostTools/modules/IBTradeLog.lua (trade + goldReceived counter increment)
