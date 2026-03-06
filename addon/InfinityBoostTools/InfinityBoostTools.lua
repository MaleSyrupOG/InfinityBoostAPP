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
        tradeLogMaxEntries = 1000,
        whisperLog = {},
        -- Addon verification (character linking)
        verified = false,
        verifyToken = nil,
        verifiedCharacter = nil,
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
-- Character Verification & Addon Lockout
------------------------------------------------------------------------

local REGION_MAP = { [1] = "US", [2] = "KR", [3] = "EU", [4] = "TW", [5] = "CN" }

function IBTools:RequireVerified()
    if self.db and self.db.char.verified then
        return true
    end
    print(self.colorString .. " You must verify your character first. Type |cff00d4ff/ib verify|r")
    return false
end

function IBTools:GenerateVerifyToken()
    local name = UnitName("player")
    local realm = GetRealmName()
    local regionId = GetCurrentRegion and GetCurrentRegion() or 3
    local region = REGION_MAP[regionId] or "EU"
    local faction = UnitFactionGroup("player") or "Horde"
    local code = string.format("%06x", math.random(0, 0xFFFFFF))
    return "IBV-" .. name .. "-" .. realm .. "-" .. region .. "-" .. faction .. "-" .. code, code
end

function IBTools:ShowCopyDialog(title, text, instruction)
    if not self._copyDialog then
        local StdUi = LibStub("StdUi")
        local dialog = StdUi:Window(UIParent, 500, 180, title or "Copy")
        dialog:SetFrameStrata("DIALOG")
        dialog:SetFrameLevel(self:GetNextFrameLevel())
        dialog:SetClampedToScreen(true)
        dialog:SetPoint("CENTER", UIParent, "CENTER", 0, 50)

        _G["IBCopyDialog"] = dialog
        tinsert(UISpecialFrames, "IBCopyDialog")

        local instrLabel = StdUi:Label(dialog, instruction or "Copy the text below (Ctrl+A then Ctrl+C):", nil, nil, 470, 14)
        instrLabel:SetPoint("TOPLEFT", dialog, "TOPLEFT", 15, -35)

        local editBox = StdUi:EditBox(dialog, 470, 28)
        editBox:SetPoint("TOPLEFT", dialog, "TOPLEFT", 15, -55)

        local discordLabel = StdUi:Label(dialog, "", nil, nil, 470, 30)
        discordLabel:SetPoint("TOPLEFT", editBox, "BOTTOMLEFT", 0, -10)

        local closeBtn = StdUi:Button(dialog, 80, 25, "Close")
        closeBtn:SetPoint("BOTTOMRIGHT", dialog, "BOTTOMRIGHT", -15, 10)
        closeBtn:SetScript("OnClick", function() dialog:Hide() end)

        self._copyDialog = dialog
        self._copyEditBox = editBox
        self._copyInstrLabel = instrLabel
        self._copyDiscordLabel = discordLabel
    end

    self._copyDialog.titlePanel.label:SetText(title or "Copy")
    if instruction then
        self._copyInstrLabel:SetText(instruction)
    end
    self._copyEditBox:SetText(text or "")
    self._copyDialog:Show()

    -- Auto-select for easy copy
    C_Timer.After(0.05, function()
        if self._copyEditBox then
            self._copyEditBox:SetFocus()
            self._copyEditBox:HighlightText(0, -1)
        end
    end)

    return self._copyDiscordLabel
end

function IBTools:HandleVerifyCommand()
    if self.db.char.verified then
        local char = self.db.char.verifiedCharacter or "Unknown"
        print(self.colorString .. " Already verified as |cff00d4ff" .. char .. "|r.")
        return
    end

    -- Reuse existing token if available
    local token, code
    if self.db.char.verifyToken then
        token = self.db.char.verifyToken
    else
        token, code = self:GenerateVerifyToken()
        self.db.char.verifyToken = token
        self.db.char._verifyCode = code
    end

    local discordCmd = "/verify-character " .. token
    local label = self:ShowCopyDialog(
        "Character Verification",
        discordCmd,
        "Copy this and paste it in Discord:"
    )
    if label then
        label:SetText("|cff888888After verifying in Discord, you'll get an unlock code.\nType /ib unlock <code> to activate the addon.|r")
    end

    print(self.colorString .. " Verification token generated. Copy it from the dialog window.")
