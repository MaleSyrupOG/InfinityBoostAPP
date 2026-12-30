-- InfinityBoostTools Core
-- Main addon initialization, slash commands, minimap button, and utilities.

local IBTools = LibStub("AceAddon-3.0"):NewAddon("InfinityBoostTools", "AceConsole-3.0", "AceEvent-3.0")
_G["InfinityBoostTools"] = IBTools

-- Constants (NOT in AceDB — these are runtime values)
IBTools.colorString = "|cff00d4ffIB|r"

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
        macro = {},
        macroSettings = {
            defaultCooldown = 60,
            defaultChannel = "Trade",
            rotationEnabled = false,
            rotationMode = "sequential",
            rotationIndex = 1,
        },
        syncPassword = "IBSYNC",
        syncInterval = 2.0,
        syncTag = "ibsync",
        payoutSettings = {
            boosterRate = 0.65,
        },
        -- Of all the characters of the account: what one of them sent, the others do not send again
        goldMail = { rows = {}, lists = {} },
        arrivedMail = {},
    },
    char = {
        windowPositions = {},
        stats = {
            macrosSentToday = 0,
            macrosSentTotal = 0,
            lastSendTimestamp = 0,
            lastResetDate = "",
            goldSentToday = 0,
            goldSentTotal = 0,
            goldReceivedToday = 0,
            goldReceivedTotal = 0,
            tradesCompletedToday = 0,
            tradesCompletedTotal = 0,
            whispersSentToday = 0,
            whispersSentTotal = 0,
            invitesSentToday = 0,
            invitesSentTotal = 0,
            sendHistory = {},
            dailyHistory = {},
        },
        mailLog = {},
        mailLogMaxEntries = 1000,
        tradeLog = {},
        tradeLogMaxEntries = 1000,
        whisperLog = {},
        -- Addon verification (character linking)
        verified = false,
        verifiedCharacter = nil,
        -- Live orders (companion app)
        liveOrders = {},
        liveOrdersLastUpdate = 0,
        -- Macro performance tracking
        macroPerformance = {},
        -- Order queue
        orderQueue = {},
        orderQueueIndex = 0,
        -- Buyer alert settings
        buyerAlert = {
            enabled = true,
            flashMinimap = true,
        },
    },
}

------------------------------------------------------------------------
-- Utility Functions
------------------------------------------------------------------------

-- Until version 1.4.0 these three wrote their size, and the first versions their place too, with another name than their place of now
local OLD_NAMES = { groupinviter = "inviter", buyerwhisperer = "whisper", mailsender = "mailSender" }

--- The first versions wrote "UIParent" after the point. The next ones wrote the size in the same places as now, over the last number of it:
--- nobody knows where that window was, so it goes to the middle.
local function AsItIsWrittenNow(place)
    if not place or place[2] ~= "UIParent" then return place end
    if place[6] then return { "CENTER", "CENTER", 0, 0, place[5], place[6] } end
    return { place[1], place[3], place[4], place[5] }
end

--- What an older version saved: with the name of now, and as it is written now.
local function TakeWhatIsOld(places, posKey)
    local name = OLD_NAMES[posKey]
    local pos, old = AsItIsWrittenNow(places[posKey]), name and AsItIsWrittenNow(places[name])
    if pos and old and old[5] and old[6] then -- the size that somebody left was written there
        pos[5], pos[6] = old[5], old[6]
    end
    places[posKey] = pos or old
    if name then places[name] = nil end
end

--- Write down where somebody left a window, and its size.
function IBTools:SaveWindow(window, posKey)
    local point, _, relativePoint, xOfs, yOfs = window:GetPoint()
    self.db.char.windowPositions[posKey] = {
        point, relativePoint, xOfs, yOfs, math.floor(window:GetWidth()), math.floor(window:GetHeight()),
    }
end

--- Put a window where it was left, as big as it was, and save its position+size on drag.
--- @param window Frame  The window, of IBTools.UI
--- @param posKey string|nil  Key in db.char.windowPositions (nil = skip position persistence)
function IBTools:RegisterWindow(window, posKey)
    if not posKey then
        -- No position key — ensure window has at least a default position
        if not window:GetPoint() then
            window:SetPoint("CENTER", UIParent, "CENTER", 0, 0)
        end
        return
    end

    -- Restore saved position (and size if available)
    TakeWhatIsOld(self.db.char.windowPositions, posKey)
    local pos = self.db.char.windowPositions[posKey]
    if pos and pos[1] then
        window:ClearAllPoints()
        window:SetPoint(pos[1], UIParent, pos[2], pos[3], pos[4])
        if pos[5] and pos[6] then
            window:SetSize(pos[5], pos[6])
        end
    elseif not window:GetPoint() then
        -- No saved data and no position set by caller — default to center
        window:SetPoint("CENTER", UIParent, "CENTER", 0, 0)
    end

    window:HookScript("OnDragStop", function(frame) IBTools:SaveWindow(frame, posKey) end)
end

--- The time of the game, which is the same in every computer.
function IBTools:Now()
    return GetServerTime and GetServerTime() or time()
end

--- A realm as the game writes it after a name: without its spaces and hyphens.
local function RealmOfAName(realm)
    return ((realm or ""):gsub("[%s%-]", ""))
end
IBTools.RealmOfAName = RealmOfAName -- whom it invites and to whom it whispers too

--- "Name-Realm" of this character.
function IBTools:WhoAmI()
    return (UnitName("player") or "?") .. "-" .. RealmOfAName(GetNormalizedRealmName and GetNormalizedRealmName() or GetRealmName())
end

