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
        if IBTools.sendsOne then return end -- the Mail Sender says what it sent (LogSent)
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
-- Is it a mail that was seen before?
------------------------------------------------------------------------

local STAYS = 30 -- days that a mail stays in the mailbox. The game says how many are left, and that says when it arrived
-- It is worked out each time that the mailbox is seen, and the days that are left are the ones of a moment before
local ABOUT_THE_SAME = 900 -- seconds

local function WhenItArrived(daysLeft)
    return math.floor(IBTools:Now() - (STAYS - (daysLeft or STAYS)) * 86400 + 0.5)
end

--- Two that arrived for the same character, from the same person and with the same subject and gold.
local function LooksLike(one, mail)
    return one.direction == "received" and one.to == mail.to and one.subject == mail.subject
        and (one.from == mail.from or one.from == "Unknown" or mail.from == "Unknown")
        and (one.goldAmount == mail.goldAmount or mail.goldAmount == 0) -- its gold was taken
end

--- A mail is known by who sent it, its subject, its gold and when it arrived, and not by its place in the mailbox, which changes. `used`: the
--- ones that another mail of the same look is already: two that are alike are two.
function Module:Find(list, mail, used)
    for i = #list, 1, -1 do
        local one = list[i]
        if not used[one] and not one.gone and LooksLike(one, mail) then
            local isIt
            if one.arrivedAt then
                isIt = math.abs(one.arrivedAt - mail.arrivedAt) <= ABOUT_THE_SAME
            else -- from before it was written: it was seen after it arrived
                isIt = (one.timestamp or 0) >= mail.arrivedAt - ABOUT_THE_SAME
            end
            if isIt then
                if one.from == "Unknown" then one.from = mail.from end
                return one
            end
        end
    end
end

local TOGETHER, A_DAY = 2, 86400 -- seconds

--- The mails of a log, each one once. Until version 1.0.1 a mail that left was written in copper and also in gold, without a direction. One
--- that arrived was written again when its place in the mailbox changed, when its gold was taken, and once more for each day that it waited
--- there. That log does not tell a mail that waits for days from somebody who pays the same every day, so one of the same look after a day
--- is another mail. Nothing is taken out of the log.
function Module:EachOnce(log)
    local mails, seen, taken = {}, {}, {}
    local lately = {} -- the ones of the last day: a log can have thousands
    for _, mail in ipairs(log) do
        local at, known = mail.timestamp or 0, nil
        if not mail.arrivedAt and mail.direction ~= "sent" then -- this version writes when it arrived
            for i = #lately, 1, -1 do
                local one = lately[i]
                if at - seen[one] > A_DAY then
                    table.remove(lately, i)
                elseif not mail.direction then
                    if one.direction == "sent" and one.to == mail.to and one.subject == mail.subject
                        and one.goldAmount == Module.CopperOf(mail) and at - seen[one] <= TOGETHER then known = one end
                elseif at ~= seen[one] and LooksLike(one, mail) -- two of the same look are two
                    and not (taken[one] and mail.goldAmount ~= 0) then -- and gold that was taken does not come back
                    known = one
                    if one.from == "Unknown" then one.from = mail.from end
                end
                if known then break end
            end
        end
        if known then
            taken[known] = taken[known] or mail.goldAmount == 0
        else
            mails[#mails + 1] = mail
            lately[#lately + 1] = mail
        end
        seen[known or mail] = at
    end
    return mails
end

--- The mailbox shows all of its mails and these are not there: they were deleted, so one like them that comes now is another.
function Module:MarkGone(list, used, to)
    for _, one in ipairs(list) do
        if one.direction == "received" and one.arrivedAt and one.to == to and not used[one] then one.gone = true end
    end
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

--- `isLoaded`: the game has just said what is in it.
function Module:ScanInbox(isLoaded)
    local log = IBTools.db.char.mailLog
    if not log then
        IBTools.db.char.mailLog = {}
        log = IBTools.db.char.mailLog
    end

    local shown, all = GetInboxNumItems()
    local playerName = UnitName("player")
    local realmName = GetRealmName()
    local now = time()
    local mails, used = {}, {}

    for i = 1, shown do
        local _packageIcon, _stationeryIcon, sender, subject, money,
              _CODAmount, daysLeft, quantity, _wasRead, wasReturned = GetInboxHeaderInfo(i)

        mails[i] = {
            timestamp = now,
            from = sender or "Unknown",
            to = playerName,
            subject = subject or "",
            goldAmount = money or 0, -- copper (raw from API)
            itemsAttached = quantity or 0,
            character = playerName,
            realm = realmName,
            direction = "received",
            arrivedAt = WhenItArrived(daysLeft),
            returned = wasReturned and true or nil,
        }
        local known = self:Find(log, mails[i], used)
        if not known then
            log[#log + 1] = mails[i]
        end
        used[known or mails[i]] = true
    end

    -- When the mailbox opens, the game may not have asked for its mails yet
    local isWhole = isLoaded and shown >= (all or shown)
    if isWhole then self:MarkGone(log, used, playerName) end
    local arrived = IBTools:GetModule("IBArrivedMail", true)
    if arrived then arrived:See(mails, isWhole) end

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
        Module:ScanInbox(true)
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

-- Task 4: MAIL_SEND_SUCCESS — a mail that somebody sent by hand (AC 4)
function Module:OnMailSendSuccess()
    if pendingSend then
        self:LogSent(pendingSend.recipient or "Unknown", pendingSend.subject or "", pendingSend.money or 0)
    end
    pendingSend = nil
end

--- A mail that left, with its gold in copper.
function Module:LogSent(to, subject, copper)
    local log = IBTools.db.char.mailLog
    if not log then
        IBTools.db.char.mailLog = {}
        log = IBTools.db.char.mailLog
    end
    local playerName = UnitName("player")
    log[#log + 1] = {
        timestamp = time(),
        from = playerName,
        to = to,
        subject = subject,
        goldAmount = copper,
        itemsAttached = 0,
        character = playerName,
        realm = GetRealmName(),
        direction = "sent",
    }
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
Module.CopperOf = NormalizeGoldToCopper -- the Profit Tracker reads this log too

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
        entriesOf = function(log) return self:EachOnce(log) end,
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