end

function IBTools:HandleUnlockCommand(args)
    if self.db.char.verified then
        print(self.colorString .. " Addon is already unlocked.")
        return
    end

    if not args or args == "" then
        print(self.colorString .. " Usage: /ib unlock IBOK-xxxxxx-timestamp")
        return
    end

    -- Parse unlock code: IBOK-{code}-{timestamp} (case-insensitive, input is lowercased by dispatcher)
    local prefix, code, timestamp = args:match("^([Ii][Bb][Oo][Kk])-([0-9a-fA-F]+)-(%d+)$")
    if not prefix or not code then
        print(self.colorString .. " Invalid unlock code format.")
        return
    end

    -- Validate code matches the stored verify token's random portion
    local storedCode = self.db.char._verifyCode
    if not storedCode then
        print(self.colorString .. " No pending verification. Run /ib verify first.")
        return
    end

    if code:lower() ~= storedCode:lower() then
        print(self.colorString .. " Unlock code does not match your verification token.")
        return
    end

    -- Unlock!
    self.db.char.verified = true
    self.db.char.verifiedCharacter = UnitName("player") .. "-" .. GetRealmName()

    print(self.colorString .. " Addon unlocked for |cff00d4ff" .. self.db.char.verifiedCharacter .. "|r. All features enabled!")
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

    -- Commands that bypass verification gate
    if cmd == "" or cmd == "help" then
        print(cs .. " Commands:")
        print("  /ib verify        - Generate character verification token")
        print("  /ib unlock <code> - Unlock addon with Discord verification code")
        print("  /ib macro (m)     - Macro Manager")
        print("  /ib invite (inv)  - Group Inviter")
        print("  /ib whisper (w)   - Buyer Whisperer")
        print("  /ib mail          - Mail Sender")
        print("  /ib maillog       - Mail Log")
        print("  /ib tradelog      - Trade Log")
        print("  /ib gold          - Gold Panel")
        print("  /ib import        - Import Discord/addon strings")
        print("  /ib pricelist     - Import price list from Discord")
        print("  /ib settings      - Open Settings")
        print("  /ib version       - Show addon version")
        return
    elseif cmd == "verify" then
        addon:HandleVerifyCommand()
        return
    elseif cmd == "unlock" then
        addon:HandleUnlockCommand(args)
        return
    elseif cmd == "version" then
        local ver = GetAddonMetadata and GetAddonMetadata("InfinityBoostTools", "Version") or "?"
        print(cs .. " v" .. ver)
        return
    end

    -- All other commands require verification
    if not addon:RequireVerified() then return end

    -- Import commands — open import dialog directly with contextual title
    local IMPORT_TITLES = {
        import    = "Import (Auto-detect)",
        pricelist = "Import Price List from Discord",
        pl        = "Import Price List from Discord",
        order     = "Import Order Data",
        payout    = "Import Payout List",
        roster    = "Import Boost Roster",
    }
    if IMPORT_TITLES[cmd] then
        local mod = addon:GetModule("IBMacros", true)
        if mod and mod.ShowImportDialog then
            mod:ShowImportDialog(IMPORT_TITLES[cmd])
        end
        return
    end

    -- Export commands (addon -> bot)
    if cmd == "stats" and args == "export" then
        local mod = addon:GetModule("IBMacros", true)
        if mod and mod.ExportStats then mod:ExportStats() end
        return
    elseif cmd == "tradelog" and args == "export" then
        local mod = addon:GetModule("IBMacros", true)
        if mod and mod.ExportTradeLog then mod:ExportTradeLog() end
        return
    elseif cmd == "gold" and args == "export" then
        local mod = addon:GetModule("IBMacros", true)
        if mod and mod.ExportGold then mod:ExportGold() end
        return
    end

    if cmd == "config" or cmd == "settings" then
        addon:ToggleSettings()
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