--- Who a mail goes to, as the game takes it. A name has no hyphen, and a realm can have one: Azjol-Nerub.
function IBTools:MailTarget(fullName)
    local name, realm = fullName:match("^(.-)%s*%-%s*(.+)$")
    if not name then return fullName end
    return name .. "-" .. RealmOfAName(realm)
end

--- A button that can be pressed or not.
function IBTools:SetEnabled(button, yes)
    if yes then button:Enable() else button:Disable() end
end

--- 80000 as 80,000
function IBTools:WithCommas(amount)
    local text = string.format("%d", amount)
    local parts = 1
    while parts > 0 do
        text, parts = text:gsub("^(%-?%d+)(%d%d%d)", "%1,%2")
    end
    return text
end

function IBTools:FormatGoldShort(amount)
    if not amount or amount == 0 then return "0g" end
    local sign = ""
    if amount < 0 then
        sign = "-"
        amount = math.abs(amount)
    end
    if amount >= 1000000 then
        return sign .. string.format("%.1fM", amount / 1000000)
    elseif amount >= 1000 then
        return sign .. string.format("%.0fk", amount / 1000)
    end
    return sign .. tostring(amount) .. "g"
end

function IBTools:RecordDailyStats()
    local stats = self.db.char.stats
    local today = date("%Y-%m-%d")

    if stats.lastResetDate == today then return end

    -- Snapshot yesterday's counters into dailyHistory (if we have data)
    if stats.lastResetDate and stats.lastResetDate ~= "" then
        local snapshot = {
            date = stats.lastResetDate,
            macrosSent = stats.macrosSentToday or 0,
            goldSent = stats.goldSentToday or 0,
            goldReceived = stats.goldReceivedToday or 0,
            trades = stats.tradesCompletedToday or 0,
            whispersSent = stats.whispersSentToday or 0,
            invitesSent = stats.invitesSentToday or 0,
        }
        snapshot.netGold = snapshot.goldReceived - snapshot.goldSent

        if not stats.dailyHistory then stats.dailyHistory = {} end
        stats.dailyHistory[#stats.dailyHistory + 1] = snapshot

        -- Roll off entries older than 30 days
        while #stats.dailyHistory > 30 do
            table.remove(stats.dailyHistory, 1)
        end
    end

    -- Reset daily counters
    stats.macrosSentToday = 0
    stats.goldSentToday = 0
    stats.goldReceivedToday = 0
    stats.tradesCompletedToday = 0
    stats.whispersSentToday = 0
    stats.invitesSentToday = 0
    stats.lastResetDate = today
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

--- `anyCharacter`: the gold can be with another character of the account than the one that somebody linked.
function IBTools:RequireVerified(anyCharacter)
    if self.db and self.db.char.verified then
        return true
    end
    if self.db and anyCharacter then
        for _, charData in pairs(self.db.sv.char or {}) do
            if charData.verified then return true end
        end
    end
    print(self.colorString .. " You must verify your character first. Type |cff00d4ff/ib verify|r")
    return false
end

--- In small letters: A to Z, the ones with an accent (À to Þ) and the Cyrillic ones (Ѐ to Я), which have two bytes and Lua does not know.
local function SmallLetters(text)
    return (text:gsub("[A-Z]", string.lower):gsub("\195([\128-\150\152-\158])", function(letter)
        return "\195" .. string.char(letter:byte() + 32)
    end):gsub("\208([\128-\175])", function(letter)
        local at = letter:byte()
        if at < 144 then return "\209" .. string.char(at + 16) end
        if at < 160 then return "\208" .. string.char(at + 32) end
        return "\209" .. string.char(at - 32)
    end))
end

--- The code that unlocks a character, the same each time and on every computer. bot/addon_codes.py makes the same one for /admin-link: of the
--- name, and of the realm without spaces, signs and capitals, which are written by hand there.
function IBTools:CodeOf(name, realm)
    local text = SmallLetters(name .. "-" .. realm:gsub("[^0-9A-Za-z\128-\255]", ""))
    local code = 0
    for i = 1, #text do
        code = (code * 257 + text:byte(i)) % 2 ^ 40
    end
    return string.format("%05x%05x", math.floor(code / 2 ^ 20), code % 2 ^ 20)
end

function IBTools:GenerateVerifyToken()
    local name = UnitName("player")
    local realm = GetRealmName()
    local regionId = GetCurrentRegion and GetCurrentRegion() or 3
    local region = REGION_MAP[regionId] or "EU"
    local faction = UnitFactionGroup("player") or "Horde"
    return "IBV-" .. name .. "-" .. realm .. "-" .. region .. "-" .. faction .. "-" .. self:CodeOf(name, realm)
end

function IBTools:ShowCopyDialog(title, text, instruction)
    if not self._copyDialog then
        local UI = IBTools.UI
        local dialog = UI:Window(UIParent, 500, 180, title or "Copy")
        IBTools:RegisterWindow(dialog, nil)
        dialog:SetClampedToScreen(true)
        dialog:SetPoint("CENTER", UIParent, "CENTER", 0, 50)

        _G["IBCopyDialog"] = dialog
        tinsert(UISpecialFrames, "IBCopyDialog")

        local instrLabel = UI:Label(dialog, instruction or "Copy the text below (Ctrl+A then Ctrl+C):", nil, nil, 470, 14)
        instrLabel:SetPoint("TOPLEFT", dialog, "TOPLEFT", 15, -35)

        local editBox = UI:EditBox(dialog, 470, 28)
        editBox:SetPoint("TOPLEFT", dialog, "TOPLEFT", 15, -55)

        local discordLabel = UI:Label(dialog, "", nil, nil, 470, 30)
        discordLabel:SetPoint("TOPLEFT", editBox, "BOTTOMLEFT", 0, -10)

        local closeBtn = UI:Button(dialog, 80, 25, "Close")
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

    local discordCmd = "/verify-character " .. self:GenerateVerifyToken()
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

    -- Rate limiting: max 5 attempts, then 60s lockout
    if not self._unlockAttempts then self._unlockAttempts = 0 end
    if not self._unlockLockoutUntil then self._unlockLockoutUntil = 0 end

    if time() < self._unlockLockoutUntil then
        local remaining = self._unlockLockoutUntil - time()
        print(self.colorString .. " Too many failed attempts. Try again in " .. remaining .. "s.")
        return
    end

    if not args or args == "" then
        print(self.colorString .. " Usage: /ib unlock IBOK-xxxxxxxxxx-timestamp")
        return
    end

    -- Parse unlock code: IBOK-{code}-{timestamp} (case-insensitive, input is lowercased by dispatcher)
    local prefix, code, timestamp = args:match("^([Ii][Bb][Oo][Kk])-([0-9a-fA-F]+)-(%d+)$")
    if not prefix or not code then
        print(self.colorString .. " Invalid unlock code format.")
        return
    end

    -- Until version 1.4.1 /ib verify made one by chance and wrote it down: Discord can have answered to that one
    code = code:lower()
    if code ~= self:CodeOf(UnitName("player"), GetRealmName()) and code ~= self.db.char._verifyCode then
        self._unlockAttempts = self._unlockAttempts + 1
        if self._unlockAttempts >= 5 then
            self._unlockLockoutUntil = time() + 60
            self._unlockAttempts = 0
            print(self.colorString .. " Too many failed attempts. Locked for 60 seconds.")
        else
            print(self.colorString .. " Unlock code does not match this character. Type /ib verify to get the one that does. (" .. (5 - self._unlockAttempts) .. " attempts remaining)")
        end
        return
    end

    self._unlockAttempts = 0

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
    macro       = { "IBMacros",         "Macros" },
    m           = { "IBMacros",         "Macros" },
    invite      = { "IBGroupInviter",   "Group Inviter" },
    inv         = { "IBGroupInviter",   "Group Inviter" },
    whisper     = { "IBBuyerWhisperer", "Buyer Whisperer" },
    w           = { "IBBuyerWhisperer", "Buyer Whisperer" },
    buyeralert  = { "IBBuyerAlert",     "Buyer Alert" },
    ba          = { "IBBuyerAlert",     "Buyer Alert" },
    mail        = { "IBMailSender",     "Mail Sender" },
    maillog     = { "IBMailLog",        "Mail Log" },
    tradelog    = { "IBTradeLog",       "Trade Log" },
    gold        = { "IBGoldPanel",      "Gold Panel" },
    orders      = { "IBLiveOrders",     "Live Orders" },
    live        = { "IBLiveOrders",     "Live Orders" },
    profit      = { "IBProfitTracker",  "Profit Tracker" },
    payoutcalc  = { "IBPayoutCalc",     "Payout Calculator" },
    pc          = { "IBPayoutCalc",     "Payout Calculator" },
    macrostats  = { "IBMacroStats",     "Macro Performance" },
    quickimport = { "IBQuickImport",    "Quick Import" },
    queue       = { "IBOrderQueue",     "Order Queue" },
    goldchart   = { "IBGoldChart",      "Gold Chart" },
    ["gold-list"] = { "IBGoldList",     "Gold List" },
    goldlist    = { "IBGoldList",       "Gold List" },
    arrived     = { "IBArrivedMail",    "What Arrived" },
}
-- For every character of the account of whoever was verified with one
local OF_THE_ACCOUNT = { ["gold-list"] = true, goldlist = true, arrived = true }

