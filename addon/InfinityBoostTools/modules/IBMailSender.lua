local IBTools = LibStub("AceAddon-3.0"):GetAddon("InfinityBoostTools")
local Module = IBTools:NewModule("IBMailSender", "AceEvent-3.0", "AceTimer-3.0")

-- It sends the mails of a list, one by one and in order: the ones that somebody writes in its window, and the ones of the website
-- (IBGoldList). A mail that may have gone is never sent again by itself.
--
-- What the game does with a mail was read, and not seen (in December of 2026, with the files of the game of 12.1.7):
-- * SendMail answers with MAIL_SEND_SUCCESS or MAIL_FAILED, and does not hear another one until then. An addon can call it without a press
--   of a key: it is only shut to /run (warcraft.wiki.gg/wiki/API_SendMail, "noscript"). If that were not so, ADDON_ACTION_BLOCKED says it.
-- * Before it sends gold to somebody who is not of the guild, a friend or of the account, the game asks. No addon can answer it, and a No
--   says nothing (warcraft.wiki.gg/wiki/SECURE_TRANSFER_CONFIRM_SEND_MAIL, and Blizzard_SecureTransferUI of the game).
-- * A subject takes 64 letters and the gold of a mail 7 digits (Blizzard_MailFrame/MailFrame.xml and
--   Blizzard_MoneyFrame/Mainline/MoneyInputFrame.xml, in github.com/Gethe/wow-ui-source).
-- * Gold goes to the characters of the same realm, or of one that is connected to it (support.blizzard.com/article/10818). From another
--   account it takes an hour to arrive, and it stays for 30 days (warcraft.wiki.gg/wiki/Mail).
local MAIL_STATUS = {
    WAITING  = "Waiting",
    SENDING  = "Sending",
    ASKING   = "The game asks", -- its own question, before it sends gold to somebody who is no friend. Only a person can answer it
    SENT     = "Sent",
    FAILED   = "Not sent",      -- the game said it, so it can be sent again
    NOT_SURE = "Not sure",      -- nobody said anything, and a person has to look
}
Module.STATUS = MAIL_STATUS

local COPPER = 10000
local NO_ANSWER = 10 -- seconds. The game answers in much less
-- What a character can have, and what the box where the game writes the gold of a mail takes
Module.MOST_GOLD = 9999999

-- Local helpers
local function NormalizeRealm(namePart)
    if not namePart:find("-") then
        local realm = GetRealmName()
        if realm then realm = realm:gsub("%s+", "") else realm = "" end
        return namePart .. "-" .. realm, realm
    else
        local name, realm = namePart:match("^(.-)%s*-%s*(.+)$")
        return namePart, realm
    end
end

local function ParseGoldAmount(str)
    if not str then return 0 end
    str = str:lower():gsub(",", ""):gsub("g", ""):match("^%s*(.-)%s*$")
    
    local amount = tonumber(str)
    if amount then return math.floor(amount) end
    
    local baseStr, suffix = str:match("^(%d+%.?%d*)([km])$")
    if baseStr and suffix then
        local num = tonumber(baseStr)
        if suffix == "k" then
            return math.floor(num * 1000)
        elseif suffix == "m" then
            return math.floor(num * 1000000)
        end
    end
    
    return 0
end

------------------------------------------------------------------------
-- Module Lifecycle
------------------------------------------------------------------------

function Module:OnInitialize()
    -- A mail that somebody sends with the window of the game: its answer is not of one of these
    hooksecurefunc("SendMail", function()
        self.isByHand = not IBTools.sendsOne
    end)
end

