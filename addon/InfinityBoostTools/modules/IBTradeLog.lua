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

    self:RefreshLogTable()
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

        -- Track trade stats (Story 8.3)
        local stats = IBTools.db.char.stats
        stats.tradesCompletedToday = (stats.tradesCompletedToday or 0) + 1
        stats.tradesCompletedTotal = (stats.tradesCompletedTotal or 0) + 1
        if pending.theirGold and pending.theirGold > 0 then
            local received = math.floor(pending.theirGold / 10000) -- copper to gold
            stats.goldReceivedToday = (stats.goldReceivedToday or 0) + received
            stats.goldReceivedTotal = (stats.goldReceivedTotal or 0) + received
        end
        if pending.myGold and pending.myGold > 0 then
            local sent = math.floor(pending.myGold / 10000) -- copper to gold
            stats.goldSentToday = (stats.goldSentToday or 0) + sent
            stats.goldSentTotal = (stats.goldSentTotal or 0) + sent
        end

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
    IBTools:CreateScrollTableViewer(self, {
        title = "Trade Log",
        globalName = "IBTradeLogWindow",
        positionKey = "tradelog",
        columns = {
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
            { name = "Traded With", index = "playerName", width = 130, align = "LEFT" },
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
            { name = "Items In",  index = "itemsInStr",  width = 80, align = "CENTER" },
            { name = "Items Out", index = "itemsOutStr", width = 80, align = "CENTER" },
        },
        tooltipBuilder = function(rowData)
            GameTooltip:AddLine("|cff00d4ffTrade Details|r")
            GameTooltip:AddDoubleLine("Traded With:", rowData._fullPlayerName or "Unknown", 1, 1, 1, 1, 0.82, 0)
            GameTooltip:AddDoubleLine("Gold In:", rowData._goldInFormatted or "0c", 1, 1, 1, 1, 0.82, 0)
            GameTooltip:AddDoubleLine("Gold Out:", rowData._goldOutFormatted or "0c", 1, 1, 1, 1, 0.82, 0)

            local theirItems = rowData._fullTheirItems
            if theirItems and #theirItems > 0 then
                GameTooltip:AddLine("Items In:", 1, 1, 1)
                for i = 1, #theirItems do
                    GameTooltip:AddLine("  " .. theirItems[i])
                end
            else
                GameTooltip:AddDoubleLine("Items In:", "(none)", 1, 1, 1, 0.5, 0.5, 0.5)
            end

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
        end,
        clearDialogKey = "IB_CONFIRM_CLEAR_TRADELOG",
        clearAllDialogKey = "IB_CONFIRM_CLEAR_ALL_TRADELOGS",
    })
end

------------------------------------------------------------------------
-- Data Building and Filtering (Story 6.2, Task 3)
------------------------------------------------------------------------

local function ProcessEntry(entry, charPrefix, searchText)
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
        displayName = IBTools.Truncate(charPrefix .. " " .. pName, 20)
    else
        displayName = IBTools.Truncate(pName, 20)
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

function Module:BuildTradeLogData()
    return IBTools:BuildLogData(self, {
        dbLogKey = "tradeLog",
        processEntry = ProcessEntry,
    })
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

function Module:RefreshLogTable()
    if not self.logScrollTable then return end
    local data = self:BuildTradeLogData()
    self.logScrollTable:SetData(data)
    self:UpdateSummaryBar(data)
end

-- Backward-compatible alias for StaticPopupDialogs and external callers
Module.RefreshTradeLogTable = Module.RefreshLogTable
