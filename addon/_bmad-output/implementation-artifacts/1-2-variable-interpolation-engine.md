# Story 1.2: Variable Interpolation Engine

Status: done

<!-- Note: Validation is optional. Run validate-create-story for quality check before dev-story. -->

## Story

As an **advertiser**,
I want to write variables in macros with `..variable..` syntax,
so that messages include dynamic achievement/item/spell links.

## Acceptance Criteria

1. `localvars` field accepts arbitrary Lua code (e.g. `local ach = GetAchievementLink(19333)`)
2. `macrotext` uses `..name..` for simple variable interpolation (e.g. `..pname..` resolves to variable `pname`)
3. `..function()..` interpolates inline function calls (e.g. `..GetRealmName()..`)
4. Engine builds a `/run` script by concatenating: localvars → message assembly → `SendChatMessage()` call
5. If `localvars` has a Lua syntax error, the engine returns a structured error (no crash, no pcall-swallowed silence)
6. If compiled macro exceeds 255 characters, the macro entry is flagged (`charactercount > 255`) for upstream consumers (UI, keybind)
7. After compilation, the macro entry's `macro`, `text`, and `charactercount` fields are updated in the DB

## Tasks / Subtasks

- [x] Task 1: Implement `GetSendCommand(channel)` helper (AC: #4)
  - [x] 1.1: Map channel name strings to `SendChatMessage()` calls: `"Trade"` → `SendChatMessage(__msg, "CHANNEL", nil, GetChannelName("Trade"))`, `"Say"` → `SendChatMessage(__msg, "SAY")`, `"Print"` → `print(__msg)` (local dry-run)
  - [x] 1.2: Use `GetChannelName("Trade")` API (name-based lookup, not hardcoded index) — returns `channelNumber, channelName` where `channelNumber` is what `SendChatMessage` needs for CHANNEL type
  - [x] 1.3: Handle the `"Service"` channel alias → maps to `GetChannelName("Services")` (WoW's actual channel name is "Services" — the data model uses "Service" singular for brevity)
  - [x] 1.4: Return the full `SendChatMessage(...)` Lua statement as a string, ready for embedding in the compiled script

- [x] Task 2: Implement `CompileMacro(localvars, macrotext, channel)` (AC: #1, #2, #3, #4)
  - [x] 2.1: Normalize line breaks: `macrotext:gsub("\r\n", "\n")`
  - [x] 2.2: Clean up user-typed concatenation artifacts — strip quotes adjacent to `..` operators: `'"%s*%.%.'` → `..` and `'%.%.%s*"'` → `..` (same for single quotes). This handles when users type `"..var.."` instead of just `..var..`
  - [x] 2.3: Escape the macrotext for safe string embedding: `\\` → `\\\\`, `"` → `\\"`
  - [x] 2.4: Interpolate function calls: `..func()..` → `'" .. func() .. "'` using pattern `%.%.(%b())%.%.` (balanced parens)
  - [x] 2.5: Interpolate variables: `..name..` → `'" .. name .. "'` using pattern `%.%.([_%a][_%w]*)%.%.` (valid Lua identifiers)
  - [x] 2.6: Assemble the script via `table.concat()` with `\n` separator: `[1]` localvars (or empty), `[2]` `local __msg = "` .. escaped .. `"`, `[3]` type safety guard `if type(__msg) ~= 'string' then __msg = tostring(__msg or '') end`, `[4]` SendChatMessage call from `GetSendCommand`
  - [x] 2.7: Return the compiled script string

- [x] Task 3: Implement `ValidateCompilation(localvars)` for syntax checking (AC: #5)
  - [x] 3.1: Use `loadstring(localvars)` (WoW Lua provides `loadstring`) to check syntax — returns `nil, errorMsg` on syntax error, or a function on success
  - [x] 3.2: Do NOT execute the loaded function — only check parse success. Many localvars reference WoW APIs that aren't available at edit time (e.g. `GetAchievementLink`)
  - [x] 3.3: Return `isValid (boolean), errorMsg (string or nil)` — callers use this to display errors in the UI (Story 1.8/1.10)
  - [x] 3.4: If `localvars` is empty or nil, return `true, nil` (no code to validate)

- [x] Task 4: Implement `GeneratePreviewText(macrotext)` for display (AC: #7)
  - [x] 4.1: Strip `..variable..` tokens and replace with the variable name in angle brackets: `..pname..` → `<pname>`, `..GetRealmName()..` → `<GetRealmName()>` — provides a readable preview without execution
  - [x] 4.2: This is the `text` field in the macro entry — used in the macro table (Story 1.9) for the preview column
  - [x] 4.3: Strip carriage returns and normalize whitespace for single-line display

- [x] Task 5: Implement `RecompileMacro(id)` integration (AC: #6, #7)
  - [x] 5.1: Look up macro by ID, extract `localvars`, `macrotext`, `channel`
  - [x] 5.2: Call `CompileMacro(localvars, macrotext, channel)` → store result in `macro.macro`
  - [x] 5.3: Call `GeneratePreviewText(macrotext)` → store result in `macro.text`
  - [x] 5.4: Compute `#macro.macro` → store in `macro.charactercount`
  - [x] 5.5: Call `ValidateCompilation(localvars)` → store validation result on the entry (e.g. `macro.syntaxError = errorMsg or nil`)
  - [x] 5.6: Return the updated macro entry

- [x] Task 6: Integration with existing CRUD (AC: #7)
  - [x] 6.1: After `AddMacro()` — auto-call `RecompileMacro(entry.id)` if `macrotext` is non-empty
  - [x] 6.2: After `UpdateMacro()` — auto-call `RecompileMacro(id)` if `macrotext` or `localvars` or `channel` changed
  - [x] 6.3: Add `RecompileAllMacros()` utility — iterates all macros and recompiles (called in `OnEnable()` to refresh after login, since WoW API availability changes)

## Dev Notes

### CompileMacro Reference Implementation (from epics.md)

The epics file provides the exact `CompileMacro` algorithm. This is based on the OblivionAdTools reference implementation (deobfuscated). Follow this exactly:

```lua
function Module:CompileMacro(localvars, macrotext, channel)
    macrotext = macrotext:gsub("\r\n", "\n")
    -- Clean user-typed concat artifacts ("..var.." → ..var..)
    macrotext = macrotext:gsub('"%s*%.%.', '..'):gsub('%.%.%s*"', '..')
    macrotext = macrotext:gsub("'%s*%.%.", '..'):gsub("%.%.%s*'", '..')
    -- Escape for string embedding
    local escaped = macrotext:gsub("\\", "\\\\"):gsub('"', '\\"')
    -- Interpolate: ..func().. → '" .. func() .. "'
    escaped = escaped:gsub("%.%.(%b())%.%.", '" .. %1 .. "')
    -- Interpolate: ..name.. → '" .. name .. "'
    escaped = escaped:gsub("%.%.([_%a][_%w]*)%.%.", '" .. %1 .. "')
    local sendCmd = self:GetSendCommand(channel)
    local script = table.concat({
        localvars or "",
        'local __msg = "' .. escaped .. '"',
        "if type(__msg) ~= 'string' then __msg = tostring(__msg or '') end",
        sendCmd,
    }, "\n")
    return script
end
```

### GetSendCommand Channel Mapping

WoW's `SendChatMessage(msg, chatType, languageID, target)` API:
- Public channels use `chatType = "CHANNEL"` and `target = channelNumber` (integer)
- Channel numbers vary by realm/region — use `GetChannelName("Trade")` which returns `(number, name)` for the named channel
- `"Say"` chat type needs no target: `SendChatMessage(__msg, "SAY")`
- `"Print"` is local-only: just `print(__msg)` — used for dry-run testing

```lua
function Module:GetSendCommand(channel)
    if channel == "Say" then
        return 'SendChatMessage(__msg, "SAY")'
    elseif channel == "Print" then
        return "print(__msg)"
    else
        -- Named public channel: "Trade", "Service"
        local lookupName = channel
        if channel == "Service" then lookupName = "Services" end
        return 'SendChatMessage(__msg, "CHANNEL", nil, GetChannelName("' .. lookupName .. '"))'
    end
end
```

**Note on `GetChannelName()`**: In WoW, this function accepts both an index (number) and a channel name (string). When passed a name like `"Trade"`, it returns the channel number. The returned value is used as the 4th argument to `SendChatMessage`.

### Syntax Validation with loadstring

WoW Lua provides `loadstring()` (not `load()` — that's Lua 5.2+). It parses code without executing it:

```lua
function Module:ValidateCompilation(localvars)
    if not localvars or localvars == "" then
        return true, nil
    end
    local fn, err = loadstring(localvars)
    if not fn then
        return false, err
    end
    return true, nil
end
```

This catches syntax errors like mismatched brackets, unterminated strings, invalid keywords. It does NOT catch runtime errors (referencing undefined globals like `GetAchievementLink(...)` is valid Lua syntax).

### 255-Character Limit

WoW's macro system limits the total script length to 255 characters per execution. The `charactercount` field stores `#macro.macro` (length of the compiled script). Upstream consumers (Story 1.4 keybind, Story 1.9 UI) use this to:
- Disable the SecureActionButton when > 255
- Color-code the character counter: green (<200), yellow (200-255), red (>255)

Story 1.2 is responsible for computing and storing the count — not for the visual indication.

### Preview Text Generation

The `text` field provides a human-readable preview without executing Lua. Variables are shown in angle brackets:

Input: `WTS ..item.. for ..price..g`
Output: `WTS <item> for <price>g`

This is displayed in the macro table (Story 1.9, column "Text"). The actual resolved text (with live WoW data) is handled by Story 1.8 (real-time preview with debounce).

### syntaxError Field

This story adds a transient field `syntaxError` to macro entries. It's NOT a persisted schema field — it's set during compilation and used by the UI. If `localvars` has a syntax error, `syntaxError` contains the error message string. If valid, it's `nil`. This field is NOT in `MACRO_DEFAULTS` because it's runtime-only.

### Files to Modify

1. **`modules/IBMacros.lua`** — Add `CompileMacro()`, `GetSendCommand()`, `ValidateCompilation()`, `GeneratePreviewText()`, `RecompileMacro()`, `RecompileAllMacros()`. Modify `AddMacro()` and `UpdateMacro()` to auto-recompile. Add recompile call in `OnEnable()`.

### Files NOT to Modify

- `InfinityBoostTools.lua` — Core is complete from Story 1.1, no changes needed
- `.toc` — No new files or SavedVariables
- `Bindings.xml` — Keybind is Story 1.4
- Any files in `libs/` — Never modify vendored libraries

### Anti-Pattern Prevention

1. **DO NOT hardcode channel numbers** — Channel indices (2=Trade, 4=Services) vary by realm/region. Always use `GetChannelName("Trade")` for dynamic lookup.
2. **DO NOT execute `loadstring()` result** — `loadstring` returns a function; calling it would execute arbitrary user code at edit time. Only check if it returns nil (syntax error) or non-nil (valid syntax).
3. **DO NOT use `pcall(CompileMacro, ...)` to hide errors** — The compilation itself is pure string manipulation and cannot error. Syntax validation is a separate step. If `CompileMacro` errors, that's a bug in the engine, not user input.
4. **DO NOT modify MACRO_DEFAULTS to add `syntaxError`** — This is a transient runtime field, not a persisted default. Adding it to defaults would save it to disk on every logout.
5. **DO NOT implement multi-channel sending** — That's Story 1.7. `GetSendCommand` takes a single channel. Multi-channel will call `CompileMacro` once per channel.
6. **DO NOT implement real-time preview with debounce** — That's Story 1.8. Story 1.2 provides `GeneratePreviewText()` (static placeholder replacement) and `CompileMacro()` (the engine). The debounced live preview builds on these.
7. **DO NOT add UI elements** — Story 1.2 is engine-only. The editor (1.10) and preview (1.8) are separate stories.
8. **DO NOT implement `RunMacro()` or `ExecuteMacro()`** — Execution goes through SecureActionButton (Story 1.4). The engine only compiles.

### Project Structure Notes

- All module code in `addon/InfinityBoostTools/modules/`
- Module naming convention: `IB<ModuleName>.lua`
- Ace3 mixins per module defined in architecture ADR-3
- New functions are methods on the existing `Module` object (self-referencing via `Module:MethodName()`)
- Line endings: CRLF throughout the project

### Previous Story Intelligence (Story 1.1)

**Patterns established:**
- `Module:GetDB()` returns parent AceDB reference
- `DeepCopy()` local helper for table duplication
- CRUD API: `AddMacro`, `UpdateMacro`, `DeleteMacro`, `GetMacro`, `GetAllMacros`
- `MACRO_DEFAULTS` table at module scope with all persisted field defaults
- Brand color: `self:GetParent().colorString` → `"|cff00d4ffIB|r"`
- Chat output: `print(colorString .. " [Macros] message")` pattern

**Code review fixes from 1.1 to avoid repeating:**
- Protected `id` field in UpdateMacro — already done, don't regress
- Countdown reset on load — already in OnEnable, don't duplicate

**Key file state after Story 1.1:**
- `modules/IBMacros.lua` — 270 lines, fully functional data model
- AceDB defaults at version 2 with macroSettings

### Git Intelligence

Recent commits are all from the web platform (stories 4.4–5.2, backend/frontend). The addon codebase was last touched for Story 1.1. No conflicts expected.

### References

- [Source: addon/_bmad-output/planning-artifacts/epics.md#Story 1.2 — CompileMacro reference implementation]
- [Source: addon/_bmad-output/planning-artifacts/prd.md#Section 2.3 — Macro entry schema (macrotext, localvars, macro, charactercount)]
- [Source: addon/_bmad-output/planning-artifacts/prd.md#FR-MACRO-2 — Variable interpolation requirement]
- [Source: addon/_bmad-output/planning-artifacts/prd.md#NFR-7 — 255 character limit]
- [Source: addon/_bmad-output/planning-artifacts/prd.md#Section 5 — WoW API: SendChatMessage, GetChannelName]
- [Source: addon/_bmad-output/planning-artifacts/architecture.md#Section 3 — Macro compilation and execution data flow]
- [Source: addon/_bmad-output/planning-artifacts/architecture.md#ADR-4 — SecureActionButton for ToS compliance]
- [Source: addon/_bmad-output/planning-artifacts/ux-design-specification.md#Section 3.2 — Character counter colors and preview display]
- [Source: addon/_bmad-output/planning-artifacts/product-brief.md — Channel indices vary by realm, use GetChannelName() with fallback]
- [Source: addon/_bmad-output/implementation-artifacts/1-1-data-model-and-macro-persistence.md — CRUD API, schema, DeepCopy, module patterns]

## Dev Agent Record

### Agent Model Used

Claude Opus 4.6

### Debug Log References

- No issues encountered. All functions implemented following the exact reference implementation from Dev Notes.
- No test framework available for WoW Lua addon — verification is manual via WoW client or code review.

### Completion Notes List

- Implemented `GetSendCommand(channel)` — maps "Say" → SAY chat type, "Print" → local print(), all others → CHANNEL type with dynamic `GetChannelName()` lookup. "Service" alias maps to "Services" (WoW's actual channel name).
- Implemented `CompileMacro(localvars, macrotext, channel)` — exact match to reference implementation: CRLF normalization, user-typed concat cleanup ("..var.." → ..var..), backslash/quote escaping, function call interpolation via `%b()` balanced parens, variable interpolation via Lua identifier pattern, 4-part script assembly via `table.concat`.
- Implemented `ValidateCompilation(localvars)` — parse-only syntax check via `loadstring()`, returns `isValid, errorMsg`, empty/nil input returns `true, nil`. Does NOT execute the loaded function.
- Implemented `GeneratePreviewText(macrotext)` — replaces `..func()..` with `<func()>` and `..name..` with `<name>` for human-readable preview. Normalizes whitespace for single-line display.
- Implemented `RecompileMacro(id)` — orchestrates compilation pipeline: CompileMacro → text, GeneratePreviewText → text, `#macro.macro` → charactercount, ValidateCompilation → syntaxError (transient field, not in MACRO_DEFAULTS).
- Implemented `RecompileAllMacros()` — iterates all macros and calls RecompileMacro for each. Called in OnEnable for post-login refresh.
- Modified `AddMacro()` — auto-calls RecompileMacro after adding if macrotext is non-empty.
- Modified `UpdateMacro()` — auto-calls RecompileMacro when macrotext, localvars, or channel fields are updated (uses `~= nil` check to handle falsy values like empty strings).
- Modified `OnEnable()` — added RecompileAllMacros call after migration and countdown reset, before load confirmation.
- File grew from 270 lines to 374 lines (+104 lines of engine code).
- All 8 anti-patterns verified avoided: no hardcoded channel numbers, no loadstring execution, no pcall wrapping, syntaxError not in MACRO_DEFAULTS, no multi-channel/UI/preview-debounce/execution code.

### File List

**Modified:**
- `addon/InfinityBoostTools/modules/IBMacros.lua` — Added Variable Interpolation Engine section (GetSendCommand, CompileMacro, ValidateCompilation, GeneratePreviewText, RecompileMacro, RecompileAllMacros). Modified AddMacro, UpdateMacro, OnEnable for auto-recompilation.

## Change Log

- **2026-03-04**: Implemented Story 1.2 — Variable Interpolation Engine. Added 6 new methods to IBMacros module: GetSendCommand (channel→SendChatMessage mapping), CompileMacro (variable/function interpolation with escaping), ValidateCompilation (loadstring syntax check), GeneratePreviewText (angle-bracket placeholder preview), RecompileMacro (orchestrates compilation pipeline), RecompileAllMacros (batch recompile on login). Integrated auto-recompilation into AddMacro, UpdateMacro, and OnEnable lifecycle.
- **2026-03-04**: Code review fixes (Claude Opus 4.6). [H1] Added nil/empty guard to CompileMacro — returns safe empty-message script instead of crashing on nil macrotext. [M2] Added quote sanitization in GetSendCommand to prevent broken Lua from corrupted channel names. [M3] Wrapped RecompileAllMacros loop body in pcall with error reporting — one corrupted entry no longer blocks the entire batch. [L2] Added loadstring deprecation risk note to ValidateCompilation doc comment. File grew from 374 to 392 lines (+18 lines of defensive hardening).