function Module:OnEnable()
    self.mailList = {}        -- the ones of its own window: they are only here, as what is written in it
    self.rows = self.mailList -- the ones that are being sent
    self.mailWindow = nil
    self.mailInProgress = false
    self.mailTimer = nil
    self.mailTimeoutTimer = nil
    self.current = nil        -- the mail that the game has not answered
    self.last = nil           -- the last one that left: its answer can come after nobody was sure
    self.onChange = nil
    self.byHand = false       -- the game wants a press for each mail

    self:RegisterEvent("MAIL_SHOW", "OnMailShow")
    self:RegisterEvent("MAIL_CLOSED", "OnMailClosed")
    self:RegisterEvent("PLAYER_MONEY", "OnPlayerMoney")
    self:RegisterEvent("MAIL_SEND_SUCCESS", "OnMailSuccess")
    self:RegisterEvent("MAIL_FAILED", "OnMailFailed")
    self:RegisterEvent("SECURE_TRANSFER_CONFIRM_SEND_MAIL", "OnTheGameAsks")
    self:RegisterEvent("ADDON_ACTION_BLOCKED", "OnBlocked")
    self:RegisterEvent("ADDON_ACTION_FORBIDDEN", "OnBlocked")

    local cs = IBTools.colorString
    print(cs .. " [Mail Sender] loaded.")
end

function Module:OnDisable()
    self:StopTimers()
    if self.uiRefreshTimer then
        self:CancelTimer(self.uiRefreshTimer)
        self.uiRefreshTimer = nil
    end
    self.mailList = {}
    self.rows = self.mailList
    self.mailInProgress = false
    self.current = nil
end

--- Pre-fill the mail input with recipient:amount lines.
--- Called by IBMacros ProcessImport routing for [IBPayout:1].
--- @param lines table Array of "Name-Realm:Amount" strings
function Module:PreFillRecipients(lines)
    if not lines or #lines == 0 then return end
    if not self.mailWindow then
        self:DrawMailWindow()
    end
    if self.mailInput and self.mailInput.editBox then
        self.mailInput.editBox:SetText(table.concat(lines, "\n"))
    end
    if self.isUnread then
        print(IBTools.colorString .. " [Mail Sender] " .. ((self.mailInProgress or self.current) and "Another list is being sent."
            or "Nobody knows if a mail of the list of before was sent: press Sent It or Did Not.")
            .. " This one goes in the table when nothing is left of it, or when you press Parse.")
    end
end

function Module:Toggle()
    local wasOpen = self.mailWindow and self.mailWindow:IsShown() -- a new one is seen as soon as it is made
    if not self.mailWindow then
        self:DrawMailWindow()
    end
    if wasOpen then
        self.mailWindow:Hide()
        if self.uiRefreshTimer then
            self:CancelTimer(self.uiRefreshTimer)
            self.uiRefreshTimer = nil
        end
    else
        self.mailWindow:Show()
        self:UpdateMailWindow()
        if self.mailInProgress and not self.uiRefreshTimer then
            self.uiRefreshTimer = self:ScheduleRepeatingTimer("UpdateMailWindow", 0.5)
        end
    end
end

------------------------------------------------------------------------
-- What is said before anything is sent
------------------------------------------------------------------------

function Module:MailboxIsOpen()
    -- The event says it with any window of the mail. The one of the game can be hidden by another addon
    return self.mailbox or (MailFrame and MailFrame:IsVisible()) or false
end

function Module:Postage()
    return GetSendMailPrice and GetSendMailPrice() or 30
end

--- How many mails wait, their gold, and the copper that they need with their postage.
function Module:WhatWaits(rows)
    local mails, gold = 0, 0
    for _, row in ipairs(rows) do
        if row.status == MAIL_STATUS.WAITING or row.status == MAIL_STATUS.FAILED then
            mails, gold = mails + 1, gold + row.amount
        end
    end
    return mails, gold, gold * COPPER + mails * self:Postage()
end

--- Is one of them waiting for its answer, or for a person to say if it went? Then nothing else is sent: the game could be busy with it.
function Module:Unsure(rows)
    for _, row in ipairs(rows) do
        if row.status == MAIL_STATUS.NOT_SURE or row.status == MAIL_STATUS.ASKING or row.status == MAIL_STATUS.SENDING then
            return row
        end
    end
end