SLASH_IB1 = "/ib"
function SlashCmdList.IB(input)
    input = string.lower(strtrim(input or ""))
    local cmd, args = input:match("^(%S+)%s*(.*)")
    if not cmd then cmd = input end

    local addon = _G["InfinityBoostTools"]
    local cs = addon.colorString

    -- Commands that bypass verification gate
    if cmd == "" or cmd == "help" then
        -- All of them, with the name that each window has: tests/test_addon_guides.py compares them with the commands and with both guides
        print(cs .. " Commands:")
        print("  /ib help            - These commands")
        print("  /ib verify          - Generate character verification token")
        print("  /ib unlock <code>   - Unlock addon with Discord verification code")
        print("  /ib macro (m)       - Macros")
        print("  /ib macrostats      - Macro Performance")
        print("  /ib invite (inv)    - Group Inviter")
        print("  /ib whisper (w)     - Buyer Whisperer")
        print("  /ib buyeralert (ba) - Buyer Alert (whisper notifications), on or off")
        print("  /ib gold-list (goldlist) - Gold List: send the gold of a list by mail (paste it from the website or Discord)")
        print("  /ib arrived         - What Arrived in your mail with the code of an order")
        print("  /ib mail            - Mail Sender")
        print("  /ib maillog         - Mail Log")
        print("  /ib tradelog        - Trade Log")
        print("  /ib gold            - Gold Panel")
        print("  /ib goldchart       - Gold Chart")
        print("  /ib profit          - Profit Tracker")
        print("  /ib payoutcalc (pc) - Payout Calculator")
        print("  /ib orders (live)   - Live Orders")
        print("  /ib queue           - Order Queue")
        print("  /ib stats           - Statistics")
        print("  /ib quickimport     - Quick Import, a small box to paste any string")
        print("  /ib import          - Import any string of Discord, the website or this addon")
        print("  /ib pricelist (pl)  - Import price list from Discord")
        print("  /ib order           - Import order data")
        print("  /ib payout          - Import payout list")
        print("  /ib roster          - Import boost roster")
        print("  /ib stats export    - Export your stats for /report-session in Discord")
        print("  /ib tradelog export - Export your trades for /log-trades in Discord")
        print("  /ib settings (config) - Settings")
        print("  /ib version         - Show addon version")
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
    if not addon:RequireVerified(OF_THE_ACCOUNT[cmd]) then return end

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

    -- Stats dashboard (no args) vs stats export
    if cmd == "stats" and args == "" then
        addon:ToggleStatsWindow()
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
    { label = "Macros",             cmd = "macro" },
    { label = "Macro Performance",  cmd = "macrostats" },
    { label = "Group Inviter",      cmd = "invite" },
    { label = "Buyer Whisperer",    cmd = "whisper" },
    { label = "Buyer Alert",        cmd = "buyeralert" },
    { label = "Gold List",          cmd = "gold-list" },
    { label = "What Arrived",       cmd = "arrived" },
    { label = "Mail Sender",        cmd = "mail" },
    { label = "Mail Log",           cmd = "maillog" },
    { label = "Trade Log",          cmd = "tradelog" },
    { separator = true },
    { label = "Gold Panel",         cmd = "gold" },
    { label = "Gold Chart",         cmd = "goldchart" },
    { label = "Profit Tracker",     cmd = "profit" },
    { label = "Payout Calculator",  cmd = "payoutcalc" },
    { separator = true },
    { label = "Live Orders",        cmd = "orders" },
    { label = "Order Queue",        cmd = "queue" },
    { label = "Statistics",         cmd = "stats" },
    { separator = true },
    { label = "Quick Import",       cmd = "quickimport" },
    { label = "Import",             cmd = "import" },
    { label = "Settings",           cmd = "config" },
}