local popupMenu

local MENU_ITEMS = {
    { label = "Macros",           cmd = "macro" },
    { label = "Group Inviter",    cmd = "invite" },
    { label = "Buyer Whisperer",  cmd = "whisper" },
    { label = "Mail Sender",      cmd = "mail" },
    { label = "Mail Log",         cmd = "maillog" },
    { label = "Trade Log",        cmd = "tradelog" },
    { label = "Gold Panel",       cmd = "gold" },
    { separator = true },
    { label = "Settings",         cmd = "config" },
}

function IBTools:CreatePopupMenu()
    if popupMenu then return popupMenu end

    local StdUi = LibStub("StdUi")
    local ITEM_HEIGHT = 22
    local ITEM_WIDTH = 150
    local PADDING = 6
    local contentHeight = 0

    local frame = CreateFrame("Frame", "IBToolsPopupMenu", UIParent, "BackdropTemplate")
    frame:SetFrameStrata("TOOLTIP")
    frame:SetClampedToScreen(true)
    frame:SetSize(ITEM_WIDTH + PADDING * 2, 10)
    StdUi:ApplyBackdrop(frame)
    frame:Hide()

    -- Close when clicking elsewhere
    frame:SetScript("OnShow", function()
        frame:SetScript("OnUpdate", function(self)
            if not MouseIsOver(self) and IsMouseButtonDown("LeftButton") then
                self:Hide()
            end
        end)
    end)
    frame:SetScript("OnHide", function(self)
        self:SetScript("OnUpdate", nil)
    end)

    -- Title
    local title = StdUi:Label(frame, "|cff00d4ffInfinityBoost Tools|r", nil, nil, ITEM_WIDTH, 16)
    title:SetPoint("TOP", frame, "TOP", 0, -PADDING)
    title:SetJustifyH("CENTER")
    contentHeight = contentHeight + 16 + PADDING

    -- Menu items
    for _, item in ipairs(MENU_ITEMS) do
        if item.separator then
            local sep = frame:CreateTexture(nil, "ARTWORK")
            sep:SetColorTexture(0.3, 0.3, 0.3, 0.8)
            sep:SetHeight(1)
            sep:SetPoint("TOPLEFT", frame, "TOPLEFT", PADDING, -(contentHeight + 4))
            sep:SetPoint("TOPRIGHT", frame, "TOPRIGHT", -PADDING, -(contentHeight + 4))
            contentHeight = contentHeight + 9
        else
            local btn = StdUi:Button(frame, ITEM_WIDTH, ITEM_HEIGHT, item.label)
            btn:SetPoint("TOP", frame, "TOP", 0, -contentHeight)
            btn:SetScript("OnClick", function()
                frame:Hide()
                SlashCmdList.IB(item.cmd)
            end)
            contentHeight = contentHeight + ITEM_HEIGHT + 2
        end
    end

    frame:SetSize(ITEM_WIDTH + PADDING * 2, contentHeight + PADDING)
    popupMenu = frame
    return frame
end

function IBTools:ShowPopupMenu()
    local menu = self:CreatePopupMenu()
    if menu:IsShown() then
        menu:Hide()
        return
    end
    -- Position at cursor
    local x, y = GetCursorPosition()
    local scale = UIParent:GetEffectiveScale()
    menu:ClearAllPoints()
    menu:SetPoint("TOPLEFT", UIParent, "BOTTOMLEFT", x / scale, y / scale)
    menu:Show()
end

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
                IBTools:ShowPopupMenu()
            end
        end,
        OnTooltipShow = function(tooltip)
            tooltip:AddLine("|cff00d4ffInfinityBoost Tools|r")
            tooltip:AddLine("Left-click: Open Macros")
            tooltip:AddLine("Right-click: Module Menu")
            tooltip:AddLine("|cff888888Version " .. (GetAddonMetadata and GetAddonMetadata("InfinityBoostTools", "Version") or "?") .. "|r")
        end,
    })

    local dbicon = LibStub("LibDBIcon-1.0")
    dbicon:Register("InfinityBoostTools", dataObj, self.db.global.minimapIcon)
