-- InfinityBoostTools Core
-- Main addon initialization, slash commands, minimap button, and utilities.

local IBTools = LibStub("AceAddon-3.0"):NewAddon("InfinityBoostTools", "AceConsole-3.0", "AceEvent-3.0")
_G["InfinityBoostTools"] = IBTools

-- Constants (NOT in AceDB — these are runtime values)
IBTools.colorString = "|cff00d4ffIB|r"
IBTools.FRAME_LEVEL = 0

-- WoW API compatibility (renamed in modern WoW)
local GetAddonMetadata = C_AddOns and C_AddOns.GetAddOnMetadata or GetAddOnMetadata

-- Keybinding localization (must be globals for WoW Key Bindings UI display)
BINDING_HEADER_INFINITYBOOSTTOOLS = "InfinityBoost Tools"
_G["BINDING_NAME_CLICK IBMacrosKeybindButton:LeftButton"] = "Execute Main Macro"

------------------------------------------------------------------------
-- AceDB Defaults
------------------------------------------------------------------------

local defaults = {
    global = {
        version = 2,
        minimapIcon = {
            hide = false,
        },
        config = {
            reset_on_send = false,
        },
        macro = {},
        macroSettings = {
            defaultCooldown = 60,
            defaultChannel = "Trade",
            rotationEnabled = false,
            rotationMode = "sequential",
            rotationIndex = 1,
            lastRotationMacroId = "",
        },
        syncPassword = "IBSYNC",
        syncInterval = 2.0,
        syncTag = "ibsync",
    },
    char = {
        windowPositions = {},
        macroWindowPosition = nil,
        editMacroPosition = nil,
        stats = {
            macrosSentToday = 0,
            macrosSentTotal = 0,
            lastSendTimestamp = 0,
            lastResetDate = "",
            lastSentDate = nil,
            goldSentToday = 0,
            goldSentTotal = 0,
            sendHistory = {},
        },
        goldHistory = {},
        mailLog = {},
        mailLogMaxEntries = 1000,
        tradeLog = {},
        whisperLog = {},
    },
}

------------------------------------------------------------------------
-- Utility Functions
------------------------------------------------------------------------

function IBTools:GetNextFrameLevel()
    self.FRAME_LEVEL = self.FRAME_LEVEL + 1
    return self.FRAME_LEVEL
end

function IBTools:MigrateOldDatabaseSchema()
    local db = self.db

    if db.global.version < 2 then
        -- Rename totalMacrosSent → macrosSentTotal in all character profiles
        for _, charData in pairs(db.sv.char or {}) do
            if charData.stats and charData.stats.totalMacrosSent then
                charData.stats.macrosSentTotal = charData.stats.totalMacrosSent
                charData.stats.totalMacrosSent = nil
            end
        end
        db.global.version = 2
    end
end

------------------------------------------------------------------------
-- Currency Formatting (Story 2.4) — Shared utility for all modules
------------------------------------------------------------------------