function IBTools:CreatePopupMenu()
    if popupMenu then return popupMenu end

    local UI = IBTools.UI
    local ITEM_HEIGHT = 22
    local ITEM_WIDTH = 150
    local PADDING = 6
    local contentHeight = 0

    local frame = CreateFrame("Frame", "IBToolsPopupMenu", UIParent, "BackdropTemplate")
    frame:SetFrameStrata("TOOLTIP")
    frame:SetClampedToScreen(true)
    frame:SetSize(ITEM_WIDTH + PADDING * 2, 10)
    UI:ApplyBackdrop(frame)
    frame:Hide()

    -- Close when clicking elsewhere
    frame:SetScript("OnShow", function()
        frame:SetScript("OnUpdate", function(self)
            if not self:IsMouseOver() and IsMouseButtonDown("LeftButton") then
                self:Hide()
            end
        end)
    end)
    frame:SetScript("OnHide", function(self)
        self:SetScript("OnUpdate", nil)
    end)

    -- Title
    local title = UI:Label(frame, "|cff00d4ffInfinityBoost Tools|r", nil, nil, ITEM_WIDTH, 16)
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
            local btn = UI:Button(frame, ITEM_WIDTH, ITEM_HEIGHT, item.label)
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
-- Statistics Dashboard (Story 8.3)
------------------------------------------------------------------------

function IBTools:ToggleStatsWindow()
    if self.statsWindow and self.statsWindow:IsShown() then
        self.statsWindow:Hide()
        return
    end
    if not self.statsWindow then
        self:DrawStatsWindow()
    end
    self:RefreshStatsWindow()
    self.statsWindow:Show()
end