end

------------------------------------------------------------------------
-- Settings Panel
------------------------------------------------------------------------

function IBTools:ToggleSettings()
    if self.settingsWindow and self.settingsWindow:IsShown() then
        self.settingsWindow:Hide()
        return
    end

    if not self.settingsWindow then
        self:DrawSettingsPanel()
    end

    self:RefreshSettingsPanel()
    self.settingsWindow:Show()
end

function IBTools:DrawSettingsPanel()
    local StdUi = LibStub("StdUi")
    local window = StdUi:Window(UIParent, 400, 580, "|cff00d4ffInfinityBoost|r Settings")
    window:SetFrameLevel(IBTools:GetNextFrameLevel())
    window:SetClampedToScreen(true)
    _G["IBSettingsWindow"] = window
    tinsert(UISpecialFrames, "IBSettingsWindow")

    local pos = self.db.char.windowPositions.settings
    if pos and pos[1] then
        window:ClearAllPoints()
        window:SetPoint(pos[1], UIParent, pos[2], pos[3], pos[4])
    else
        window:SetPoint("CENTER", UIParent, "CENTER", 0, 0)
    end

    window:HookScript("OnDragStop", function(frame)
        local point, _, relativePoint, xOfs, yOfs = frame:GetPoint()
        self.db.char.windowPositions.settings = { point, relativePoint, xOfs, yOfs }
    end)

    local contentWidth = 370
    local yOffset = -35

    -- Section: General
    local generalHeader = StdUi:Label(window, "|cff00d4ffGeneral|r", 14)
    generalHeader:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)
    yOffset = yOffset - 22

    -- Minimap icon toggle
    local minimapCheck = StdUi:Checkbox(window, "Show minimap icon")
    minimapCheck:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)
    minimapCheck:SetChecked(not self.db.global.minimapIcon.hide)
    minimapCheck:HookScript("OnClick", function()
        self.db.global.minimapIcon.hide = not minimapCheck:GetChecked()
        local dbicon = LibStub("LibDBIcon-1.0")
        if self.db.global.minimapIcon.hide then
            dbicon:Hide("InfinityBoostTools")
        else
            dbicon:Show("InfinityBoostTools")
        end
    end)
    yOffset = yOffset - 28

    -- Section: Macro Settings
    local macroHeader = StdUi:Label(window, "|cff00d4ffMacro Settings|r", 14)
    macroHeader:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)
    yOffset = yOffset - 22

    -- Default cooldown
    local cdLabel = StdUi:Label(window, "Default cooldown (seconds):")
    cdLabel:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)

    local cdBox = StdUi:EditBox(window, 60, 24, "")
    cdBox:SetPoint("LEFT", cdLabel, "RIGHT", 10, 0)
    cdBox:SetNumeric(true)
    cdBox:HookScript("OnEditFocusLost", function(box)
        local val = tonumber(box:GetText())
        if val and val >= 0 then
            self.db.global.macroSettings.defaultCooldown = val
        else
            box:SetText(tostring(self.db.global.macroSettings.defaultCooldown))
        end
    end)
    self._settingsCdBox = cdBox
    yOffset = yOffset - 30

    -- Default channel
    local chanLabel = StdUi:Label(window, "Default channel:")
    chanLabel:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)

    local chanOptions = {
        { text = "Trade", value = "Trade" },
        { text = "Services", value = "Services" },
        { text = "General", value = "General" },
        { text = "Say", value = "SAY" },
        { text = "Yell", value = "YELL" },
        { text = "Party", value = "PARTY" },
        { text = "Guild", value = "GUILD" },
    }
    local chanDropdown = StdUi:Dropdown(window, 120, 24, chanOptions)
    chanDropdown:SetPoint("LEFT", chanLabel, "RIGHT", 10, 0)
    chanDropdown.OnValueChanged = function(_, val)
        self.db.global.macroSettings.defaultChannel = val
    end
    self._settingsChanDropdown = chanDropdown
    yOffset = yOffset - 30

    -- Rotation enabled
    local rotCheck = StdUi:Checkbox(window, "Enable macro rotation")
    rotCheck:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)
    rotCheck:HookScript("OnClick", function()
        self.db.global.macroSettings.rotationEnabled = rotCheck:GetChecked()
    end)
    self._settingsRotCheck = rotCheck
    yOffset = yOffset - 28

    -- Rotation mode
    local rotLabel = StdUi:Label(window, "Rotation mode:")
    rotLabel:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)

    local rotOptions = {
        { text = "Sequential", value = "sequential" },
        { text = "Random", value = "random" },
    }
    local rotDropdown = StdUi:Dropdown(window, 120, 24, rotOptions)
    rotDropdown:SetPoint("LEFT", rotLabel, "RIGHT", 10, 0)
    rotDropdown.OnValueChanged = function(_, val)
        self.db.global.macroSettings.rotationMode = val
    end
    self._settingsRotDropdown = rotDropdown
    yOffset = yOffset - 35

    -- Section: Sync Settings
    local syncHeader = StdUi:Label(window, "|cff00d4ffBNet Sync|r", 14)
    syncHeader:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)
    yOffset = yOffset - 22

    -- Sync password
    local pwLabel = StdUi:Label(window, "Sync password:")
    pwLabel:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)

    local pwBox = StdUi:EditBox(window, 120, 24, "")
    pwBox:SetPoint("LEFT", pwLabel, "RIGHT", 10, 0)
    pwBox:HookScript("OnEditFocusLost", function(box)
        local pw = box:GetText()
        if pw and pw ~= "" then
            self.db.global.syncPassword = pw
            if _G.IBMacrosDB then
                _G.IBMacrosDB.syncPassword = pw
            end
        else
            box:SetText(self.db.global.syncPassword)
        end
    end)
    self._settingsPwBox = pwBox
    yOffset = yOffset - 30

    -- Sync interval
    local intLabel = StdUi:Label(window, "Sync interval (seconds):")
    intLabel:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)

    local intBox = StdUi:EditBox(window, 60, 24, "")
    intBox:SetPoint("LEFT", intLabel, "RIGHT", 10, 0)
    intBox:SetNumeric(true)
    intBox:HookScript("OnEditFocusLost", function(box)
        local val = tonumber(box:GetText())
        if val and val >= 0.5 then
            self.db.global.syncInterval = val
            if _G.IBMacrosDB then
                _G.IBMacrosDB.syncInterval = val
            end
        else
            box:SetText(tostring(self.db.global.syncInterval))
        end
    end)
    self._settingsIntBox = intBox
    yOffset = yOffset - 30

    -- Sync tag
    local tagLabel = StdUi:Label(window, "BNet friend note tag:")
    tagLabel:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)

    local tagBox = StdUi:EditBox(window, 100, 24, "")
    tagBox:SetPoint("LEFT", tagLabel, "RIGHT", 10, 0)
    tagBox:HookScript("OnEditFocusLost", function(box)
        local val = box:GetText()
        if val and val ~= "" then
            self.db.global.syncTag = val
        else
            box:SetText(self.db.global.syncTag)
        end
    end)
    self._settingsTagBox = tagBox
    yOffset = yOffset - 35

    -- Section: Log Settings
    local logHeader = StdUi:Label(window, "|cff00d4ffLog Settings|r", 14)
    logHeader:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)
    yOffset = yOffset - 22

    -- Mail log retention
    local mailRetLabel = StdUi:Label(window, "Mail log max entries:")
    mailRetLabel:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)

    local mailRetBox = StdUi:EditBox(window, 60, 24, "")
    mailRetBox:SetPoint("LEFT", mailRetLabel, "RIGHT", 10, 0)
    mailRetBox:SetNumeric(true)
    mailRetBox:HookScript("OnEditFocusLost", function(box)
        local val = tonumber(box:GetText())
        if val and val >= 100 and val <= 10000 then
            self.db.char.mailLogMaxEntries = val
        else
            box:SetText(tostring(self.db.char.mailLogMaxEntries or 1000))
        end
    end)
    self._settingsMailRetBox = mailRetBox
    yOffset = yOffset - 30

    -- Trade log retention
    local tradeRetLabel = StdUi:Label(window, "Trade log max entries:")
    tradeRetLabel:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)

    local tradeRetBox = StdUi:EditBox(window, 60, 24, "")
    tradeRetBox:SetPoint("LEFT", tradeRetLabel, "RIGHT", 10, 0)
    tradeRetBox:SetNumeric(true)
    tradeRetBox:HookScript("OnEditFocusLost", function(box)
        local val = tonumber(box:GetText())
        if val and val >= 100 and val <= 10000 then
            self.db.char.tradeLogMaxEntries = val
        else
            box:SetText(tostring(self.db.char.tradeLogMaxEntries or 1000))
        end
    end)
    self._settingsTradeRetBox = tradeRetBox
    yOffset = yOffset - 35

    -- Section: Discord Integration
    local discordHeader = StdUi:Label(window, "|cff00d4ffDiscord Integration|r", 14)
    discordHeader:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)
    yOffset = yOffset - 22

    -- Verification status (read-only)
    local verifyStatusLabel = StdUi:Label(window, "Status:")
    verifyStatusLabel:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)

    local verifyStatusValue = StdUi:Label(window, "", nil, nil, 250, 14)
    verifyStatusValue:SetPoint("LEFT", verifyStatusLabel, "RIGHT", 10, 0)
    self._settingsVerifyStatus = verifyStatusValue
    yOffset = yOffset - 22

    -- Linked character (read-only)
    local charLabel = StdUi:Label(window, "Character:")
    charLabel:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)

    local charValue = StdUi:Label(window, "", nil, nil, 250, 14)
    charValue:SetPoint("LEFT", charLabel, "RIGHT", 10, 0)
    self._settingsCharValue = charValue
    yOffset = yOffset - 28

    -- Verify / Re-verify button
    local verifyBtn = StdUi:Button(window, 120, 25, "Verify Character")
    verifyBtn:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)
    verifyBtn:SetScript("OnClick", function()
        self:HandleVerifyCommand()
    end)
    self._settingsVerifyBtn = verifyBtn

    -- Reset verification button (for re-verify)
    local resetBtn = StdUi:Button(window, 120, 25, "Reset & Re-verify")
    resetBtn:SetPoint("LEFT", verifyBtn, "RIGHT", 10, 0)
    resetBtn:SetScript("OnClick", function()
        self.db.char.verified = false
        self.db.char.verifyToken = nil
        self.db.char._verifyCode = nil
        self.db.char.verifiedCharacter = nil
        self:RefreshSettingsPanel()
        self:HandleVerifyCommand()
    end)
    self._settingsResetBtn = resetBtn

    self.settingsWindow = window
    window:Hide()
