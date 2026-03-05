-- IBTradeLog - Trade transaction logging (Story 6.1)
-- Automatically logs all completed trades with gold/item details.
-- Captures trade data on TRADE_ACCEPT_UPDATE (both accepted) and confirms
-- commit on UI_INFO_MESSAGE with ERR_TRADE_COMPLETE.
local IBTools = LibStub("AceAddon-3.0"):GetAddon("InfinityBoostTools")
local Module = IBTools:NewModule("IBTradeLog", "AceEvent-3.0", "AceHook-3.0")

------------------------------------------------------------------------
-- Retention enforcement (Task 4, AC 6)
------------------------------------------------------------------------

local function EnforceRetention(log)
    local maxEntries = IBTools.db.char.tradeLogMaxEntries or 1000
    local excess = #log - maxEntries
    if excess > 0 then
        -- Bulk removal: shift kept entries to front, nil out the rest
        for i = 1, maxEntries do
            log[i] = log[i + excess]
        end
        for i = maxEntries + 1, maxEntries + excess do
            log[i] = nil
        end
    end
end

------------------------------------------------------------------------
-- Module Lifecycle (Task 1, AC 1, 7, 8)
------------------------------------------------------------------------

function Module:OnInitialize()
    self.tradeOpen = false
    self.pendingTrade = nil
end

function Module:OnEnable()
    self:RegisterEvent("TRADE_SHOW", "OnTradeShow")
    self:RegisterEvent("TRADE_ACCEPT_UPDATE", "OnTradeAcceptUpdate")
    self:RegisterEvent("UI_INFO_MESSAGE", "OnUIInfoMessage")
    self:RegisterEvent("TRADE_CLOSED", "OnTradeClosed")

    local cs = IBTools.colorString
    print(cs .. " [Trade Log] loaded.")
end

function Module:OnDisable()
    self:UnregisterEvent("TRADE_SHOW")
    self:UnregisterEvent("TRADE_ACCEPT_UPDATE")
    self:UnregisterEvent("UI_INFO_MESSAGE")
    self:UnregisterEvent("TRADE_CLOSED")

    self.tradeOpen = false
    self.pendingTrade = nil
end

function Module:Toggle()
    if self.logWindow and self.logWindow:IsShown() then
        self.logWindow:Hide()
        return
    end

    if not self.logWindow then
        self:DrawTradeLogWindow()
    end

    self:RefreshTradeLogTable()
    self.logWindow:Show()
end

------------------------------------------------------------------------
-- Trade Data Capture (Task 2, AC 1, 4)
------------------------------------------------------------------------

-- Task 2.1 / 2.3: TRADE_SHOW — trade window opens
function Module:OnTradeShow()
    self.tradeOpen = true
    self.pendingTrade = nil
end