--- Why these mails cannot be sent now, or nil.
function Module:WhyNot(rows)
    for _, row in ipairs(rows) do
        if row.amount > self.MOST_GOLD then
            return string.format("%s is of %sg, and a mail takes %sg. Trade it.", row.subject, IBTools:WithCommas(row.amount), IBTools:WithCommas(self.MOST_GOLD))
        end
    end
    if self.current or self.mailInProgress then return "A mail is on its way. Wait for its answer." end
    if self:Unsure(rows) then return "Say first if the mail that is not sure was sent." end
    local mails, _, copper = self:WhatWaits(rows)
    if mails == 0 then return "Nothing is left to send." end
    if not self:MailboxIsOpen() then return "Open a mailbox first." end
    if GetMoney() < copper then
        return "Not enough gold. You need " .. IBTools:FormatRawCurrency(copper - GetMoney()) .. " more."
    end
end

------------------------------------------------------------------------
-- One mail after the other
------------------------------------------------------------------------

function Module:StopTimers()
    if self.mailTimer then
        self:CancelTimer(self.mailTimer)
        self.mailTimer = nil
    end
    if self.mailTimeoutTimer then
        self:CancelTimer(self.mailTimeoutTimer)
        self.mailTimeoutTimer = nil
    end
end

function Module:Say(text)
    self.notice = text
    print(IBTools.colorString .. " [Mail Sender] " .. text)
end

--- Something of a mail changed: whoever shows it draws it again.
function Module:Changed()
    if self.onChange then self.onChange() end
    self:UpdateMailWindow()
end

--- Send the ones that wait. `onChange` is called each time that something of them changes. Returns why not, or nil.
function Module:Send(rows, onChange)
    local why = self:WhyNot(rows)
    if why then
        self:Say(why)
        return why
    end
    for _, row in ipairs(rows) do -- the game said that it did not go
        if row.status == MAIL_STATUS.FAILED then row.status = MAIL_STATUS.WAITING end
    end
    self.rows, self.onChange, self.mailInProgress = rows, onChange, true
    if self.mailWindow and self.mailWindow:IsShown() and not self.uiRefreshTimer then
        self.uiRefreshTimer = self:ScheduleRepeatingTimer("UpdateMailWindow", 0.5)
    end
    self.notice = nil
    self:MailNextEntry()
end

function Module:StartMailing()
    self:Send(self.mailList)
end

--- Nothing else is sent. The one that is on its way still gets its answer.
function Module:Stop(why)
    self.mailInProgress = false
    if self.mailTimer then
        self:CancelTimer(self.mailTimer)
        self.mailTimer = nil
    end
    if self.uiRefreshTimer then
        self:CancelTimer(self.uiRefreshTimer)
        self.uiRefreshTimer = nil
    end
    if why then self:Say(why) end
    self:Changed()
end

function Module:CancelMailing()
    self:Stop("Stopped. Press Send to go on from there.")
end

function Module:MailNextEntry()
    self.mailTimer = nil
    if not self.mailInProgress or self.current then return end

    if not self:MailboxIsOpen() then
        self:Stop("The mailbox closed. Open it and press Send to go on.")
        return
    end

    local row
    for _, one in ipairs(self.rows) do
        if one.status == MAIL_STATUS.WAITING then
            row = one
            break
        end
    end
    if not row then
        local refused = self:WhatWaits(self.rows)
        self:Stop(refused == 0 and "Done: nothing is left to send." or string.format(
            "%d mail%s not sent: the game refused %s. Look at the name, and press Send to try again.", refused,
            refused == 1 and " was" or "s were", refused == 1 and "it" or "them"))
        return
    end

    -- A mail that somebody sends by hand: the game does not hear another one until it answers
    if C_Mail and C_Mail.IsCommandPending and C_Mail.IsCommandPending() then
        self.mailTimer = self:ScheduleTimer("MailNextEntry", 0.5)
        return
    end

    local copper, postage = row.amount * COPPER, self:Postage()
    if GetMoney() < copper + postage then
        self:Stop("Not enough gold for the next one. You need " .. IBTools:FormatRawCurrency(copper + postage - GetMoney()) .. " more.")
        return
    end

    -- What was left in the window of the game would go with it
    if ClearSendMail then ClearSendMail() end
    if SetSendMailCOD then SetSendMailCOD(0) end
    if SetSendMailMoney(copper) == false or (GetSendMailMoney and GetSendMailMoney() ~= copper) then
        row.status = MAIL_STATUS.FAILED
        self:Stop("The game did not take the gold of " .. row.subject .. ", so it was not sent.")
        return
    end

    -- It is written down before it leaves: after a /reload in the middle, its money says if it went
    row.status, row.sentAt, row.by, row.money, row.postage = MAIL_STATUS.SENDING, IBTools:Now(), IBTools:WhoAmI(), GetMoney(), postage
    self.current, self.last = row, row
    self:Changed()
    self.mailTimeoutTimer = self:ScheduleTimer("OnMailTimeout", NO_ANSWER)
    IBTools.sendsOne = true -- the Mail Log hears of it from here
    SendMail(IBTools:MailTarget(row.fullName), row.subject, "")
    IBTools.sendsOne = false
