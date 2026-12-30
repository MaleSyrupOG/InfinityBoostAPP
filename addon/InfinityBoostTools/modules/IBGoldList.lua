-- IBGoldList - The gold of a list, by mail
-- The website and Discord give a code, [IBGold:1], with who gets how much and for what. Each row is a mail of its own (IBMailSender sends
-- them), and what was sent goes back as another code, [IBSent:1]. A row is known by its id, for every character of the account: the
-- same list again goes on where it was. The formats are in backend/app/services/addon_codes.py of the project.
local IBTools = LibStub("AceAddon-3.0"):GetAddon("InfinityBoostTools")
local Module = IBTools:NewModule("IBGoldList", "AceEvent-3.0")

local MOST_ROWS = 50
local SUBJECT = 64       -- letters that the game takes in one
local DISCORD = 6000     -- letters that a command of Discord takes
local KEEP = 90 * 86400  -- seconds that a row is remembered after it was sent
local KEEP_LISTS = 20

local NO_LIST = "This is not a list of mails. Copy it again from the website or from Discord."
local BROKEN = "A part of this list is missing or changed. Copy all of it again."

local Sender -- the module that sends
local STATUS

------------------------------------------------------------------------
-- Module Lifecycle
------------------------------------------------------------------------

function Module:OnEnable()
    Sender = IBTools:GetModule("IBMailSender")
    STATUS = Sender.STATUS
    self:Forget()
    -- The game closed between a mail and its answer, or it was sent with another character
    Sender:JudgeAll(self:Store().rows)
end

--- What is known of each row and which lists were pasted, for every character of the account.
function Module:Store()
    return IBTools.db.global.goldMail
end

--- What is old enough goes away: the lists after some more, and the rows that no list has.
function Module:Forget()
    local store = self:Store()
    while #store.lists > KEEP_LISTS do table.remove(store.lists, 1) end
    local used = {}
    for _, list in ipairs(store.lists) do
        for _, id in ipairs(list.ids) do used[id] = true end
    end
    for id, row in pairs(store.rows) do
        if not used[id] and IBTools:Now() - (row.sentAt or row.pastedAt or 0) > KEEP then store.rows[id] = nil end
    end
end

------------------------------------------------------------------------
-- Reading a list
------------------------------------------------------------------------

local function IsText(value, most)
    return type(value) == "string" and value ~= "" and #value <= most and not value:find("%c")
end

local function IsARow(row)
    return type(row) == "table" and IsText(row.id, 60) and IsText(row.to, 400) and row.to:find("^[^%-]+%-.") ~= nil
        and type(row.gold) == "number" and row.gold >= 1 and row.gold == math.floor(row.gold) and IsText(row.subject, SUBJECT)
end

--- The list of a pasted text, or nil and why not.
function Module:Read(text)
    text = (text or ""):gsub("%s+", "")
    if text == "" then return nil, "Paste a list first." end
    local version, payload = text:match("^%[IBGold:(%d+)%](.*)$")
    if not version then return nil, NO_LIST end
    if version ~= "1" then return nil, "This list is for another version of the addon. Update it." end
    if #payload > 50000 or #payload % 4 ~= 0 or payload:find("[^%w%+/=]") then return nil, BROKEN end

    local codec = IBTools:GetModule("IBMacros")
    local raw = codec:Base64Decode(payload)
    -- One that was cut can still be read in part, and then some mails would be missing: the rows are the last thing of it
    if raw:sub(-2) ~= "]}" then return nil, BROKEN end
    local list = codec:JsonDecode(raw)
    if type(list) ~= "table" or not IsText(list.list, 60) or type(list.rows) ~= "table" or #list.rows == 0 or #list.rows > MOST_ROWS then
        return nil, BROKEN
    end
    local seen = {}
    for _, row in ipairs(list.rows) do
        if not IsARow(row) or seen[row.id] then return nil, BROKEN end
        seen[row.id] = true
    end
    for _, row in ipairs(list.rows) do
        if row.gold > Sender.MOST_GOLD then
            return nil, string.format(
                "%s is of %sg, and a mail takes %sg. Trade it.", row.subject, IBTools:WithCommas(row.gold), IBTools:WithCommas(Sender.MOST_GOLD))
        end
    end
    return list