-- Task 2.2: TRADE_ACCEPT_UPDATE — capture data when both players accept
function Module:OnTradeAcceptUpdate(_event, playerAccepted, targetAccepted)
    if not self.tradeOpen then return end
    if playerAccepted ~= 1 or targetAccepted ~= 1 then return end

    -- Capture target player name (try UnitName("NPC") first, fallback to TradeFrame text)
    local targetName = UnitName("NPC")
    if not targetName or targetName == "" then
        local nameText = TradeFrameRecipientNameText
        if nameText and nameText.GetText then
            targetName = nameText:GetText()
        end
    end
    targetName = targetName or "Unknown"

    -- Capture gold amounts (copper)
    local theirGold = GetTargetTradeMoney() or 0
    local myGold = GetPlayerTradeMoney() or 0

    -- Capture items: slots 1-6 (NOT slot 7 — "will not be traded" slot)
    -- Prefer item links (clickable, tooltip-ready) with fallback to plain names
    local theirItems = {}
    local myItems = {}
    for slot = 1, 6 do
        local myItem = GetTradePlayerItemLink(slot) or GetTradePlayerItemInfo(slot)
        if myItem then
            myItems[#myItems + 1] = myItem
        end

        local theirItem = GetTradeTargetItemLink(slot) or GetTradeTargetItemInfo(slot)
        if theirItem then
            theirItems[#theirItems + 1] = theirItem
        end
    end

    self.pendingTrade = {
        targetName = targetName,
        theirGold = theirGold,
        myGold = myGold,
        theirItems = theirItems,
        myItems = myItems,
    }
end

------------------------------------------------------------------------
-- Trade Completion Confirmation (Task 3, AC 2, 3)
------------------------------------------------------------------------

function Module:OnUIInfoMessage(_event, _errorType, message)
    -- Task 3.5: Trade cancelled — clear pending state
    if message == ERR_TRADE_CANCELLED then
        self.pendingTrade = nil
        self.tradeOpen = false
        return
    end

    -- Task 3.1 / 3.2: Trade complete — commit pending trade to log
    if message == ERR_TRADE_COMPLETE and self.pendingTrade then
        local log = IBTools.db.char.tradeLog

        -- Task 3.3: Build log entry
        local pending = self.pendingTrade
        log[#log + 1] = {
            timestamp = time(),
            playerName = pending.targetName,
            theirGold = pending.theirGold,
            myGold = pending.myGold,
            theirItems = pending.theirItems,
            myItems = pending.myItems,
            character = UnitName("player"),
            realm = GetRealmName(),
        }

        -- Task 4.2: Enforce retention after every log write
        EnforceRetention(log)

        local cs = IBTools.colorString
        print(cs .. " Trade logged: " .. pending.targetName)

        -- Task 3.4: Clear pending state after commit
        self.pendingTrade = nil
        self.tradeOpen = false
    end
end

-- Safety net: TRADE_CLOSED fires for both cancel and success.
-- Clears any leaked state from edge cases (disconnect, Blizzard bugs).
-- Runs AFTER UI_INFO_MESSAGE, so commit path already consumed pendingTrade.
function Module:OnTradeClosed()
    self.tradeOpen = false
    self.pendingTrade = nil
end

------------------------------------------------------------------------
-- Confirmation Dialogs (Story 6.2, AC 8)
------------------------------------------------------------------------

StaticPopupDialogs["IB_CONFIRM_CLEAR_TRADELOG"] = {
    text = "Clear trade log for this character?",
    button1 = "Yes",
    button2 = "No",
    OnAccept = function()
        IBTools.db.char.tradeLog = {}
        local mod = IBTools:GetModule("IBTradeLog")
        mod:RefreshTradeLogTable()
    end,
    timeout = 0,
    whileDead = true,
    hideOnEscape = true,
}

StaticPopupDialogs["IB_CONFIRM_CLEAR_ALL_TRADELOGS"] = {
    text = "Clear ALL character trade logs? This cannot be undone.",
    button1 = "Yes",
    button2 = "No",
    OnAccept = function()
        for profileKey, charData in pairs(IBTools.db.sv.char or {}) do
            if charData.tradeLog then
                charData.tradeLog = {}
            end
        end
        local mod = IBTools:GetModule("IBTradeLog")
        mod:RefreshTradeLogTable()
    end,
    timeout = 0,
    whileDead = true,
    hideOnEscape = true,
}

------------------------------------------------------------------------
-- UI: Trade Log Window (Story 6.2, Tasks 1–5)
------------------------------------------------------------------------

function Module:DrawTradeLogWindow()
    local StdUi = LibStub("StdUi")

    -- Task 2.1: Create window 700x450 (AC 1)
    local window = StdUi:Window(UIParent, 700, 450, "|cff00d4ffInfinityBoost|r Trade Log")
    window:SetFrameLevel(IBTools:GetNextFrameLevel())
    window:SetClampedToScreen(true)

    -- Task 2.2: Global registration (AC 1)
    _G["IBTradeLogWindow"] = window
    tinsert(UISpecialFrames, "IBTradeLogWindow")

    -- Task 2.3: Position persistence (AC 1)
    local pos = IBTools.db.char.windowPositions.tradelog
    if pos then
        window:ClearAllPoints()
        window:SetPoint(pos[1], UIParent, pos[2], pos[3], pos[4])
    else
        window:SetPoint("CENTER", UIParent, "CENTER", 0, 0)
    end

    window:HookScript("OnDragStop", function(frame)
        local point, _, relativePoint, xOfs, yOfs = frame:GetPoint()
        IBTools.db.char.windowPositions.tradelog = { point, relativePoint, xOfs, yOfs }
    end)

    self.logWindow = window
    self.showAllCharacters = false

    local yOffset = -35

    -- Task 2.4: Search bar 300px EditBox with 300ms debounce (AC 3)
    local searchBox = StdUi:EditBox(window, 300, 24, "")
    searchBox:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)

    local searchPlaceholder = StdUi:Label(searchBox, "Search...", nil, nil, 280, 14)
    searchPlaceholder:SetPoint("LEFT", searchBox, "LEFT", 6, 0)
    searchPlaceholder:SetTextColor(0.5, 0.5, 0.5, 0.7)
    self.searchPlaceholder = searchPlaceholder

    searchBox:HookScript("OnTextChanged", function(_, userInput)
        local text = searchBox:GetText() or ""
        if text == "" then
            searchPlaceholder:Show()
        else
            searchPlaceholder:Hide()
        end
        if not userInput then return end
        if Module.searchTimer then
            Module.searchTimer:Cancel()
            Module.searchTimer = nil
        end
        Module.searchTimer = C_Timer.NewTimer(0.3, function()
            Module.searchTimer = nil
            Module:RefreshTradeLogTable()
        end)
    end)
    self.searchBox = searchBox

    -- Task 2.5: "All Characters" checkbox (AC 4)
    local allCharsCheck = StdUi:Checkbox(window, "All Characters")
    allCharsCheck:SetPoint("LEFT", searchBox, "RIGHT", 15, 0)
    allCharsCheck:SetChecked(false)
    allCharsCheck:HookScript("OnClick", function()
        Module.showAllCharacters = allCharsCheck:GetChecked()
        Module:RefreshTradeLogTable()
    end)
    self.allCharsCheck = allCharsCheck

    yOffset = yOffset - 56

    -- Task 2.6: ScrollTable with 6 columns, 14 rows, 20px height (AC 2, 5, 6)
    local columns = {
        {
            name = "Date",
            index = "dateStr",
            width = 120,
            align = "LEFT",
            defaultSort = "dsc",
            compareSort = function(st, rowA, rowB, sortBy)
                local a = st:GetRow(rowA)._timestamp or 0
                local b = st:GetRow(rowB)._timestamp or 0
                if a == b then return false end
                local dir = st.columns[sortBy].sort or "asc"
                if dir == "asc" then return a > b else return a < b end
            end,
        },
        {
            name = "Traded With",
            index = "playerName",
            width = 130,
            align = "LEFT",
        },
        {
            name = "Gold In",
            index = "goldInStr",
            width = 90,
            align = "RIGHT",
            compareSort = function(st, rowA, rowB, sortBy)
                local a = st:GetRow(rowA)._theirGoldCopper or 0
                local b = st:GetRow(rowB)._theirGoldCopper or 0
                if a == b then return false end
                local dir = st.columns[sortBy].sort or "asc"
                if dir == "asc" then return a > b else return a < b end
            end,
        },
        {
            name = "Gold Out",
            index = "goldOutStr",
            width = 90,
            align = "RIGHT",
            compareSort = function(st, rowA, rowB, sortBy)
                local a = st:GetRow(rowA)._myGoldCopper or 0
                local b = st:GetRow(rowB)._myGoldCopper or 0
                if a == b then return false end
                local dir = st.columns[sortBy].sort or "asc"
                if dir == "asc" then return a > b else return a < b end
            end,
        },
        {
            name = "Items In",
            index = "itemsInStr",
            width = 80,
            align = "CENTER",
        },
        {
            name = "Items Out",
            index = "itemsOutStr",
            width = 80,
            align = "CENTER",
        },
    }

    local scrollTable = StdUi:ScrollTable(window, columns, 14, 20)
    scrollTable:SetPoint("TOPLEFT", window, "TOPLEFT", 10, yOffset)
    scrollTable:SetPoint("TOPRIGHT", window, "TOPRIGHT", -10, yOffset)
    self.logScrollTable = scrollTable

    -- Task 2.7: Row tooltip via RegisterEvents (AC 9)
    scrollTable:RegisterEvents({
        OnEnter = function(st, cellFrame, rowFrame, rowData, columnData, rowIndex)
            st:SetHighLightColor(rowFrame, st.stdUi.config.highlight.color)
            GameTooltip:SetOwner(rowFrame, "ANCHOR_CURSOR")
            GameTooltip:ClearLines()
            GameTooltip:AddLine("|cff00d4ffTrade Details|r")
            GameTooltip:AddDoubleLine("Traded With:", rowData._fullPlayerName or "Unknown", 1, 1, 1, 1, 0.82, 0)
            GameTooltip:AddDoubleLine("Gold In:", rowData._goldInFormatted or "0c", 1, 1, 1, 1, 0.82, 0)
            GameTooltip:AddDoubleLine("Gold Out:", rowData._goldOutFormatted or "0c", 1, 1, 1, 1, 0.82, 0)

            -- Items In
            local theirItems = rowData._fullTheirItems
            if theirItems and #theirItems > 0 then
                GameTooltip:AddLine("Items In:", 1, 1, 1)
                for i = 1, #theirItems do
                    GameTooltip:AddLine("  " .. theirItems[i])
                end
            else
                GameTooltip:AddDoubleLine("Items In:", "(none)", 1, 1, 1, 0.5, 0.5, 0.5)
            end

            -- Items Out
            local myItems = rowData._fullMyItems
            if myItems and #myItems > 0 then
                GameTooltip:AddLine("Items Out:", 1, 1, 1)
                for i = 1, #myItems do
                    GameTooltip:AddLine("  " .. myItems[i])
                end
            else
                GameTooltip:AddDoubleLine("Items Out:", "(none)", 1, 1, 1, 0.5, 0.5, 0.5)
            end

            GameTooltip:AddDoubleLine("Date:", rowData.dateStr or "Unknown", 1, 1, 1, 1, 0.82, 0)
            if rowData._charDisplay then
                GameTooltip:AddDoubleLine("Character:", rowData._charDisplay, 1, 1, 1, 1, 0.82, 0)
            end
            GameTooltip:Show()
            return true
        end,
        OnLeave = function(st, cellFrame, rowFrame, rowData, columnData, rowIndex)
            if rowIndex ~= st.selected or not st.selectionEnabled then
                st:SetHighLightColor(rowFrame, nil)
            end
            GameTooltip:Hide()
            return true
        end,
    }, nil, true)

    -- Task 2.8: Summary label at bottom-left (AC 7)
    local summaryLabel = StdUi:Label(window, "Trades: 0 | Gold In: 0g | Gold Out: 0g | Net: 0g", nil, nil, 450, 14)
    summaryLabel:SetPoint("BOTTOMLEFT", window, "BOTTOMLEFT", 15, 12)
    self.summaryLabel = summaryLabel

    -- Task 2.9: Clear Log and Clear All buttons at bottom-right (AC 8)
    local btnHeight = 25
    local clearAllBtn = StdUi:Button(window, 80, btnHeight, "Clear All")
    clearAllBtn:SetPoint("BOTTOMRIGHT", window, "BOTTOMRIGHT", -15, 8)
    clearAllBtn:SetScript("OnClick", function()
        StaticPopup_Show("IB_CONFIRM_CLEAR_ALL_TRADELOGS")
    end)

    local clearBtn = StdUi:Button(window, 100, btnHeight, "Clear Log")
    clearBtn:SetPoint("RIGHT", clearAllBtn, "LEFT", -6, 0)
    clearBtn:SetScript("OnClick", function()
        StaticPopup_Show("IB_CONFIRM_CLEAR_TRADELOG")
    end)

    window:Hide()
end

------------------------------------------------------------------------
-- Data Building and Filtering (Story 6.2, Task 3)
------------------------------------------------------------------------

function Module:BuildTradeLogData()
    local searchText = (self.searchBox and self.searchBox:GetText() or ""):lower()
    local data = {}

    local function Truncate(str, maxLen)
        if #str <= maxLen then return str end
        local cutoff = maxLen - 2
        -- Walk back to a valid UTF-8 boundary (avoid splitting multi-byte chars)
        while cutoff > 0 and str:byte(cutoff) >= 128 and str:byte(cutoff) < 192 do
            cutoff = cutoff - 1
        end
        return str:sub(1, cutoff) .. ".."
    end

    local function ProcessEntry(entry, charPrefix)
        local ts = entry.timestamp or 0
        local dateStr = ts > 0 and date("%Y-%m-%d %H:%M", ts) or "Unknown"

        local pName = entry.playerName or "Unknown"
        local theirGold = entry.theirGold or 0
        local myGold = entry.myGold or 0
        local theirItems = entry.theirItems or {}
        local myItems = entry.myItems or {}
        local character = entry.character or "Unknown"
        local realm = entry.realm or ""

        -- Search filter (AC 3) — match playerName and item names
        if searchText ~= "" then
            local found = false
            if pName:lower():find(searchText, 1, true) then
                found = true
            end
            if not found then
                for i = 1, #theirItems do
                    if theirItems[i]:lower():find(searchText, 1, true) then
                        found = true
                        break
                    end
                end
            end
            if not found then
                for i = 1, #myItems do
                    if myItems[i]:lower():find(searchText, 1, true) then
                        found = true
                        break
                    end
                end
            end
            if not found then return nil end
        end

        -- Display name: prefix with [CharName] in All Characters mode
        local displayName
        if charPrefix then
            displayName = Truncate(charPrefix .. " " .. pName, 20)
        else
            displayName = Truncate(pName, 20)
        end

        -- Items count display
        local itemsInCount = #theirItems
        local itemsOutCount = #myItems
        local itemsInStr = itemsInCount > 0 and (itemsInCount .. " item" .. (itemsInCount > 1 and "s" or "")) or "\226\128\148"
        local itemsOutStr = itemsOutCount > 0 and (itemsOutCount .. " item" .. (itemsOutCount > 1 and "s" or "")) or "\226\128\148"

        return {
            dateStr = dateStr,
            playerName = displayName,
            goldInStr = IBTools:FormatRawCurrencyColored(theirGold),
            goldOutStr = IBTools:FormatRawCurrencyColored(myGold),
            itemsInStr = itemsInStr,
            itemsOutStr = itemsOutStr,
            -- Hidden sort/summary fields
            _timestamp = ts,
            _theirGoldCopper = theirGold,
            _myGoldCopper = myGold,
            -- Full-text for tooltip
            _fullPlayerName = pName,
            _fullTheirItems = theirItems,
            _fullMyItems = myItems,
            _goldInFormatted = IBTools:FormatRawCurrency(theirGold),
            _goldOutFormatted = IBTools:FormatRawCurrency(myGold),
            _charDisplay = character .. " - " .. realm,
        }
    end

    if self.showAllCharacters then
        -- AC 4: Merge all character logs
        for profileKey, charData in pairs(IBTools.db.sv.char or {}) do
            local charTradeLog = charData.tradeLog
            if charTradeLog then
                local charName = profileKey:match("^(.-)%s*%-") or profileKey
                local prefix = "[" .. charName .. "]"
                for i = 1, #charTradeLog do
                    local row = ProcessEntry(charTradeLog[i], prefix)
                    if row then
                        data[#data + 1] = row
                    end
                end
            end
        end
    else
        -- Current character only
        local log = IBTools.db.char.tradeLog or {}
        for i = 1, #log do
            local row = ProcessEntry(log[i], nil)
            if row then
                data[#data + 1] = row
            end
        end
    end

    -- Default sort: timestamp descending (newest first) (AC 5)
    table.sort(data, function(a, b)
        return (a._timestamp or 0) > (b._timestamp or 0)
    end)

    return data
end

------------------------------------------------------------------------
-- Summary Bar Update (Story 6.2, Task 4)
------------------------------------------------------------------------

function Module:UpdateSummaryBar(data)
    if not self.summaryLabel then return end

    local count = #data
    local goldIn = 0
    local goldOut = 0

    for i = 1, count do
        local row = data[i]
        goldIn = goldIn + (row._theirGoldCopper or 0)
        goldOut = goldOut + (row._myGoldCopper or 0)
    end

    local net = goldIn - goldOut
    local netStr = IBTools:FormatRawCurrency(math.abs(net))
    local netColored
    if net >= 0 then
        netColored = "|cff00ff00" .. netStr .. "|r"
    else
        netColored = "|cffff0000-" .. netStr .. "|r"
    end

    local goldInStr = IBTools:FormatRawCurrency(goldIn)
    local goldOutStr = IBTools:FormatRawCurrency(goldOut)
    self.summaryLabel:SetText("Trades: " .. count .. " | Gold In: " .. goldInStr .. " | Gold Out: " .. goldOutStr .. " | Net: " .. netColored)
end

------------------------------------------------------------------------
-- Refresh Integration (Story 6.2, Task 5)
------------------------------------------------------------------------

function Module:RefreshTradeLogTable()
    if not self.logScrollTable then return end
    local data = self:BuildTradeLogData()
    self.logScrollTable:SetData(data)
    self:UpdateSummaryBar(data)
end