function IBTools:GetDailyHistory()
    local stats = self.db.char.stats
    if not stats.dailyHistory then stats.dailyHistory = {} end

    -- Build today's entry on-the-fly (not yet snapshotted)
    local today = {
        date = date("%Y-%m-%d"),
        macrosSent = stats.macrosSentToday or 0,
        goldSent = stats.goldSentToday or 0,
        goldReceived = stats.goldReceivedToday or 0,
        trades = stats.tradesCompletedToday or 0,
        whispersSent = stats.whispersSentToday or 0,
        invitesSent = stats.invitesSentToday or 0,
    }
    today.netGold = today.goldReceived - today.goldSent

    -- Combine: historical + today
    local result = {}
    for _, entry in ipairs(stats.dailyHistory) do
        result[#result + 1] = entry
    end
    result[#result + 1] = today
    return result
end

function IBTools:CalcSummary(history)
    local today = history[#history] or {}
    local sum7 = { macrosSent = 0, goldSent = 0, goldReceived = 0, trades = 0, days = 0 }
    local sum30 = { macrosSent = 0, goldSent = 0, goldReceived = 0, trades = 0, days = 0 }

    for i = #history, 1, -1 do
        local e = history[i]
        if sum30.days < 30 then
            sum30.macrosSent = sum30.macrosSent + (e.macrosSent or 0)
            sum30.goldSent = sum30.goldSent + (e.goldSent or 0)
            sum30.goldReceived = sum30.goldReceived + (e.goldReceived or 0)
            sum30.trades = sum30.trades + (e.trades or 0)
            sum30.days = sum30.days + 1
        end
        if sum7.days < 7 then
            sum7.macrosSent = sum7.macrosSent + (e.macrosSent or 0)
            sum7.goldSent = sum7.goldSent + (e.goldSent or 0)
            sum7.goldReceived = sum7.goldReceived + (e.goldReceived or 0)
            sum7.trades = sum7.trades + (e.trades or 0)
            sum7.days = sum7.days + 1
        end
    end

    local avg7days = math.max(sum7.days, 1)
    return {
        today = today,
        avg7 = {
            macrosSent = math.floor(sum7.macrosSent / avg7days),
            goldSent = math.floor(sum7.goldSent / avg7days),
            goldReceived = math.floor(sum7.goldReceived / avg7days),
            trades = math.floor(sum7.trades / avg7days),
        },
        total30 = sum30,
    }
end

function IBTools:DrawStatsWindow()
    local UI = IBTools.UI
    local window = UI:Window(UIParent, 700, 560, "|cff00d4ffInfinityBoost|r Statistics")
    IBTools:RegisterWindow(window, "stats")
    window:SetClampedToScreen(true)
    _G["IBStatsWindow"] = window
    tinsert(UISpecialFrames, "IBStatsWindow")

    local W = 670
    local yOffset = -35

    -- Summary header
    local headerBg = CreateFrame("Frame", nil, window, "BackdropTemplate")
    headerBg:SetSize(W, 80)
    headerBg:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)
    UI:ApplyBackdrop(headerBg)

    local colWidth = math.floor(W / 3)
    local headers = { "Today", "7-Day Avg", "30-Day Total" }
    self._statsSummaryLabels = {}

    for i, title in ipairs(headers) do
        local x = (i - 1) * colWidth + 10
        local hdr = UI:Label(headerBg, "|cff00d4ff" .. title .. "|r", 12)
        hdr:SetPoint("TOPLEFT", headerBg, "TOPLEFT", x, -5)

        local macLabel = UI:Label(headerBg, "Macros: 0", 11)
        macLabel:SetPoint("TOPLEFT", headerBg, "TOPLEFT", x, -22)

        local goldOutLabel = UI:Label(headerBg, "Gold Out: 0g", 11)
        goldOutLabel:SetPoint("TOPLEFT", headerBg, "TOPLEFT", x, -36)

        local goldInLabel = UI:Label(headerBg, "Gold In: 0g", 11)
        goldInLabel:SetPoint("TOPLEFT", headerBg, "TOPLEFT", x, -50)

        local netLabel = UI:Label(headerBg, "Net: 0g", 11)
        netLabel:SetPoint("TOPLEFT", headerBg, "TOPLEFT", x, -64)

        self._statsSummaryLabels[i] = { mac = macLabel, goldOut = goldOutLabel, goldIn = goldInLabel, net = netLabel }
    end
    yOffset = yOffset - 90

    -- Chart section
    local chartLabel = UI:Label(window, "|cff00d4ffDaily Activity (30 days)|r", 12)
    chartLabel:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)

    -- Metric dropdown
    local metricOptions = {
        { text = "Macros Sent", value = "macrosSent" },
        { text = "Gold Out", value = "goldSent" },
        { text = "Gold In", value = "goldReceived" },
        { text = "Net Gold", value = "netGold" },
        { text = "Trades", value = "trades" },
    }
    local metricDropdown = UI:Dropdown(window, 120, 22, metricOptions)
    metricDropdown:SetPoint("TOPLEFT", window, "TOPLEFT", 200, yOffset + 2)
    metricDropdown:SetValue("macrosSent")
    metricDropdown.OnValueChanged = function()
        self:RefreshChart()
    end
    self._statsMetricDropdown = metricDropdown
    yOffset = yOffset - 18

    -- Chart container
    local chartHeight = 80
    local chartFrame = CreateFrame("Frame", nil, window, "BackdropTemplate")
    chartFrame:SetSize(W, chartHeight + 20)
    chartFrame:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)
    UI:ApplyBackdrop(chartFrame)
    -- X-axis day labels
    local xLabelPositions = { 1, 5, 10, 15, 20, 25, 30 }
    local barWidth = math.floor(W / 30) - 2
    for _, day in ipairs(xLabelPositions) do
        local lbl = chartFrame:CreateFontString(nil, "OVERLAY", "GameFontNormalSmall")
        lbl:SetText(tostring(day))
        lbl:SetPoint("BOTTOMLEFT", chartFrame, "BOTTOMLEFT", (day - 1) * (barWidth + 2) + 4, 1)
        lbl:SetTextColor(0.6, 0.6, 0.6)
    end

    self._statsChartFrame = chartFrame
    self._statsChartHeight = chartHeight
    self._statsChartBars = {}
    yOffset = yOffset - chartHeight - 30

    -- Day breakdown table header
    local tableHeader = UI:Label(window, "|cff00d4ffDaily Breakdown|r", 12)
    tableHeader:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)
    yOffset = yOffset - 18

    -- Table column headers
    local cols = { { "Date", 90 }, { "Macros", 60 }, { "Gold Out", 80 }, { "Gold In", 80 }, { "Trades", 55 }, { "Whispers", 65 }, { "Net", 80 } }
    local colX = 15
    for _, col in ipairs(cols) do
        local lbl = UI:Label(window, "|cffaaaaaa" .. col[1] .. "|r", 10)
        lbl:SetPoint("TOPLEFT", window, "TOPLEFT", colX, yOffset)
        colX = colX + col[2]
    end
    yOffset = yOffset - 15

    -- Scrollable table area
    local tableContainer = CreateFrame("ScrollFrame", "IBStatsTableScroll", window, "UIPanelScrollFrameTemplate")
    tableContainer:SetSize(W, 130)
    tableContainer:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)

    local tableContent = CreateFrame("Frame", nil, tableContainer)
    tableContent:SetSize(W, 1) -- height set dynamically
    tableContainer:SetScrollChild(tableContent)

    self._statsTableContent = tableContent
    self._statsTableRows = {}
    yOffset = yOffset - 140

    -- Day detail panel (AC-5: date selector)
    local detailBg = CreateFrame("Frame", nil, window, "BackdropTemplate")
    detailBg:SetSize(W, 30)
    detailBg:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)
    UI:ApplyBackdrop(detailBg)

    local detailLabel = UI:Label(detailBg, "|cff888888Click a day in the table above to see details|r", 11)
    detailLabel:SetPoint("LEFT", detailBg, "LEFT", 10, 0)
    self._statsDetailLabel = detailLabel
    yOffset = yOffset - 35

    -- Bottom buttons
    local exportBtn = UI:Button(window, 90, 25, "Export CSV")
    exportBtn:SetPoint("BOTTOMLEFT", window, "BOTTOMLEFT", 15, 10)
    exportBtn:SetScript("OnClick", function() self:ExportStatsCSV() end)

    local resetBtn = UI:Button(window, 90, 25, "Reset Today")
    resetBtn:SetPoint("LEFT", exportBtn, "RIGHT", 10, 0)
    resetBtn:SetScript("OnClick", function()
        StaticPopup_Show("IB_STATS_RESET_TODAY")
    end)

    local clearBtn = UI:Button(window, 100, 25, "Clear History")
    clearBtn:SetPoint("LEFT", resetBtn, "RIGHT", 10, 0)
    clearBtn:SetScript("OnClick", function()
        StaticPopup_Show("IB_STATS_CLEAR_HISTORY")
    end)

    local refreshBtn = UI:Button(window, 80, 25, "Refresh")
    refreshBtn:SetPoint("BOTTOMRIGHT", window, "BOTTOMRIGHT", -15, 10)
    refreshBtn:SetScript("OnClick", function() self:RefreshStatsWindow() end)

    -- Static popups
    StaticPopupDialogs["IB_STATS_RESET_TODAY"] = {
        text = "Reset today's statistics to zero?",
        button1 = "Reset",
        button2 = "Cancel",
        OnAccept = function()
            local stats = IBTools.db.char.stats
            stats.macrosSentToday = 0
            stats.goldSentToday = 0
            stats.goldReceivedToday = 0
            stats.tradesCompletedToday = 0
            stats.whispersSentToday = 0
            stats.invitesSentToday = 0
            IBTools:RefreshStatsWindow()
        end,
        timeout = 0,
        whileDead = true,
        hideOnEscape = true,
    }

    StaticPopupDialogs["IB_STATS_CLEAR_HISTORY"] = {
        text = "Clear all 30-day history? This cannot be undone.",
        button1 = "Clear",
        button2 = "Cancel",
        OnAccept = function()
            IBTools.db.char.stats.dailyHistory = {}
            IBTools:RefreshStatsWindow()
        end,
        timeout = 0,
        whileDead = true,
        hideOnEscape = true,
    }

    self.statsWindow = window
    window:Hide()
