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

    self:RefreshLogTable()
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
    IBTools:CreateScrollTableViewer(self, {
        title = "Mail Log",
        globalName = "IBMailLogWindow",
        positionKey = "mailLog",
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
            { name = "From/To",   index = "fromTo",        width = 130, align = "LEFT" },
            { name = "Subject",   index = "subject",       width = 130, align = "LEFT" },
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
            { name = "Items",     index = "itemsStr",      width = 50,  align = "CENTER" },
            {
                name = "Direction",
                index = "directionText",
                width = 70,
                align = "CENTER",
                color = function(st, value, rowData, columnData)
                    return rowData._dirColor
                end,
            },
        },
        tooltipBuilder = function(rowData)
            GameTooltip:AddLine("|cff00d4ffMail Details|r")
            GameTooltip:AddDoubleLine("From:", rowData._fullFrom or "Unknown", 1, 1, 1, 1, 0.82, 0)
            GameTooltip:AddDoubleLine("To:", rowData._fullTo or "Unknown", 1, 1, 1, 1, 0.82, 0)
            GameTooltip:AddDoubleLine("Subject:", rowData._fullSubject or "", 1, 1, 1, 1, 0.82, 0)
            GameTooltip:AddDoubleLine("Gold:", rowData._goldFormatted or "0c", 1, 1, 1, 1, 0.82, 0)
            GameTooltip:AddDoubleLine("Date:", rowData.dateStr or "Unknown", 1, 1, 1, 1, 0.82, 0)
            GameTooltip:AddDoubleLine("Direction:", rowData.directionText or "Sent", 1, 1, 1, 1, 0.82, 0)
        end,
        onRowClick = function(st, cellFrame, rowFrame, rowData, columnData, rowIndex, button)
            if button == "LeftButton" then
                if st:GetSelection() == rowIndex then
                    st:ClearSelection()
                else
                    st:SetSelection(rowIndex)
                end
                return true
            end
        end,
        clearDialogKey = "IB_CONFIRM_CLEAR_MAILLOG",
        clearAllDialogKey = "IB_CONFIRM_CLEAR_ALL_MAILLOGS",
    })
end

------------------------------------------------------------------------
-- Data Building and Filtering (Story 5.2, Task 5)
------------------------------------------------------------------------

-- Direction color constants
local COLOR_SENT = { r = 0, g = 1, b = 0, a = 1 }       -- green
local COLOR_RECEIVED = { r = 0, g = 0.83, b = 1, a = 1 } -- cyan

local function ProcessEntry(entry, charPrefix, searchText)
    local ts = entry.timestamp or 0
    local dateStr = ts > 0 and date("%Y-%m-%d %H:%M", ts) or "Unknown"

    local from = entry.from or entry.character or "Unknown"
    local to = entry.to or "Unknown"
    local subj = entry.subject or ""
    local direction = entry.direction or "sent"
    local items = entry.itemsAttached or 0

    -- Search filter (AC 3) — filter on original values before truncation
    if searchText ~= "" then
        if not from:lower():find(searchText, 1, true)
            and not to:lower():find(searchText, 1, true)
            and not subj:lower():find(searchText, 1, true) then
            return nil
        end
    end

    -- Disambiguate in All Characters mode; truncate to fit column widths
    local fromTo
    if charPrefix then
        fromTo = IBTools.Truncate(charPrefix .. " " .. from .. " > " .. to, 20)
    else
        fromTo = IBTools.Truncate(from .. " > " .. to, 20)
    end
    subj = IBTools.Truncate(subj, 20)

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

function Module:BuildMailLogData()
    return IBTools:BuildLogData(self, {
        dbLogKey = "mailLog",
        processEntry = ProcessEntry,
    })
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

function Module:RefreshLogTable()
    if not self.logScrollTable then return end
    local data = self:BuildMailLogData()
    self.logScrollTable:SetData(data)
    self:UpdateSummaryBar(data)
end

-- Backward-compatible alias for StaticPopupDialogs and external callers
Module.RefreshMailLogTable = Module.RefreshLogTable
