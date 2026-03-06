local IBTools = LibStub("AceAddon-3.0"):GetAddon("InfinityBoostTools")
local Module = IBTools:NewModule("IBMailSender", "AceEvent-3.0", "AceTimer-3.0")

local MAIL_STATUS = {
    WAITING  = "Waiting",
    SENDING  = "Sending",
    SENT     = "Sent",
    FAILED   = "Failed",
}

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
end

function Module:OnEnable()
    -- Runtime state (session-only, not persisted)
    self.mailList = {}
    self.mailWindow = nil
    self.mailInProgress = false
    self.mailTimer = nil
    self.mailTimeoutTimer = nil
    self.pendingMailTarget = nil

    self:RegisterEvent("MAIL_SHOW", "OnMailShow")
    self:RegisterEvent("MAIL_CLOSED", "OnMailClosed")
    self:RegisterEvent("PLAYER_MONEY", "OnPlayerMoney")

    local cs = IBTools.colorString
    print(cs .. " [Mail Sender] loaded.")
end

function Module:OnDisable()
    if self.mailInProgress then
        if self.mailTimer then
            self:CancelTimer(self.mailTimer)
            self.mailTimer = nil
        end
        if self.mailTimeoutTimer then
            self:CancelTimer(self.mailTimeoutTimer)
            self.mailTimeoutTimer = nil
        end
        self:UnregisterMailEvents()
    end
    if self.uiRefreshTimer then
        self:CancelTimer(self.uiRefreshTimer)
        self.uiRefreshTimer = nil
    end
    self.mailList = {}
    self.mailInProgress = false
    self.pendingMailTarget = nil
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
end

function Module:Toggle()
    if not self.mailWindow then
        self:DrawMailWindow()
    end
    if self.mailWindow:IsShown() then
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
-- Sequential Mail Engine (Story 4.2)
------------------------------------------------------------------------

function Module:LogMail(entry)
    local log = IBTools.db.char.mailLog
    if not log then
        IBTools.db.char.mailLog = {}
        log = IBTools.db.char.mailLog
    end

    log[#log + 1] = {
        timestamp = time(),
        to = entry.fullName,
        subject = "Payout",
        goldAmount = entry.amount,
        character = UnitName("player"),
        realm = GetRealmName()
    }

    if #log > 1000 then
        table.remove(log, 1)
    end
end

function Module:RegisterMailEvents()
    self:RegisterEvent("MAIL_SEND_SUCCESS", "OnMailSuccess")
    self:RegisterEvent("MAIL_FAILED", "OnMailFailed")
end

function Module:UnregisterMailEvents()
    self:UnregisterEvent("MAIL_SEND_SUCCESS")
    self:UnregisterEvent("MAIL_FAILED")
end

function Module:StartMailing()
    if self.mailInProgress then return end

    if not MailFrame or not MailFrame:IsVisible() then
        local cs = IBTools.colorString
        print(cs .. " [Mail Sender] Error: Mailbox is not open.")
        return
    end

    local isValid, deficit = self:ValidateMailGold()
    if not isValid then
        local cs = IBTools.colorString
        print(cs .. " [Mail Sender] Error: Not enough gold. Need " .. IBTools:FormatRawCurrency(deficit) .. " more.")
        return
    end

    self.mailInProgress = true
    self:RegisterMailEvents()
    self.pendingMailTarget = nil
    
    if self.mailWindow and self.mailWindow:IsShown() and not self.uiRefreshTimer then
        self.uiRefreshTimer = self:ScheduleRepeatingTimer("UpdateMailWindow", 0.5)
    end
    
    local cs = IBTools.colorString
    print(cs .. " [Mail Sender] Starting mail distribution...")
    self:MailNextEntry()
end

function Module:CancelMailing()
    self.mailInProgress = false
    
    if self.mailTimer then
        self:CancelTimer(self.mailTimer)
        self.mailTimer = nil
    end
    
    if self.uiRefreshTimer then
        self:CancelTimer(self.uiRefreshTimer)
        self.uiRefreshTimer = nil
    end
    
    -- If there's no pending mail, we can clean up fully.
    -- If there is one, the event handlers or timeout will clean it up.
    if not self.pendingMailTarget then
        if self.mailTimeoutTimer then
            self:CancelTimer(self.mailTimeoutTimer)
            self.mailTimeoutTimer = nil
        end
        self:UnregisterMailEvents()
    end
    
    local cs = IBTools.colorString
    print(cs .. " [Mail Sender] Mail distribution cancelled.")
end

