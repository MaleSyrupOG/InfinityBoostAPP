-- IBBuyerAlert - Buyer Notification System
-- Listens for incoming whispers, checks if content matches service keywords
-- from active macros, plays an alert sound, and flashes the minimap icon.
local IBTools = LibStub("AceAddon-3.0"):GetAddon("InfinityBoostTools")
local Module = IBTools:NewModule("IBBuyerAlert", "AceEvent-3.0", "AceTimer-3.0")

------------------------------------------------------------------------
-- Constants
------------------------------------------------------------------------

-- Default alert sound (WoW built-in ready check sound)
local ALERT_SOUND_ID = 8959  -- SOUNDKIT.RAID_WARNING

-- Keywords that suggest a buyer is interested (common boosting terms)
local DEFAULT_KEYWORDS = {
    "boost", "carry", "run", "price", "gold", "how much",
    "interested", "need", "want", "looking for", "lf ",
    "wts", "wtb", "mythic", "heroic", "raid", "dungeon",
    "key", "keystone", "arena", "rbg", "pvp", "leveling",
}

------------------------------------------------------------------------
-- Module Lifecycle
------------------------------------------------------------------------

function Module:OnInitialize()
end

function Module:OnEnable()
    self.alertEnabled = true

    -- Load settings from DB
    local settings = IBTools.db.char.buyerAlert
    if settings then
        self.alertEnabled = settings.enabled ~= false
        self.flashMinimap = settings.flashMinimap ~= false
    end

    if self.alertEnabled then
        self:RegisterEvent("CHAT_MSG_WHISPER", "OnWhisperReceived")
    end

    local cs = IBTools.colorString
    print(cs .. " [Buyer Alert] loaded" .. (self.alertEnabled and "" or " (disabled)") .. ".")
end

function Module:OnDisable()
    self:UnregisterEvent("CHAT_MSG_WHISPER")
    if self.flashTimer then
        self:CancelTimer(self.flashTimer)
        self.flashTimer = nil
    end
end

function Module:Toggle()
    -- Toggle enable/disable
    self.alertEnabled = not self.alertEnabled
    IBTools.db.char.buyerAlert.enabled = self.alertEnabled

    if self.alertEnabled then
        self:RegisterEvent("CHAT_MSG_WHISPER", "OnWhisperReceived")
    else
        self:UnregisterEvent("CHAT_MSG_WHISPER")
    end

    local cs = IBTools.colorString
    local state = self.alertEnabled and "|cff00ff00enabled|r" or "|cffff4444disabled|r"
    print(cs .. " [Buyer Alert] " .. state)
end

------------------------------------------------------------------------
-- Keyword Collection
------------------------------------------------------------------------

--- Collect service keywords from active macros in IBMacros.
local function CollectMacroKeywords()
    local macrosMod = IBTools:GetModule("IBMacros", true)
    if not macrosMod then return DEFAULT_KEYWORDS end

    local db = IBTools.db.global.macro
    if not db or #db == 0 then return DEFAULT_KEYWORDS end

    local keywords = {}
    local seen = {}

    -- Add default keywords first
    for _, kw in ipairs(DEFAULT_KEYWORDS) do
        local lower = kw:lower()
        if not seen[lower] then
            seen[lower] = true
            keywords[#keywords + 1] = lower
        end
    end

    -- Extract keywords from macro text
    for _, macro in ipairs(db) do
        if macro.enabled then
            local text = macro.macrotext or macro.text or ""
            -- Strip WoW formatting codes
            local clean = text:gsub("|c%x%x%x%x%x%x%x%x", ""):gsub("|r", ""):gsub("|H.-|h", ""):gsub("|h", "")
            clean = clean:gsub("%.%.", " "):gsub('"', " "):gsub("'", " ")
            for word in clean:gmatch("[%w']+") do
                local lower = word:lower()
                if #lower >= 4 and not seen[lower] then
                    seen[lower] = true
                    keywords[#keywords + 1] = lower
                end
            end
        end
    end

    return keywords
end

------------------------------------------------------------------------
-- Whisper Handler
------------------------------------------------------------------------

function Module:OnWhisperReceived(_, message, sender)
    if not self.alertEnabled then return end
    if not message or message == "" then return end

    local msgLower = message:lower()
    local keywords = CollectMacroKeywords()

    local matched = false
    for _, keyword in ipairs(keywords) do
        if msgLower:find(keyword, 1, true) then
            matched = true
            break
        end
    end

    if not matched then return end

    -- Play alert sound
    PlaySound(ALERT_SOUND_ID, "Master")

    -- Flash minimap icon
    if self.flashMinimap ~= false then
        self:FlashMinimapIcon()
    end

    -- Print notification in chat
    local cs = IBTools.colorString
    local displaySender = Ambiguate(sender, "short")
    print(cs .. " |cffffd700[Buyer Alert]|r Whisper from |cff00d4ff" .. displaySender .. "|r may be a buyer!")
end

------------------------------------------------------------------------
-- Minimap Flash
------------------------------------------------------------------------

function Module:FlashMinimapIcon()
    local dbicon = LibStub("LibDBIcon-1.0", true)
    if not dbicon then return end

    local button = dbicon:GetMinimapButton("InfinityBoostTools")
    if not button then return end

    -- Cancel any existing flash
    if self.flashTimer then
        self:CancelTimer(self.flashTimer)
        self.flashTimer = nil
    end

    local flashCount = 0
    local maxFlashes = 6  -- 3 on/off cycles

    self.flashTimer = self:ScheduleRepeatingTimer(function()
        flashCount = flashCount + 1
        if flashCount > maxFlashes then
            -- Reset to normal
            button:SetAlpha(1.0)
            Module:CancelTimer(Module.flashTimer)
            Module.flashTimer = nil
            return
        end

        if flashCount % 2 == 1 then
            button:SetAlpha(0.2)
        else
            button:SetAlpha(1.0)
        end
    end, 0.3)
end