end

--- What happened to the mail that was on its way.
function Module:Answered(row, status)
    if self.current == row then
        self.current = nil
        if self.mailTimeoutTimer then
            self:CancelTimer(self.mailTimeoutTimer)
            self.mailTimeoutTimer = nil
        end
    end
    row.status = status
    if status == MAIL_STATUS.SENT then
        local log = IBTools:GetModule("IBMailLog", true)
        if log then log:LogSent(row.fullName, row.subject, row.amount * COPPER) end
        -- The amount is in gold.
        local stats = IBTools.db.char.stats
        stats.goldSentToday = (stats.goldSentToday or 0) + row.amount
        stats.goldSentTotal = (stats.goldSentTotal or 0) + row.amount
    end

    if status == MAIL_STATUS.NOT_SURE then
        self:Stop(self:AskAbout(row))
    elseif self.mailInProgress and self.byHand and self:WhatWaits(self.rows) > 0 then
        self:Stop("Press Send the Next One.")
    elseif self.mailInProgress then
        self:Changed()
        self.mailTimer = self:ScheduleTimer("MailNextEntry", 0.5)
    else
        self:Changed()
    end
end

function Module:AskAbout(row)
    local before = row.money and (" You had " .. IBTools:FormatRawCurrency(row.money) .. " before it.") or ""
    return "Nobody knows if " .. row.subject .. " was sent. Look at your gold and at what you sent in the Mail Log." .. before
        .. " Then press Sent It or Did Not."
end

--- Did it go, by the money of the character? It has to be less by that amount and the postage, and by nothing else.
function Module:ItsMoneySaysSo(row)
    return row.by == IBTools:WhoAmI() and row.money ~= nil and GetMoney() == row.money - row.amount * COPPER - (row.postage or 0)
end

--- After a /reload, or with another character: what was on its way then.
function Module:JudgeAll(rows)
    for _, row in pairs(rows) do
        local isOpen = row.status == MAIL_STATUS.SENDING or row.status == MAIL_STATUS.ASKING or row.status == MAIL_STATUS.NOT_SURE
        if isOpen and row ~= self.current then
            if self:ItsMoneySaysSo(row) then
                self:Answered(row, MAIL_STATUS.SENT)
            else
                row.status = MAIL_STATUS.NOT_SURE
            end
        end
    end
end

--- A person says what happened to one that nobody is sure of.
function Module:SaySent(row, wasSent)
    if row.status ~= MAIL_STATUS.NOT_SURE and row.status ~= MAIL_STATUS.ASKING then return end
    self.mailInProgress = false
    self.notice = nil
    if not wasSent then row.money = nil end
    self:Answered(row, wasSent and MAIL_STATUS.SENT or MAIL_STATUS.WAITING)
end

------------------------------------------------------------------------
-- What the game says
------------------------------------------------------------------------

function Module:OnMailSuccess()
    local row = self.current
    if row then
        self:Answered(row, MAIL_STATUS.SENT)
    elseif self.isByHand then
        self.isByHand = false
    elseif self.last and self.last.status ~= MAIL_STATUS.SENT then
        -- Late, also after somebody said that it did not go: nothing left after it, so it is its answer
        self:Answered(self.last, MAIL_STATUS.SENT)
        self:Say("The game says now that " .. self.last.subject .. " was sent.")
        self:Changed()
    end
