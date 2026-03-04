-- IBMacros - Advertising macro management
-- Data model, persistence, CRUD API, variable interpolation engine, and schema validation.
local IBTools = LibStub("AceAddon-3.0"):GetAddon("InfinityBoostTools")
local Module = IBTools:NewModule("IBMacros", "AceEvent-3.0", "AceHook-3.0", "AceConsole-3.0", "AceTimer-3.0")

------------------------------------------------------------------------
-- Macro Entry Schema Defaults (PRD Section 2.3)
------------------------------------------------------------------------

local MACRO_DEFAULTS = {
    -- id is assigned by GenerateID() in NewMacroEntry, not from defaults
    text = "",
    macrotext = "",
    localvars = "",
    macro = "",
    charactercount = 0,
    channel = "Trade",
    channels = { "Trade" },
    icon = "",
    countdown = 0,
    defaultCD = 60,
    isMainMacro = false,
    enabled = true,
    tags = {},
    createdAt = 0,
    lastUsedAt = nil,
    useCount = 0,
}

------------------------------------------------------------------------
-- Predefined Variable Catalog (Story 1.3)
------------------------------------------------------------------------

local PREDEFINED_VARIABLES = {
    -- Player Info
    {
        category = "Player Info",
        label = "Player Name",
        localvars = 'local pname = UnitName("player")',
        placeholder = "..pname..",
    },
    {
        category = "Player Info",
        label = "Realm",
        localvars = "local realm = GetRealmName()",
        placeholder = "..realm..",
    },
    {
        category = "Player Info",
        label = "Faction",
        localvars = 'local faction = UnitFactionGroup("player")',
        placeholder = "..faction..",
    },
    -- Achievement Links
    {
        category = "Achievement Links",
        label = "Achievement",
        localvars = "local ach = GetAchievementLink({ID})",
        placeholder = "..ach..",
        parameterized = true,
        paramLabel = "Achievement ID",
    },
    -- Item Links
    {
        category = "Item Links",
        label = "Item",
        localvars = "local item = select(2, GetItemInfo({ID}))",
        placeholder = "..item..",
        parameterized = true,
        paramLabel = "Item ID",
    },
    -- Spell Links
    {
        category = "Spell Links",
        label = "Spell",
        localvars = "local spell = C_Spell.GetSpellLink({ID})",
        placeholder = "..spell..",
        parameterized = true,
        paramLabel = "Spell ID",
    },
    -- IB Custom
    {
        category = "IB Custom",
        label = "IB Discord",
        localvars = 'local disc = "discord.gg/infinityboost"',
        placeholder = "..disc..",
    },
}

--- Returns a shallow copy of the predefined variable catalog for UI consumption.
--- Each entry table is shared (read-only by convention); the outer array is a fresh copy.
function Module:GetPredefinedVariables()
    local copy = {}
    for i = 1, #PREDEFINED_VARIABLES do
        copy[i] = PREDEFINED_VARIABLES[i]
    end
    return copy
end

