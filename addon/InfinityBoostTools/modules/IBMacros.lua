-- IBMacros - Advertising macro management
-- Data model, persistence, CRUD API, variable interpolation engine, and schema validation.
local IBTools = LibStub("AceAddon-3.0"):GetAddon("InfinityBoostTools")
local Module = IBTools:NewModule("IBMacros", "AceEvent-3.0", "AceHook-3.0", "AceConsole-3.0", "AceTimer-3.0")

------------------------------------------------------------------------
-- Constants
------------------------------------------------------------------------

-- WoW SendChatMessage() enforces a hard 255-character limit on all channels.
-- Messages exceeding this are split into multiple sends automatically.
local CHAT_MSG_MAX = 255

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
    source = "manual",
}

------------------------------------------------------------------------
-- Base64 Codec (RFC 4648)
------------------------------------------------------------------------

local B64_CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
local B64_DECODE = {}
for i = 1, 64 do B64_DECODE[B64_CHARS:sub(i, i)] = i - 1 end

function Module:Base64Decode(data)
    data = data:gsub("[^%w%+%/%=]", "")
    local out = {}
    for i = 1, #data, 4 do
        local a = B64_DECODE[data:sub(i, i)] or 0
        local b = B64_DECODE[data:sub(i + 1, i + 1)] or 0
        local c = B64_DECODE[data:sub(i + 2, i + 2)] or 0
        local d = B64_DECODE[data:sub(i + 3, i + 3)] or 0
        local n = a * 262144 + b * 4096 + c * 64 + d
        out[#out + 1] = string.char(math.floor(n / 65536) % 256)
        if data:sub(i + 2, i + 2) ~= "=" then
            out[#out + 1] = string.char(math.floor(n / 256) % 256)
        end
        if data:sub(i + 3, i + 3) ~= "=" then
            out[#out + 1] = string.char(n % 256)
        end
    end
    return table.concat(out)
end

function Module:Base64Encode(data)
    local out = {}
    for i = 1, #data, 3 do
        local a = data:byte(i)
        local b = data:byte(i + 1) or 0
        local c = data:byte(i + 2) or 0
        local n = a * 65536 + b * 256 + c
        out[#out + 1] = B64_CHARS:sub(math.floor(n / 262144) % 64 + 1, math.floor(n / 262144) % 64 + 1)
        out[#out + 1] = B64_CHARS:sub(math.floor(n / 4096) % 64 + 1, math.floor(n / 4096) % 64 + 1)
        if i + 1 <= #data then
            out[#out + 1] = B64_CHARS:sub(math.floor(n / 64) % 64 + 1, math.floor(n / 64) % 64 + 1)
        else
            out[#out + 1] = "="
        end
        if i + 2 <= #data then
            out[#out + 1] = B64_CHARS:sub(n % 64 + 1, n % 64 + 1)
        else
            out[#out + 1] = "="
        end
    end
    return table.concat(out)
end

------------------------------------------------------------------------
-- JSON Codec (minimal recursive-descent parser)
------------------------------------------------------------------------

local function _jsonSkipWhitespace(s, pos)
    return s:match("^%s*()", pos)
end

local function _jsonParseString(s, pos)
    if s:sub(pos, pos) ~= '"' then return nil, pos end
    local out = {}
    local i = pos + 1
    while i <= #s do
        local ch = s:sub(i, i)
        if ch == '"' then
            return table.concat(out), i + 1
        elseif ch == "\\" then
            i = i + 1
            local esc = s:sub(i, i)
            if esc == '"' or esc == "\\" or esc == "/" then out[#out + 1] = esc
            elseif esc == "n" then out[#out + 1] = "\n"
            elseif esc == "r" then out[#out + 1] = "\r"
            elseif esc == "t" then out[#out + 1] = "\t"
            else out[#out + 1] = esc end
        else
            out[#out + 1] = ch
        end
        i = i + 1
    end
    return nil, pos
end

local _jsonParseValue -- forward declaration

local function _jsonParseArray(s, pos, depth)
    if s:sub(pos, pos) ~= "[" then return nil, pos end
    pos = _jsonSkipWhitespace(s, pos + 1)
    local arr = {}
    if s:sub(pos, pos) == "]" then return arr, pos + 1 end
    while true do
        local val
        val, pos = _jsonParseValue(s, pos, depth)
        arr[#arr + 1] = val
        pos = _jsonSkipWhitespace(s, pos)
        if s:sub(pos, pos) == "]" then return arr, pos + 1 end
        if s:sub(pos, pos) ~= "," then return arr, pos end
        pos = _jsonSkipWhitespace(s, pos + 1)
    end
end

local function _jsonParseObject(s, pos, depth)
    if s:sub(pos, pos) ~= "{" then return nil, pos end
    pos = _jsonSkipWhitespace(s, pos + 1)
    local obj = {}
    if s:sub(pos, pos) == "}" then return obj, pos + 1 end
    while true do
        local key
        key, pos = _jsonParseString(s, pos)
        if not key then return obj, pos end
        pos = _jsonSkipWhitespace(s, pos)
        if s:sub(pos, pos) ~= ":" then return obj, pos end
        pos = _jsonSkipWhitespace(s, pos + 1)
        local val
        val, pos = _jsonParseValue(s, pos, depth)
        obj[key] = val
        pos = _jsonSkipWhitespace(s, pos)
        if s:sub(pos, pos) == "}" then return obj, pos + 1 end
        if s:sub(pos, pos) ~= "," then return obj, pos end
        pos = _jsonSkipWhitespace(s, pos + 1)
    end
end

local _JSON_MAX_DEPTH = 20

function _jsonParseValue(s, pos, depth)
    depth = (depth or 0) + 1
    if depth > _JSON_MAX_DEPTH then return nil, pos end
    pos = _jsonSkipWhitespace(s, pos)
    local ch = s:sub(pos, pos)
    if ch == '"' then return _jsonParseString(s, pos)
    elseif ch == '{' then return _jsonParseObject(s, pos, depth)
    elseif ch == '[' then return _jsonParseArray(s, pos, depth)
    elseif s:sub(pos, pos + 3) == "true" then return true, pos + 4
    elseif s:sub(pos, pos + 4) == "false" then return false, pos + 5
    elseif s:sub(pos, pos + 3) == "null" then return nil, pos + 4
    else
        local numStr = s:match("^-?%d+%.?%d*[eE]?[%+%-]?%d*", pos)
        if numStr then return tonumber(numStr), pos + #numStr end
        return nil, pos
    end
end

function Module:JsonDecode(s)
    if not s or s == "" then return nil end
    local val, _ = _jsonParseValue(s, 1)
    return val
end

local function _jsonEncodeValue(val)
    local t = type(val)
    if val == nil then return "null"
    elseif t == "boolean" then return val and "true" or "false"
    elseif t == "number" then return tostring(val)
    elseif t == "string" then
        local escaped = val:gsub("\\", "\\\\"):gsub('"', '\\"'):gsub("\n", "\\n"):gsub("\r", "\\r"):gsub("\t", "\\t")
        return '"' .. escaped .. '"'
    elseif t == "table" then
        -- Detect array vs object: if table has sequential integer keys starting at 1
        if #val > 0 or next(val) == nil then
            local parts = {}
            for i = 1, #val do
                parts[i] = _jsonEncodeValue(val[i])
            end
            return "[" .. table.concat(parts, ",") .. "]"
        else
            local parts = {}
            for k, v in pairs(val) do
                parts[#parts + 1] = '"' .. tostring(k) .. '":' .. _jsonEncodeValue(v)
            end
            return "{" .. table.concat(parts, ",") .. "}"
        end
    end
    return "null"
end

function Module:JsonEncode(tbl)
    return _jsonEncodeValue(tbl)
end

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
        localvars = "local item = select(2, C_Item.GetItemInfo({ID}))",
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
        localvars = 'local disc = "discord.gg/sNNhdhGRXB"',
        placeholder = "..disc..",
    },
}

------------------------------------------------------------------------
-- Macro Templates Catalog (Story 8.1)
------------------------------------------------------------------------

local MACRO_TEMPLATES = {
    ------------------------------------------------------------------------
    -- M+ Dungeons
    ------------------------------------------------------------------------
    {
        category = "M+ Dungeons",
        name = "Mythic +0 Packages",
        localvars = "",
        macrotext = "WTS Mythic +0 Runs! 1x: 250k | 4x Saved: 600k | 8x Saved: 1.2m. Unsaved teams also available (4x: 900k | 8x: 1.7m). Whisper for details & fast start!",
    },
    {
        category = "M+ Dungeons",
        name = "Normal Dungeons Spam",
        localvars = "",
        macrotext = "WTS Normal Dungeon runs! 1x: 150k | 4x: 450k | 8x: 750k. Fast clears for quick gear. Whisper me to join the group!",
    },
    {
        category = "M+ Dungeons",
        name = "Heroic Dungeons Spam",
        localvars = "",
        macrotext = "WTS Heroic Dungeon spam! 1x: 300k | 4x: 800k | 8x: 1.4m. Get your pre-raid gear easily. Whisper for availability!",
    },
    {
        category = "M+ Dungeons",
        name = "Normals & Heroics Combined",
        localvars = "",
        macrotext = "WTS Dungeon Boosts! Normal (1x: 150k | 4x: 450k) // Heroic (1x: 300k | 4x: 800k). Fast and smooth clears. Whisper me!",
    },

    ------------------------------------------------------------------------
    -- Leveling
    ------------------------------------------------------------------------
    {
        category = "Leveling",
        name = "AFK Mob Farming (10-80 & 70-80)",
        localvars = "",
        macrotext = "WTS AFK Leveling (Mob Farming)! 10-80 for 450k | 70-80 for 250k. Very fast, safe, and completely AFK. Whisper me to reserve your spot!",
    },
    {
        category = "Leveling",
        name = "80-90 Dungeon Leveling",
        localvars = "",
        macrotext = "WTS 80-90 Dungeon Leveling! Only 1.3m for the full boost. Extremely fast XP with our geared group. Whisper for info.",
    },
    {
        category = "Leveling",
        name = "All Leveling Services",
        localvars = "",
        macrotext = "WTS Leveling! 10-80 AFK Mob Farm: 450k | 70-80 AFK Mob Farm: 250k | 80-90 Dungeon Leveling: 1.3m. Fast & reliable. Whisper me!",
    },

    ------------------------------------------------------------------------
    -- Delves
    ------------------------------------------------------------------------
    {
        category = "Delves",
        name = "Delves Tiers 1-7",
        localvars = "",
        macrotext = "WTS Delves Runs! Tier 1-3: 175k | Tier 4-5: 200k | Tier 6-7: 325k. Quick clears, max rewards! Whisper me to start.",
    },
    {
        category = "Delves",
        name = "Delves (EU Prices)",
        localvars = "",
        macrotext = "WTS Delves Runs! Tier 1-3: 150k | Tier 4-5: 175k | Tier 6-7: 300k. Get your vault slots filled fast. Whisper to book!",
    },
}

--- Returns the categorized template catalog.
function Module:GetMacroTemplates()
    return MACRO_TEMPLATES
end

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
    self:PutItemLinksRight(entry) -- it can come from somebody who has not updated
    local macros = self:GetDB().global.macro
    macros[#macros + 1] = entry
    if entry.macrotext and entry.macrotext ~= "" then
        self:RecompileMacro(entry.id)
    end
    if self.macroWindow and self.macroWindow:IsShown() then
        self:RefreshMacroTable()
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
            if self.macroWindow and self.macroWindow:IsShown() then
                self:RefreshMacroTable()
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
            if self.macroWindow and self.macroWindow:IsShown() then
                self:RefreshMacroTable()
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
    if self.macroWindow and self.macroWindow:IsShown() then
        self:RefreshMacroTable()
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
        local cs = IBTools.colorString
        print(cs .. " [Macros] Migrated " .. migrated .. " legacy macro(s) to new format.")
    end

    return migrated
end

--- The game took GetItemInfo away in 12.1.5, and a macro that somebody saved before calls it in its text: it is C_Item.GetItemInfo.
local function PutCallsRight(text)
    return (text:gsub("([%w_%.:]*)GetItemInfo(%s*%()", function(before, call)
        before = before:gsub("%f[%w_]_G%.$", "")
        -- After any other name, a dot or a colon it is something else
        if before == "" or before:sub(-2) == ".." then return before .. "C_Item.GetItemInfo" .. call end
    end))
end

--- Only the calls: its variables, and what goes between two dots in what it says. A macro that keeps the old function under another name
--- first is not put right.
function Module:PutItemLinksRight(macro)
    local vars = macro.localvars or ""
    -- Somebody gave it a function of that name: it works, and with the new name in its place it would not, or would take the one of the game
    if vars:find("function%s+GetItemInfo%s*%(") or vars:find("function%s+_G%.GetItemInfo%s*%(")
        or vars:find("%f[%w_]GetItemInfo%s*=%s*function") then return end
    if macro.localvars then macro.localvars = PutCallsRight(macro.localvars) end
    if macro.macrotext then
        macro.macrotext = macro.macrotext:gsub("%.%.(%b())%.%.", function(call) return ".." .. PutCallsRight(call) .. ".." end)
    end
end

------------------------------------------------------------------------
-- Variable Interpolation Engine
------------------------------------------------------------------------

--- Maps a single channel name to a SendChatMessage() Lua statement.
--- Building block for single and multi-channel send scripts (Story 1.7).
function Module:BuildSendLine(channel)
    if channel == "Say" then
        return 'SendChatMessage(m,"SAY")'
    elseif channel == "Print" then
        return "print(m)"
    else
        -- Named public channel: "Trade", "Service", "General", etc.
        local lookupName = channel
        if channel == "Service" then lookupName = "Services" end
        -- Sanitize to prevent broken Lua if channel name contains quotes
        lookupName = lookupName:gsub('"', '')
        return 'SendChatMessage(m,"CHANNEL",nil,GetChannelName("' .. lookupName .. '"))'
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
    return table.concat(lines, " ; ")
end

--- Backward-compatible wrapper: maps a single channel name to a send statement.
function Module:GetSendCommand(channel)
    return self:BuildSendLine(channel)
end

--- Interpolates macrotext: cleans concat artifacts, escapes for string embedding,
--- and converts ..name.. / ..func().. patterns into Lua concatenation.
--- Returns the escaped string ready for embedding in a quoted Lua expression.
--- Shared by CompileMacro and DryRunPreview to avoid duplication.
function Module:InterpolateMacroText(macrotext)
    local escaped = macrotext:gsub("\r\n", "\n")
    -- Clean user-typed concat artifacts ("..var.." → ..var..)
    escaped = escaped:gsub('"%s*%.%.', '..'):gsub('%.%.%s*"', '..')
    escaped = escaped:gsub("'%s*%.%.", '..'):gsub("%.%.%s*'", '..')
    -- Escape for string embedding
    escaped = escaped:gsub("\\", "\\\\"):gsub('"', '\\"')
    -- Interpolate: ..func().. → '" .. func() .. "'
    escaped = escaped:gsub("%.%.(%b())%.%.", '" .. %1 .. "')
    -- Interpolate: ..name.. → '" .. name .. "'
    escaped = escaped:gsub("%.%.([_%a][_%w]*)%.%.", '" .. %1 .. "')
    return escaped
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
    -- Use " ; " as separator so compiled length matches actual /run macro length.
    -- WoW macros treat newlines as separate commands; only the first line gets /run.
    local sep = " ; "
    local parts = {}
    -- Only include localvars if non-empty
    if localvars and localvars ~= "" then
        parts[#parts + 1] = localvars
    end
    if not macrotext or macrotext == "" then
        parts[#parts + 1] = 'local m=""'
    else
        local escaped = self:InterpolateMacroText(macrotext)
        parts[#parts + 1] = 'local m="' .. escaped .. '"'
    end
    parts[#parts + 1] = self:GetMultiChannelScript(channels)
    return table.concat(parts, sep)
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

------------------------------------------------------------------------
-- Real-Time Preview Engine (Story 1.8)
------------------------------------------------------------------------

--- Returns a color classification for a compiled macro character count.
--- "green" for count < 200, "yellow" for 200-250, "red" for > 250.
--- Threshold aligns with SyncKeybindButton's > 250 disable check.
--- The count refers to the compiled macro length (#macro.macro), not raw macrotext.
function Module:ClassifyCharCount(count)
    if not count or count <= 0 then
        return "green"
    end
    if count < 200 then
        return "green"
    elseif count <= CHAT_MSG_MAX then
        return "yellow"
    else
        return "red"
    end
end

--- Safely evaluates localvars + macrotext interpolation and returns the resolved message.
--- Returns previewText (string), errorMsg (nil) on success.
--- Returns nil, errorMsg (string) on syntax or runtime error.
--- DOES NOT call SendChatMessage — captures the resolved message via a temporary global.
function Module:DryRunPreview(localvars, macrotext)
    if (not macrotext or macrotext == "") and (not localvars or localvars == "") then
        return "", nil
    end

    -- Build evaluation script WITHOUT SendChatMessage
    -- Reuse CompileMacro's interpolation logic but replace send with capture
    local msgExpr
    if not macrotext or macrotext == "" then
        msgExpr = '""'
    else
        local escaped = self:InterpolateMacroText(macrotext)
        msgExpr = '"' .. escaped .. '"'
    end

    local script = table.concat({
        localvars or "",
        "local __msg = " .. msgExpr,
        "if type(__msg) ~= 'string' then __msg = tostring(__msg or '') end",
        "__IBPREVIEW_RESULT = __msg",
    }, "\n")

    -- Syntax check via loadstring
    local fn, syntaxErr = loadstring(script)
    if not fn then
        return nil, syntaxErr
    end

    -- Runtime execution with pcall
    _G.__IBPREVIEW_RESULT = nil
    local ok, runtimeErr = pcall(fn)
    if not ok then
        _G.__IBPREVIEW_RESULT = nil
        return nil, runtimeErr
    end

    local result = _G.__IBPREVIEW_RESULT or ""
    _G.__IBPREVIEW_RESULT = nil
    return result, nil
end

--- Builds a complete preview result table for UI consumption.
--- Returns { previewText, errorMsg, charCount, charClass }.
--- charCount is now the length of the actual evaluated message text, removing the 76+ char code overhead.
function Module:BuildPreviewResult(localvars, macrotext, channels)
    local previewText, errorMsg = self:DryRunPreview(localvars, macrotext)

    -- Character count is now the actual length of the message
    local charCount = previewText and #previewText or 0
    local charClass = self:ClassifyCharCount(charCount)

    return {
        previewText = previewText,
        errorMsg = errorMsg,
        charCount = charCount,
        charClass = charClass,
    }
end

--- Schedules a debounced preview update. Cancels any pending preview timer
--- before scheduling a new one with a 0.3s delay. Uses AceTimer for lifecycle.
--- callback receives a single result table from BuildPreviewResult.
function Module:ScheduleDebouncedPreview(localvars, macrotext, channels, callback)
    -- Cancel pending timer if exists
    if self.previewDebounceTimer then
        self:CancelTimer(self.previewDebounceTimer)
        self.previewDebounceTimer = nil
    end

    self.previewDebounceTimer = self:ScheduleTimer(function()
        self.previewDebounceTimer = nil
        local result = self:BuildPreviewResult(localvars, macrotext, channels)
        if callback then
            callback(result)
        end
    end, 0.3)
end

--- Cancels any pending debounced preview timer. Call on editor window close.
function Module:CancelDebouncedPreview()
    if self.previewDebounceTimer then
        self:CancelTimer(self.previewDebounceTimer)
        self.previewDebounceTimer = nil
    end
end

--- Recompiles a single macro by ID: updates text, charactercount, syntaxError.
--- Returns the updated macro entry, or nil if not found.
function Module:RecompileMacro(id)
    local macro = self:GetMacro(id)
    if not macro then return nil end

    -- Evaluate the message to get the actual send length
    local previewText, evalErr = self:DryRunPreview(macro.localvars, macro.macrotext)

    macro.text = self:GeneratePreviewText(macro.macrotext)
    -- Character count is now the actual message length
    macro.charactercount = previewText and #previewText or 0

    local isValid, errorMsg = self:ValidateCompilation(macro.localvars)
    macro.syntaxError = errorMsg or evalErr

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

    button:RegisterForClicks("AnyDown")
    button:Show()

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

    -- Use the keybind button with native chat commands (/s, /2 etc).
    -- Message is evaluated at sync time to resolve achievement links, then
    -- hyperlink escape codes are stripped (WoW rejects them from any addon/macro
    -- path for chat messages). Achievement names remain as plain [bracketed text].
    -- If over 255 chars, the message is split across multiple /s or /2 lines
    -- at word boundaries — each sends as a separate chat message.
    local channels = macro.channels or { macro.channel or "Trade" }

    -- Evaluate localvars + macrotext to build the resolved message
    local msg, evalErr = self:DryRunPreview(macro.localvars, macro.macrotext)
    if evalErr or not msg or msg == "" then
        self.keybindButton:SetAttribute("type", nil)
        self.keybindDisabledReason = "Macro evaluation error: " .. tostring(evalErr)
        return
    end

    -- Strip ALL pipe escape codes — WoW rejects any | followed by a letter/digit
    -- in chat messages from addon code. This handles hyperlinks, colors, and any
    -- stray | characters in the user's message text.
    -- |cffffff00|Hachievement:...|h[Name]|h|r → [Name]
    -- Also: "text|0-80" → "text0-80" (stray pipes)
    local cleanMsg = msg
    -- Remove color codes: |cXXXXXXXX
    cleanMsg = cleanMsg:gsub("|c%x%x%x%x%x%x%x%x", "")
    -- Remove hyperlink payloads: |H...|h (greedy within single link)
    cleanMsg = cleanMsg:gsub("|H.-|h", "")
    -- Remove remaining |h and |r
    cleanMsg = cleanMsg:gsub("|h", "")
    cleanMsg = cleanMsg:gsub("|r", "")
    -- Remove any remaining pipe followed by letter/digit (WoW treats these as escape codes)
    cleanMsg = cleanMsg:gsub("|", "")

    -- Split message into 255-char parts at word boundaries
    local msgParts = {}
    if #cleanMsg <= CHAT_MSG_MAX then
        msgParts[1] = cleanMsg
    else
        local remaining = cleanMsg
        while #remaining > 0 do
            if #remaining <= CHAT_MSG_MAX then
                msgParts[#msgParts + 1] = remaining
                break
            end
            local splitAt = CHAT_MSG_MAX
            local spacePos = remaining:sub(1, splitAt):match(".*() ")
            if spacePos and spacePos > 100 then
                splitAt = spacePos
            end
            msgParts[#msgParts + 1] = remaining:sub(1, splitAt)
            remaining = remaining:sub(splitAt + 1)
        end
    end

    -- Build native chat command lines: for each channel, add all message parts
    local macroLines = {}
    for _, channel in ipairs(channels) do
        local prefix
        if channel == "Say" then
            prefix = "/s "
        elseif channel == "Yell" then
            prefix = "/y "
        elseif channel == "Party" then
            prefix = "/p "
        elseif channel == "Raid" then
            prefix = "/rw "
        elseif channel == "Guild" then
            prefix = "/g "
        elseif channel == "Print" then
            prefix = nil  -- handled separately
        else
            local lookupName = channel
            if channel == "Service" then lookupName = "Services" end
            local chanId = GetChannelName(lookupName)
            if chanId and chanId > 0 then
                prefix = "/" .. chanId .. " "
            end
        end

        if prefix then
            for _, part in ipairs(msgParts) do
                macroLines[#macroLines + 1] = prefix .. part
            end
        elseif channel == "Print" then
            macroLines[#macroLines + 1] = '/run print("' .. cleanMsg:sub(1, 200):gsub('"', '\\"') .. '")'
        end
    end

    local fullMacrotext = table.concat(macroLines, "\n")

    self.keybindButton:SetAttribute("type", "macro")
    self.keybindButton:SetAttribute("macrotext", fullMacrotext)
    self.keybindDisabledReason = nil
end

--- Called after the keybind button is clicked. Prints confirmation, updates stats,
--- and starts the visual cooldown timer.
--- Checks if the daily counter needs to be reset (midnight crossover).
function Module:CheckDailyReset()
    -- Daily reset is now handled by IBTools:RecordDailyStats() in core (Story 8.3).
    -- This function is kept for backward compatibility but delegates to core.
    IBTools:RecordDailyStats()
end

function Module:OnKeybindPostClick()
    if self.keybindDisabledReason then return end

    local macro = self:GetCurrentMacro()
    if not macro then return end

    if self:IsOnCooldown(macro.id) then
        local remaining = self:GetCooldownRemaining(macro.id)
        print(IBTools.colorString .. " [Macros] Macro is on cooldown (" .. remaining .. "s remaining).")
        return
    end

    -- Message was sent by the SecureActionButton's macro engine (type="macro").
    -- We just handle post-send: stats, cooldown, confirmation.
    local msg = self:GeneratePreviewText(macro.macrotext) or macro.macrotext

    -- Daily reset check before incrementing (Story 1.13)
    self:CheckDailyReset()

    local cs = IBTools.colorString
    print(cs .. " [Macros] Macro sent: " .. macro.text)

    -- Per-macro stats
    macro.useCount = macro.useCount + 1
    macro.lastUsedAt = time()

    -- Per-character stats
    local stats = self:GetDB().char.stats
    local now = time()
    stats.macrosSentToday = stats.macrosSentToday + 1
    stats.macrosSentTotal = stats.macrosSentTotal + 1
    stats.lastSendTimestamp = now

    -- Send history (Story 1.13) — store last 100 entries
    local history = stats.sendHistory
    if not history then
        stats.sendHistory = {}
        history = stats.sendHistory
    end
    -- Store all channels for multi-channel macros
    local chStr = macro.channels and table.concat(macro.channels, "+") or "Trade"
    history[#history + 1] = {
        timestamp = now,
        macroText = (macro.text or ""):sub(1, 80),
        channel = chStr,
        charCount = macro.charactercount or 0,
    }
    if #history > 100 then
        table.remove(history, 1)
    end

    -- Start visual cooldown timer (Story 1.5)
    self:StartCooldown(macro.id)

    -- Advance macro rotation for next send (Story 1.6)
    local settings = self:GetDB().global.macroSettings
    if settings.rotationEnabled then
        self:AdvanceRotation()
        self:SyncKeybindButton()
    end

    -- Refresh window for stats update (Story 1.9)
    if self.macroWindow and self.macroWindow:IsShown() then
        self:RefreshMacroTable()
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

    if self.macroWindow and self.macroWindow:IsShown() then
        self:RefreshMacroTable()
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
-- Macro Templates UI (Story 8.1)
------------------------------------------------------------------------

--- Opens the Template Selection Window.
function Module:OpenTemplatesWindow()
    if self.templateWindow and self.templateWindow:IsShown() then
        self.templateWindow:Hide()
        return
    end

    if not self.templateWindow then
        self:DrawTemplateWindow()
    end

    self:RefreshTemplateCategories()
    self.templateWindow:Show()
end

--- Builds the Template Selection Window UI.
function Module:DrawTemplateWindow()
    local StdUi = LibStub("StdUi")
    
    local window = StdUi:Window(UIParent, 600, 400, "Macro Templates")
    window:SetFrameStrata("DIALOG")
    window:SetFrameLevel(IBTools:GetNextFrameLevel())
    IBTools:RegisterWindow(window, nil)
    window:SetClampedToScreen(true)
    window:SetPoint("CENTER", UIParent, "CENTER", 0, 0)
    
    -- Register for ESC-close
    _G["IBMacroTemplatesWindow"] = window
    tinsert(UISpecialFrames, "IBMacroTemplatesWindow")
    
    -- Category list (Left side)
    local catLabel = StdUi:Label(window, "Categories", nil, nil, 150, 14)
    catLabel:SetPoint("TOPLEFT", window, "TOPLEFT", 15, -35)
    
    local catScrollFrame = StdUi:ScrollFrame(window, 150, 300)
    catScrollFrame:SetPoint("TOPLEFT", catLabel, "BOTTOMLEFT", 0, -5)

    local catContainer = CreateFrame("Frame", nil, catScrollFrame.scrollChild)
    catContainer:SetPoint("TOPLEFT", catScrollFrame.scrollChild, "TOPLEFT", 0, 0)
    catContainer:SetPoint("TOPRIGHT", catScrollFrame.scrollChild, "TOPRIGHT", 0, 0)
    catContainer:SetSize(150, 10)
    self.templateCatContainer = catContainer

    -- Templates list (Right side)
    local tplLabel = StdUi:Label(window, "Templates", nil, nil, 200, 14)
    tplLabel:SetPoint("TOPLEFT", catScrollFrame, "TOPRIGHT", 15, 19)

    local tplScrollFrame = StdUi:ScrollFrame(window, 400, 150)
    tplScrollFrame:SetPoint("TOPLEFT", tplLabel, "BOTTOMLEFT", 0, -5)

    local tplContainer = CreateFrame("Frame", nil, tplScrollFrame.scrollChild)
    tplContainer:SetPoint("TOPLEFT", tplScrollFrame.scrollChild, "TOPLEFT", 0, 0)
    tplContainer:SetPoint("TOPRIGHT", tplScrollFrame.scrollChild, "TOPRIGHT", 0, 0)
    tplContainer:SetSize(400, 10)
    self.templateListContainer = tplContainer    
    -- Preview area
    local prevLabel = StdUi:Label(window, "Preview:", nil, nil, 400, 14)
    prevLabel:SetPoint("TOPLEFT", tplScrollFrame, "BOTTOMLEFT", 0, -10)
    
    local prevBox = StdUi:MultiLineBox(window, 400, 90)
    prevBox:SetPoint("TOPLEFT", prevLabel, "BOTTOMLEFT", 0, -5)
    prevBox:SetText("")
    prevBox.editBox:SetScript("OnTextChanged", nil) -- Disable editing
    -- Allow mouse for scrolling but prevent editing focus
    prevBox.editBox:HookScript("OnEditFocusGained", function(self)
        self:ClearFocus()
    end)
    self.templatePreviewBox = prevBox
    
    -- Use button
    local useBtn = StdUi:Button(window, 120, 25, "Use Template")
    useBtn:SetPoint("BOTTOMRIGHT", window, "BOTTOMRIGHT", -15, 15)
    useBtn:Disable()
    useBtn:SetScript("OnClick", function()
        if self.selectedTemplate then
            self:UseTemplate(self.selectedTemplate)
        end
    end)
    self.templateUseBtn = useBtn
    
    -- Cancel button
    local cancelBtn = StdUi:Button(window, 80, 25, "Cancel")
    cancelBtn:SetPoint("BOTTOMLEFT", window, "BOTTOMLEFT", 15, 15)
    cancelBtn:SetScript("OnClick", function()
        window:Hide()
    end)
    
    self.templateWindow = window
end

--- Refreshes the category list in the template window.
function Module:RefreshTemplateCategories()
    local StdUi = LibStub("StdUi")
    local container = self.templateCatContainer
    if not container then return end
    
    -- Initialize button pool if missing
    self.categoryButtons = self.categoryButtons or {}
    
    -- Hide all existing buttons
    for _, btn in ipairs(self.categoryButtons) do
        btn:Hide()
    end
    
    local templates = self:GetMacroTemplates()
    local categories = {}
    local seen = {}
    
    for _, tpl in ipairs(templates) do
        if not seen[tpl.category] then
            seen[tpl.category] = true
            categories[#categories + 1] = tpl.category
        end
    end
    
    table.sort(categories)
    
    local yPos = 0
    for i, cat in ipairs(categories) do
        local btn = self.categoryButtons[i]
        if not btn then
            btn = StdUi:Button(container, 140, 22, "")
            self.categoryButtons[i] = btn
        end
        
        btn:SetText(cat)
        btn:SetPoint("TOPLEFT", container, "TOPLEFT", 5, -yPos)
        btn:SetScript("OnClick", function()
            self:SelectTemplateCategory(cat)
        end)
        btn:Show()
        yPos = yPos + 25
    end
    
    container:SetHeight(yPos)
    
    -- Select first category by default
    if #categories > 0 then
        self:SelectTemplateCategory(categories[1])
    else
        self:SelectTemplateCategory(nil)
    end
end

--- Selects a category and refreshes the template list.
function Module:SelectTemplateCategory(category)
    self.selectedTemplateCategory = category
    self.selectedTemplate = nil
    self.templateUseBtn:Disable()
    self.templatePreviewBox.editBox:SetText("")
    
    local StdUi = LibStub("StdUi")
    local container = self.templateListContainer
    if not container then return end
    
    -- Initialize button pool if missing
    self.templateButtons = self.templateButtons or {}
    
    -- Hide all existing buttons
    for _, btn in ipairs(self.templateButtons) do
        btn:Hide()
    end
    
    if not category then return end
    
    local templates = self:GetMacroTemplates()
    local yPos = 0
    local btnIndex = 1
    
    for _, tpl in ipairs(templates) do
        if tpl.category == category then
            local btn = self.templateButtons[btnIndex]
            if not btn then
                btn = StdUi:Button(container, 380, 22, "")
                self.templateButtons[btnIndex] = btn
            end
            
            btn:SetText(tpl.name)
            btn:SetPoint("TOPLEFT", container, "TOPLEFT", 5, -yPos)
            btn:SetScript("OnClick", function()
                self:SelectTemplate(tpl)
            end)
            btn:Show()
            
            yPos = yPos + 25
            btnIndex = btnIndex + 1
        end
    end
    
    container:SetHeight(yPos)
end

--- Selects a template and updates the preview.
function Module:SelectTemplate(template)
    self.selectedTemplate = template
    
    if template then
        self.templateUseBtn:Enable()
        
        -- Generate a preview combining localvars and macrotext for display
        local previewText = ""
        if template.localvars and template.localvars ~= "" then
            previewText = previewText .. "-- Variables --\n" .. template.localvars .. "\n\n"
        end
        previewText = previewText .. "-- Macro Text --\n" .. template.macrotext
        
        self.templatePreviewBox.editBox:SetText(previewText)
    else
        self.templateUseBtn:Disable()
        self.templatePreviewBox.editBox:SetText("")
    end
end

--- Uses a template to create a new macro and opens it in the editor.
function Module:UseTemplate(template)
    if not template then return end
    
    local settings = self:GetDB().global.macroSettings or {}
    
    local macroData = {
        macrotext = template.macrotext,
        localvars = template.localvars,
        channels = settings.defaultChannels or { "Trade" }, -- Default to Trade if not set
        defaultCD = settings.defaultCD or 60,
    }
    
    local newMacro = self:AddMacro(macroData)
    
    self.templateWindow:Hide()
    self:OpenMacroEditor(newMacro.id)
end

------------------------------------------------------------------------
-- Main Macro Window (Story 1.9)
------------------------------------------------------------------------

local COLORS = {
    green  = { r = 0.0, g = 1.0, b = 0.0, a = 1.0 },
    yellow = { r = 1.0, g = 0.8, b = 0.0, a = 1.0 },
    red    = { r = 1.0, g = 0.2, b = 0.2, a = 1.0 },
    gray   = { r = 0.5, g = 0.5, b = 0.5, a = 1.0 },
    white  = { r = 1.0, g = 1.0, b = 1.0, a = 1.0 },
    brand  = { r = 0.0, g = 0.83, b = 1.0, a = 1.0 },
}

--- Returns a status icon string based on macro state.
--- green circle = ready, orange timer = cooldown, red X = error, gray circle = disabled.
local function GetStatusIcon(macro, module)
    if not macro.enabled then
        return "|cff808080\226\151\143|r" -- gray circle (disabled)
    end
    if macro.syntaxError then
        return "|cffff3333\226\156\151|r" -- red X (error)
    end
    if module:IsOnCooldown(macro.id) then
        return "|cffffaa00\226\143\179|r" -- orange timer (cooldown)
    end
    return "|cff00ff00\226\151\143|r" -- green circle (ready)
end

--- Builds ScrollTable-compatible row data from the macro array.
function Module:BuildTableData()
    local macros = self:GetAllMacros()
    local data = {}

    for i = 1, #macros do
        local macro = macros[i]
        local charClass = self:ClassifyCharCount(macro.charactercount)
        local charColor = COLORS[charClass] or COLORS.white

        local channelStr = table.concat(macro.channels or { macro.channel or "Trade" }, ", ")

        local cdText
        if self:IsOnCooldown(macro.id) then
            cdText = tostring(self:GetCooldownRemaining(macro.id)) .. "s"
        else
            cdText = tostring(macro.defaultCD) .. "s"
        end

        local mainIndicator = ""
        if macro.isMainMacro then
            mainIndicator = "|cffffcc00\226\152\133|r" -- gold star
        end

        data[#data + 1] = {
            statusIcon = GetStatusIcon(macro, self),
            previewText = self:GeneratePreviewText(macro.macrotext),
            charCount = tostring(macro.charactercount),
            channelStr = channelStr,
            cdText = cdText,
            mainIndicator = mainIndicator,
            macroId = macro.id,
            -- Color for charCount column is handled via column color function
            _charColor = charColor,
        }
    end

    return data
end

--- Creates the main macro window using StdUi.
function Module:DrawMacroWindow()
    local StdUi = LibStub("StdUi")
    local window = StdUi:Window(UIParent, 910, 550, "|cff00d4ffInfinityBoost Macros|r")
    window:SetFrameLevel(IBTools:GetNextFrameLevel())
    IBTools:RegisterWindow(window, "macros")
    window:SetClampedToScreen(true)

    -- Register global reference for ESC-close (UISpecialFrames uses _G lookup)
    _G["IBMacrosMainWindow"] = window
    tinsert(UISpecialFrames, "IBMacrosMainWindow")

    -- Resizable with ScrollTable row recalculation
    IBTools:MakeWindowResizable(window, {
        positionKey = "macros",
        minW = 910, minH = 400, maxW = 1200, maxH = 700,
        onResize = function(frame, w, h)
            if Module.macroTable then
                local TOP_OFFSET = 50
                local BOTTOM_MARGIN = 75
                local newRows = math.max(5, math.floor((h - TOP_OFFSET - BOTTOM_MARGIN) / 20))
                if newRows ~= Module.macroTable.numberOfRows then
                    Module.macroTable:SetDisplayRows(newRows, 20)
                end
                IBTools:ScaleScrollTableColumns(Module.macroTable, w - 20)
            end
        end,
    })

    local savedPos = IBTools.db.char.windowPositions.macros
    if savedPos and savedPos[5] and savedPos[6] then
        C_Timer.After(0, function()
            if Module.macroTable then
                local TOP_OFFSET = 50
                local BOTTOM_MARGIN = 75
                local newRows = math.max(5, math.floor((savedPos[6] - TOP_OFFSET - BOTTOM_MARGIN) / 20))
                Module.macroTable:SetDisplayRows(newRows, 20)
                IBTools:ScaleScrollTableColumns(Module.macroTable, savedPos[5] - 20)
            end
        end)
    end

    -- ScrollTable columns
    local columns = {
        {
            name = "",
            index = "statusIcon",
            width = 20,
            align = "CENTER",
            sortable = false,
        },
        {
            name = "Text",
            index = "previewText",
            width = 400,
            align = "LEFT",
        },
        {
            name = "Chars",
            index = "charCount",
            width = 50,
            align = "CENTER",
            color = function(st, value, rowData, columnData)
                return rowData._charColor or COLORS.white
            end,
        },
        {
            name = "Channel",
            index = "channelStr",
            width = 80,
            align = "LEFT",
        },
        {
            name = "CD",
            index = "cdText",
            width = 50,
            align = "CENTER",
        },
        {
            name = "Main",
            index = "mainIndicator",
            width = 60,
            align = "CENTER",
            sortable = false,
        },
    }

    -- Create ScrollTable (offset below title bar to prevent overlap)
    -- Row count sized to leave room for action buttons below (75px from bottom)
    local availHeight = window:GetHeight() - 50 - 75  -- top offset - bottom margin
    local numRows = math.max(5, math.floor(availHeight / 20))
    local scrollTable = StdUi:ScrollTable(window, columns, numRows, 20)
    scrollTable:ClearAllPoints()
    scrollTable:SetPoint("TOPLEFT", window, "TOPLEFT", 10, -50)
    scrollTable:SetWidth(window:GetWidth() - 20)
    scrollTable:EnableSelection(true)
    -- StdUi Panel enables mouse on the scroll table frame, making it a click
    -- sink that blocks buttons underneath. Disable it — row cells and the
    -- inner scrollFrame handle their own mouse events independently.
    scrollTable:EnableMouse(false)

    -- Row click handler: update selected macro, highlight row, and button states
    scrollTable:RegisterEvents({
        OnClick = function(st, cellFrame, rowFrame, rowData, columnData, rowIndex, button)
            if rowData then
                self.selectedMacroId = rowData.macroId
                st:SetSelection(rowIndex)
            else
                self.selectedMacroId = nil
                st:ClearSelection()
            end
            self:UpdateButtonStates()
            return true
        end,
    })

    self.macroTable = scrollTable

    -- Action Buttons (below the table)
    local btnHeight = 25
    local btnSpacing = 8

    local addBtn = StdUi:Button(window, 100, btnHeight, "Add Macro")
    addBtn:SetPoint("BOTTOMLEFT", window, "BOTTOMLEFT", 10, 45)
    addBtn:SetScript("OnClick", function()
        self:OpenMacroEditor(nil)
    end)
    addBtn:SetFrameLevel(window:GetFrameLevel() + 10)

    local editBtn = StdUi:Button(window, 100, btnHeight, "Edit Macro")
    editBtn:SetPoint("LEFT", addBtn, "RIGHT", btnSpacing, 0)
    editBtn:SetScript("OnClick", function()
        if self.selectedMacroId then
            self:OpenMacroEditor(self.selectedMacroId)
        end
    end)
    editBtn:SetFrameLevel(window:GetFrameLevel() + 10)

    local deleteBtn = StdUi:Button(window, 110, btnHeight, "Delete Macro")
    deleteBtn:SetPoint("LEFT", editBtn, "RIGHT", btnSpacing, 0)
    deleteBtn:SetScript("OnClick", function()
        if not self.selectedMacroId then return end
        local macro = self:GetMacro(self.selectedMacroId)
        if not macro then return end
        local confirmText = "Delete macro?\n\n" .. (macro.text ~= "" and macro.text or "(empty macro)")
        StdUi:Confirm("Delete Macro", confirmText, {
            ok = {
                text = "Delete",
                onClick = function(btn)
                    self:DeleteMacro(self.selectedMacroId)
                    self.selectedMacroId = nil
                    btn.window:Hide()
                end,
            },
            cancel = {
                text = "Cancel",
                onClick = function(btn)
                    btn.window:Hide()
                end,
            },
        })
    end)
    deleteBtn:SetFrameLevel(window:GetFrameLevel() + 10)

    -- Import button
    local importBtn = StdUi:Button(window, 80, btnHeight, "Import")
    importBtn:SetPoint("LEFT", deleteBtn, "RIGHT", btnSpacing + 15, 0)
    importBtn:SetScript("OnClick", function()
        self:ShowImportDialog()
    end)
    importBtn:SetFrameLevel(window:GetFrameLevel() + 10)

    -- Export button (left-click: selected, right-click: all)
    local exportBtn = StdUi:Button(window, 80, btnHeight, "Export")
    exportBtn:SetPoint("LEFT", importBtn, "RIGHT", btnSpacing, 0)
    exportBtn:SetScript("OnClick", function()
        if self.selectedMacroId then
            self:ExportMacro(self.selectedMacroId)
        end
    end)
    exportBtn:HookScript("OnMouseDown", function(btn, mouseBtn)
        if mouseBtn == "RightButton" then
            self:ExportAllMacros()
        end
    end)
    exportBtn:SetFrameLevel(window:GetFrameLevel() + 10)
    StdUi:FrameTooltip(exportBtn, "Left-click: Export selected macro\nRight-click: Export all (always available)", nil, "BOTTOMLEFT", true)

    local setMainBtn = StdUi:Button(window, 100, btnHeight, "Set Main")
    setMainBtn:SetPoint("LEFT", exportBtn, "RIGHT", btnSpacing + 15, 0)
    setMainBtn:SetScript("OnClick", function()
        if self.selectedMacroId then
            self:SetMainMacro(self.selectedMacroId)
        end
    end)
    setMainBtn:SetFrameLevel(window:GetFrameLevel() + 10)

    -- Sync button (right side of button row)
    local syncBtn = StdUi:Button(window, 100, btnHeight, "Sync")
    syncBtn:SetPoint("LEFT", setMainBtn, "RIGHT", btnSpacing + 15, 0)
    syncBtn:SetScript("OnClick", function()
        if self.syncInProgress then
            self:CancelSync()
        else
            self:SyncMainMacro()
        end
    end)
    syncBtn:HookScript("OnMouseDown", function(btn, mouseBtn)
        if mouseBtn == "RightButton" then
            self:ShowSyncSettings()
        end
    end)
    syncBtn:SetFrameLevel(window:GetFrameLevel() + 10)
    StdUi:FrameTooltip(syncBtn, "Left-click: Sync main macro\nRight-click: Sync settings", nil, "BOTTOMLEFT", true)

    local templatesBtn = StdUi:Button(window, 100, btnHeight, "Templates")
    templatesBtn:SetPoint("LEFT", syncBtn, "RIGHT", btnSpacing + 15, 0)
    templatesBtn:SetScript("OnClick", function()
        self:OpenTemplatesWindow()
    end)
    templatesBtn:SetFrameLevel(window:GetFrameLevel() + 10)

    self.addBtn = addBtn
    self.editBtn = editBtn
    self.deleteBtn = deleteBtn
    self.importBtn = importBtn
    self.exportBtn = exportBtn
    self.setMainBtn = setMainBtn
    self.syncBtn = syncBtn
    self.templatesBtn = templatesBtn

    -- Clean up popups when main window closes
    window:HookScript("OnHide", function()
        if Module.syncSettingsWindow then Module.syncSettingsWindow:Hide() end
        if Module.exportDialog then Module.exportDialog:Hide() end
        if Module.importDialog then Module.importDialog:Hide() end
        if Module.importConfirmDialog then Module.importConfirmDialog:Hide() end
    end)

    -- Status Bar (bottom of window)
    local statusBar = StdUi:Frame(window, 0, 20)
    statusBar:SetPoint("BOTTOMLEFT", window, "BOTTOMLEFT", 10, 10)
    statusBar:SetPoint("BOTTOMRIGHT", window, "BOTTOMRIGHT", -10, 10)

    local statusLeft = StdUi:Label(statusBar, "Ready", nil, nil, 200, 20)
    statusLeft:SetPoint("LEFT", statusBar, "LEFT", 0, 0)
    statusLeft:SetJustifyH("LEFT")

    local statusCenter = StdUi:Label(statusBar, "Today: 0", nil, nil, 200, 20)
    statusCenter:SetPoint("CENTER", statusBar, "CENTER", 0, 0)
    statusCenter:SetJustifyH("CENTER")

    local statusRight = StdUi:Label(statusBar, "Total: 0", nil, nil, 300, 20)
    statusRight:SetPoint("RIGHT", statusBar, "RIGHT", 0, 0)
    statusRight:SetJustifyH("RIGHT")

    self.statusLeft = statusLeft
    self.statusCenter = statusCenter
    self.statusRight = statusRight

    -- History tooltip overlay on "Today: N sent" label (Story 1.13)
    local centerTooltipFrame = CreateFrame("Frame", nil, statusBar)
    centerTooltipFrame:SetAllPoints(statusCenter)
    centerTooltipFrame:EnableMouse(true)
    centerTooltipFrame:SetScript("OnEnter", function(frame)
        GameTooltip:SetOwner(frame, "ANCHOR_TOP")
        GameTooltip:AddLine("Send History", 1, 1, 1)
        local stats = Module:GetDB().char.stats
        local history = stats.sendHistory
        if not history or #history == 0 then
            GameTooltip:AddLine("No sends yet", 0.5, 0.5, 0.5)
        else
            local count = math.min(#history, 10)
            for i = #history, #history - count + 1, -1 do
                local entry = history[i]
                local timeStr = date("%H:%M", entry.timestamp)
                local ch = entry.channel or "T"
                local chShort = ch:find("+") and ch:gsub("(%a)%a*%+?", "%1+"):gsub("%+$", "") or ch:sub(1, 1)
                local preview = (entry.macroText or ""):sub(1, 50)
                GameTooltip:AddLine(timeStr .. " [" .. chShort .. "] " .. preview, 0.8, 0.8, 0.8)
            end
        end
        GameTooltip:Show()
    end)
    centerTooltipFrame:SetScript("OnLeave", function()
        GameTooltip:Hide()
    end)

    self.macroWindow = window
end

------------------------------------------------------------------------
-- Macro Editor (Story 1.10)
------------------------------------------------------------------------

--- Opens the macro editor for creating or editing a macro.
--- If macroId is nil, opens in "Add" mode; otherwise "Edit" mode.
function Module:OpenMacroEditor(macroId)
    -- Hide existing editor if shown (prevents stale state)
    if self.editorWindow and self.editorWindow:IsShown() then
        self.editorWindow:Hide()
    end

    -- Lazy-create the editor window
    if not self.editorWindow then
        self:DrawMacroEditor()
    end

    -- Populate fields and show
    self:PopulateEditorFields(macroId)
    self.editorWindow:Show()
end

--- Builds the editor window UI. Called once, reused by OpenMacroEditor.
function Module:DrawMacroEditor()
    local StdUi = LibStub("StdUi")

    local window = StdUi:Window(UIParent, 450, 520, "Add Macro")
    window:SetFrameStrata("DIALOG")
    window:SetFrameLevel(IBTools:GetNextFrameLevel())
    IBTools:RegisterWindow(window, "macroeditor")
    window:SetClampedToScreen(true)

    -- Ensure the window has a valid position (RegisterWindow may skip if no saved data)
    if not window:GetPoint() then
        window:SetPoint("CENTER", UIParent, "CENTER", 0, 0)
    end

    -- Register for ESC-close
    _G["IBMacrosEditorWindow"] = window
    tinsert(UISpecialFrames, "IBMacrosEditorWindow")

    -- Resizable (no ScrollTable — width helps see more horizontal text)
    IBTools:MakeWindowResizable(window, {
        positionKey = "macroeditor",
        minW = 450, minH = 400, maxW = 600, maxH = 700,
    })

    -- Cleanup on any hide (ESC, close button, Cancel, Save)
    window:HookScript("OnHide", function()
        Module:CancelDebouncedPreview()
        if Module.varDropdown then Module.varDropdown:Hide() end
        if Module.paramDialog then Module.paramDialog:Hide() end
    end)

    local contentWidth = 420
    local yOffset = -35

    -- Local Variables label + field
    local lvLabel = StdUi:Label(window, "Local Variables:", nil, nil, contentWidth, 14)
    lvLabel:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)
    yOffset = yOffset - 18

    local lvBox = StdUi:MultiLineBox(window, contentWidth, 80)
    lvBox:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)
    yOffset = yOffset - 85

    -- Macro Text label + field
    local mtLabel = StdUi:Label(window, "Macro Text:", nil, nil, contentWidth, 14)
    mtLabel:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)
    yOffset = yOffset - 18

    local mtBox = StdUi:MultiLineBox(window, contentWidth, 80)
    mtBox:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)
    yOffset = yOffset - 85

    -- Channels label + checkboxes
    local chLabel = StdUi:Label(window, "Channels:", nil, nil, 70, 14)
    chLabel:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)

    local channelNames = { "Trade", "Service", "Say", "Print" }
    local channelChecks = {}
    local prevAnchor = chLabel
    for idx, name in ipairs(channelNames) do
        local cb = StdUi:Checkbox(window, name, 80, 20)
        if idx == 1 then
            cb:SetPoint("LEFT", chLabel, "RIGHT", 8, 0)
        else
            cb:SetPoint("LEFT", prevAnchor, "RIGHT", 8, 0)
        end
        cb:SetChecked(false)
        -- Trigger preview on channel change
        cb:HookScript("OnClick", function()
            self:EditorTriggerPreview()
        end)
        channelChecks[name] = cb
        prevAnchor = cb
    end
    yOffset = yOffset - 28

    -- Cooldown input with label
    local cdLabel = StdUi:Label(window, "Cooldown (seconds):", nil, nil, 150, 14)
    cdLabel:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)
    yOffset = yOffset - 18

    local cdInput = StdUi:EditBox(window, 100, 24)
    cdInput:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)
    cdInput:SetNumeric(true)
    yOffset = yOffset - 30

    -- Insert Variable button
    local insertVarBtn = StdUi:Button(window, 130, 22, "Insert Variable")
    insertVarBtn:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)
    insertVarBtn:SetScript("OnClick", function()
        self:ShowVariableDropdown(insertVarBtn)
    end)
    yOffset = yOffset - 30

    -- Preview section
    local prevLabel = StdUi:Label(window, "Preview:", nil, nil, contentWidth, 14)
    prevLabel:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)
    yOffset = yOffset - 18

    local previewText = StdUi:Label(window, "", nil, nil, contentWidth, 40)
    previewText:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)
    previewText:SetJustifyH("LEFT")
    previewText:SetJustifyV("TOP")
    previewText:SetWordWrap(true)
    yOffset = yOffset - 45

    -- Character count label
    local charCountLabel = StdUi:Label(window, "Chars: 0", nil, nil, 100, 14)
    charCountLabel:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)

    -- Error label (inline, right of char count)
    local errorLabel = StdUi:Label(window, "", nil, nil, 300, 14)
    errorLabel:SetPoint("LEFT", charCountLabel, "RIGHT", 15, 0)
    errorLabel:SetTextColor(1.0, 0.2, 0.2, 1.0)

    -- Save button (bottom-right)
    local saveBtn = StdUi:Button(window, 80, 25, "Save")
    saveBtn:SetPoint("BOTTOMRIGHT", window, "BOTTOMRIGHT", -15, 12)
    saveBtn:SetScript("OnClick", function()
        self:EditorSave()
    end)

    -- Cancel button (bottom-left)
    local cancelBtn = StdUi:Button(window, 80, 25, "Cancel")
    cancelBtn:SetPoint("BOTTOMLEFT", window, "BOTTOMLEFT", 15, 12)
    cancelBtn:SetScript("OnClick", function()
        self.editorWindow:Hide()
    end)

    -- Hook text changes for live preview (hooked once, persists for window lifetime)
    lvBox.editBox:HookScript("OnTextChanged", function(_, userInput)
        if not userInput then return end
        self:EditorTriggerPreview()
    end)
    mtBox.editBox:HookScript("OnTextChanged", function(_, userInput)
        if not userInput then return end
        self:EditorTriggerPreview()
    end)

    -- Store references
    self.editorWindow = window
    self.editorLocalvars = lvBox
    self.editorMacrotext = mtBox
    self.editorChannelChecks = channelChecks
    self.editorCooldownInput = cdInput
    self.editorPreviewLabel = previewText
    self.editorCharCountLabel = charCountLabel
    self.editorErrorLabel = errorLabel
end

--- Populates editor fields from an existing macro (edit mode) or clears them (add mode).
function Module:PopulateEditorFields(macroId)
    self.editingMacroId = macroId
    local macro = nil

    if macroId then
        macro = self:GetMacro(macroId)
        if not macro then
            -- Macro was deleted while editor was being opened; treat as new
            self.editingMacroId = nil
            macroId = nil
        end
    end

    -- Update window title
    if macroId then
        self.editorWindow.titlePanel.label:SetText("Edit Macro")
    else
        self.editorWindow.titlePanel.label:SetText("Add Macro")
    end

    if macroId then

        -- Localvars
        self.editorLocalvars.editBox:SetText(macro.localvars or "")

        -- Macrotext
        self.editorMacrotext.editBox:SetText(macro.macrotext or "")

        -- Channels
        local activeChannels = {}
        if macro.channels and type(macro.channels) == "table" then
            for _, ch in ipairs(macro.channels) do
                activeChannels[ch] = true
            end
        end
        for name, cb in pairs(self.editorChannelChecks) do
            cb:SetChecked(activeChannels[name] or false)
        end

        -- Cooldown
        self.editorCooldownInput:SetText(tostring(macro.defaultCD or 60))
    else
        -- Add mode: clear all fields
        self.editorLocalvars.editBox:SetText("")
        self.editorMacrotext.editBox:SetText("")
        for _, cb in pairs(self.editorChannelChecks) do
            cb:SetChecked(false)
        end
        -- Default: Trade checked
        if self.editorChannelChecks["Trade"] then
            self.editorChannelChecks["Trade"]:SetChecked(true)
        end
        self.editorCooldownInput:SetText("60")
    end

    -- Clear preview/error state
    self.editorPreviewLabel:SetText("")
    self.editorCharCountLabel:SetText("Chars: 0")
    self.editorCharCountLabel:SetTextColor(0.0, 1.0, 0.0, 1.0)
    self.editorErrorLabel:SetText("")

    -- Trigger immediate preview for edit mode
    if macroId then
        self:EditorUpdatePreviewImmediate()
    end
end

--- Returns the currently selected channels from editor checkboxes.
function Module:EditorGetSelectedChannels()
    local channels = {}
    local channelOrder = { "Trade", "Service", "Say", "Print" }
    for _, name in ipairs(channelOrder) do
        local cb = self.editorChannelChecks[name]
        if cb and cb:GetChecked() then
            channels[#channels + 1] = name
        end
    end
    return channels
end

--- Triggers a debounced preview update from editor field changes.
function Module:EditorTriggerPreview()
    local lv = self.editorLocalvars.editBox:GetText() or ""
    local mt = self.editorMacrotext.editBox:GetText() or ""
    local channels = self:EditorGetSelectedChannels()

    self:ScheduleDebouncedPreview(lv, mt, channels, function(result)
        self:EditorApplyPreviewResult(result)
    end)
end

--- Runs an immediate (non-debounced) preview update. Used on editor open in edit mode.
function Module:EditorUpdatePreviewImmediate()
    local lv = self.editorLocalvars.editBox:GetText() or ""
    local mt = self.editorMacrotext.editBox:GetText() or ""
    local channels = self:EditorGetSelectedChannels()
    local result = self:BuildPreviewResult(lv, mt, channels)
    self:EditorApplyPreviewResult(result)
end

--- Applies a preview result to the editor UI labels.
function Module:EditorApplyPreviewResult(result)
    if not self.editorPreviewLabel then return end

    if result.errorMsg then
        self.editorPreviewLabel:SetText(result.errorMsg)
        self.editorPreviewLabel:SetTextColor(1.0, 0.2, 0.2, 1.0)
    else
        self.editorPreviewLabel:SetText(result.previewText or "")
        self.editorPreviewLabel:SetTextColor(1.0, 1.0, 1.0, 1.0)
    end

    -- Character count with color coding
    local charClass = result.charClass or "green"
    local color = COLORS[charClass] or COLORS.green
    self.editorCharCountLabel:SetText("Chars: " .. (result.charCount or 0))
    self.editorCharCountLabel:SetTextColor(color.r, color.g, color.b, color.a)
end

--- Validates and saves the macro from editor fields.
function Module:EditorSave()
    local mt = self.editorMacrotext.editBox:GetText() or ""
    local lv = self.editorLocalvars.editBox:GetText() or ""
    local channels = self:EditorGetSelectedChannels()
    local cd = tonumber(self.editorCooldownInput:GetText()) or 60
    if cd < 1 then cd = 1 end

    -- Validation
    if mt == "" then
        self.editorErrorLabel:SetText("Macro text is required")
        return
    end
    if #channels == 0 then
        self.editorErrorLabel:SetText("Select at least one channel")
        return
    end

    -- Clear error on successful validation
    self.editorErrorLabel:SetText("")

    local macroData = {
        macrotext = mt,
        localvars = lv,
        channels = channels,
        defaultCD = cd,
    }

    if self.editingMacroId then
        -- Edit mode: check if macro still exists
        local existing = self:GetMacro(self.editingMacroId)
        if existing then
            self:UpdateMacro(self.editingMacroId, macroData)
        else
            -- Macro was deleted while editing; create new
            self:AddMacro(macroData)
        end
    else
        self:AddMacro(macroData)
    end

    self.editorWindow:Hide()
end

--- Shows the Insert Variable dropdown as a StdUi popup frame anchored to the given button.
function Module:ShowVariableDropdown(anchorButton)
    -- Toggle: hide if already shown
    if self.varDropdown and self.varDropdown:IsShown() then
        self.varDropdown:Hide()
        return
    end

    -- Lazy-create the dropdown frame
    if not self.varDropdown then
        local StdUi = LibStub("StdUi")
        local dropdown = CreateFrame("Frame", "IBMacrosVarDropdown", UIParent, "BackdropTemplate")
        dropdown:SetFrameStrata("TOOLTIP")
        dropdown:SetSize(200, 10) -- height computed dynamically
        dropdown:SetBackdrop({
            bgFile = "Interface\\Tooltips\\UI-Tooltip-Background",
            edgeFile = "Interface\\Tooltips\\UI-Tooltip-Border",
            tile = true, tileSize = 16, edgeSize = 16,
            insets = { left = 4, right = 4, top = 4, bottom = 4 },
        })
        dropdown:SetBackdropColor(0.1, 0.1, 0.1, 0.95)
        dropdown:SetBackdropBorderColor(0.4, 0.4, 0.4, 1)
        dropdown:EnableMouse(true)
        dropdown:Hide()

        -- Overlay for close-on-click-outside
        local overlay = CreateFrame("Button", nil, UIParent)
        overlay:SetAllPoints(UIParent)
        overlay:SetFrameStrata("TOOLTIP")
        overlay:RegisterForClicks("AnyUp")
        overlay:Hide()
        overlay:SetScript("OnClick", function()
            dropdown:Hide()
        end)

        dropdown:SetScript("OnShow", function()
            overlay:SetFrameLevel(dropdown:GetFrameLevel() - 1)
            overlay:Show()
        end)
        dropdown:SetScript("OnHide", function()
            overlay:Hide()
        end)

        -- Build content buttons
        local yPos = -8
        local lastCategory = nil
        local buttons = {}

        for _, var in ipairs(PREDEFINED_VARIABLES) do
            if var.category ~= lastCategory then
                -- Category header
                local header = dropdown:CreateFontString(nil, "OVERLAY", "GameFontNormalSmall")
                header:SetPoint("TOPLEFT", dropdown, "TOPLEFT", 10, yPos)
                header:SetText("|cff00d4ff" .. var.category .. "|r")
                yPos = yPos - 16
                lastCategory = var.category
            end

            local entry = var
            local label = entry.label
            if entry.parameterized then
                label = label .. " (" .. entry.paramLabel .. ")"
            end

            local btn = CreateFrame("Button", nil, dropdown)
            btn:SetSize(184, 18)
            btn:SetPoint("TOPLEFT", dropdown, "TOPLEFT", 8, yPos)

            local btnText = btn:CreateFontString(nil, "OVERLAY", "GameFontHighlightSmall")
            btnText:SetPoint("LEFT", btn, "LEFT", 4, 0)
            btnText:SetText(label)
            btn:SetFontString(btnText)

            -- Highlight on hover
            local highlight = btn:CreateTexture(nil, "HIGHLIGHT")
            highlight:SetAllPoints(btn)
            highlight:SetColorTexture(1, 1, 1, 0.15)

            btn:SetScript("OnClick", function()
                dropdown:Hide()
                if entry.parameterized then
                    self:ShowParamInputDialog(entry)
                else
                    -- Insert localvars (with duplicate detection)
                    local newLv = self:InsertVariable(entry,
                        self.editorLocalvars.editBox:GetText() or "", "")
                    if newLv then
                        self.editorLocalvars:SetText(newLv)
                    end
                    -- Insert placeholder at cursor position in macrotext
                    local editBox = self.editorMacrotext.editBox
                    local cursorPos = editBox:GetCursorPosition()
                    local currentText = self.editorMacrotext.editBox:GetText() or ""
                    if cursorPos == 0 and #currentText > 0 then
                        cursorPos = #currentText
                    end
                    local before = currentText:sub(1, cursorPos)
                    local after = currentText:sub(cursorPos + 1)
                    self.editorMacrotext:SetText(before .. entry.placeholder .. after)
                    editBox:SetCursorPosition(cursorPos + #entry.placeholder)
                    self:EditorTriggerPreview()
                end
            end)

            buttons[#buttons + 1] = btn
            yPos = yPos - 18
        end

        dropdown:SetHeight(math.abs(yPos) + 8)
        self.varDropdown = dropdown
    end

    -- Position and show
    self.varDropdown:ClearAllPoints()
    self.varDropdown:SetPoint("TOPLEFT", anchorButton, "BOTTOMLEFT", 0, -2)
    self.varDropdown:Show()
end

--- Shows an input dialog to collect an ID for parameterized variables (Achievement, Item, Spell).
function Module:ShowParamInputDialog(entry)
    local StdUi = LibStub("StdUi")

    -- Reuse or create dialog
    if not self.paramDialog then
        local dialog = StdUi:Window(UIParent, 280, 120, "Enter ID")
        dialog:SetFrameStrata("TOOLTIP")
        dialog:SetFrameLevel(IBTools:GetNextFrameLevel())
        IBTools:RegisterWindow(dialog, nil)
        dialog:SetClampedToScreen(true)
        dialog:SetPoint("CENTER", UIParent, "CENTER", 0, 100)

        local inputLabel = StdUi:Label(dialog, "", nil, nil, 250, 14)
        inputLabel:SetPoint("TOPLEFT", dialog, "TOPLEFT", 15, -35)

        local inputBox = StdUi:EditBox(dialog, 250, 25)
        inputBox:SetPoint("TOPLEFT", inputLabel, "BOTTOMLEFT", 0, -5)
        inputBox:SetNumeric(true)

        local okBtn = StdUi:Button(dialog, 80, 25, "Insert")
        okBtn:SetPoint("BOTTOMRIGHT", dialog, "BOTTOMRIGHT", -15, 10)

        local cancelBtn = StdUi:Button(dialog, 80, 25, "Cancel")
        cancelBtn:SetPoint("BOTTOMLEFT", dialog, "BOTTOMLEFT", 15, 10)
        cancelBtn:SetScript("OnClick", function()
            dialog:Hide()
        end)

        inputBox:SetScript("OnEnterPressed", function()
            okBtn:Click()
        end)

        -- Register for ESC-close
        _G["IBMacrosParamDialog"] = dialog
        tinsert(UISpecialFrames, "IBMacrosParamDialog")

        self.paramDialog = dialog
        self.paramDialogLabel = inputLabel
        self.paramDialogInput = inputBox
        self.paramDialogOkBtn = okBtn
    end

    self.paramDialogLabel:SetText("Enter " .. entry.paramLabel .. ":")
    self.paramDialogInput:SetText("")
    self.paramDialog.titlePanel.label:SetText(entry.label)

    self.paramDialogOkBtn:SetScript("OnClick", function()
        local idValue = self.paramDialogInput:GetText()
        if not idValue or idValue == "" then return end

        -- Insert localvars (with duplicate detection)
        local newLv = self:InsertVariable(entry,
            self.editorLocalvars.editBox:GetText() or "", "", idValue)
        if newLv then
            self.editorLocalvars:SetText(newLv)
        end
        -- Insert placeholder at cursor position in macrotext
        local editBox = self.editorMacrotext.editBox
        local cursorPos = editBox:GetCursorPosition()
        local currentText = self.editorMacrotext.editBox:GetText() or ""
        if cursorPos == 0 and #currentText > 0 then
            cursorPos = #currentText
        end
        local before = currentText:sub(1, cursorPos)
        local after = currentText:sub(cursorPos + 1)
        self.editorMacrotext:SetText(before .. entry.placeholder .. after)
        editBox:SetCursorPosition(cursorPos + #entry.placeholder)
        self:EditorTriggerPreview()
        self.paramDialog:Hide()
    end)

    self.paramDialog:Show()
    self.paramDialogInput:SetFocus()
end

--- Updates action button enabled/disabled states based on selection.
function Module:UpdateButtonStates()
    local hasSelection = self.selectedMacroId ~= nil and self:GetMacro(self.selectedMacroId) ~= nil
    if not hasSelection then
        self.selectedMacroId = nil
    end

    if self.editBtn then
        if hasSelection then
            self.editBtn:Enable()
        else
            self.editBtn:Disable()
        end
    end
    if self.deleteBtn then
        if hasSelection then
            self.deleteBtn:Enable()
        else
            self.deleteBtn:Disable()
        end
    end
    if self.setMainBtn then
        if hasSelection then
            self.setMainBtn:Enable()
        else
            self.setMainBtn:Disable()
        end
    end
    if self.exportBtn then
        if hasSelection then
            self.exportBtn:Enable()
        else
            self.exportBtn:Disable()
        end
    end
end

--- Updates the status bar text with current cooldown, daily stats, and total stats.
function Module:UpdateStatusBar()
    if not self.statusLeft then return end

    local stats = self:GetDB().char.stats

    -- Left: cooldown state or last send time
    local currentMacro = self:GetCurrentMacro()
    if currentMacro and self:IsOnCooldown(currentMacro.id) then
        local remaining = self:GetCooldownRemaining(currentMacro.id)
        self.statusLeft:SetText("|cffffaa00Cooldown: " .. remaining .. "s|r")
    elseif stats.lastSendTimestamp and stats.lastSendTimestamp > 0 then
        self.statusLeft:SetText("|cff00ff00Last: " .. date("%H:%M", stats.lastSendTimestamp) .. "|r")
    else
        self.statusLeft:SetText("|cff00ff00Ready|r")
    end

    -- Center: daily stats
    self.statusCenter:SetText("Today: " .. (stats.macrosSentToday or 0) .. " sent")

    -- Right: total stats + rotation mode
    local rotEnabled, rotMode = self:GetRotationSettings()
    local totalText = "Total: " .. stats.macrosSentTotal
    if rotEnabled then
        local modeLabel = rotMode == "sequential" and "Sequential" or "Random"
        totalText = totalText .. " | Rotation: " .. modeLabel
    end
    self.statusRight:SetText(totalText)
end

--- Refreshes the macro table data, status bar, and button states.
--- Only rebuilds data arrays — does not recreate UI elements.
function Module:RefreshMacroTable()
    if not self.macroTable then return end

    local data = self:BuildTableData()
    self.macroTable:SetData(data)

    -- Validate selection still exists
    if self.selectedMacroId then
        local found = false
        for i = 1, #data do
            if data[i].macroId == self.selectedMacroId then
                found = true
                break
            end
        end
        if not found then
            self.selectedMacroId = nil
            self.macroTable:ClearSelection()
        end
    end

    self:UpdateStatusBar()
    self:UpdateButtonStates()
end

--- Toggles the main macro window: show/hide.
--- Lazy-creates the window on first call.
function Module:Toggle()
    if self.macroWindow and self.macroWindow:IsShown() then
        self.macroWindow:Hide()
    else
        if not self.macroWindow then
            self:DrawMacroWindow()
        end
        self:RefreshMacroTable()
        self.macroWindow:Show()
    end
end

------------------------------------------------------------------------
-- BNet Macro Sync (Story 1.11)
------------------------------------------------------------------------

local LibSerialize = LibStub("LibSerialize")
local LibDeflate = LibStub("LibDeflate")

--- Fields to strip from macro entry before sync (runtime-computed or receiver-local).
local SYNC_STRIP_FIELDS = {
    countdown = true,
    icon = true,
    macro = true,
    text = true,
    charactercount = true,
    isMainMacro = true,
    id = true,
    lastUsedAt = true,
    useCount = true,
}

--- Shallow-copies a macro entry excluding runtime and receiver-local fields.
function Module:StripRuntimeFields(entry)
    local stripped = {}
    for k, v in pairs(entry) do
        if not SYNC_STRIP_FIELDS[k] then
            if type(v) == "table" then
                local copy = {}
                for i2, v2 in ipairs(v) do
                    copy[i2] = v2
                end
                stripped[k] = copy
            else
                stripped[k] = v
            end
        end
    end
    return stripped
end

--- Encodes a macro entry for BNet sync transmission.
--- Pipeline: strip runtime → LibSerialize → LibDeflate:CompressDeflate → EncodeForPrint.
--- Returns encoded string or nil, errorMsg on failure.
function Module:EncodeMacroForSync(macroEntry)
    local stripped = self:StripRuntimeFields(macroEntry)

    local ok, serialized = pcall(function()
        return LibSerialize:Serialize(stripped)
    end)
    if not ok or not serialized then
        return nil, "Serialization failed: " .. tostring(serialized)
    end

    local compressed = LibDeflate:CompressDeflate(serialized)
    if not compressed then
        return nil, "Compression failed"
    end

    local encoded = LibDeflate:EncodeForPrint(compressed)
    if not encoded then
        return nil, "Encoding failed"
    end

    return encoded, nil
end

--- Decodes a sync payload back to a macro entry table.
--- Pipeline: DecodeForPrint → DecompressDeflate → Deserialize.
--- Returns success (bool), macroEntry or errorMsg.
function Module:DecodeSyncPayload(encoded)
    local decoded = LibDeflate:DecodeForPrint(encoded)
    if not decoded then
        return false, "DecodeForPrint failed"
    end

    local decompressed = LibDeflate:DecompressDeflate(decoded)
    if not decompressed then
        return false, "DecompressDeflate failed"
    end

    local ok, data = LibSerialize:Deserialize(decompressed)
    if not ok then
        return false, "Deserialize failed: " .. tostring(data)
    end

    -- Validate required fields
    if type(data) ~= "table" or not data.macrotext or not data.channels then
        return false, "Invalid macro data: missing required fields"
    end

    return true, data
end

--- Scans BNet friends list for online friends with the sync tag in their note.
--- Returns array of {bnetAccountID, accountName, characterName}.
function Module:FindSyncTargets()
    local syncTag = IBTools.db.global.syncTag or "ibsync"
    local targets = {}

    local numTotal = BNGetNumFriends()
    if not numTotal or numTotal == 0 then
        return targets
    end

    for i = 1, numTotal do
        local info = C_BattleNet.GetFriendAccountInfo(i)
        if info and info.note and info.note:lower():find(syncTag:lower(), 1, true) then
            local isOnline = info.gameAccountInfo and info.gameAccountInfo.isOnline
            if isOnline then
                targets[#targets + 1] = {
                    bnetAccountID = info.bnetAccountID,
                    accountName = info.accountName or "Unknown",
                    characterName = info.gameAccountInfo.characterName or "",
                }
            end
        end
    end

    return targets
end

--- Sends the main macro to all sync targets with staggered timing.
function Module:SyncMainMacro()
    local cs = IBTools.colorString
    local mainMacro = self:GetCurrentMacro()
    if not mainMacro then
        print(cs .. " [Sync] No main macro selected. Set a main macro first.")
        return
    end

    local targets = self:FindSyncTargets()
    if #targets == 0 then
        local syncTag = IBTools.db.global.syncTag or "ibsync"
        print(cs .. " [Sync] No online friends with tag '" .. syncTag .. "' found.")
        return
    end

    local encoded, encodeErr = self:EncodeMacroForSync(mainMacro)
    if not encoded then
        print(cs .. " [Sync] Encode failed: " .. tostring(encodeErr))
        return
    end

    local password = self:GetSyncPassword()
    local macroName = mainMacro.macrotext:sub(1, 30):gsub("|", "")
    if macroName == "" then macroName = "Unnamed" end
    local message = "[IBSync] " .. password .. "|" .. macroName .. "|" .. encoded

    -- Validate BNet message length
    if #message > 4000 then
        print(cs .. " [Sync] Encoded message too long (" .. #message .. " chars). Cannot sync this macro.")
        return
    end

    local interval = self:GetSyncInterval()
    self.syncTimers = {}
    self.syncInProgress = true
    self.syncTargetCount = #targets
    self.syncSentCount = 0

    -- Update button text
    if self.syncBtn then
        self.syncBtn:SetText("Cancel Sync")
    end

    print(cs .. " [Sync] Sending to " .. #targets .. " target(s)...")

    for i, target in ipairs(targets) do
        local delay = (i - 1) * interval
        local timer = self:ScheduleTimer(function()
            -- Remove timer from tracking
            for j = #self.syncTimers, 1, -1 do
                if self.syncTimers[j] == timer then
                    table.remove(self.syncTimers, j)
                    break
                end
            end

            local sendOk, sendErr = pcall(function()
                BNSendWhisper(target.bnetAccountID, message)
            end)

            self.syncSentCount = self.syncSentCount + 1

            if sendOk then
                print(cs .. " [Sync] Sent to " .. target.accountName .. " (" .. self.syncSentCount .. "/" .. self.syncTargetCount .. ")")
            else
                print(cs .. " [Sync] Failed to send to " .. target.accountName .. ": " .. tostring(sendErr))
            end

            -- Check if all sends complete
            if #self.syncTimers == 0 then
                self.syncInProgress = false
                if self.syncBtn then
                    self.syncBtn:SetText("Sync")
                end
                print(cs .. " [Sync] Complete. Sent to " .. self.syncSentCount .. "/" .. self.syncTargetCount .. " target(s).")
            end
        end, delay)
        self.syncTimers[#self.syncTimers + 1] = timer
    end
end

--- Cancels all pending sync send timers. Silent if no sync is in progress.
function Module:CancelSync()
    local wasInProgress = self.syncInProgress
    if self.syncTimers then
        for _, timer in ipairs(self.syncTimers) do
            self:CancelTimer(timer)
        end
    end
    self.syncTimers = {}
    self.syncInProgress = false
    if self.syncBtn then
        self.syncBtn:SetText("Sync")
    end
    if wasInProgress then
        local cs = IBTools.colorString
        print(cs .. " [Sync] Sync cancelled.")
    end
end

--- CHAT_MSG_BN_WHISPER event handler. Parses incoming sync messages.
function Module:OnBNetWhisper(event, message, senderName, ...)
    if not message or not message:find("^%[IBSync%] ") then
        return
    end

    local payload = message:sub(10) -- strip "[IBSync] " prefix
    local password, macroName, encodedData = payload:match("^([^|]+)|([^|]+)|(.+)$")
    if not password or not macroName or not encodedData then
        return -- malformed message, silently ignore
    end

    -- Validate password (log failed attempts for awareness)
    if password ~= self:GetSyncPassword() then
        local cs = IBTools.colorString
        print(cs .. " [Sync] Rejected sync from " .. tostring(senderName) .. " (wrong password)")
        return
    end

    local cs = IBTools.colorString
    local ok, macroData = self:DecodeSyncPayload(encodedData)
    if not ok then
        print(cs .. " [Sync] Failed to decode macro from " .. tostring(senderName) .. ": " .. tostring(macroData))
        return
    end

    -- Add received macro with a fresh ID
    macroData.source = "bnet"
    self:AddMacro(macroData)
    print(cs .. " [Sync] Received macro '" .. macroName .. "' from " .. tostring(senderName))
end

--- Shows the sync settings popup (password, interval, tag).
function Module:ShowSyncSettings()
    -- Toggle: hide if already shown
    if self.syncSettingsWindow and self.syncSettingsWindow:IsShown() then
        self.syncSettingsWindow:Hide()
        return
    end

    -- Lazy-create
    if not self.syncSettingsWindow then
        local StdUi = LibStub("StdUi")
        local popup = StdUi:Window(UIParent, 280, 200, "Sync Settings")
        popup:SetFrameStrata("DIALOG")
        popup:SetFrameLevel(IBTools:GetNextFrameLevel())
        IBTools:RegisterWindow(popup, nil)
        popup:SetClampedToScreen(true)
        popup:SetPoint("CENTER", UIParent, "CENTER", 0, 100)

        -- Register for ESC-close
        _G["IBMacrosSyncSettings"] = popup
        tinsert(UISpecialFrames, "IBMacrosSyncSettings")

        local yOfs = -35

        -- Password field
        local pwLabel = StdUi:Label(popup, "Sync Password:", nil, nil, 250, 14)
        pwLabel:SetPoint("TOPLEFT", popup, "TOPLEFT", 15, yOfs)
        yOfs = yOfs - 18

        local pwBox = StdUi:EditBox(popup, 250, 25)
        pwBox:SetPoint("TOPLEFT", popup, "TOPLEFT", 15, yOfs)
        yOfs = yOfs - 32

        -- Interval slider
        local intLabel = StdUi:Label(popup, "Interval (seconds):", nil, nil, 250, 14)
        intLabel:SetPoint("TOPLEFT", popup, "TOPLEFT", 15, yOfs)
        yOfs = yOfs - 18

        local intSlider = StdUi:Slider(popup, 250, 20, 2.0, false, 1.0, 10.0)
        intSlider:SetPoint("TOPLEFT", popup, "TOPLEFT", 15, yOfs)
        intSlider:SetValueStep(0.5)
        intSlider:SetObeyStepOnDrag(true)
        yOfs = yOfs - 32

        -- Tag field
        local tagLabel = StdUi:Label(popup, "Friend Note Tag:", nil, nil, 250, 14)
        tagLabel:SetPoint("TOPLEFT", popup, "TOPLEFT", 15, yOfs)
        yOfs = yOfs - 18

        local tagBox = StdUi:EditBox(popup, 250, 25)
        tagBox:SetPoint("TOPLEFT", popup, "TOPLEFT", 15, yOfs)

        -- Save button
        local saveBtn = StdUi:Button(popup, 80, 25, "Save")
        saveBtn:SetPoint("BOTTOMRIGHT", popup, "BOTTOMRIGHT", -15, 10)
        saveBtn:SetScript("OnClick", function()
            local pw = pwBox:GetText() or ""
            pw = pw:gsub("[|%c]", ""):sub(1, 32) -- strip pipes, control chars, max 32 chars
            if pw == "" then pw = "IBSYNC" end
            _G.IBMacrosDB.syncPassword = pw
            IBTools.db.global.syncPassword = pw

            local intVal = intSlider:GetValue()
            if intVal < 1.0 then intVal = 1.0 end
            _G.IBMacrosDB.syncInterval = intVal
            IBTools.db.global.syncInterval = intVal

            local tag = tagBox:GetText() or ""
            if tag == "" then tag = "ibsync" end
            IBTools.db.global.syncTag = tag

            popup:Hide()
            local cs = IBTools.colorString
            print(cs .. " [Sync] Settings saved.")
        end)

        -- Close button
        local closeBtn = StdUi:Button(popup, 80, 25, "Close")
        closeBtn:SetPoint("BOTTOMLEFT", popup, "BOTTOMLEFT", 15, 10)
        closeBtn:SetScript("OnClick", function()
            popup:Hide()
        end)

        self.syncSettingsWindow = popup
        self.syncPwBox = pwBox
        self.syncIntSlider = intSlider
        self.syncTagBox = tagBox
    end

    -- Populate current values
    self.syncPwBox:SetText(self:GetSyncPassword() or "IBSYNC")
    self.syncIntSlider:SetValue(self:GetSyncInterval() or 2.0)
    self.syncTagBox:SetText(IBTools.db.global.syncTag or "ibsync")

    self.syncSettingsWindow:Show()
end

------------------------------------------------------------------------
-- Import/Export (Story 1.12)
------------------------------------------------------------------------

--- Encodes all macros as a profile export string.
--- Returns "[IBProfile:1]<encoded>" or nil, errorMsg.
function Module:EncodeProfileForExport()
    local macros = self:GetDB().global.macro
    if #macros == 0 then
        return nil, "No macros to export"
    end

    local entries = {}
    for _, macro in ipairs(macros) do
        entries[#entries + 1] = self:StripRuntimeFields(macro)
    end

    local ok, serialized = pcall(function()
        return LibSerialize:Serialize(entries)
    end)
    if not ok or not serialized then
        return nil, "Serialization failed: " .. tostring(serialized)
    end

    local compressed = LibDeflate:CompressDeflate(serialized)
    if not compressed then
        return nil, "Compression failed"
    end

    local encoded = LibDeflate:EncodeForPrint(compressed)
    if not encoded then
        return nil, "Encoding failed"
    end

    return "[IBProfile:1]" .. encoded, nil
end

--- Detects import format and decodes the payload.
--- Returns (type, data, errorMsg). type is "single" or "profile".
--- For single: data is a macro entry table.
--- For profile: data is an array of macro entry tables.
function Module:DecodeImportPayload(text)
    if not text or text == "" then
        return nil, nil, "Paste an import string first"
    end

    -- Strip whitespace
    text = text:match("^%s*(.-)%s*$")

    -- Detect prefix (Lua patterns don't support | alternation)
    local kind, version, payload = text:match("^%[IB(%a+):(%d+)%](.+)$")
    if not kind or not version or not payload then
        return nil, nil, "Unrecognized import format. Expected [IBExport:1] or [IBProfile:1] prefix."
    end
    if version ~= "1" then
        return nil, nil, "Unsupported version: " .. version .. ". Update your addon."
    end

    -- Discord integration formats (Base64 JSON)
    local DISCORD_TYPES = {
        Discord = "discord",
        Order = "order",
        Payout = "payout",
        Gold = "gold",
        Roster = "roster",
        Whisper = "whisper",
    }

    if DISCORD_TYPES[kind] then
        -- Security: limit payload size (max 50KB base64 = ~37KB decoded)
        if #payload > 50000 then
            return nil, nil, "Payload too large (" .. #payload .. " chars). Max 50,000."
        end

        local raw = self:Base64Decode(payload)
        if not raw or raw == "" then
            return nil, nil, "Base64 decode failed for [IB" .. kind .. ":1]"
        end
        local tbl = self:JsonDecode(raw)
        if type(tbl) ~= "table" then
            return nil, nil, "JSON decode failed for [IB" .. kind .. ":1]"
        end

        local importType = DISCORD_TYPES[kind]

        -- For discord macro imports: convert to macro entry array
        if importType == "discord" and tbl.macros then
            local VALID_CHANNELS = { Trade = true, Services = true, General = true, SAY = true, YELL = true, PARTY = true, GUILD = true, RAID = true }
            local macros = {}
            for i, m in ipairs(tbl.macros) do
                if type(m) == "table" and m.macrotext and type(m.macrotext) == "string" then
                    local entry = {}
                    for k, v in pairs(MACRO_DEFAULTS) do entry[k] = v end
                    -- Sanitize: limit lengths, strip control chars
                    entry.macrotext = m.macrotext:sub(1, 2000):gsub("%c", "")
                    entry.localvars = type(m.localvars) == "string" and m.localvars:sub(1, 1000) or ""
                    entry.channel = (type(m.channel) == "string" and VALID_CHANNELS[m.channel]) and m.channel or "Trade"
                    -- Validate channels array
                    local channels = {}
                    if type(m.channels) == "table" then
                        for _, ch in ipairs(m.channels) do
                            if type(ch) == "string" and VALID_CHANNELS[ch] then
                                channels[#channels + 1] = ch
                            end
                        end
                    end
                    entry.channels = #channels > 0 and channels or { "Trade" }
                    entry.defaultCD = type(m.defaultCD) == "number" and math.max(10, math.min(m.defaultCD, 300)) or 60
                    -- Validate tags array
                    local tags = {}
                    if type(m.tags) == "table" then
                        for _, t in ipairs(m.tags) do
                            if type(t) == "string" and #t <= 30 then
                                tags[#tags + 1] = t:sub(1, 30)
                            end
                        end
                    end
                    entry.tags = tags
                    entry.source = "discord"
                    entry.createdAt = time()
                    entry.id = self:GenerateID()
                    macros[#macros + 1] = entry
                end
            end
            if #macros == 0 then
                return nil, nil, "No valid macros in Discord import"
            end
            if #macros > 200 then
                return nil, nil, "Too many macros (" .. #macros .. "). Max 200 per import."
            end
            return importType, macros, nil
        end

        return importType, tbl, nil
    end

    -- Legacy formats (LibSerialize + LibDeflate)
    if kind ~= "Export" and kind ~= "Profile" then
        return nil, nil, "Unknown import type: [IB" .. kind .. "]. Type /ib help for supported formats."
    end

    if kind == "Export" then
        -- Single macro — reuse sync decode
        local ok, data = self:DecodeSyncPayload(payload)
        if not ok then
            return nil, nil, "Decode failed: " .. tostring(data)
        end
        data.source = "import"
        return "single", data, nil

    elseif kind == "Profile" then
        -- Profile — decode array of macros
        local decoded = LibDeflate:DecodeForPrint(payload)
        if not decoded then
            return nil, nil, "DecodeForPrint failed"
        end

        local decompressed = LibDeflate:DecompressDeflate(decoded)
        if not decompressed then
            return nil, nil, "DecompressDeflate failed"
        end

        local ok, data = LibSerialize:Deserialize(decompressed)
        if not ok then
            return nil, nil, "Deserialize failed: " .. tostring(data)
        end

        if type(data) ~= "table" or #data == 0 then
            return nil, nil, "No macros in profile"
        end

        -- Validate each entry
        for i, entry in ipairs(data) do
            if type(entry) ~= "table" or not entry.macrotext or not entry.channels then
                return nil, nil, "Invalid macro at position " .. i .. ": missing required fields"
            end
            entry.source = "import"
        end

        return "profile", data, nil
    end

    return nil, nil, "Unknown import type: " .. kind
end

--- Exports a single macro by ID. Opens the export dialog.
function Module:ExportMacro(macroId)
    local macro = self:GetMacro(macroId)
    if not macro then
        local cs = IBTools.colorString
        print(cs .. " [Export] Macro not found.")
        return
    end

    local encoded, err = self:EncodeMacroForSync(macro)
    if not encoded then
        local cs = IBTools.colorString
        print(cs .. " [Export] Encode failed: " .. tostring(err))
        return
    end

    local exportString = "[IBExport:1]" .. encoded
    self:ShowExportDialog(exportString)
end

--- Exports all macros as a profile string. Opens the export dialog.
function Module:ExportAllMacros()
    local exportString, err = self:EncodeProfileForExport()
    if not exportString then
        local cs = IBTools.colorString
        print(cs .. " [Export] " .. tostring(err))
        return
    end

    self:ShowExportDialog(exportString)
end

--- Shows the export dialog with a copyable encoded string.
function Module:ShowExportDialog(title, exportString)
    -- Support legacy single-arg call: ShowExportDialog(exportString)
    if exportString == nil then
        exportString = title
        title = nil
    end

    -- Lazy-create
    if not self.exportDialog then
        local StdUi = LibStub("StdUi")
        local dialog = StdUi:Window(UIParent, 420, 220, "Export")
        dialog:SetFrameStrata("DIALOG")
        dialog:SetFrameLevel(IBTools:GetNextFrameLevel())
        IBTools:RegisterWindow(dialog, nil)
        dialog:SetClampedToScreen(true)
        dialog:SetPoint("CENTER", UIParent, "CENTER", 0, 50)

        _G["IBMacrosExportDialog"] = dialog
        tinsert(UISpecialFrames, "IBMacrosExportDialog")

        local instrLabel = StdUi:Label(dialog, "Copy the string below (Ctrl+A then Ctrl+C):", nil, nil, 390, 14)
        instrLabel:SetPoint("TOPLEFT", dialog, "TOPLEFT", 15, -35)

        local mlBox = StdUi:MultiLineBox(dialog, 390, 120)
        mlBox:SetPoint("TOPLEFT", dialog, "TOPLEFT", 15, -53)

        local closeBtn = StdUi:Button(dialog, 80, 25, "Close")
        closeBtn:SetPoint("BOTTOMRIGHT", dialog, "BOTTOMRIGHT", -15, 10)
        closeBtn:SetScript("OnClick", function()
            dialog:Hide()
        end)

        self.exportDialog = dialog
        self.exportMlBox = mlBox
    end

    -- Update title
    if title then
        self.exportDialog.titlePanel.label:SetText(title)
    else
        local isProfile = exportString:find("^%[IBProfile:")
        self.exportDialog.titlePanel.label:SetText(isProfile and "Export All Macros" or "Export Macro")
    end

    self.exportMlBox.editBox:SetText(exportString)
    self.exportDialog:Show()

    -- Auto-select for copy
    C_Timer.After(0.05, function()
        if self.exportMlBox and self.exportMlBox.editBox then
            self.exportMlBox.editBox:SetFocus()
            self.exportMlBox.editBox:HighlightText(0, -1)
        end
    end)
end

--- Shows the import dialog with a paste area.
function Module:ShowImportDialog(title)
    -- Lazy-create
    if not self.importDialog then
        local StdUi = LibStub("StdUi")
        local dialog = StdUi:Window(UIParent, 420, 280, title or "Import")
        dialog:SetFrameStrata("DIALOG")
        dialog:SetFrameLevel(IBTools:GetNextFrameLevel())
        IBTools:RegisterWindow(dialog, nil)
        dialog:SetClampedToScreen(true)
        dialog:SetPoint("CENTER", UIParent, "CENTER", 0, 50)

        _G["IBMacrosImportDialog"] = dialog
        tinsert(UISpecialFrames, "IBMacrosImportDialog")

        local instrLabel = StdUi:Label(dialog, "Paste an import string below:", nil, nil, 390, 14)
        instrLabel:SetPoint("TOPLEFT", dialog, "TOPLEFT", 15, -35)

        local mlBox = StdUi:MultiLineBox(dialog, 390, 140)
        mlBox:SetPoint("TOPLEFT", dialog, "TOPLEFT", 15, -53)

        local errorLabel = StdUi:Label(dialog, "", nil, nil, 390, 14)
        errorLabel:SetPoint("TOPLEFT", mlBox, "BOTTOMLEFT", 0, -5)
        errorLabel:SetTextColor(1.0, 0.2, 0.2, 1.0)

        local importBtn = StdUi:Button(dialog, 80, 25, "Import")
        importBtn:SetPoint("BOTTOMRIGHT", dialog, "BOTTOMRIGHT", -15, 10)
        importBtn:SetScript("OnClick", function()
            self:ProcessImport()
        end)

        local cancelBtn = StdUi:Button(dialog, 80, 25, "Cancel")
        cancelBtn:SetPoint("BOTTOMLEFT", dialog, "BOTTOMLEFT", 15, 10)
        cancelBtn:SetScript("OnClick", function()
            dialog:Hide()
        end)

        self.importDialog = dialog
        self.importMlBox = mlBox
        self.importErrorLabel = errorLabel
    end

    -- Update title if provided
    if title then
        self.importDialog.titlePanel.label:SetText(title)
    end

    -- Clear fields on open
    self.importMlBox.editBox:SetText("")
    self.importErrorLabel:SetText("")
    self.importDialog:Show()
    self.importMlBox.editBox:SetFocus()
end

--- Bulk-imports macros. If replace is true, deletes all existing macros first.
--- Suppresses per-item table refresh and does a single refresh at the end.
function Module:BulkImportMacros(entries, replace)
    if replace then
        -- Clear all existing macros: cancel cooldowns, wipe array, reset keybind
        local macros = self:GetDB().global.macro
        for i = #macros, 1, -1 do
            self:CancelCooldown(macros[i].id)
            table.remove(macros, i)
        end
        self:SyncKeybindButton()
    end

    -- Temporarily hide macro window to suppress per-AddMacro refresh
    local wasShown = self.macroWindow and self.macroWindow:IsShown()
    if wasShown then
        self.macroWindow.suppressHide = true
        self.macroWindow:SetAlpha(0.5)
    end

    for _, entry in ipairs(entries) do
        self:AddMacro(entry)
    end

    -- Single refresh at end
    if wasShown then
        self.macroWindow.suppressHide = nil
        self.macroWindow:SetAlpha(1.0)
        self:RefreshMacroTable()
    end
end

--- How an order is called: "RUN-12", or the numbers of several of them.
function Module:OrderName(data)
    return data.order_numbers and table.concat(data.order_numbers, ", ") or data.order_number or data.num or "?"
end

--- What /order-export gives: everybody goes to the Group Inviter, and each customer to the Buyer Whisperer with what they are told.
--- A bot from before 1.3.0 says it only to the first customer. The Order Queue does it from here too.
function Module:LoadOrder(data)
    local function FullName(who) return who.name .. "-" .. who.realm end

    local everybody = data.all_invite_targets
    if not everybody then -- a text that has only who bought it and who boosts it
        everybody = { data.buyer }
        for _, booster in ipairs(data.boosters or {}) do everybody[#everybody + 1] = booster end
    end
    local names = {}
    for _, who in ipairs(everybody) do
        names[#names + 1] = FullName(who)
    end
    local targets = data.targets
    if not targets then
        targets = data.buyer and data.whisper_template and {{ name = FullName(data.buyer), message = data.whisper_template }} or {}
    end

    local inviter = IBTools:GetModule("IBGroupInviter", true)
    if inviter and #names > 0 then
        inviter:PreFillNames(names)
        inviter.inviteWindow:Show()
    end
    local whisperer = IBTools:GetModule("IBBuyerWhisperer", true)
    if whisperer and #targets > 0 then
        whisperer:PreFillTargets(targets)
        whisperer.whisperWindow:Show()
    end
    return #names, #targets
end

--- Processes the import from the import dialog's text field.
function Module:ProcessImport()
    local text = self.importMlBox.editBox:GetText() or ""
    local importType, data, err = self:DecodeImportPayload(text)

    if err then
        self.importErrorLabel:SetText(err)
        return
    end

    local cs = IBTools.colorString

    if importType == "single" then
        self:AddMacro(data)
        print(cs .. " [Import] Imported 1 macro.")
        self.importDialog:Hide()

    elseif importType == "profile" or importType == "discord" then
        local label = importType == "discord" and "Discord Import" or "Import Profile"
        -- Show replace/append confirmation
        local StdUi = LibStub("StdUi")
        local confirmDialog = StdUi:Confirm(label, #data .. " macros found.\n\nReplace all existing macros\nor append to current list?", {
            ok = {
                text = "Replace",
                onClick = function(btn)
                    self:BulkImportMacros(data, true)
                    print(cs .. " [" .. label .. "] Replaced with " .. #data .. " macro(s).")
                    btn.window:Hide()
                    self.importDialog:Hide()
                end,
            },
            cancel = {
                text = "Append",
                onClick = function(btn)
                    self:BulkImportMacros(data, false)
                    print(cs .. " [" .. label .. "] Appended " .. #data .. " macro(s).")
                    btn.window:Hide()
                    self.importDialog:Hide()
                end,
            },
        })
        self.importConfirmDialog = confirmDialog

    elseif importType == "order" then
        -- Route to Group Inviter + Buyer Whisperer
        self.importDialog:Hide()
        local people, customers = self:LoadOrder(data)
        print(cs .. " [Order] Loaded " .. self:OrderName(data) .. ": " .. people .. (people == 1 and " person, " or " people, ") .. customers .. " customer" .. (customers == 1 and "" or "s") .. ".")

    elseif importType == "payout" then
        -- Route to Mail Sender
        self.importDialog:Hide()
        local mailSender = IBTools:GetModule("IBMailSender", true)
        if mailSender and data.payouts then
            local lines = {}
            for _, p in ipairs(data.payouts) do
                lines[#lines + 1] = p.name .. "-" .. p.realm .. ":" .. p.amount
            end
            mailSender:PreFillRecipients(lines)
            if mailSender.mailWindow then mailSender.mailWindow:Show() end
        end
        print(cs .. " [Payout] Loaded " .. (data.payouts and #data.payouts or 0) .. " payout(s).")

    elseif importType == "gold" then
        -- Route to the Gold List, which reads it whole and says what is wrong with it
        self.importDialog:Hide()
        local goldList = IBTools:GetModule("IBGoldList", true)
        if goldList then
            goldList:Open()
            goldList:Load(text)
        end

    elseif importType == "roster" then
        -- Route to Group Inviter
        self.importDialog:Hide()
        local inviter = IBTools:GetModule("IBGroupInviter", true)
        if inviter and data.players then
            local names = {}
            for _, p in ipairs(data.players) do
                names[#names + 1] = p.name .. "-" .. p.realm
            end
            inviter:PreFillNames(names)
            if inviter.inviteWindow then inviter.inviteWindow:Show() end
        end
        print(cs .. " [Roster] Loaded " .. (data.players and #data.players or 0) .. " player(s).")

    elseif importType == "whisper" then
        -- Route to Buyer Whisperer
        self.importDialog:Hide()
        local whisperer = IBTools:GetModule("IBBuyerWhisperer", true)
        if whisperer and data.targets then
            whisperer:PreFillTargets(data.targets)
            if whisperer.whisperWindow then whisperer.whisperWindow:Show() end
        end
        print(cs .. " [Whisper] Loaded " .. (data.targets and #data.targets or 0) .. " target(s).")
    end
end

------------------------------------------------------------------------
-- Addon-to-Bot Export Generators (Story 8.2, AC: 4, 6, 10)
------------------------------------------------------------------------

function Module:ExportStats()
    local stats = IBTools.db.char.stats
    local payload = {
        version = 1,
        character = UnitName("player"),
        realm = GetRealmName(),
        macros_today = stats.macrosSentToday or 0,
        macros_total = stats.macrosSentTotal or 0,
        gold_sent_today = stats.goldSentToday or 0,
        gold_sent_total = stats.goldSentTotal or 0,
        timestamp = time(),
    }
    local json = self:JsonEncode(payload)
    local encoded = "[IBStats:1]" .. self:Base64Encode(json)
    self:ShowExportDialog("Stats Export", encoded)
end

function Module:ExportTradeLog()
    local trades = IBTools.db.char.tradeLog or {}
    local exportTrades = {}
    local limit = math.min(#trades, 100) -- last 100 entries
    for i = math.max(1, #trades - limit + 1), #trades do
        local t = trades[i]
        exportTrades[#exportTrades + 1] = {
            partner = t.playerName or t.partner or "Unknown",
            gold_in = t.theirGold or t.goldIn or 0,
            gold_out = t.myGold or t.goldOut or 0,
            items = t.items or {},
            timestamp = t.timestamp or 0,
        }
    end
    local payload = {
        version = 1,
        character = UnitName("player"),
        realm = GetRealmName(),
        trades = exportTrades,
    }
    local json = self:JsonEncode(payload)
    local encoded = "[IBTrades:1]" .. self:Base64Encode(json)
    self:ShowExportDialog("Trade Log Export", encoded)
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
    -- Initialize debounce timer handle (Story 1.8)
    self.previewDebounceTimer = nil
    -- Initialize UI runtime state (Story 1.9)
    self.macroWindow = nil
    self.macroTable = nil
    self.selectedMacroId = nil
    -- Initialize editor runtime state (Story 1.10)
    self.editorWindow = nil
    self.editingMacroId = nil
    -- Initialize sync runtime state (Story 1.11)
    self.syncTimers = {}
    self.syncInProgress = false
    self.syncTargetCount = 0
    self.syncSentCount = 0

    -- Reset runtime-only fields (runtime state, reset on login)
    for i = 1, #macros do
        macros[i].countdown = 0
        macros[i].icon = ""
    end

    for i = 1, #macros do
        self:PutItemLinksRight(macros[i])
    end

    -- Recompile all macros (WoW API availability changes after login)
    self:RecompileAllMacros()

    -- Create keybind button and sync to current main macro
    self:CreateKeybindButton()
    self:SyncKeybindButton()

    -- Daily reset check on login (Story 1.13)
    self:CheckDailyReset()

    -- Register BNet whisper listener for sync (Story 1.11)
    self:RegisterEvent("CHAT_MSG_BN_WHISPER", "OnBNetWhisper")

    -- Print load confirmation
    local cs = IBTools.colorString
    print(cs .. " [Macros] loaded — " .. #macros .. " macro(s) found.")
end

--- Cleans up all active cooldown timers on module disable (Story 1.5).
function Module:OnDisable()
    self:CancelAllCooldowns()
    self:CancelDebouncedPreview()
    self:CancelSync()
end