end

function Module:OnMailFailed()
    local row = self.current or (not self.isByHand and self.last and self.last.status == MAIL_STATUS.NOT_SURE and self.last)
    self.isByHand = false
    if row then self:Answered(row, MAIL_STATUS.FAILED) end
end

function Module:OnMailTimeout()
    self.mailTimeoutTimer = nil
    local row = self.current
    if row then self:Answered(row, self:ItsMoneySaysSo(row) and MAIL_STATUS.SENT or MAIL_STATUS.NOT_SURE) end
end

--- SECURE_TRANSFER_CONFIRM_SEND_MAIL: gold for somebody who is not of the guild, a friend or of the account. The question is of the game,
--- and no addon can press its buttons nor hear a No, so there is no hurry.
function Module:OnTheGameAsks()
    local row = self.current
    if not row then return end
    if self.mailTimeoutTimer then
        self:CancelTimer(self.mailTimeoutTimer)
        self.mailTimeoutTimer = nil
    end
    row.status = MAIL_STATUS.ASKING
    self:Say("The game asks if you want to send gold to " .. row.fullName .. ": press its button. If you said no, press Did Not.")
    self:Changed()
end

--- The game did not let the addon send it without a press of a key or a button.
function Module:OnBlocked(_, name, what)
    local row = self.current
    if not row or name ~= "InfinityBoostTools" or not tostring(what):find("SendMail") then return end
    self.byHand = true
    self.current = nil
    self:StopTimers()
    row.status, row.money = MAIL_STATUS.WAITING, nil
    self:Stop("The game wants a press for each mail: press Send the Next One.")
end

function Module:OnMailShow()
    self.mailbox = true
    self:Changed()
end

function Module:OnMailClosed()
    self.mailbox = false
    local row = self.current
    if row then
        self.mailInProgress = false
        self:Answered(row, self:ItsMoneySaysSo(row) and MAIL_STATUS.SENT or MAIL_STATUS.NOT_SURE)
    elseif self.mailInProgress then
        self:Stop("The mailbox closed. Open it and press Send to go on.")
    else
        self:Changed()
    end
end

function Module:OnPlayerMoney()
    local row = self.last
    if row and not self.current and row.status == MAIL_STATUS.NOT_SURE and self:ItsMoneySaysSo(row) then
        self:Answered(row, MAIL_STATUS.SENT)
    end
    self:UpdateMailWindow()
end

------------------------------------------------------------------------
-- What somebody writes in its window
------------------------------------------------------------------------

function Module:ParseMailInput(text)
    local parsed = {}
    if not text or text == "" then return parsed end

    for line in text:gmatch("[^\r\n]+") do
        -- Match name:amount format, trimming whitespace
        local namePart, amountPart = line:match("^%s*(.-)%s*:%s*(.-)%s*$")
        if namePart and amountPart then
            local fullName, realm = NormalizeRealm(namePart)
            -- Each line is a mail, also two of the same person
            table.insert(parsed, {
                name = fullName:match("^(.-)-"),
                realm = realm,
                fullName = fullName,
                amount = ParseGoldAmount(amountPart),
            })
        end
    end

    return parsed
end

function Module:BuildMailList(entries)
    self:ClearMailList()
    for _, entry in ipairs(entries) do
        table.insert(self.mailList, {
            name = entry.name,
            realm = entry.realm,
            fullName = entry.fullName,
            amount = entry.amount,
            subject = "Payout",
            status = MAIL_STATUS.WAITING,
            sentAt = nil
        })
    end
end

--- What is written in its box is the list, unless another one is being sent or has a mail that may have gone: nobody would see that one again.
function Module:ReadInput()
    self.isUnread = self.mailInProgress or self:Unsure(self.mailList) ~= nil
    if not self.isUnread then
        self:BuildMailList(self:ParseMailInput(self.mailInput.editBox:GetText()))
    end
