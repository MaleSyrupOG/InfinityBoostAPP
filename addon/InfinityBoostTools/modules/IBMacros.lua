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
    return self:GetParent().db
end

------------------------------------------------------------------------
-- Sync Settings (IBMacrosDB)
------------------------------------------------------------------------

function Module:OnInitialize()
    -- Seed RNG once for UUID generation
    math.randomseed(time() * 1000 + (GetTime() * 1000) % 1000)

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
        id = string.format("%08x", math.random(0, 0xFFFFFFFF))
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
    return true, nil
end

------------------------------------------------------------------------
-- CRUD API
------------------------------------------------------------------------

--- Adds a new macro from the provided data table.
--- Returns the new macro entry.
function Module:AddMacro(data)
    local entry = self:NewMacroEntry(data)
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
            local needsRecompile = fields.macrotext ~= nil or fields.localvars ~= nil or fields.channel ~= nil
            for k, v in pairs(fields) do
                if k ~= "id" then
                    if type(v) == "table" then
                        macros[i][k] = DeepCopy(v)
                    else
                        macros[i][k] = v
                    end
                end
            end
            if needsRecompile then
                self:RecompileMacro(id)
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
            table.remove(macros, i)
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
        local cs = self:GetParent().colorString
        print(cs .. " [Macros] Migrated " .. migrated .. " legacy macro(s) to new format.")
    end

    return migrated
end

------------------------------------------------------------------------
-- Variable Interpolation Engine
------------------------------------------------------------------------

--- Maps a channel name to the corresponding SendChatMessage() Lua statement.
--- Uses GetChannelName() for dynamic channel number lookup (indices vary by realm).
function Module:GetSendCommand(channel)
    if channel == "Say" then
        return 'SendChatMessage(__msg, "SAY")'
    elseif channel == "Print" then
        return "print(__msg)"
    else
        -- Named public channel: "Trade", "Service", "General", etc.
        local lookupName = channel
        if channel == "Service" then lookupName = "Services" end
        return 'SendChatMessage(__msg, "CHANNEL", nil, GetChannelName("' .. lookupName .. '"))'
    end
end

--- Compiles macrotext with localvars into an executable /run script.
--- Handles variable interpolation (..name..), function interpolation (..func()..)
--- and user-typed concatenation cleanup ("..var.." → ..var..).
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

--- Validates localvars syntax using loadstring (parse-only, no execution).
--- Returns isValid (boolean), errorMsg (string or nil).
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

    macro.macro = self:CompileMacro(macro.localvars, macro.macrotext, macro.channel)
    macro.text = self:GeneratePreviewText(macro.macrotext)
    macro.charactercount = #macro.macro

    local isValid, errorMsg = self:ValidateCompilation(macro.localvars)
    macro.syntaxError = errorMsg

    return macro
end

--- Recompiles all macros. Called on login when WoW API availability changes.
function Module:RecompileAllMacros()
    local macros = self:GetDB().global.macro
    for i = 1, #macros do
        self:RecompileMacro(macros[i].id)
    end
end

------------------------------------------------------------------------
-- OnEnable Lifecycle
------------------------------------------------------------------------

function Module:OnEnable()
    local db = self:GetDB()
    local macros = db.global.macro

    -- Run legacy migration
    self:MigrateLegacyMacros()

    -- Reset runtime-only fields (countdown is visual timer state, not persisted)
    for i = 1, #macros do
        macros[i].countdown = 0
    end

    -- Recompile all macros (WoW API availability changes after login)
    self:RecompileAllMacros()

    -- Print load confirmation
    local cs = self:GetParent().colorString
    print(cs .. " [Macros] loaded — " .. #macros .. " macro(s) found.")
end