function Module:MailNextEntry()
    if not self.mailInProgress then return end

    if not MailFrame or not MailFrame:IsVisible() then
        local cs = IBTools.colorString
        print(cs .. " [Mail Sender] Mailbox closed. Aborting distribution.")
        self:CancelMailing()
        return
    end

    local nextEntry = nil
    for _, entry in ipairs(self.mailList) do
        if entry.status == MAIL_STATUS.WAITING then
            nextEntry = entry
            break
        end
    end

    if not nextEntry then
        -- We are done!
        self:CancelMailing()
        local cs = IBTools.colorString
        print(cs .. " [Mail Sender] Distribution complete!")
        return
    end

    -- Send Mail
    self.pendingMailTarget = nextEntry.fullName
    self:SetMailStatus(nextEntry.fullName, MAIL_STATUS.SENDING)
    
    local copperAmount = nextEntry.amount * 10000
    SetSendMailMoney(copperAmount)
    SendMail(nextEntry.fullName, "Payout", "")
    
    -- Set a 3.0s timeout timer in case events drop
    if self.mailTimeoutTimer then self:CancelTimer(self.mailTimeoutTimer) end
    self.mailTimeoutTimer = self:ScheduleTimer("OnMailTimeout", 3.0)
end

function Module:OnMailSuccess()
    if not self.pendingMailTarget then return end
    
    if self.mailTimeoutTimer then
        self:CancelTimer(self.mailTimeoutTimer)
        self.mailTimeoutTimer = nil
    end

    self:SetMailStatus(self.pendingMailTarget, MAIL_STATUS.SENT)
    
    local entry = self:GetMailEntry(self.pendingMailTarget)
    if entry then
        self:LogMail(entry)
    end
    
    self.pendingMailTarget = nil
    
    if self.mailInProgress then
        if self.mailTimer then self:CancelTimer(self.mailTimer) end
        self.mailTimer = self:ScheduleTimer("MailNextEntry", 0.5)
    else
        self:UnregisterMailEvents()
    end
end

function Module:OnMailFailed()
    if not self.pendingMailTarget then return end

    if self.mailTimeoutTimer then
        self:CancelTimer(self.mailTimeoutTimer)
        self.mailTimeoutTimer = nil
    end
    
    self:SetMailStatus(self.pendingMailTarget, MAIL_STATUS.FAILED)
    self.pendingMailTarget = nil
    
    if self.mailInProgress then
        if self.mailTimer then self:CancelTimer(self.mailTimer) end
        self.mailTimer = self:ScheduleTimer("MailNextEntry", 0.5)
    else
        self:UnregisterMailEvents()
    end
end

function Module:OnMailTimeout()
    if not self.pendingMailTarget then return end

    self.mailTimeoutTimer = nil
    self:SetMailStatus(self.pendingMailTarget, MAIL_STATUS.FAILED)
    self.pendingMailTarget = nil
    
    if self.mailInProgress then
        if self.mailTimer then self:CancelTimer(self.mailTimer) end
        self.mailTimer = self:ScheduleTimer("MailNextEntry", 0.5)
    else
        self:UnregisterMailEvents()
    end
end

------------------------------------------------------------------------
-- Mail Data Model & Parsing (Story 4.1)
------------------------------------------------------------------------

function Module:ParseMailInput(text)
    local parsed = {}
    if not text or text == "" then return parsed end

    local nameIndexMap = {}

    for line in text:gmatch("[^\r\n]+") do
        -- Ignore empty lines
        if line:match("%S") then
            -- Match name:amount format, trimming whitespace
            local namePart, amountPart = line:match("^%s*(.-)%s*:%s*(.-)%s*$")
            if namePart and amountPart then
                local fullName, realm = NormalizeRealm(namePart)
                local lowerName = fullName:lower()
                local amount = ParseGoldAmount(amountPart)

                -- If we already have this name, sum the gold amounts instead of ignoring it
                if nameIndexMap[lowerName] then
                    local existingEntry = parsed[nameIndexMap[lowerName]]
                    existingEntry.amount = existingEntry.amount + amount
                else
                    table.insert(parsed, {
                        name = fullName:match("^(.-)-"),
                        realm = realm,
                        fullName = fullName,
                        amount = amount
                    })
                    nameIndexMap[lowerName] = #parsed
                end
            end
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
            status = MAIL_STATUS.WAITING,
            sentAt = nil
        })
    end
end

function Module:ClearMailList()
    self.mailList = {}
end