end

function Module:ClearMailList()
    self.mailList = {}
end

------------------------------------------------------------------------
-- UI: Mail Sender Window (Story 4.3)
------------------------------------------------------------------------

function Module:DrawMailWindow()
    local UI = IBTools.UI
    
    local window = UI:Window(UIParent, 450, 350, "|cff00d4ffInfinityBoost|r Mail Sender")
    IBTools:RegisterWindow(window, "mailsender")
    window:SetClampedToScreen(true)

    _G["IBMailSenderWindow"] = window
    tinsert(UISpecialFrames, "IBMailSenderWindow")

    -- Resizable with ScrollTable row recalculation
    IBTools:MakeWindowResizable(window, {
        positionKey = "mailsender",
        minW = 450, minH = 350, maxW = 600, maxH = 500,
        onResize = function(frame, w, h)
            if Module.scrollTable then
                local TOP_OFFSET = 236
                local BOTTOM_MARGIN = 15
                local newRows = math.max(2, math.floor((h - TOP_OFFSET - BOTTOM_MARGIN) / 20))
                if newRows ~= Module.scrollTable.numberOfRows then
                    Module.scrollTable:SetDisplayRows(newRows, 20)
                end
                IBTools:ScaleScrollTableColumns(Module.scrollTable, w - 30)
            end
        end,
    })
    
    -- A list can come while it is closed, and somebody else can open it
    window:HookScript("OnShow", function() Module:UpdateMailWindow() end)
    window:SetScript("OnHide", function()
        if Module.uiRefreshTimer then
            Module:CancelTimer(Module.uiRefreshTimer)
            Module.uiRefreshTimer = nil
        end
    end)

    local contentWidth = 420
    local yOffset = -35

    local inputLabel = UI:Label(window, "Paste recipients (name:amount):", nil, nil, 380, 14)
    inputLabel:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)

    -- Info icon
    local infoIcon = UI:Frame(window, 20, 14)
    infoIcon:SetPoint("LEFT", inputLabel, "RIGHT", 5, 0)
    
    local infoText = UI:Label(infoIcon, "(?)", nil, "GameFontHighlight")
    infoText:SetAllPoints()
    
    UI:FrameTooltip(infoIcon, "Accepted formats:\nName:50k\nName:50000g\nName:50000", "Info", "TOPLEFT", true)
    
    yOffset = yOffset - 18

    local mailInput = UI:MultiLineBox(window, contentWidth, 80)
    mailInput:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)
    yOffset = yOffset - 88

    local statusLabel = UI:Label(window, "Total: 0g | Available: 0g", nil, nil, contentWidth, 14)
    statusLabel:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)
    yOffset = yOffset - 20
    
    local mailboxWarning = UI:Label(window, "|cffff0000[!] Mailbox must be open|r", nil, nil, contentWidth, 14)
    mailboxWarning:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)
    mailboxWarning:Hide()
    yOffset = yOffset - 30

    -- Action Buttons
    local btnHeight = 24
    local parseBtn = UI:Button(window, 60, btnHeight, "Parse")
    parseBtn:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)
    
    local startBtn = UI:Button(window, 100, btnHeight, "Start Sending")
    startBtn:SetPoint("LEFT", parseBtn, "RIGHT", 8, 0)
    
    local cancelBtn = UI:Button(window, 60, btnHeight, "Cancel")
    cancelBtn:SetPoint("LEFT", startBtn, "RIGHT", 8, 0)

    -- For the one that nobody is sure of
    local sentItBtn = UI:Button(window, 80, btnHeight, "Sent It")
    sentItBtn:SetPoint("LEFT", cancelBtn, "RIGHT", 8, 0)
    local didNotBtn = UI:Button(window, 80, btnHeight, "Did Not")
    didNotBtn:SetPoint("LEFT", sentItBtn, "RIGHT", 8, 0)

    yOffset = yOffset - 45

    -- Table
    local cols = {
        { name = "Recipient", width = 180, align = "LEFT", index = "fullName" },
        { name = "Amount", width = 120, align = "RIGHT", 
          format = function(val, row) 
              if row.amount == 0 then return "0" end
              return IBTools:FormatRawCurrency(row.amount * 10000) 
          end 
        },
        { name = "Status", width = 80, align = "CENTER",
          format = function(val, row)
              return Module:Coloured(row.status)
          end
        }
    }
    local scrollTable = UI:ScrollTable(window, cols, 4, 20)
    scrollTable:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)
    scrollTable:SetPoint("BOTTOMRIGHT", window, "BOTTOMRIGHT", -15, 15)

    -- Wiring
    local function Read()
        self:ReadInput()
        self:UpdateMailWindow()
    end
    mailInput.editBox:HookScript("OnTextChanged", Read)
    parseBtn:SetScript("OnClick", Read)

    startBtn:SetScript("OnClick", function()
        self:StartMailing()
        self:UpdateMailWindow()
    end)

    cancelBtn:SetScript("OnClick", function()
        self:CancelMailing()
        self:UpdateMailWindow()
    end)

    local function Say(wasSent)
        local row = self:Unsure(self.mailList)
        if row then self:SaySent(row, wasSent) end
        self:UpdateMailWindow()
    end
    sentItBtn:SetScript("OnClick", function() Say(true) end)
    didNotBtn:SetScript("OnClick", function() Say(false) end)

    self.mailWindow = window
    self.mailInput = mailInput
    self.statusLabel = statusLabel
    self.mailboxWarning = mailboxWarning
    self.parseBtn = parseBtn
    self.startBtn = startBtn
    self.cancelBtn = cancelBtn
    self.sentItBtn = sentItBtn
    self.didNotBtn = didNotBtn
    self.scrollTable = scrollTable