--- Returns an ordered list of unique category names preserving insertion order.
function Module:GetVariableCategories()
    local categories = {}
    local seen = {}
    for i = 1, #PREDEFINED_VARIABLES do
        local cat = PREDEFINED_VARIABLES[i].category
        if not seen[cat] then
            seen[cat] = true
            categories[#categories + 1] = cat
        end
    end
    return categories
end

--- Inserts a predefined variable into existing localvars and macrotext.
--- For parameterized variables, replaces {ID} with paramValue.
--- Duplicate localvars lines are skipped; placeholder is always appended.
--- Returns newLocalvars, newMacrotext, errorMsg (nil on success).
function Module:InsertVariable(entry, existingLocalvars, existingMacrotext, paramValue)
    if entry.parameterized and (not paramValue or paramValue == "") then
        return nil, nil, "ID required"
    end

    -- Resolve localvars line
    local localvarsLine = entry.localvars
    if entry.parameterized then
        local safeValue = tostring(paramValue):gsub("%%", "%%%%")
        localvarsLine = localvarsLine:gsub("{ID}", safeValue)
    end

    -- Duplicate detection: check if localvarsLine already exists
    local newLocalvars = existingLocalvars or ""
    local isDuplicate = false
    if newLocalvars ~= "" then
        local trimmedNew = localvarsLine:match("^%s*(.-)%s*$")
        for line in newLocalvars:gmatch("[^\n]+") do
            if line:match("^%s*(.-)%s*$") == trimmedNew then
                isDuplicate = true
                break
            end
        end
    end

    -- Build newLocalvars
    if not isDuplicate then
        if newLocalvars ~= "" then
            newLocalvars = newLocalvars .. "\n" .. localvarsLine
        else
            newLocalvars = localvarsLine
        end
    end

    -- Build newMacrotext: always append placeholder
    local newMacrotext = existingMacrotext or ""
    if newMacrotext ~= "" then
        newMacrotext = newMacrotext .. " " .. entry.placeholder
    else
        newMacrotext = entry.placeholder
    end

    return newLocalvars, newMacrotext, nil
end

------------------------------------------------------------------------
-- Internal Helpers
------------------------------------------------------------------------

--- Recursively deep-copy a table and all nested tables.
local function DeepCopy(src)
    if type(src) ~= "table" then return src end
    local copy = {}
    for k, v in pairs(src) do
        if type(v) == "table" then
            copy[k] = DeepCopy(v)
        else
            copy[k] = v
        end
    end
    return copy
end

--- Returns the parent addon's DB reference.
function Module:GetDB()
    return IBTools.db
end

------------------------------------------------------------------------
-- Sync Settings (IBMacrosDB)
------------------------------------------------------------------------

function Module:OnInitialize()
    -- Initialize independent SavedVariable for sync settings
    _G.IBMacrosDB = _G.IBMacrosDB or {
        syncPassword = "IBSYNC",
        syncInterval = 2.0,
    }
end

--- Returns the sync password from the independent IBMacrosDB.
function Module:GetSyncPassword()
    return _G.IBMacrosDB.syncPassword
end

--- Returns the sync interval from the independent IBMacrosDB.
function Module:GetSyncInterval()
    return _G.IBMacrosDB.syncInterval
end

------------------------------------------------------------------------
-- UUID Generation
------------------------------------------------------------------------

--- Generates a unique 8-character hex ID not already in use.
function Module:GenerateID()
    local id
    repeat
        id = string.format("%04x%04x", math.random(0, 0xFFFF), math.random(0, 0xFFFF))
    until not self:GetMacro(id)
    return id
end

------------------------------------------------------------------------
-- Schema Defaults and Validation
------------------------------------------------------------------------

--- Creates a new macro entry by deep-merging overrides into MACRO_DEFAULTS.
--- Always assigns a fresh UUID and createdAt — callers needing to preserve
--- original IDs (e.g., import/sync) should set them via UpdateMacro after creation.
function Module:NewMacroEntry(overrides)
    local entry = DeepCopy(MACRO_DEFAULTS)
    if overrides then
        for k, v in pairs(overrides) do
            if type(v) == "table" and type(entry[k]) == "table" then
                entry[k] = DeepCopy(v)
            else
                entry[k] = v
            end
        end
    end
    entry.id = self:GenerateID()
    entry.createdAt = time()
    return entry
end

--- Validates a macro entry has required fields.
--- Returns isValid (boolean), errorMessage (string or nil).
function Module:ValidateMacroEntry(entry)
    if type(entry) ~= "table" then
        return false, "Macro entry must be a table"
    end
    if not entry.id or entry.id == "" then
        return false, "Macro entry missing required field: id"
    end
    if not entry.macrotext or entry.macrotext == "" then
        return false, "Macro entry missing required field: macrotext"
    end
    if not entry.channels or type(entry.channels) ~= "table" or #entry.channels == 0 then
        return false, "Macro channels must be a non-empty array of strings"
    end
    local seenChannels = {}
    for i = 1, #entry.channels do
        if type(entry.channels[i]) ~= "string" then
            return false, "Macro channels[" .. i .. "] must be a string"
        end
        if seenChannels[entry.channels[i]] then
            return false, "Macro channels contains duplicate: " .. entry.channels[i]
        end
        seenChannels[entry.channels[i]] = true
    end
    return true, nil
end

------------------------------------------------------------------------
-- CRUD API
------------------------------------------------------------------------

--- Adds a new macro from the provided data table.
--- Returns the new macro entry.
function Module:AddMacro(data)
    local entry = self:NewMacroEntry(data)
    -- Sync channel/channels: channels is source of truth (Story 1.7)
    if data and data.channels and type(data.channels) == "table" and #data.channels > 0 then
        entry.channel = entry.channels[1]
    elseif data and data.channel then
        entry.channels = { entry.channel }
    end
    local macros = self:GetDB().global.macro
    macros[#macros + 1] = entry
    if entry.macrotext and entry.macrotext ~= "" then
        self:RecompileMacro(entry.id)
    end
    return entry
end

--- Updates an existing macro by id, merging fields (id is protected).
--- Returns the updated entry, or nil if not found.
function Module:UpdateMacro(id, fields)
    local macros = self:GetDB().global.macro
    for i = 1, #macros do
        if macros[i].id == id then
            local needsRecompile = fields.macrotext ~= nil or fields.localvars ~= nil
                or fields.channel ~= nil or fields.channels ~= nil
            for k, v in pairs(fields) do
                if k ~= "id" then
                    if type(v) == "table" then
                        macros[i][k] = DeepCopy(v)
                    else
                        macros[i][k] = v
                    end
                end
            end
            -- Sync channel/channels: channels is source of truth (Story 1.7)
            if fields.channels and type(fields.channels) == "table" then
                if #fields.channels == 0 then
                    -- Reject empty channels: restore from channel or default
                    macros[i].channels = { macros[i].channel or "Trade" }
                end
                macros[i].channel = macros[i].channels[1]
            elseif fields.channel and not fields.channels then
                macros[i].channels = { macros[i].channel }
            end
            if needsRecompile then
                self:RecompileMacro(id)
            else
                local settings = self:GetDB().global.macroSettings
                if macros[i].isMainMacro or settings.rotationEnabled then
                    self:SyncKeybindButton()
                end
            end
            return macros[i]
        end
    end
    return nil
end

--- Deletes a macro by id. Main macro designation is lost if deleted macro was main.
--- Returns true if deleted, false if not found.
function Module:DeleteMacro(id)
    local macros = self:GetDB().global.macro
    for i = 1, #macros do
        if macros[i].id == id then
            local wasMain = macros[i].isMainMacro
            local settings = self:GetDB().global.macroSettings
            self:CancelCooldown(id)
            table.remove(macros, i)
            if wasMain or settings.rotationEnabled then
                self:SyncKeybindButton()
            end
            return true
        end
    end
    return false
end

--- Returns a macro entry by id, or nil if not found.
function Module:GetMacro(id)
    local macros = self:GetDB().global.macro
    for i = 1, #macros do
        if macros[i].id == id then
            return macros[i]
        end
    end
    return nil
end

--- Returns the full macro array.
function Module:GetAllMacros()
    return self:GetDB().global.macro
end

--- Sets a macro as the main macro, clearing the flag on all others.
function Module:SetMainMacro(id)
    local macros = self:GetDB().global.macro
    for i = 1, #macros do
        macros[i].isMainMacro = (macros[i].id == id)
    end
    self:SyncKeybindButton()
end

--- Returns the macro entry where isMainMacro is true, or nil.
function Module:GetMainMacro()
    local macros = self:GetDB().global.macro
    for i = 1, #macros do
        if macros[i].isMainMacro then
            return macros[i]
        end
    end
    return nil
end

------------------------------------------------------------------------
-- Legacy Migration
------------------------------------------------------------------------

--- Migrates legacy macro entries (missing `id` field) by assigning UUIDs
--- and filling in missing schema defaults.
function Module:MigrateLegacyMacros()
    local macros = self:GetDB().global.macro
    local migrated = 0

    for i = 1, #macros do
        if not macros[i].id or macros[i].id == "" then
            -- Assign UUID
            macros[i].id = self:GenerateID()
            -- Fill missing fields from defaults
            for k, v in pairs(MACRO_DEFAULTS) do
                if macros[i][k] == nil then
                    if type(v) == "table" then
                        macros[i][k] = DeepCopy(v)
                    else
                        macros[i][k] = v
                    end
                end
            end
            if macros[i].createdAt == 0 then
                macros[i].createdAt = time()
            end
            migrated = migrated + 1
        end
    end

    if migrated > 0 then
        local cs = IBTools.colorString
        print(cs .. " [Macros] Migrated " .. migrated .. " legacy macro(s) to new format.")
    end

    return migrated
end

------------------------------------------------------------------------
-- Variable Interpolation Engine
------------------------------------------------------------------------

--- Maps a single channel name to a SendChatMessage() Lua statement.
--- Building block for single and multi-channel send scripts (Story 1.7).
function Module:BuildSendLine(channel)
    if channel == "Say" then
        return 'SendChatMessage(__msg, "SAY")'
    elseif channel == "Print" then
        return "print(__msg)"
    else
        -- Named public channel: "Trade", "Service", "General", etc.
        local lookupName = channel
        if channel == "Service" then lookupName = "Services" end
        -- Sanitize to prevent broken Lua if channel name contains quotes
        lookupName = lookupName:gsub('"', '')
        return 'SendChatMessage(__msg, "CHANNEL", nil, GetChannelName("' .. lookupName .. '"))'
    end
end

--- Builds a send script from an array of channel names (Story 1.7).
--- Single channel: returns one send statement (no timer overhead).
--- Multiple channels: first channel sends immediately, subsequent channels
--- staggered by 0.5s via C_Timer.After() to avoid Blizzard rate-limiting.
function Module:GetMultiChannelScript(channels)
    if not channels or #channels == 0 then
        channels = { "Trade" }
    end
    if #channels == 1 then
        return self:BuildSendLine(channels[1])
    end
    local lines = {}
    lines[1] = self:BuildSendLine(channels[1])
    for i = 2, #channels do
        local delay = 0.5 * (i - 1)
        local sendLine = self:BuildSendLine(channels[i])
        lines[#lines + 1] = "C_Timer.After(" .. delay .. ",function() " .. sendLine .. " end)"
    end
    return table.concat(lines, "\n")
end

--- Backward-compatible wrapper: maps a single channel name to a send statement.
function Module:GetSendCommand(channel)
    return self:BuildSendLine(channel)
end

--- Compiles macrotext with localvars into an executable /run script.
--- Handles variable interpolation (..name..), function interpolation (..func()..)
--- and user-typed concatenation cleanup ("..var.." → ..var..).
--- Accepts channels as an array (Story 1.7) or a single string (backward compat).
function Module:CompileMacro(localvars, macrotext, channels)
    -- Backward compatibility: accept single channel string
    if type(channels) == "string" then
        channels = { channels }
    end
    if not channels or #channels == 0 then
        channels = { "Trade" }
    end
    if not macrotext or macrotext == "" then
        macrotext = ""
        local sendScript = self:GetMultiChannelScript(channels)
        return table.concat({
            localvars or "",
            'local __msg = ""',
            "if type(__msg) ~= 'string' then __msg = tostring(__msg or '') end",
            sendScript,
        }, "\n")
    end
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
    local sendScript = self:GetMultiChannelScript(channels)
    local script = table.concat({
        localvars or "",
        'local __msg = "' .. escaped .. '"',
        "if type(__msg) ~= 'string' then __msg = tostring(__msg or '') end",
        sendScript,
    }, "\n")
    return script
end

--- Validates localvars syntax using loadstring (parse-only, no execution).
--- Returns isValid (boolean), errorMsg (string or nil).
--- Note: loadstring is Lua 5.1 (WoW's runtime). If Blizzard removes it in 12.0.x,
--- replace with pattern-based validation as a fallback.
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

--- Generates human-readable preview text from macrotext.
--- Replaces ..variable.. with <variable> and ..func().. with <func()>.
function Module:GeneratePreviewText(macrotext)
    if not macrotext or macrotext == "" then return "" end
    local preview = macrotext:gsub("\r\n", " "):gsub("\n", " ")
    -- Replace ..func().. with <func()>
    preview = preview:gsub("%.%.(%b())%.%.", "<%1>")
    -- Replace ..name.. with <name>
    preview = preview:gsub("%.%.([_%a][_%w]*)%.%.", "<%1>")
    -- Normalize whitespace for single-line display
    preview = preview:gsub("%s+", " "):match("^%s*(.-)%s*$")
    return preview
end

--- Recompiles a single macro by ID: updates macro, text, charactercount, syntaxError.
--- Returns the updated macro entry, or nil if not found.
function Module:RecompileMacro(id)
    local macro = self:GetMacro(id)
    if not macro then return nil end

    macro.macro = self:CompileMacro(macro.localvars, macro.macrotext, macro.channels)
    macro.text = self:GeneratePreviewText(macro.macrotext)
    macro.charactercount = #macro.macro

    local isValid, errorMsg = self:ValidateCompilation(macro.localvars)
    macro.syntaxError = errorMsg

    -- Sync keybind if this macro is the active one (main or rotation target)
    local settings = self:GetDB().global.macroSettings
    if macro.isMainMacro or settings.rotationEnabled then
        self:SyncKeybindButton()
    end

    return macro
end

--- Recompiles all macros. Called on login when WoW API availability changes.
--- Uses pcall per-macro so one corrupted entry doesn't break the entire batch.
function Module:RecompileAllMacros()
    local macros = self:GetDB().global.macro
    local cs = IBTools.colorString
    for i = 1, #macros do
        local ok, err = pcall(self.RecompileMacro, self, macros[i].id)
        if not ok then
            print(cs .. " [Macros] Failed to recompile macro " .. tostring(macros[i].id) .. ": " .. tostring(err))
        end
    end
end

------------------------------------------------------------------------
-- Keybind Button (Story 1.4)
------------------------------------------------------------------------

--- Creates the hidden SecureActionButton used as a keybind target.
--- The button is 1x1 pixel, off-screen, alpha 0 — but NOT hidden
--- (hidden buttons don't receive keybind clicks in WoW).
function Module:CreateKeybindButton()
    local button = CreateFrame("Button", "IBMacrosKeybindButton", UIParent, "SecureActionButtonTemplate")
    button:SetSize(1, 1)
    button:SetPoint("CENTER", UIParent, "CENTER", -10000, -10000)
    button:SetAlpha(0)

    -- PostClick hook for cooldown placeholder and stats tracking
    button:HookScript("PostClick", function()
        self:OnKeybindPostClick()
    end)

    -- Tooltip scripts for programmatic inspection of disabled state
    button:SetScript("OnEnter", function(btn)
        if self.keybindDisabledReason then
            GameTooltip:SetOwner(btn, "ANCHOR_RIGHT")
            GameTooltip:AddLine("InfinityBoost Macro Keybind", 1, 1, 1)
            GameTooltip:AddLine(self.keybindDisabledReason, 1, 0.2, 0.2)
            GameTooltip:Show()
        end
    end)
    button:SetScript("OnLeave", function()
        GameTooltip:Hide()
    end)

    self.keybindButton = button
end

--- Syncs the keybind button attributes to match the current main macro state.
--- Guards against combat lockdown — defers to PLAYER_REGEN_ENABLED if in combat.
function Module:SyncKeybindButton()
    if not self.keybindButton then return end

    -- Cannot SetAttribute during combat lockdown
    if InCombatLockdown() then
        self.pendingKeybindSync = true
        self:RegisterEvent("PLAYER_REGEN_ENABLED")
        return
    end

    local macro = self:GetCurrentMacro()

    if not macro then
        -- No macro available → disable
        self.keybindButton:SetAttribute("type", nil)
        self.keybindDisabledReason = "No main macro selected"
        return
    end

    if macro.syntaxError then
        -- Syntax error in localvars → disable
        self.keybindButton:SetAttribute("type", nil)
        self.keybindDisabledReason = "Macro has syntax error: " .. macro.syntaxError
        return
    end

    -- "/run " prefix is 5 chars; compiled script must fit in remaining 250
    if macro.charactercount > 250 then
        -- Macro too long → disable
        self.keybindButton:SetAttribute("type", nil)
        self.keybindDisabledReason = "Macro exceeds 255 characters (" .. (macro.charactercount + 5) .. " with /run prefix)"
        return
    end

    -- Valid macro → enable
    self.keybindButton:SetAttribute("type", "macro")
    self.keybindButton:SetAttribute("macrotext", "/run " .. macro.macro)
    self.keybindDisabledReason = nil
end

--- Called after the keybind button is clicked. Prints confirmation, updates stats,
--- and starts the visual cooldown timer.
function Module:OnKeybindPostClick()
    if self.keybindDisabledReason then return end

    local macro = self:GetCurrentMacro()
    if not macro then return end

    local cs = IBTools.colorString
    print(cs .. " [Macros] Macro sent: " .. macro.text)

    -- Per-macro stats
    macro.useCount = macro.useCount + 1
    macro.lastUsedAt = time()

    -- Per-character stats
    local stats = self:GetDB().char.stats
    stats.macrosSentToday = stats.macrosSentToday + 1
    stats.macrosSentTotal = stats.macrosSentTotal + 1
    stats.lastSendTimestamp = time()

    -- Start visual cooldown timer (Story 1.5)
    self:StartCooldown(macro.id)

    -- Advance macro rotation for next send (Story 1.6)
    local settings = self:GetDB().global.macroSettings
    if settings.rotationEnabled then
        self:AdvanceRotation()
        self:SyncKeybindButton()
    end
end

--- Deferred sync handler: fires when combat ends if a sync was pending.
function Module:PLAYER_REGEN_ENABLED()
    if self.pendingKeybindSync then
        self:UnregisterEvent("PLAYER_REGEN_ENABLED")
        self.pendingKeybindSync = false
        self:SyncKeybindButton()
    end
end

------------------------------------------------------------------------
-- Visual Cooldown System (Story 1.5)
------------------------------------------------------------------------

--- Starts an advisory cooldown timer for the given macro.
--- Enforces minimum 10s for public channels (Trade, Service, General) per NFR-6.
--- If a cooldown is already running for this macro, it is cancelled and restarted.
function Module:StartCooldown(id)
    local macro = self:GetMacro(id)
    if not macro then return end

    -- Cancel existing cooldown if running (prevents double-timers)
    if self.cooldownTimers[id] then
        self:CancelTimer(self.cooldownTimers[id])
        self.cooldownTimers[id] = nil
    end

    -- Enforce minimum 10s for public channels (NFR-6); Print/Say exempt
    -- Check ALL channels (Story 1.7): if ANY channel is public, enforce 10s minimum
    local duration = macro.defaultCD
    local hasPublicChannel = false
    local channels = macro.channels or { macro.channel or "Trade" }
    for i = 1, #channels do
        if channels[i] ~= "Print" and channels[i] ~= "Say" then
            hasPublicChannel = true
            break
        end
    end
    if hasPublicChannel then
        duration = math.max(duration, 10)
    else
        duration = math.max(duration, 1)
    end

    macro.countdown = duration
    macro.icon = "cooldown"

    self.cooldownTimers[id] = self:ScheduleRepeatingTimer(function()
        self:OnCooldownTick(id)
    end, 1)
end

--- Called every 1s by the repeating timer. Decrements countdown and handles expiry.
function Module:OnCooldownTick(id)
    local macro = self:GetMacro(id)

    -- Edge case: macro deleted during cooldown
    if not macro then
        if self.cooldownTimers[id] then
            self:CancelTimer(self.cooldownTimers[id])
            self.cooldownTimers[id] = nil
        end
        return
    end

    macro.countdown = macro.countdown - 1

    if macro.countdown <= 0 then
        macro.countdown = 0
        macro.icon = ""
        self:CancelTimer(self.cooldownTimers[id])
        self.cooldownTimers[id] = nil
        local cs = IBTools.colorString
        print(cs .. " [Macros] Cooldown complete: " .. macro.text)
    end
end

--- Returns true if the macro with the given id is currently on cooldown.
function Module:IsOnCooldown(id)
    return self.cooldownTimers[id] ~= nil
end

--- Returns the remaining cooldown seconds for the given macro, or 0.
function Module:GetCooldownRemaining(id)
    local macro = self:GetMacro(id)
    if not macro then return 0 end
    return macro.countdown
end

--- Cancels an active cooldown for the given macro and resets its state.
function Module:CancelCooldown(id)
    if self.cooldownTimers[id] then
        self:CancelTimer(self.cooldownTimers[id])
        self.cooldownTimers[id] = nil
    end
    local macro = self:GetMacro(id)
    if macro then
        macro.countdown = 0
        macro.icon = ""
    end
end

--- Cancels all active cooldown timers and resets all macro cooldown states.
function Module:CancelAllCooldowns()
    for id, handle in pairs(self.cooldownTimers) do
        self:CancelTimer(handle)
        local macro = self:GetMacro(id)
        if macro then
            macro.countdown = 0
            macro.icon = ""
        end
    end
    self.cooldownTimers = {}
end

------------------------------------------------------------------------
-- Macro Rotation (Story 1.6)
------------------------------------------------------------------------

--- Returns a new array containing only macros where enabled == true,
--- preserving DB array order. Never mutates the source array.
function Module:GetEnabledMacros()
    local macros = self:GetDB().global.macro
    local enabled = {}
    for i = 1, #macros do
        if macros[i].enabled then
            enabled[#enabled + 1] = macros[i]
        end
    end
    return enabled
end

--- Returns the macro that the keybind button should execute.
--- When rotation is disabled, delegates to GetMainMacro() (existing behavior).
--- When rotation is enabled, returns the macro at the current rotation index.
--- NOTE: Clamps rotationIndex to valid range as a side-effect (defensive write to AceDB).
function Module:GetCurrentMacro()
    local settings = self:GetDB().global.macroSettings
    if not settings.rotationEnabled then
        return self:GetMainMacro()
    end

    local enabledMacros = self:GetEnabledMacros()
    if #enabledMacros == 0 then
        return self:GetMainMacro()
    end

    -- Clamp rotationIndex to valid range
    local index = settings.rotationIndex
    index = math.max(index, 1)
    index = math.min(index, #enabledMacros)
    settings.rotationIndex = index

    return enabledMacros[index]
end

--- Advances the rotation index based on current mode (sequential or random).
--- Sequential: increments by 1, wrapping to 1 at end.
--- Random: picks a different index (guaranteed different when 2+ macros).
function Module:AdvanceRotation()
    local settings = self:GetDB().global.macroSettings
    local enabledMacros = self:GetEnabledMacros()

    if #enabledMacros <= 1 then
        return
    end

    -- Clamp before advancing to handle macros added/removed between calls
    settings.rotationIndex = math.max(1, math.min(settings.rotationIndex, #enabledMacros))

    if settings.rotationMode == "sequential" then
        settings.rotationIndex = settings.rotationIndex + 1
        if settings.rotationIndex > #enabledMacros then
            settings.rotationIndex = 1
        end
    elseif settings.rotationMode == "random" then
        local currentIndex = settings.rotationIndex
        local newIndex
        repeat
            newIndex = math.random(1, #enabledMacros)
        until newIndex ~= currentIndex
        settings.rotationIndex = newIndex
    end

    settings.lastRotationMacroId = enabledMacros[settings.rotationIndex].id
end

--- Enables or disables rotation and syncs the keybind button.
function Module:SetRotationEnabled(enabled)
    local settings = self:GetDB().global.macroSettings
    settings.rotationEnabled = enabled
    self:SyncKeybindButton()
end

--- Sets the rotation mode ("sequential" or "random") and resets the index.
--- Returns true on success, false if mode is invalid.
function Module:SetRotationMode(mode)
    if mode ~= "sequential" and mode ~= "random" then
        local cs = IBTools.colorString
        print(cs .. " [Macros] Invalid rotation mode: " .. tostring(mode) .. ". Use 'sequential' or 'random'.")
        return false
    end
    local settings = self:GetDB().global.macroSettings
    settings.rotationMode = mode
    settings.rotationIndex = 1
    self:SyncKeybindButton()
    return true
end

--- Returns rotation settings for UI consumption.
function Module:GetRotationSettings()
    local settings = self:GetDB().global.macroSettings
    return settings.rotationEnabled, settings.rotationMode, settings.rotationIndex
end

--- Resets rotation state to initial values and syncs the keybind button.
function Module:ResetRotation()
    local settings = self:GetDB().global.macroSettings
    settings.rotationIndex = 1
    settings.lastRotationMacroId = ""
    self:SyncKeybindButton()
end

------------------------------------------------------------------------
-- OnEnable Lifecycle
------------------------------------------------------------------------

function Module:OnEnable()
    local db = self:GetDB()
    local macros = db.global.macro

    -- Run legacy migration
    self:MigrateLegacyMacros()

    -- Migrate channels field (Story 1.7): backfill channels from channel
    local channelsMigrated = 0
    for i = 1, #macros do
        if macros[i].channels == nil or (type(macros[i].channels) == "table" and #macros[i].channels == 0) then
            macros[i].channels = { macros[i].channel or "Trade" }
            channelsMigrated = channelsMigrated + 1
        end
    end
    if channelsMigrated > 0 then
        print(IBTools.colorString .. " [Macros] Migrated " .. channelsMigrated .. " macro(s) to multi-channel format.")
    end

    -- Initialize cooldown timer tracking table (Story 1.5)
    self.cooldownTimers = {}

    -- Reset runtime-only fields (runtime state, reset on login)
    for i = 1, #macros do
        macros[i].countdown = 0
        macros[i].icon = ""
    end

    -- Recompile all macros (WoW API availability changes after login)
    self:RecompileAllMacros()

    -- Create keybind button and sync to current main macro
    self:CreateKeybindButton()
    self:SyncKeybindButton()

    -- Print load confirmation
    local cs = IBTools.colorString
    print(cs .. " [Macros] loaded — " .. #macros .. " macro(s) found.")
end

--- Cleans up all active cooldown timers on module disable (Story 1.5).
function Module:OnDisable()
    self:CancelAllCooldowns()
end
