-- IBArrivedMail - The gold that arrived in the mail with the code of an order
-- It is kept from when the mailbox is seen, for every character of the account: whoever takes the gold first does not lose it. An admin
-- copies it as [IBArrived:1] and pastes it on the website or in Discord, where they say yes to each one. IBMailLog reads the mailbox. The
-- formats are in backend/app/services/addon_codes.py of the project.
local IBTools = LibStub("AceAddon-3.0"):GetAddon("InfinityBoostTools")
local Module = IBTools:NewModule("IBArrivedMail")

local MOST = 50          -- mails of a code
local DISCORD = 6000     -- letters that a command of Discord takes
local KEEP = 90 * 86400  -- seconds
local UNKNOWN = "Unknown"

function Module:Store()
    return IBTools.db.global.arrivedMail
end

function Module:OnEnable()
    local store = self:Store()
    for i = #store, 1, -1 do
        if IBTools:Now() - store[i].arrivedAt > KEEP then table.remove(store, i) end
    end
end

--- The code of an order in a subject, in capitals: it can be written by hand.
local function CodeIn(subject)
    local code = (subject or ""):upper():match("PAY%-(%w+)")
    return code and #code <= 16 and "PAY-" .. code or nil
end

--- The mails of the mailbox of this character. `isWhole`: all of them are there, so one that is not has gone.
function Module:See(mails, isWhole)
    local store, log, me, used = self:Store(), IBTools:GetModule("IBMailLog"), IBTools:WhoAmI(), {}
    for _, mail in ipairs(mails) do
        local code = CodeIn(mail.subject)
        if code and not mail.returned then
            local from = mail.from
            if from ~= UNKNOWN then from = IBTools:MailTarget(from:find("-", 1, true) and from or from .. "-" .. me:match("%-(.*)$")) end
            local one = {
                to = me, from = from, subject = code, goldAmount = mail.goldAmount, arrivedAt = mail.arrivedAt, direction = "received",
            }
            local known = log:Find(store, one, used)
            if known then
                used[known] = true
            elseif one.goldAmount > 0 then
                store[#store + 1] = one
                used[one] = true
            end
        end
    end
    if isWhole then log:MarkGone(store, used, me) end
    self:Refresh()
end

------------------------------------------------------------------------
-- The code
------------------------------------------------------------------------

--- The mails of a character that can be in a code, the oldest first. Without a name nobody could say whose the gold is: the game says
--- it the next time.
function Module:Of(character, onlyNew)
    local found = {}
    for _, one in ipairs(self:Store()) do
        if one.to == character and one.from ~= UNKNOWN and not (onlyNew and one.given) then found[#found + 1] = one end
    end
    table.sort(found, function(a, b) return a.arrivedAt < b.arrivedAt end)
    return found
end

--- Whose mails go in the next code: the ones of this character first.
function Module:Whose(onlyNew)
    local me = IBTools:WhoAmI()
    if #self:Of(me, onlyNew) > 0 then return me end
    for _, one in ipairs(self:Store()) do
        if #self:Of(one.to, onlyNew) > 0 then return one.to end
    end
end

--- [IBArrived:1], of the ones that were in no code before or of all of them.
function Module:Code(onlyNew)
    local character = self:Whose(onlyNew)
    if not character then return nil end
    local found, mails = self:Of(character, onlyNew), {}
    local from = onlyNew and 1 or math.max(1, #found - MOST + 1)
    for i = from, math.min(#found, from + MOST - 1) do
        local one = found[i]
        one.given = true
        mails[#mails + 1] = { sender = one.from, code = one.subject, copper = one.goldAmount, at = one.arrivedAt }
    end
    local codec = IBTools:GetModule("IBMacros")
    return "[IBArrived:1]" .. codec:Base64Encode(codec:JsonEncode({ character = character, mails = mails }))
end

------------------------------------------------------------------------
-- The window
------------------------------------------------------------------------

function Module:Toggle()
    if self.window and self.window:IsShown() then
        self.window:Hide()
        return
    end
    if not self.window then self:DrawWindow() end
    self.codeBox.editBox:SetText("")
    self.text = nil
    self.window:Show()
    self:Refresh()
end

function Module:DrawWindow()
    local StdUi = LibStub("StdUi")
    local WIDTH = 580

    local window = StdUi:Window(UIParent, WIDTH, 500, "|cff00d4ffInfinityBoost|r What Arrived")
    window:SetFrameLevel(IBTools:GetNextFrameLevel())
    IBTools:RegisterWindow(window, "arrivedMail")
    _G["IBArrivedMailWindow"] = window
    tinsert(UISpecialFrames, "IBArrivedMailWindow")

    local columns = {
        { name = "Arrived", width = 110, align = "LEFT", format = function(_, one) return date("%Y-%m-%d %H:%M", one.arrivedAt) end },
        { name = "From", width = 140, align = "LEFT", index = "from" },
        { name = "Code", width = 110, align = "LEFT", index = "subject" },
        { name = "Gold", width = 90, align = "RIGHT", format = function(_, one) return IBTools:WithCommas(math.floor(one.goldAmount / 10000)) .. "g" end },
        { name = "", width = 60, align = "CENTER", format = function(_, one) return one.given and "|cff999999Copied|r" or "|cff00ff00New|r" end },
    }
    local scrollTable = StdUi:ScrollTable(window, columns, 12, 20)
    scrollTable:SetPoint("TOPLEFT", window, "TOPLEFT", 15, -60)

    local newBtn = StdUi:Button(window, 170, 24, "Copy the New Ones")
    newBtn:SetPoint("TOPLEFT", window, "TOPLEFT", 15, -315)
    newBtn:SetScript("OnClick", function() self:Copy(true) end)
    local allBtn = StdUi:Button(window, 120, 24, "Copy All of Them")
    allBtn:SetPoint("LEFT", newBtn, "RIGHT", 8, 0)
    allBtn:SetScript("OnClick", function() self:Copy(false) end)

    local noticeLabel = StdUi:Label(window, "", nil, nil, WIDTH - 30, 40)
    noticeLabel:SetPoint("TOPLEFT", window, "TOPLEFT", 15, -350)
    noticeLabel:SetJustifyH("LEFT")
    noticeLabel:SetJustifyV("TOP")
    local codeBox = StdUi:MultiLineBox(window, WIDTH - 30, 80)
    codeBox:SetPoint("TOPLEFT", window, "TOPLEFT", 15, -398)

    self.window, self.scrollTable, self.newBtn, self.allBtn, self.noticeLabel, self.codeBox = window, scrollTable, newBtn, allBtn, noticeLabel, codeBox
    window:Hide()
end

function Module:Copy(onlyNew)
    local code = self:Code(onlyNew)
    if not code then return end
    local long = #code > DISCORD and " It is longer than what Discord takes, so paste it on the website." or ""
    self.text = "Copy this code (Ctrl+A and Ctrl+C) and paste it on the website, in Advertiser Payouts or Transactions, or in Discord with /admin arrived."
        .. " Nothing is written down until you say yes there." .. long
    self.codeBox.editBox:SetText(code)
    self.codeBox.editBox:SetFocus()
    self.codeBox.editBox:HighlightText(0, -1)
    self:Refresh()
end

function Module:Refresh()
    if not self.window then return end
    local rows = {}
    for _, one in ipairs(self:Store()) do rows[#rows + 1] = one end
    table.sort(rows, function(a, b) return a.arrivedAt > b.arrivedAt end)
    self.scrollTable:SetData(rows)

    local whose = self:Whose(true)
    local new = whose and #self:Of(whose, true) or 0
    self.newBtn:SetText(new > 0 and string.format("Copy the New Ones (%d)", new) or "Copy the New Ones")
    IBTools:SetEnabled(self.newBtn, new > 0)
    IBTools:SetEnabled(self.allBtn, self:Whose(false) ~= nil)
    self.noticeLabel:SetText(self.text or (#rows > 0 and "A code is of one character, with 50 mails at most: press again for the next ones." or
        "Open your mailbox. The mails with gold and the code of an order (PAY-...) as their subject are kept here."))
end