function Module:GetMailEntry(fullName)
    if not fullName then return nil end
    local search = fullName:lower()
    for _, entry in ipairs(self.mailList) do
        if entry.fullName:lower() == search then
            return entry
        end
    end
    return nil
end

function Module:SetMailStatus(fullName, status)
    local entry = self:GetMailEntry(fullName)
    if entry then
        -- Validate status
        local valid = false
        for _, v in pairs(MAIL_STATUS) do
            if v == status then valid = true; break end
        end
        
        if valid then
            entry.status = status
            if status == MAIL_STATUS.SENDING and not entry.sentAt then
                entry.sentAt = time()
            end
            return true
        end
    end
    return false
end

function Module:ValidateMailGold()
    local totalGoldNeeded = 0
    local numMails = 0

    for _, entry in ipairs(self.mailList) do
        if entry.status == MAIL_STATUS.WAITING then
            totalGoldNeeded = totalGoldNeeded + entry.amount
            numMails = numMails + 1
        end
    end

    -- 1 gold = 10,000 copper. Postage is 30 copper per mail.
    local totalCopperNeeded = (totalGoldNeeded * 10000) + (numMails * 30)
    local currentCopper = GetMoney()

    if currentCopper >= totalCopperNeeded then
        return true, 0
    else
        return false, totalCopperNeeded - currentCopper
    end
end

------------------------------------------------------------------------
-- UI: Mail Sender Window (Story 4.3)
------------------------------------------------------------------------

function Module:DrawMailWindow()
    local StdUi = LibStub("StdUi")
    
    local window = StdUi:Window(UIParent, 450, 350, "|cff00d4ffInfinityBoost|r Mail Sender")
    StdUi:MakeDraggable(window)
    window:SetFrameLevel(IBTools:GetNextFrameLevel())
    window:SetClampedToScreen(true)

    _G["IBMailSenderWindow"] = window
    tinsert(UISpecialFrames, "IBMailSenderWindow")

    -- Position persistence: migrate legacy mailWindowPosition → windowPositions.mailSender
    if IBTools.db.char.mailWindowPosition and not IBTools.db.char.windowPositions.mailSender then
        local old = IBTools.db.char.mailWindowPosition
        if #old == 5 then
            IBTools.db.char.windowPositions.mailSender = { old[1], old[3], old[4], old[5], nil, nil }
        else
            IBTools.db.char.windowPositions.mailSender = old
        end
        IBTools.db.char.mailWindowPosition = nil
    end

    local pos = IBTools.db.char.windowPositions.mailSender
    if pos and pos[1] then
        window:ClearAllPoints()
        window:SetPoint(pos[1], UIParent, pos[2], pos[3], pos[4])
        if pos[5] and pos[6] then
            window:SetSize(pos[5], pos[6])
        end
    else
        window:ClearAllPoints()
        window:SetPoint("CENTER", UIParent, "CENTER", 0, 0)
    end

    window:HookScript("OnDragStop", function(self)
        local point, _, relativePoint, xOfs, yOfs = self:GetPoint()
        local p = IBTools.db.char.windowPositions.mailSender
        local w = p and p[5] or nil
        local h = p and p[6] or nil
        IBTools.db.char.windowPositions.mailSender = { point, relativePoint, xOfs, yOfs, w, h }
    end)

    -- Resizable with ScrollTable row recalculation
    IBTools:MakeWindowResizable(window, {
        positionKey = "mailSender",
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
    
    window:SetScript("OnHide", function()
        if Module.uiRefreshTimer then
            Module:CancelTimer(Module.uiRefreshTimer)
            Module.uiRefreshTimer = nil
        end
    end)

    local contentWidth = 420
    local yOffset = -35

    local inputLabel = StdUi:Label(window, "Paste recipients (name:amount):", nil, nil, 380, 14)
    inputLabel:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)

    -- Info icon
    local infoIcon = StdUi:Frame(window, 20, 14)
    infoIcon:SetPoint("LEFT", inputLabel, "RIGHT", 5, 0)
    
    local infoText = StdUi:Label(infoIcon, "(?)", nil, "GameFontHighlight")
    infoText:SetAllPoints()
    
    StdUi:FrameTooltip(infoIcon, "Accepted formats:\nName:50k\nName:50000g\nName:50000", "Info", "TOPLEFT", true)
    
    yOffset = yOffset - 18

    local mailInput = StdUi:MultiLineBox(window, contentWidth, 80)
    mailInput:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)
    yOffset = yOffset - 88

    local statusLabel = StdUi:Label(window, "Total: 0g | Available: 0g", nil, nil, contentWidth, 14)
    statusLabel:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)
    yOffset = yOffset - 20
    
    local mailboxWarning = StdUi:Label(window, "|cffff0000[!] Mailbox must be open|r", nil, nil, contentWidth, 14)
    mailboxWarning:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)
    mailboxWarning:Hide()
    yOffset = yOffset - 30

    -- Action Buttons
    local btnHeight = 24
    local parseBtn = StdUi:Button(window, 100, btnHeight, "Parse")
    parseBtn:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)
    
    local startBtn = StdUi:Button(window, 120, btnHeight, "Start Sending")
    startBtn:SetPoint("LEFT", parseBtn, "RIGHT", 10, 0)
    
    local cancelBtn = StdUi:Button(window, 80, btnHeight, "Cancel")
    cancelBtn:SetPoint("LEFT", startBtn, "RIGHT", 10, 0)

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
              local color = "|cff999999" -- Waiting
              if row.status == MAIL_STATUS.SENDING then color = "|cffffff00" end
              if row.status == MAIL_STATUS.SENT then color = "|cff00ff00" end
              if row.status == MAIL_STATUS.FAILED then color = "|cffff0000" end
              return color .. tostring(row.status) .. "|r"
          end
        }
    }
    local scrollTable = StdUi:ScrollTable(window, cols, 4, 20)
    scrollTable:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)
    scrollTable:SetPoint("BOTTOMRIGHT", window, "BOTTOMRIGHT", -15, 15)

    -- Wiring
    mailInput.editBox:HookScript("OnTextChanged", function()
        if not self.mailInProgress then
            local text = mailInput.editBox:GetText()
            local parsed = self:ParseMailInput(text)
            self:BuildMailList(parsed)
            self:UpdateMailWindow()
        end
    end)
    
    parseBtn:SetScript("OnClick", function()
        if self.mailInProgress then return end
        local text = mailInput.editBox:GetText()
        local parsed = self:ParseMailInput(text)
        self:BuildMailList(parsed)
        self:UpdateMailWindow()
    end)

    startBtn:SetScript("OnClick", function()
        self:StartMailing()
        self:UpdateMailWindow()
    end)

    cancelBtn:SetScript("OnClick", function()
        self:CancelMailing()
        self:UpdateMailWindow()
    end)

    self.mailWindow = window
    self.mailInput = mailInput
    self.statusLabel = statusLabel
    self.mailboxWarning = mailboxWarning
    self.parseBtn = parseBtn
    self.startBtn = startBtn
    self.cancelBtn = cancelBtn
    self.scrollTable = scrollTable