end

function IBTools:RefreshChart()
    if not self._statsChartFrame then return end
    local history = self:GetDailyHistory()
    local metric = self._statsMetricDropdown:GetValue() or "macrosSent"
    local chartHeight = self._statsChartHeight
    local chartWidth = self._statsChartFrame:GetWidth() or 670
    local barWidth = math.floor(chartWidth / 30) - 2
    local maxVal = 1

    -- Find max value for scaling
    for _, entry in ipairs(history) do
        local val = entry[metric] or 0
        if val > maxVal then maxVal = val end
    end

    -- Create/update bars (Frames for mouse events + tooltip)
    for i = 1, 30 do
        if not self._statsChartBars[i] then
            local barFrame = CreateFrame("Frame", nil, self._statsChartFrame)
            barFrame:SetWidth(barWidth)
            barFrame:EnableMouse(true)
            barFrame.tex = barFrame:CreateTexture(nil, "ARTWORK")
            barFrame.tex:SetAllPoints()

            barFrame:SetScript("OnEnter", function(bf)
                if bf._tipDate then
                    GameTooltip:SetOwner(bf, "ANCHOR_TOP")
                    GameTooltip:AddLine(bf._tipDate, 1, 1, 1)
                    GameTooltip:AddLine(bf._tipValue, 0, 0.83, 1)
                    GameTooltip:Show()
                end
            end)
            barFrame:SetScript("OnLeave", function()
                GameTooltip:Hide()
            end)

            self._statsChartBars[i] = barFrame
        end

        local barFrame = self._statsChartBars[i]
        local entryIdx = #history - 30 + i
        local entry = history[entryIdx]

        if entry then
            local val = entry[metric] or 0
            local h = math.max(2, (math.abs(val) / maxVal) * chartHeight)
            barFrame:SetHeight(h)
            barFrame:ClearAllPoints()
            barFrame:SetPoint("BOTTOMLEFT", self._statsChartFrame, "BOTTOMLEFT", (i - 1) * (barWidth + 2) + 4, 15)

            -- Tooltip data
            barFrame._tipDate = entry.date or "?"
            if metric == "goldSent" or metric == "goldReceived" or metric == "netGold" then
                barFrame._tipValue = self:FormatGoldShort(val)
            else
                barFrame._tipValue = tostring(val)
            end

            if val > 0 then
                barFrame.tex:SetColorTexture(0, 0.83, 1, 0.9) -- IB brand blue
            elseif val < 0 then
                barFrame.tex:SetColorTexture(0.8, 0.2, 0.2, 0.9) -- red for negative
            else
                barFrame.tex:SetColorTexture(0.3, 0.3, 0.3, 0.5) -- gray
            end
            barFrame:Show()
        else
            barFrame:Hide()
        end
    end

    -- Max value label
    if not self._statsChartMaxLabel then
        self._statsChartMaxLabel = self._statsChartFrame:CreateFontString(nil, "OVERLAY", "GameFontNormalSmall")
        self._statsChartMaxLabel:SetPoint("TOPLEFT", self._statsChartFrame, "TOPLEFT", 4, -2)
    end
    if metric == "goldSent" or metric == "goldReceived" or metric == "netGold" then
        self._statsChartMaxLabel:SetText(self:FormatGoldShort(maxVal))
    else
        self._statsChartMaxLabel:SetText(tostring(maxVal))
    end