--- Formats a copper amount as "Xg Ys Zc" (plain text).
--- Omits zero sub-units when higher units are present.
--- Returns "0c" for nil, negative, or non-number input.
function IBTools:FormatRawCurrency(copperAmount)
    if type(copperAmount) ~= "number" or copperAmount < 0 then
        return "0c"
    end

    copperAmount = math.floor(copperAmount)
    local gold = math.floor(copperAmount / 10000)
    local silver = math.floor((copperAmount % 10000) / 100)
    local copper = copperAmount % 100

    local parts = {}
    if gold > 0 then
        parts[#parts + 1] = gold .. "g"
    end
    if silver > 0 then
        parts[#parts + 1] = silver .. "s"
    end
    if copper > 0 or #parts == 0 then
        parts[#parts + 1] = copper .. "c"
    end

    return table.concat(parts, " ")
end

--- Formats a copper amount with WoW color codes: gold=|cffffd700, silver=|cffc0c0c0, copper=|cffb87333.
--- Same logic as FormatRawCurrency but each component is color-wrapped.
function IBTools:FormatRawCurrencyColored(copperAmount)
    if type(copperAmount) ~= "number" or copperAmount < 0 then
        return "|cffb873330c|r"
    end

    copperAmount = math.floor(copperAmount)
    local gold = math.floor(copperAmount / 10000)
    local silver = math.floor((copperAmount % 10000) / 100)
    local copper = copperAmount % 100

    local parts = {}
    if gold > 0 then
        parts[#parts + 1] = "|cffffd700" .. gold .. "g|r"
    end
    if silver > 0 then
        parts[#parts + 1] = "|cffc0c0c0" .. silver .. "s|r"
    end
    if copper > 0 or #parts == 0 then
        parts[#parts + 1] = "|cffb87333" .. copper .. "c|r"
    end

    return table.concat(parts, " ")
end

------------------------------------------------------------------------
-- Slash Command Dispatcher (global registration, NOT AceConsole)
------------------------------------------------------------------------

-- Module dispatch table: subcommand → { module name, display name }
local moduleDispatch = {
    macro   = { "IBMacros",         "Macros" },
    m       = { "IBMacros",         "Macros" },
    invite  = { "IBGroupInviter",   "Group Inviter" },
    inv     = { "IBGroupInviter",   "Group Inviter" },
    whisper = { "IBBuyerWhisperer", "Buyer Whisperer" },
    w       = { "IBBuyerWhisperer", "Buyer Whisperer" },
    mail    = { "IBMailSender",     "Mail Sender" },
    maillog = { "IBMailLog",        "Mail Log" },
    tradelog = { "IBTradeLog",      "Trade Log" },
    gold    = { "IBGoldPanel",      "Gold Panel" },
}

SLASH_IB1 = "/ib"
function SlashCmdList.IB(input)
    input = string.lower(strtrim(input or ""))
    local cmd, args = input:match("^(%S+)%s*(.*)")
    if not cmd then cmd = input end

    local addon = _G["InfinityBoostTools"]
    local cs = addon.colorString

    if cmd == "" or cmd == "help" then
        print(cs .. " Commands:")
        print("  /ib macro (m)     - Macro Manager")
        print("  /ib invite (inv)  - Group Inviter")
        print("  /ib whisper (w)   - Buyer Whisperer")
        print("  /ib mail          - Mail Sender")
        print("  /ib maillog       - Mail Log")
        print("  /ib tradelog      - Trade Log")
        print("  /ib gold          - Gold Panel")
        print("  /ib config        - Open Settings")
    elseif cmd == "config" then
        print(cs .. " [Settings] coming in a future update.")
    elseif moduleDispatch[cmd] then
        local entry = moduleDispatch[cmd]
        local mod = addon:GetModule(entry[1], true)
        if mod and mod.Toggle then
            mod:Toggle()
        else
            print(cs .. " [" .. entry[2] .. "] coming in a future update.")
        end
    else
        print(cs .. " Unknown command: " .. cmd .. ". Type /ib help for a list of commands.")
    end
end

------------------------------------------------------------------------
-- Minimap Button
------------------------------------------------------------------------

local menuFrame, menuList

function IBTools:DrawMinimapButton()
    local ldb = LibStub("LibDataBroker-1.1")
    local dataObj = ldb:NewDataObject("InfinityBoostTools", {
        type = "data source",
        icon = "Interface\\AddOns\\InfinityBoostTools\\media\\IBLogoNew",
        text = "IBTools",
        OnClick = function(_, button)
            if button == "LeftButton" then
                SlashCmdList.IB("macro")
            elseif button == "RightButton" then
                if menuFrame and EasyMenu then
                    EasyMenu(menuList, menuFrame, "cursor", 0, 0, "MENU")
                else
                    print(self.colorString .. " Right-click menu unavailable. Use /ib help for commands.")
                end
            end
        end,
        OnTooltipShow = function(tooltip)
            tooltip:AddLine("|cff00d4ffInfinityBoost Tools|r")
            tooltip:AddLine("Left-click: Open Macros")
            tooltip:AddLine("Right-click: Module Menu")
            tooltip:AddLine("|cff888888Version " .. (GetAddonMetadata and GetAddonMetadata("InfinityBoostTools", "Version") or "?") .. "|r")
        end,
    })

    -- Lazy-init dropdown menu frame (UIDropDownMenuTemplate may not exist in future WoW versions)
    if UIDropDownMenuTemplate then
        menuFrame = CreateFrame("Frame", "IBToolsMinimapMenu", UIParent, "UIDropDownMenuTemplate")
        menuList = {
            { text = "|cff00d4ffInfinityBoost Tools|r", isTitle = true, notCheckable = true },
            { text = "Macros", func = function() SlashCmdList.IB("macro") end, notCheckable = true },
            { text = "Group Inviter", func = function() SlashCmdList.IB("invite") end, notCheckable = true },
            { text = "Buyer Whisperer", func = function() SlashCmdList.IB("whisper") end, notCheckable = true },
            { text = "Mail Sender", func = function() SlashCmdList.IB("mail") end, notCheckable = true },
            { text = "Mail Log", func = function() SlashCmdList.IB("maillog") end, notCheckable = true },
            { text = "Trade Log", func = function() SlashCmdList.IB("tradelog") end, notCheckable = true },
            { text = "Gold Panel", func = function() SlashCmdList.IB("gold") end, notCheckable = true },
            { text = "Settings", func = function() SlashCmdList.IB("config") end, notCheckable = true },
            { text = "Close", func = function() CloseDropDownMenus() end, notCheckable = true },
        }
    end

    local dbicon = LibStub("LibDBIcon-1.0")
    dbicon:Register("InfinityBoostTools", dataObj, self.db.global.minimapIcon)
end

------------------------------------------------------------------------
-- Lifecycle
------------------------------------------------------------------------

function IBTools:OnInitialize()
    self.db = LibStub("AceDB-3.0"):New("InfinityBoostToolsDB", defaults, true)
    self:DrawMinimapButton()
    self:MigrateOldDatabaseSchema()
end

function IBTools:OnEnable()
    local version = GetAddonMetadata and GetAddonMetadata("InfinityBoostTools", "Version") or "?"
    print(self.colorString .. " v" .. version .. " loaded. Type /ib for help.")
end
