-- IBMailLog - Mail transaction logging (Story 5.1)
-- Automatically logs all mail when the player opens the mailbox or sends gold.
-- Provides an auditable history of gold transactions via mail.
local IBTools = LibStub("AceAddon-3.0"):GetAddon("InfinityBoostTools")
local Module = IBTools:NewModule("IBMailLog", "AceEvent-3.0")

------------------------------------------------------------------------
-- Pending sent-mail tracking (populated by SendMail hook)
------------------------------------------------------------------------

local pendingSend = nil -- {recipient, subject, money} captured before MAIL_SEND_SUCCESS

------------------------------------------------------------------------
-- Module Lifecycle (Task 1, AC 1 & 8)
------------------------------------------------------------------------

function Module:OnInitialize()
    -- Hook SendMail to capture outgoing mail data before the event fires (Task 4.3)
    hooksecurefunc("SendMail", function(recipient, subject, _body)
        pendingSend = {
            recipient = recipient,
            subject = subject,
            money = GetSendMailMoney() or 0, -- copper
        }
    end)
end

function Module:OnEnable()
    self.inboxDebounceTimer = nil

    self:RegisterEvent("MAIL_SHOW", "OnMailShow")
    self:RegisterEvent("MAIL_INBOX_UPDATE", "OnMailInboxUpdate")
    self:RegisterEvent("MAIL_SEND_SUCCESS", "OnMailSendSuccess")
    self:RegisterEvent("MAIL_CLOSED", "OnMailClosed")
    self:RegisterEvent("MAIL_FAILED", "OnMailFailed")

    local cs = IBTools.colorString
    print(cs .. " [Mail Log] loaded.")
end

function Module:OnDisable()
    self:UnregisterEvent("MAIL_SHOW")
    self:UnregisterEvent("MAIL_INBOX_UPDATE")
    self:UnregisterEvent("MAIL_SEND_SUCCESS")
    self:UnregisterEvent("MAIL_CLOSED")
    self:UnregisterEvent("MAIL_FAILED")

    if self.inboxDebounceTimer then
        self.inboxDebounceTimer:Cancel()
        self.inboxDebounceTimer = nil
    end

    pendingSend = nil
end

function Module:Toggle()
    if self.logWindow and self.logWindow:IsShown() then
        self.logWindow:Hide()
        return
    end

    if not self.logWindow then
        self:DrawMailLogWindow()
    end

    self:RefreshMailLogTable()
    self.logWindow:Show()
end

------------------------------------------------------------------------
-- Deduplication (Task 2.4)
------------------------------------------------------------------------

local function IsDuplicate(log, entry, windowSeconds)
    for i = #log, 1, -1 do
        local existing = log[i]
        -- Early exit: entries are chronological — once we're past the window, stop
        if (entry.timestamp - (existing.timestamp or 0)) > windowSeconds then
            break
        end
        if (existing.from or "") == (entry.from or "")
            and (existing.subject or "") == (entry.subject or "")
            and (existing.goldAmount or 0) == (entry.goldAmount or 0)
            and (existing.direction or "sent") == (entry.direction or "sent")
            and (existing.mailIndex or 0) == (entry.mailIndex or 0) then
            return true
        end
    end
    return false
end

------------------------------------------------------------------------
-- Retention enforcement (Task 5, AC 6)
------------------------------------------------------------------------

local function EnforceRetention(log)
    local maxEntries = IBTools.db.char.mailLogMaxEntries or 1000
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
-- Inbox scanning helper (shared by MAIL_SHOW and MAIL_INBOX_UPDATE)
------------------------------------------------------------------------