end

function IBTools:RefreshSettingsPanel()
    local settings = self.db.global.macroSettings
    self._settingsCdBox:SetText(tostring(settings.defaultCooldown))
    self._settingsChanDropdown:SetValue(settings.defaultChannel)
    self._settingsRotCheck:SetChecked(settings.rotationEnabled)
    self._settingsRotDropdown:SetValue(settings.rotationMode)
    self._settingsPwBox:SetText(self.db.global.syncPassword)
    self._settingsIntBox:SetText(tostring(self.db.global.syncInterval))
    self._settingsTagBox:SetText(self.db.global.syncTag or "ibsync")
    self._settingsMailRetBox:SetText(tostring(self.db.char.mailLogMaxEntries or 1000))
    self._settingsTradeRetBox:SetText(tostring(self.db.char.tradeLogMaxEntries or 1000))

    -- Discord integration status
    if self.db.char.verified then
        self._settingsVerifyStatus:SetText("|cff00ff00Verified|r")
        self._settingsCharValue:SetText("|cff00d4ff" .. (self.db.char.verifiedCharacter or "Unknown") .. "|r")
        self._settingsVerifyBtn:Disable()
    else
        self._settingsVerifyStatus:SetText("|cffff4444Not verified|r")
        self._settingsCharValue:SetText("|cff888888None|r")
        self._settingsVerifyBtn:Enable()
    end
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