end

--- Paste a list. What was sent of it, or may have been, stays as it is.
function Module:Load(text)
    if Sender.mailInProgress or Sender.current then
        self:Notice("A mail is on its way. Wait for its answer, or press Cancel.")
        return
    end
    local list, why = self:Read(text)
    if not list then
        self:Notice(why)
        return
    end

    local store, ids, changed, notes = self:Store(), {}, {}, {}
    for _, row in ipairs(list.rows) do
        local known = store.rows[row.id]
        local waits = known and (known.status == STATUS.WAITING or known.status == STATUS.FAILED)
        if known and known.amount ~= row.gold and (not waits or known.list == list.list) then
            -- The same id with other gold: it was sent already with the one of before, or somebody changed this text
            changed[row.id] = row.gold
            notes[#notes + 1] = string.format(
                "%s %s %sg, and this list says %sg: it is not sent.", row.subject, waits and "was of" or "was sent as",
                IBTools:WithCommas(known.amount), IBTools:WithCommas(row.gold))
        elseif not known or waits then
            -- The same row, and not another one in its place: the game can still say that it was sent (OnMailSuccess)
            known = known or { id = row.id }
            known.list, known.fullName, known.amount, known.subject = list.list, row.to, row.gold, row.subject
            known.status, known.pastedAt = STATUS.WAITING, IBTools:Now()
            store.rows[row.id] = known
        end
        ids[#ids + 1] = row.id
    end
    for i = #store.lists, 1, -1 do -- pasted again, it is the last one
        if store.lists[i].id == list.list then table.remove(store.lists, i) end
    end
    store.lists[#store.lists + 1] = { id = list.list, ids = ids, changed = changed, pastedAt = IBTools:Now() }
    self.at = #store.lists
    self:Forget()
    self:Notice(#notes > 0 and table.concat(notes, "\n") or nil)
    if self.pasteBox then self.pasteBox.editBox:SetText("") end
end

------------------------------------------------------------------------
-- The list that the window shows
------------------------------------------------------------------------

function Module:List()
    local lists = self:Store().lists
    if #lists == 0 then return nil end
    self.at = math.max(1, math.min(self.at or #lists, #lists))
    return lists[self.at]
end

--- Its mails, less the ones that changed: those are not sent.
function Module:Rows(list, withTheChanged)
    local rows = {}
    for _, id in ipairs(list and list.ids or {}) do
        local row = self:Store().rows[id]
        if row and (withTheChanged or not list.changed[id]) then rows[#rows + 1] = row end
    end
    return rows
end

--- [IBSent:1] of what was sent of a list, or nil. What was sent before with another list is in it too.
function Module:SentCode(list)
    local sent = {}
    for _, row in ipairs(self:Rows(list, true)) do
        if row.status == STATUS.SENT then
            sent[#sent + 1] = { id = row.id, gold = row.amount, at = math.floor(row.sentAt or row.pastedAt) }
        end
    end
    if #sent == 0 then return nil end
    local codec = IBTools:GetModule("IBMacros")
    return "[IBSent:1]" .. codec:Base64Encode(codec:JsonEncode({ list = list.id, character = IBTools:WhoAmI(), sent = sent }))
end

------------------------------------------------------------------------
-- Sending
------------------------------------------------------------------------

StaticPopupDialogs["IB_SEND_GOLD_LIST"] = {
    text = "%s",
    button1 = "Send",
    button2 = "Cancel",
    OnAccept = function()
        local mod = IBTools:GetModule("IBGoldList")
        mod:SendIt()
    end,
    timeout = 0,
    whileDead = true,
    hideOnEscape = true,
}

--- "7 mails, 560,000g and the postage, to 2 characters", once for all of them.
function Module:AskAndSend()
    local list = self:List()
    local rows = self:Rows(list)
    local why = Sender:WhyNot(rows)
    if why then
        self:Notice(why)
        return
    end
    if list.said and Sender.byHand then -- they said yes to all of them, and the game wants a press for each one
        self:SendIt()
        return
    end
    local mails, gold = Sender:WhatWaits(rows)
    local names, people = {}, 0
    for _, row in ipairs(rows) do
        local waits = row.status == STATUS.WAITING or row.status == STATUS.FAILED
        if waits and not names[row.fullName] then
            names[row.fullName], people = true, people + 1
        end
    end
    StaticPopup_Show("IB_SEND_GOLD_LIST", string.format(
        "%d mail%s, %sg and the postage, to %d character%s. Send them?", mails, mails == 1 and "" or "s", IBTools:WithCommas(gold), people,
        people == 1 and "" or "s"))
end

function Module:SendIt()
    local list = self:List()
    list.said = true
    self:Notice(nil)
    Sender:Send(self:Rows(list), function()
        if Sender.mailInProgress or Sender.current then
            self:Refresh()
        else -- it is over, or it stopped: the code is ready to copy, also if somebody closed the window meanwhile
            self:Open()
            self:SelectTheCode()
        end
    end)
end

------------------------------------------------------------------------
-- The window
------------------------------------------------------------------------

function Module:Notice(text)
    self.text = text
    Sender.notice = nil
    self:Refresh()
end

function Module:Open()
    if not self.window then self:DrawWindow() end
    self.window:Show()
    self:Refresh()
end

function Module:Toggle()
    if self.window and self.window:IsShown() then
        self.window:Hide()
    else
        self:Open()
    end
end

function Module:DrawWindow()
    local StdUi = LibStub("StdUi")
    local WIDTH = 560

    local window = StdUi:Window(UIParent, WIDTH, 560, "|cff00d4ffInfinityBoost|r Gold List")
    window:SetFrameLevel(IBTools:GetNextFrameLevel())
    IBTools:RegisterWindow(window, "goldList")
    _G["IBGoldListWindow"] = window
    tinsert(UISpecialFrames, "IBGoldListWindow")

    local function Label(text, y, height)
        local label = StdUi:Label(window, text, nil, nil, WIDTH - 30, height)
        label:SetPoint("TOPLEFT", window, "TOPLEFT", 15, y)
        label:SetJustifyH("LEFT")
        label:SetJustifyV("TOP")
        return label
    end

    Label("Paste the list that the website or Discord gave you:", -35, 14)
    local pasteBox = StdUi:MultiLineBox(window, WIDTH - 130, 50)
    pasteBox:SetPoint("TOPLEFT", window, "TOPLEFT", 15, -53)
    local loadBtn = StdUi:Button(window, 90, 24, "Load")
    loadBtn:SetPoint("TOPRIGHT", window, "TOPRIGHT", -15, -53)
    loadBtn:SetScript("OnClick", function() self:Load(pasteBox.editBox:GetText()) end)

    local columns = {
        { name = "For", width = 175, align = "LEFT", index = "subject" },
        { name = "To", width = 150, align = "LEFT", index = "fullName" },
        { name = "Gold", width = 80, align = "RIGHT", format = function(_, row) return IBTools:WithCommas(row.amount) .. "g" end },
        { name = "", width = 90, align = "CENTER", format = function(_, row) return row.shown end },
    }
    local scrollTable = StdUi:ScrollTable(window, columns, 9, 20)
    scrollTable:SetPoint("TOPLEFT", window, "TOPLEFT", 15, -135)

    local buttons = {}
    local function Button(name, width, text, onClick)
        local button = StdUi:Button(window, width, 24, text)
        if #buttons == 0 then
            button:SetPoint("TOPLEFT", window, "TOPLEFT", 15, -330)
        else
            button:SetPoint("LEFT", buttons[#buttons], "RIGHT", 8, 0)
        end
        button:SetScript("OnClick", onClick)
        buttons[#buttons + 1] = button
        self[name] = button
    end
    Button("sendBtn", 130, "Send", function() self:AskAndSend() end)
    Button("cancelBtn", 70, "Cancel", function() Sender:CancelMailing() end)
    -- For the one that nobody is sure of
    Button("sentItBtn", 80, "Sent It", function() self:SaySent(true) end)
    Button("didNotBtn", 80, "Did Not", function() self:SaySent(false) end)
    Button("olderBtn", 100, "Older List", function() self:Turn(-1) end)
    Button("newerBtn", 30, ">", function() self:Turn(1) end)

    self.noticeLabel = Label("", -362, 80)
    self.codeBox = StdUi:MultiLineBox(window, WIDTH - 30, 80)
    self.codeBox:SetPoint("TOPLEFT", window, "TOPLEFT", 15, -446)

    self.window, self.pasteBox, self.loadBtn, self.scrollTable = window, pasteBox, loadBtn, scrollTable
    window:Hide()
end

function Module:SaySent(wasSent)
    local row = Sender:Unsure(self:Rows(self:List()))
    if not row then return end
    self.text = nil
    Sender:SaySent(row, wasSent)
    self:Refresh()
end

--- An older list, or a newer one: its code can be copied again.
function Module:Turn(by)
    self:List()
    self.at = self.at + by
    self:Notice(nil)
end

--- What the window says under the list.
function Module:WhatToDo(list, code)
    if self.text then return self.text end
    if Sender.notice and not code then return Sender.notice end
    if not list then return "Open a mailbox, paste a list and press Send. It asks once before it sends anything." end
    local rows = self:Rows(list)
    local unsure = Sender:Unsure(rows)
    if unsure and unsure ~= Sender.current then return Sender:AskAbout(unsure) end
    if unsure or (Sender.notice and Sender:WhatWaits(rows) > 0) then return Sender.notice or "A mail is on its way." end
    if not code then return "Open a mailbox and press Send. It asks once before it sends anything." end
    local long = #code > DISCORD and " It is longer than what Discord takes, so paste it on the website." or ""
    return "Copy this code (Ctrl+A and Ctrl+C) and paste it where you copied the list: on the website, or in Discord with /gold-sent." .. long
        .. " A mail can take an hour to arrive."
end

function Module:Refresh()
    if not self.window then return end
    local list = self:List()
    local rows = self:Rows(list, true)
    local data = {}
    for i, row in ipairs(rows) do
        data[i] = {
            subject = row.subject, fullName = row.fullName, amount = row.amount,
            shown = list.changed[row.id] and "|cffff8800Changed|r" or Sender:Coloured(row.status),
        }
    end
    self.shownRows = list and data or nil
    self.scrollTable:SetData(data)

    local theirs = self:Rows(list)
    local unsure, waiting = Sender:Unsure(theirs), Sender:WhatWaits(theirs)
    local busy = Sender.mailInProgress or Sender.current ~= nil
    local canSay = unsure ~= nil and unsure.status ~= STATUS.SENDING
    IBTools:SetEnabled(self.sendBtn, waiting > 0 and not unsure and not busy)
    self.sendBtn:SetText(Sender.byHand and "Send the Next One" or "Send")
    IBTools:SetEnabled(self.cancelBtn, Sender.mailInProgress and true or false)
    IBTools:SetEnabled(self.sentItBtn, canSay)
    IBTools:SetEnabled(self.didNotBtn, canSay)
    IBTools:SetEnabled(self.olderBtn, list ~= nil and self.at > 1)
    IBTools:SetEnabled(self.newerBtn, list ~= nil and self.at < #self:Store().lists)

    local code = list and self:SentCode(list) or nil
    self.noticeLabel:SetText(self:WhatToDo(list, code))
    if self.codeBox.editBox:GetText() ~= (code or "") then
        self.codeBox.editBox:SetText(code or "")
    end
end

function Module:SelectTheCode()
    if self.codeBox.editBox:GetText() == "" then return end
    self.codeBox.editBox:SetFocus()
    self.codeBox.editBox:HighlightText(0, -1)
end