end

function IBTools:RefreshStatsTable()
    if not self._statsTableContent then return end
    local history = self:GetDailyHistory()
    local today = date("%Y-%m-%d")

    -- Clear old rows
    for _, row in ipairs(self._statsTableRows) do
        row:Hide()
    end

    local rowHeight = 16
    local totalHeight = 0

    -- Show newest first
    for i = #history, math.max(1, #history - 29), -1 do
        local entry = history[i]
        local rowIdx = #history - i + 1

        if not self._statsTableRows[rowIdx] then
            local row = CreateFrame("Button", nil, self._statsTableContent)
            row:SetSize(670, rowHeight)
            row.labels = {}
            row:RegisterForClicks("LeftButtonUp")
            row:SetScript("OnClick", function(btn)
                if btn._entry then
                    self:ShowDayDetail(btn._entry)
                end
            end)
            row:SetHighlightTexture("Interface\\QuestFrame\\UI-QuestTitleHighlight", "ADD")
            self._statsTableRows[rowIdx] = row
        end

        local row = self._statsTableRows[rowIdx]
        row:SetPoint("TOPLEFT", self._statsTableContent, "TOPLEFT", 0, -totalHeight)
        row._entry = entry
        row:Show()

        local colData = {
            { entry.date or "?", 90 },
            { tostring(entry.macrosSent or 0), 60 },
            { self:FormatGoldShort(entry.goldSent or 0), 80 },
            { self:FormatGoldShort(entry.goldReceived or 0), 80 },
            { tostring(entry.trades or 0), 55 },
            { tostring(entry.whispersSent or 0), 65 },
            { self:FormatGoldShort(entry.netGold or 0), 80 },
        }

        local colX = 0
        for j, col in ipairs(colData) do
            if not row.labels[j] then
                row.labels[j] = row:CreateFontString(nil, "OVERLAY", "GameFontNormalSmall")
                row.labels[j]:SetJustifyH("LEFT")
            end
            row.labels[j]:SetPoint("TOPLEFT", row, "TOPLEFT", colX, 0)

            -- Highlight today
            if entry.date == today then
                row.labels[j]:SetText("|cff00d4ff" .. col[1] .. "|r")
            else
                row.labels[j]:SetText(col[1])
            end
            row.labels[j]:Show()
            colX = colX + col[2]
        end

        totalHeight = totalHeight + rowHeight
    end

    self._statsTableContent:SetHeight(math.max(totalHeight, 1))
end

function IBTools:ShowDayDetail(entry)
    if not self._statsDetailLabel then return end
    local d = entry.date or "?"
    local detail = string.format(
        "|cff00d4ff%s|r  Macros: %d | Gold Out: %s | Gold In: %s | Trades: %d | Whispers: %d | Invites: %d | Net: %s",
        d,
        entry.macrosSent or 0,
        self:FormatGoldShort(entry.goldSent or 0),
        self:FormatGoldShort(entry.goldReceived or 0),
        entry.trades or 0,
        entry.whispersSent or 0,
        entry.invitesSent or 0,
        self:FormatGoldShort(entry.netGold or 0)
    )
    self._statsDetailLabel:SetText(detail)
end

function IBTools:RefreshStatsWindow()
    if not self.statsWindow then return end
    local history = self:GetDailyHistory()
    local summary = self:CalcSummary(history)

    -- Update summary labels
    local sections = {
        { summary.today, false },
        { summary.avg7, false },
        { summary.total30, true },
    }

    for i, sec in ipairs(sections) do
        local data = sec[1]
        local isTotal = sec[2]
        local labels = self._statsSummaryLabels[i]
        if labels and data then
            labels.mac:SetText("Macros: " .. (data.macrosSent or 0))
            labels.goldOut:SetText("Gold Out: " .. self:FormatGoldShort(data.goldSent or 0))
            labels.goldIn:SetText("Gold In: " .. self:FormatGoldShort(data.goldReceived or 0))
            local net = (data.goldReceived or 0) - (data.goldSent or 0)
            if isTotal then net = data.goldReceived - data.goldSent end
            local netColor = net >= 0 and "|cff00ff00+" or "|cffff4444"
            labels.net:SetText("Net: " .. netColor .. self:FormatGoldShort(math.abs(net)) .. "|r")
        end
    end

    self:RefreshChart()
    self:RefreshStatsTable()
end