end

function Module:UpdateMailWindow()
    if not self.mailWindow or not self.mailWindow:IsShown() then return end

    local totalGoldNeeded = 0
    local numMails = 0
    for _, entry in ipairs(self.mailList) do
        if entry.status == MAIL_STATUS.WAITING then
            totalGoldNeeded = totalGoldNeeded + entry.amount
            numMails = numMails + 1
        end
    end

    local totalCopperNeeded = (totalGoldNeeded * 10000) + (numMails * 30)
    local currentCopper = GetMoney()

    self.statusLabel:SetText(string.format("Total: %s | Available: %s", 
        IBTools:FormatRawCurrency(totalCopperNeeded),
        IBTools:FormatRawCurrency(currentCopper)
    ))

    local mailboxOpen = MailFrame and MailFrame:IsVisible()
    if mailboxOpen then
        self.mailboxWarning:Hide()
    else
        self.mailboxWarning:Show()
    end

    local isValid = (currentCopper >= totalCopperNeeded)
    local hasItems = (#self.mailList > 0)
    
    if self.mailInProgress then
        self.startBtn:Disable()
        self.parseBtn:Disable()
        self.mailInput.editBox:Disable()
        self.cancelBtn:Enable()
    else
        self.cancelBtn:Disable()
        self.parseBtn:Enable()
        self.mailInput.editBox:Enable()
        if mailboxOpen and isValid and hasItems then
            self.startBtn:Enable()
        else
            self.startBtn:Disable()
        end
    end

    self.scrollTable:SetData(self.mailList)
end

function Module:OnMailShow()
    if self.mailWindow and self.mailWindow:IsShown() then
        self:UpdateMailWindow()
    end
end

function Module:OnMailClosed()
    if self.mailWindow and self.mailWindow:IsShown() then
        self:UpdateMailWindow()
    end
end

function Module:OnPlayerMoney()
    if self.mailWindow and self.mailWindow:IsShown() then
        self:UpdateMailWindow()
    end
end