end

local COLOURS = {
    [MAIL_STATUS.SENDING] = "|cffffff00", [MAIL_STATUS.ASKING] = "|cffffff00", [MAIL_STATUS.SENT] = "|cff00ff00",
    [MAIL_STATUS.FAILED] = "|cffff0000", [MAIL_STATUS.NOT_SURE] = "|cffff8800",
}
function Module:Coloured(status)
    return (COLOURS[status] or "|cff999999") .. tostring(status) .. "|r"
end

function Module:UpdateMailWindow()
    if not self.mailWindow or not self.mailWindow:IsShown() then return end

    -- A list that came while the one of before was being sent, or had a mail that nobody was sure of. What is left of that one goes first
    if self.isUnread and not self.mailInProgress and not self:Unsure(self.mailList) and self:WhatWaits(self.mailList) == 0 then
        self:ReadInput()
    end

    local numMails, _, totalCopperNeeded = self:WhatWaits(self.mailList)
    local currentCopper = GetMoney()

    self.statusLabel:SetText(string.format("Total: %s | Available: %s", 
        IBTools:FormatRawCurrency(totalCopperNeeded),
        IBTools:FormatRawCurrency(currentCopper)
    ))

    local mailboxOpen = self:MailboxIsOpen()
    if mailboxOpen then
        self.mailboxWarning:Hide()
    else
        self.mailboxWarning:Show()
    end

    local isValid = (currentCopper >= totalCopperNeeded)
    local unsure = self:Unsure(self.mailList)
    local canSay = unsure and unsure.status ~= MAIL_STATUS.SENDING
    IBTools:SetEnabled(self.sentItBtn, canSay)
    IBTools:SetEnabled(self.didNotBtn, canSay)
    self.startBtn:SetText(self.byHand and "Send Next" or "Start Sending")

    if self.mailInProgress then
        self.startBtn:Disable()
        self.parseBtn:Disable()
        self.mailInput.editBox:Disable()
        self.cancelBtn:Enable()
    else
        self.cancelBtn:Disable()
        IBTools:SetEnabled(self.parseBtn, not unsure)
        self.mailInput.editBox:Enable()
        if mailboxOpen and isValid and numMails > 0 and not unsure and not self.current then
            self.startBtn:Enable()
        else
            self.startBtn:Disable()
        end
    end

    self.scrollTable:SetData(self.mailList)
end