function IBTools:ExportStatsCSV()
    local history = self:GetDailyHistory()
    local lines = { "Date,Macros Sent,Gold Sent,Gold Received,Trades,Whispers,Invites,Net Gold" }
    for _, entry in ipairs(history) do
        lines[#lines + 1] = string.format("%s,%d,%d,%d,%d,%d,%d,%d",
            entry.date or "",
            entry.macrosSent or 0,
            entry.goldSent or 0,
            entry.goldReceived or 0,
            entry.trades or 0,
            entry.whispersSent or 0,
            entry.invitesSent or 0,
            entry.netGold or 0
        )
    end
    local csv = table.concat(lines, "\n")
    local macros = IBTools:GetModule("IBMacros", true)
    if macros and macros.ShowExportDialog then
        macros:ShowExportDialog("Statistics CSV", csv)
    end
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
    local UI = IBTools.UI
    local window = UI:Window(UIParent, 400, 640, "|cff00d4ffInfinityBoost|r Settings")
    IBTools:RegisterWindow(window, "settings")
    window:SetClampedToScreen(true)
    _G["IBSettingsWindow"] = window
    tinsert(UISpecialFrames, "IBSettingsWindow")

    local yOffset = -35

    -- Section: General
    local generalHeader = UI:Label(window, "|cff00d4ffGeneral|r", 14)
    generalHeader:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)
    yOffset = yOffset - 22

    -- Minimap icon toggle
    local minimapCheck = UI:Checkbox(window, "Show minimap icon")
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
    local macroHeader = UI:Label(window, "|cff00d4ffMacro Settings|r", 14)
    macroHeader:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)
    yOffset = yOffset - 22

    -- Default cooldown
    local cdLabel = UI:Label(window, "Default cooldown (seconds):")
    cdLabel:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)

    local cdBox = UI:EditBox(window, 60, 24, "")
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
    local chanLabel = UI:Label(window, "Default channel:")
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
    local chanDropdown = UI:Dropdown(window, 120, 24, chanOptions)
    chanDropdown:SetPoint("LEFT", chanLabel, "RIGHT", 10, 0)
    chanDropdown.OnValueChanged = function(_, val)
        self.db.global.macroSettings.defaultChannel = val
    end
    self._settingsChanDropdown = chanDropdown
    yOffset = yOffset - 30

    -- Rotation enabled
    local rotCheck = UI:Checkbox(window, "Enable macro rotation")
    rotCheck:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)
    rotCheck:HookScript("OnClick", function()
        self.db.global.macroSettings.rotationEnabled = rotCheck:GetChecked()
        local macros = self:GetModule("IBMacros")
        macros:SyncKeybindButton() -- it has the macro of its next press already
        macros:UpdateStatusBar()
    end)
    self._settingsRotCheck = rotCheck
    yOffset = yOffset - 28

    -- Rotation mode
    local rotLabel = UI:Label(window, "Rotation mode:")
    rotLabel:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)

    local rotOptions = {
        { text = "Sequential", value = "sequential" },
        { text = "Random", value = "random" },
    }
    local rotDropdown = UI:Dropdown(window, 120, 24, rotOptions)
    rotDropdown:SetPoint("LEFT", rotLabel, "RIGHT", 10, 0)
    rotDropdown.OnValueChanged = function(_, val)
        self.db.global.macroSettings.rotationMode = val -- the next press reads it to choose the one after it
        self:GetModule("IBMacros"):UpdateStatusBar()
    end
    self._settingsRotDropdown = rotDropdown
    yOffset = yOffset - 35

    -- Section: Sync Settings
    local syncHeader = UI:Label(window, "|cff00d4ffBNet Sync|r", 14)
    syncHeader:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)
    yOffset = yOffset - 22

    -- Sync password
    local pwLabel = UI:Label(window, "Sync password:")
    pwLabel:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)

    local pwBox = UI:EditBox(window, 120, 24, "")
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
    local intLabel = UI:Label(window, "Sync interval (seconds):")
    intLabel:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)

    local intBox = UI:EditBox(window, 60, 24, "")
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
    local tagLabel = UI:Label(window, "BNet friend note tag:")
    tagLabel:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)

    local tagBox = UI:EditBox(window, 100, 24, "")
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
    local logHeader = UI:Label(window, "|cff00d4ffLog Settings|r", 14)
    logHeader:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)
    yOffset = yOffset - 22

    -- Mail log retention
    local mailRetLabel = UI:Label(window, "Mail log max entries:")
    mailRetLabel:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)

    local mailRetBox = UI:EditBox(window, 60, 24, "")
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
    local tradeRetLabel = UI:Label(window, "Trade log max entries:")
    tradeRetLabel:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)

    local tradeRetBox = UI:EditBox(window, 60, 24, "")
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
    local discordHeader = UI:Label(window, "|cff00d4ffDiscord Integration|r", 14)
    discordHeader:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)
    yOffset = yOffset - 22

    -- Verification status (read-only)
    local verifyStatusLabel = UI:Label(window, "Status:")
    verifyStatusLabel:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)

    local verifyStatusValue = UI:Label(window, "", nil, nil, 250, 14)
    verifyStatusValue:SetPoint("LEFT", verifyStatusLabel, "RIGHT", 10, 0)
    self._settingsVerifyStatus = verifyStatusValue
    yOffset = yOffset - 22

    -- Linked character (read-only)
    local charLabel = UI:Label(window, "Character:")
    charLabel:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)

    local charValue = UI:Label(window, "", nil, nil, 250, 14)
    charValue:SetPoint("LEFT", charLabel, "RIGHT", 10, 0)
    self._settingsCharValue = charValue
    yOffset = yOffset - 28

    -- Verify / Re-verify button
    local verifyBtn = UI:Button(window, 120, 25, "Verify Character")
    verifyBtn:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)
    verifyBtn:SetScript("OnClick", function()
        self:HandleVerifyCommand()
    end)
    self._settingsVerifyBtn = verifyBtn

    -- Reset verification button (for re-verify)
    local resetBtn = UI:Button(window, 120, 25, "Reset & Re-verify")
    resetBtn:SetPoint("LEFT", verifyBtn, "RIGHT", 10, 0)
    resetBtn:SetScript("OnClick", function()
        self.db.char.verified = false
        self.db.char._verifyCode = nil
        self.db.char.verifiedCharacter = nil
        self:RefreshSettingsPanel()
        self:HandleVerifyCommand()
    end)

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
    self:RecordDailyStats()
end

function IBTools:OnEnable()
    local version = GetAddonMetadata and GetAddonMetadata("InfinityBoostTools", "Version") or "?"
    print(self.colorString .. " v" .. version .. " loaded. Type /ib for help.")
end