function Module:ScanInbox()
    local log = IBTools.db.char.mailLog
    if not log then
        IBTools.db.char.mailLog = {}
        log = IBTools.db.char.mailLog
    end

    local numItems = GetInboxNumItems()
    local playerName = UnitName("player")
    local realmName = GetRealmName()
    local now = time()

    for i = 1, numItems do
        local _packageIcon, _stationeryIcon, sender, subject, money,
              _CODAmount, _daysLeft, quantity, _wasRead, _wasReturned,
              _textCreated, _canReply, _isGM, _itemTextCreated = GetInboxHeaderInfo(i)

        local entry = {
            timestamp = now,
            from = sender or "Unknown",
            to = playerName,
            subject = subject or "",
            goldAmount = money or 0, -- copper (raw from API)
            itemsAttached = quantity or 0,
            character = playerName,
            realm = realmName,
            direction = "received",
            mailIndex = i, -- disambiguates identical mails in the same scan
        }

        -- Dedup window: 1 day (86400s) — prevents re-logging same mail on repeated opens (Task 2.4)
        if not IsDuplicate(log, entry, 86400) then
            log[#log + 1] = entry
        end
    end

    EnforceRetention(log)
end

------------------------------------------------------------------------
-- Event Handlers
------------------------------------------------------------------------

-- Task 2: MAIL_SHOW — player opens mailbox (AC 2)
function Module:OnMailShow()
    self:ScanInbox()
end

-- Task 3: MAIL_INBOX_UPDATE — new mail while mailbox open (AC 3)
function Module:OnMailInboxUpdate()
    -- Debounce rapid-fire events: 0.5s (Task 3.2)
    if self.inboxDebounceTimer then
        self.inboxDebounceTimer:Cancel()
        self.inboxDebounceTimer = nil
    end
    self.inboxDebounceTimer = C_Timer.NewTimer(0.5, function()
        Module.inboxDebounceTimer = nil
        Module:ScanInbox()
    end)
end

-- MAIL_CLOSED — cancel pending debounce and clear stale state
function Module:OnMailClosed()
    if self.inboxDebounceTimer then
        self.inboxDebounceTimer:Cancel()
        self.inboxDebounceTimer = nil
    end
end

-- MAIL_FAILED — clear stale pendingSend so it doesn't leak into next success
function Module:OnMailFailed()
    pendingSend = nil
end

-- Task 4: MAIL_SEND_SUCCESS — outgoing mail succeeded (AC 4)
function Module:OnMailSendSuccess()
    local log = IBTools.db.char.mailLog
    if not log then
        IBTools.db.char.mailLog = {}
        log = IBTools.db.char.mailLog
    end

    local now = time()
    local recipient = pendingSend and pendingSend.recipient or nil

    -- Check if IBMailSender already logged this send (Task 4.1)
    -- Scan last 5 entries for a sent entry to the same recipient within 2 seconds
    local alreadyLogged = false
    if recipient then
        local recipientLower = recipient:lower()
        for i = #log, math.max(1, #log - 4), -1 do
            local existing = log[i]
            local dir = existing.direction or "sent" -- legacy entries have no direction (AC 7)
            if dir == "sent"
                and (now - (existing.timestamp or 0)) <= 2
                and ((existing.to or ""):lower() == recipientLower) then
                alreadyLogged = true
                break
            end
        end
    end

    if not alreadyLogged and pendingSend then
        local playerName = UnitName("player")
        log[#log + 1] = {
            timestamp = now,
            from = playerName,
            to = pendingSend.recipient or "Unknown",
            subject = pendingSend.subject or "",
            goldAmount = pendingSend.money or 0, -- copper
            itemsAttached = 0,
            character = playerName,
            realm = GetRealmName(),
            direction = "sent",
        }
    end

    pendingSend = nil
    EnforceRetention(log)
end

------------------------------------------------------------------------
-- Legacy Gold Normalization (Story 5.2, AC 6)
------------------------------------------------------------------------

--- Returns goldAmount in copper, handling legacy IBMailSender entries.
--- Legacy entries (no direction field) store goldAmount in gold units.
--- New entries (with direction field) store goldAmount in copper.
local function NormalizeGoldToCopper(entry)
    if entry.direction then
        return entry.goldAmount or 0
    else
        return (entry.goldAmount or 0) * 10000
    end
end

------------------------------------------------------------------------
-- Confirmation Dialogs (Story 5.2, AC 8)
------------------------------------------------------------------------

StaticPopupDialogs["IB_CONFIRM_CLEAR_MAILLOG"] = {
    text = "Clear mail log for this character?",
    button1 = "Yes",
    button2 = "No",
    OnAccept = function()
        IBTools.db.char.mailLog = {}
        local mod = IBTools:GetModule("IBMailLog")
        mod:RefreshMailLogTable()
    end,
    timeout = 0,
    whileDead = true,
    hideOnEscape = true,
}

StaticPopupDialogs["IB_CONFIRM_CLEAR_ALL_MAILLOGS"] = {
    text = "Clear ALL character mail logs? This cannot be undone.",
    button1 = "Yes",
    button2 = "No",
    OnAccept = function()
        for profileKey, charData in pairs(IBTools.db.sv.char or {}) do
            if charData.mailLog then
                charData.mailLog = {}
            end
        end
        local mod = IBTools:GetModule("IBMailLog")
        mod:RefreshMailLogTable()
    end,
    timeout = 0,
    whileDead = true,
    hideOnEscape = true,
}

------------------------------------------------------------------------
-- UI: Mail Log Window (Story 5.2, Tasks 1–8)
------------------------------------------------------------------------

function Module:DrawMailLogWindow()
    local StdUi = LibStub("StdUi")

    -- Task 1.2: Create window (AC 1)
    local window = StdUi:Window(UIParent, 700, 450, "|cff00d4ffInfinityBoost|r Mail Log")
    window:SetFrameLevel(IBTools:GetNextFrameLevel())
    window:SetClampedToScreen(true)
    _G["IBMailLogWindow"] = window
    tinsert(UISpecialFrames, "IBMailLogWindow")

    -- Task 1.3: Position persistence (AC 1)
    local pos = IBTools.db.char.windowPositions.mailLog
    if pos then
        window:ClearAllPoints()
        window:SetPoint(pos[1], UIParent, pos[3], pos[4], pos[5])
    else
        window:SetPoint("CENTER", UIParent, "CENTER", 0, 0)
    end

    window:HookScript("OnDragStop", function(frame)
        local point, _, relativePoint, xOfs, yOfs = frame:GetPoint()
        IBTools.db.char.windowPositions.mailLog = { point, "UIParent", relativePoint, xOfs, yOfs }
    end)

    self.logWindow = window
    self.showAllCharacters = false

    local yOffset = -35

    -- Task 2: Search bar (AC 3)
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
        -- 300ms debounce (AC 3)
        if Module.searchTimer then
            Module.searchTimer:Cancel()
            Module.searchTimer = nil
        end
        Module.searchTimer = C_Timer.NewTimer(0.3, function()
            Module.searchTimer = nil
            Module:RefreshMailLogTable()
        end)
    end)
    self.searchBox = searchBox

    -- Task 3: Character toggle (AC 4)
    local allCharsCheck = StdUi:Checkbox(window, "All Characters")
    allCharsCheck:SetPoint("LEFT", searchBox, "RIGHT", 15, 0)
    allCharsCheck:SetChecked(false)
    allCharsCheck:HookScript("OnClick", function()
        Module.showAllCharacters = allCharsCheck:GetChecked()
        Module:RefreshMailLogTable()
    end)
    self.allCharsCheck = allCharsCheck

    yOffset = yOffset - 56  -- 24px search bar + 20px ScrollTable header (above anchor) + 12px padding

    -- Task 4: ScrollTable with columns (AC 2, 5, 6, 7, 10)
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
            name = "From/To",
            index = "fromTo",
            width = 130,
            align = "LEFT",
        },
        {
            name = "Subject",
            index = "subject",
            width = 130,
            align = "LEFT",
        },
        {
            name = "Gold",
            index = "goldStr",
            width = 100,
            align = "RIGHT",
            compareSort = function(st, rowA, rowB, sortBy)
                local a = st:GetRow(rowA)._copperAmount or 0
                local b = st:GetRow(rowB)._copperAmount or 0
                if a == b then return false end
                local dir = st.columns[sortBy].sort or "asc"
                if dir == "asc" then return a > b else return a < b end
            end,
        },
        {
            name = "Items",
            index = "itemsStr",
            width = 50,
            align = "CENTER",
        },
        {
            name = "Direction",
            index = "directionText",
            width = 70,
            align = "CENTER",
            color = function(st, value, rowData, columnData)
                return rowData._dirColor
            end,
        },
    }

    local scrollTable = StdUi:ScrollTable(window, columns, 14, 20)
    scrollTable:SetPoint("TOPLEFT", window, "TOPLEFT", 10, yOffset)
    scrollTable:SetPoint("TOPRIGHT", window, "TOPRIGHT", -10, yOffset)
    self.logScrollTable = scrollTable

    -- Row tooltip: show full mail details on hover
    scrollTable:RegisterEvents({
        OnEnter = function(st, cellFrame, rowFrame, rowData, columnData, rowIndex)
            st:SetHighLightColor(rowFrame, st.stdUi.config.highlight.color)
            GameTooltip:SetOwner(rowFrame, "ANCHOR_CURSOR")
            GameTooltip:ClearLines()
            GameTooltip:AddLine("|cff00d4ffMail Details|r")
            GameTooltip:AddDoubleLine("From:", rowData._fullFrom or "Unknown", 1, 1, 1, 1, 0.82, 0)
            GameTooltip:AddDoubleLine("To:", rowData._fullTo or "Unknown", 1, 1, 1, 1, 0.82, 0)
            GameTooltip:AddDoubleLine("Subject:", rowData._fullSubject or "", 1, 1, 1, 1, 0.82, 0)
            GameTooltip:AddDoubleLine("Gold:", rowData._goldFormatted or "0c", 1, 1, 1, 1, 0.82, 0)
            GameTooltip:AddDoubleLine("Date:", rowData.dateStr or "Unknown", 1, 1, 1, 1, 0.82, 0)
            GameTooltip:AddDoubleLine("Direction:", rowData.directionText or "Sent", 1, 1, 1, 1, 0.82, 0)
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
        OnClick = function(st, cellFrame, rowFrame, rowData, columnData, rowIndex, button)
            if button == "LeftButton" then
                if st:GetSelection() == rowIndex then
                    st:ClearSelection()
                else
                    st:SetSelection(rowIndex)
                end
                return true
            end
        end,
    }, nil, true)

    -- Task 6: Summary status bar (AC 9)
    local summaryLabel = StdUi:Label(window, "Entries: 0 | Gold Sent: 0g | Gold Received: 0g", nil, nil, 450, 14)
    summaryLabel:SetPoint("BOTTOMLEFT", window, "BOTTOMLEFT", 15, 12)
    self.summaryLabel = summaryLabel

    -- Task 7: Clear buttons (AC 8)
    local btnHeight = 25
    local clearAllBtn = StdUi:Button(window, 80, btnHeight, "Clear All")
    clearAllBtn:SetPoint("BOTTOMRIGHT", window, "BOTTOMRIGHT", -15, 8)
    clearAllBtn:SetScript("OnClick", function()
        StaticPopup_Show("IB_CONFIRM_CLEAR_ALL_MAILLOGS")
    end)

    local clearBtn = StdUi:Button(window, 100, btnHeight, "Clear Log")
    clearBtn:SetPoint("RIGHT", clearAllBtn, "LEFT", -6, 0)
    clearBtn:SetScript("OnClick", function()
        StaticPopup_Show("IB_CONFIRM_CLEAR_MAILLOG")
    end)

    window:Hide()
end

------------------------------------------------------------------------
-- Data Building and Filtering (Story 5.2, Task 5)
------------------------------------------------------------------------

function Module:BuildMailLogData()
    local searchText = (self.searchBox and self.searchBox:GetText() or ""):lower()
    local data = {}

    -- Direction color constants
    local COLOR_SENT = { r = 0, g = 1, b = 0, a = 1 }       -- green
    local COLOR_RECEIVED = { r = 0, g = 0.83, b = 1, a = 1 } -- cyan

    local function Truncate(str, maxLen)
        if #str > maxLen then
            return str:sub(1, maxLen - 2) .. ".."
        end
        return str
    end

    local function ProcessEntry(entry, charPrefix)
        local ts = entry.timestamp or 0
        local dateStr = ts > 0 and date("%Y-%m-%d %H:%M", ts) or "Unknown"

        local from = entry.from or entry.character or "Unknown"
        local to = entry.to or "Unknown"
        local subj = entry.subject or ""
        local direction = entry.direction or "sent"
        local items = entry.itemsAttached or 0

        -- Search filter (AC 3) — filter on original values before truncation
        if searchText ~= "" then
            local fromLower = from:lower()
            local toLower = to:lower()
            local subjLower = subj:lower()
            if not fromLower:find(searchText, 1, true)
                and not toLower:find(searchText, 1, true)
                and not subjLower:find(searchText, 1, true) then
                return nil
            end
        end

        -- Disambiguate in All Characters mode; truncate to fit column widths
        local fromTo
        if charPrefix then
            fromTo = Truncate(charPrefix .. " " .. from .. " > " .. to, 20)
        else
            fromTo = Truncate(from .. " > " .. to, 20)
        end
        subj = Truncate(subj, 20)

        local copperAmount = NormalizeGoldToCopper(entry)

        -- Direction display (AC 7) — color applied via ScrollTable color function
        local dirText, dirColor
        if direction == "received" then
            dirText = "Received"
            dirColor = COLOR_RECEIVED
        else
            dirText = "Sent"
            dirColor = COLOR_SENT
        end

        return {
            dateStr = dateStr,
            fromTo = fromTo,
            subject = subj,
            goldStr = IBTools:FormatRawCurrencyColored(copperAmount),
            itemsStr = tostring(items),
            directionText = dirText,
            -- Hidden sort/summary fields
            _timestamp = ts,
            _copperAmount = copperAmount,
            _dirColor = dirColor,
            _direction = direction,
            -- Full-text for tooltip
            _fullFrom = from,
            _fullTo = to,
            _fullSubject = entry.subject or "",
            _goldFormatted = IBTools:FormatRawCurrency(copperAmount),
        }
    end

    if self.showAllCharacters then
        -- AC 4: Merge all character logs
        for profileKey, charData in pairs(IBTools.db.sv.char or {}) do
            local charMailLog = charData.mailLog
            if charMailLog then
                -- Extract char name from profileKey ("CharName - RealmName" → "CharName")
                local charName = profileKey:match("^(.-)%s*%-") or profileKey
                local prefix = "[" .. charName .. "]"
                for i = 1, #charMailLog do
                    local row = ProcessEntry(charMailLog[i], prefix)
                    if row then
                        data[#data + 1] = row
                    end
                end
            end
        end
    else
        -- Current character only
        local log = IBTools.db.char.mailLog or {}
        for i = 1, #log do
            local row = ProcessEntry(log[i], nil)
            if row then
                data[#data + 1] = row
            end
        end
    end

    -- Default sort: timestamp descending (newest first) (AC 2)
    table.sort(data, function(a, b)
        return (a._timestamp or 0) > (b._timestamp or 0)
    end)

    return data
end

------------------------------------------------------------------------
-- Summary Bar Update (Story 5.2, Task 6)
------------------------------------------------------------------------

function Module:UpdateSummaryBar(data)
    if not self.summaryLabel then return end

    local count = #data
    local goldSent = 0
    local goldReceived = 0

    for i = 1, count do
        local row = data[i]
        local copper = row._copperAmount or 0
        if row._direction == "received" then
            goldReceived = goldReceived + copper
        else
            goldSent = goldSent + copper
        end
    end

    local sentStr = IBTools:FormatRawCurrency(goldSent)
    local recvStr = IBTools:FormatRawCurrency(goldReceived)
    self.summaryLabel:SetText("Entries: " .. count .. " | Gold Sent: " .. sentStr .. " | Gold Received: " .. recvStr)
end

------------------------------------------------------------------------
-- Refresh Integration (Story 5.2, Task 8)
------------------------------------------------------------------------

function Module:RefreshMailLogTable()
    if not self.logScrollTable then return end
    local data = self:BuildMailLogData()
    self.logScrollTable:SetData(data)
    self:UpdateSummaryBar(data)
end
