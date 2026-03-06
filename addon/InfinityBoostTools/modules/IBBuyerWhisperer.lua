-- IBBuyerWhisperer - Buyer whisper management
-- Data model, buyer parsing, template system (Story 3.1)
-- Sequential whisper engine with retry (Story 3.2)
-- UI window with progress table (Story 3.3)
local IBTools = LibStub("AceAddon-3.0"):GetAddon("InfinityBoostTools")
local Module = IBTools:NewModule("IBBuyerWhisperer", "AceEvent-3.0", "AceTimer-3.0")

------------------------------------------------------------------------
-- Status Constants
------------------------------------------------------------------------

local WHISPER_STATUS = {
    WAITING  = "Waiting",
    SENDING  = "Sending",
    SENT     = "Sent",
    FAILED   = "Failed",
    OFFLINE  = "Offline",
}

local STATUS_COLORS = {
    [WHISPER_STATUS.WAITING]  = { r = 0.5, g = 0.5, b = 0.5, a = 1.0 },
    [WHISPER_STATUS.SENDING]  = { r = 1.0, g = 1.0, b = 0.0, a = 1.0 },
    [WHISPER_STATUS.SENT]     = { r = 0.0, g = 1.0, b = 0.0, a = 1.0 },
    [WHISPER_STATUS.FAILED]   = { r = 1.0, g = 0.0, b = 0.0, a = 1.0 },
    [WHISPER_STATUS.OFFLINE]  = { r = 1.0, g = 0.53, b = 0.0, a = 1.0 },
}

------------------------------------------------------------------------
-- Template Constants
------------------------------------------------------------------------

local DEFAULT_WHISPER_TEMPLATE = "Hi {buyer}, your boost is ready! Invite sent from {booster}. /w!"

------------------------------------------------------------------------
-- Helpers
------------------------------------------------------------------------

--- Strips all spaces from a realm name for API-compatible format.
local function NormalizeRealm(realm)
    return realm:gsub("%s+", "")
end

------------------------------------------------------------------------
-- Buyer Input Parsing (Story 3.1)
------------------------------------------------------------------------

--- Parses raw text input into an array of buyer entries.
--- Each line is "Name" or "Name:custom message" or "Name-Realm:custom message".
--- Splits on newlines ONLY (not commas — messages may contain commas).
--- Returns array of {name, realm, fullName, message} where message is nil for default template.
function Module:ParseBuyerInput(text)
    if not text or text:match("^%s*$") then
        return {}
    end

    local currentRealm = NormalizeRealm(GetRealmName())
    local results = {}
    local seen = {}

    for line in text:gmatch("[^\n\r]+") do
        line = line:match("^%s*(.-)%s*$") -- trim
        if line ~= "" then
            local namePart, customMessage

            -- Check for Name:message format (lazy match on name, greedy on message)
            local parsedName, parsedMsg = line:match("^(.-)%s*:%s*(.+)$")
            if parsedName and parsedName ~= "" and parsedMsg and parsedMsg ~= "" then
                namePart = parsedName:match("^%s*(.-)%s*$")
                customMessage = parsedMsg
            else
                namePart = line
                customMessage = nil
            end

            -- Parse name part for Name-Realm
            local name, realm
            local pName, pRealm = namePart:match("^(.-)%s*-%s*(.+)$")
            if pName and pName ~= "" and pRealm and pRealm ~= "" then
                name = pName:match("^%s*(.-)%s*$")
                realm = NormalizeRealm(pRealm:match("^%s*(.-)%s*$"))
            else
                name = namePart
                realm = currentRealm
            end

            -- Strip spaces from name
            name = name:gsub("%s+", "")

            if name ~= "" then
                local fullName = name .. "-" .. realm
                local key = fullName:lower()
                if not seen[key] then
                    seen[key] = true
                    results[#results + 1] = {
                        name = name,
                        realm = realm,
                        fullName = fullName,
                        message = customMessage,
                    }
                end
            end
        end
    end

    return results
end

------------------------------------------------------------------------
-- Template System (Story 3.1)
------------------------------------------------------------------------

--- Resolves template variables: {buyer}, {booster}, {service}, {realm}.
function Module:ResolveTemplate(template, buyerName)
    local resolved = template
    -- Use function replacement to avoid % being treated as capture reference in gsub
    resolved = resolved:gsub("{buyer}", function() return buyerName or "" end)
    resolved = resolved:gsub("{booster}", function() return UnitName("player") or "" end)
    resolved = resolved:gsub("{service}", function() return self.serviceName or "Boost" end)
    resolved = resolved:gsub("{realm}", function() return GetRealmName() or "" end)
    return resolved
end

------------------------------------------------------------------------
-- Buyer List Management (Story 3.1)
------------------------------------------------------------------------

--- Creates the buyer list from parsed entries. Resolves templates at build time.
function Module:BuildBuyerList(parsedEntries)
    self.buyerList = {}
    for _, entry in ipairs(parsedEntries) do
        local msg = entry.message
        if not msg then
            msg = self:ResolveTemplate(self.defaultTemplate, entry.name)
        end
        self.buyerList[#self.buyerList + 1] = {
            name = entry.name,
            realm = entry.realm,
            fullName = entry.fullName,
            message = msg,
            status = WHISPER_STATUS.WAITING,
            sentAt = nil,
            retryCount = 0,
        }
    end
    return self.buyerList
end

--- Clears the buyer list.
function Module:ClearBuyerList()
    self.buyerList = {}
end

--- Finds a buyer entry by fullName (case-insensitive).
function Module:GetBuyerEntry(fullName)
    if not fullName then return nil end
    local key = fullName:lower()
    for _, entry in ipairs(self.buyerList) do
        if entry.fullName:lower() == key then
            return entry
        end
    end
    return nil
end

--- Updates the status of a buyer entry with validation.
function Module:SetBuyerStatus(fullName, status)
    local valid = false
    for _, v in pairs(WHISPER_STATUS) do
        if v == status then valid = true; break end
    end
    if not valid then return false end

    local entry = self:GetBuyerEntry(fullName)
    if not entry then return false end

    entry.status = status
    -- Only set sentAt on first attempt (SENDING), preserve through SENT confirmation
    if status == WHISPER_STATUS.SENDING and not entry.sentAt then
        entry.sentAt = time()
    end
    return true
end

--- Returns aggregate stats for the current buyer list.
function Module:GetBuyerStats()
    local stats = {
        total = #self.buyerList,
        waiting = 0,
        sending = 0,
        sent = 0,
        failed = 0,
        offline = 0,
    }
    for _, entry in ipairs(self.buyerList) do
        if entry.status == WHISPER_STATUS.WAITING then
            stats.waiting = stats.waiting + 1
        elseif entry.status == WHISPER_STATUS.SENDING then
            stats.sending = stats.sending + 1
        elseif entry.status == WHISPER_STATUS.SENT then
            stats.sent = stats.sent + 1
        elseif entry.status == WHISPER_STATUS.FAILED then
            stats.failed = stats.failed + 1
        elseif entry.status == WHISPER_STATUS.OFFLINE then
            stats.offline = stats.offline + 1
        end
    end
    return stats
end

------------------------------------------------------------------------
-- Whisper Engine (Story 3.2)
------------------------------------------------------------------------

--- System message patterns for whisper error detection (English client).
local WHISPER_ERROR_PATTERNS = {
    { pattern = "No player named '(.+)' is currently playing", action = "retry_or_fail", fallbackStatus = WHISPER_STATUS.FAILED },
    { pattern = "(.+) is not online", action = "set_status", fallbackStatus = WHISPER_STATUS.OFFLINE },
}

--- Registers events for whisper error tracking.
function Module:RegisterWhisperEvents()
    self:RegisterEvent("CHAT_MSG_SYSTEM", "OnWhisperSystemMessage")
end

--- Unregisters whisper error tracking events.
function Module:UnregisterWhisperEvents()
    self:UnregisterEvent("CHAT_MSG_SYSTEM")
end

--- Starts the sequential whisper process.
function Module:StartWhispering()
    if #self.buyerList == 0 then
        local cs = IBTools.colorString
        print(cs .. " [Buyer Whisperer] No buyers to whisper.")
        return
    end

    -- Cancel existing process if re-entering
    if self.whisperInProgress then
        if self.whisperTimer then
            self:CancelTimer(self.whisperTimer)
            self.whisperTimer = nil
        end
        if self.confirmTimer then
            self:CancelTimer(self.confirmTimer)
            self.confirmTimer = nil
        end
        self:UnregisterWhisperEvents()
    end

    self.whisperInProgress = true
    self.pendingWhisperTarget = nil
    self:RegisterWhisperEvents()

    local cs = IBTools.colorString
    local stats = self:GetBuyerStats()
    print(cs .. " [Buyer Whisperer] Starting whispers for " .. stats.waiting .. " buyer(s)...")

    self:WhisperNextEntry()
end

--- Finds and whispers the next Waiting entry. Schedules confirmation + next dispatch.
function Module:WhisperNextEntry()
    if not self.whisperInProgress then return end

    -- Find next Waiting entry
    local nextEntry = nil
    for _, entry in ipairs(self.buyerList) do
        if entry.status == WHISPER_STATUS.WAITING then
            nextEntry = entry
            break
        end
    end

    if not nextEntry then
        -- No more Waiting entries — timers/events still monitor pending
        return
    end

    -- Send whisper
    self:SetBuyerStatus(nextEntry.fullName, WHISPER_STATUS.SENDING)
    SendChatMessage(nextEntry.message, "WHISPER", nil, nextEntry.fullName)
    self.pendingWhisperTarget = nextEntry.fullName

    -- Track whisper stats
    local stats = IBTools.db.char.stats
    stats.whispersSentToday = (stats.whispersSentToday or 0) + 1
    stats.whispersSentTotal = (stats.whispersSentTotal or 0) + 1

    local cs = IBTools.colorString
    print(cs .. " [Buyer Whisperer] Whispered: " .. nextEntry.fullName)

    -- Refresh UI if window visible (Story 3.3 hook)
    if self.whisperWindow and self.whisperWindow:IsShown() and self.RefreshWhisperTable then
        self:RefreshWhisperTable()
    end

    -- Confirmation timer (0.8s): if no error arrives, assume success
    self.confirmTimer = self:ScheduleTimer(function()
        self.confirmTimer = nil
        if self.pendingWhisperTarget then
            local target = self.pendingWhisperTarget
            self.pendingWhisperTarget = nil
            self:SetBuyerStatus(target, WHISPER_STATUS.SENT)
            self:LogWhisper(target, WHISPER_STATUS.SENT)

            -- Refresh UI
            if self.whisperWindow and self.whisperWindow:IsShown() and self.RefreshWhisperTable then
                self:RefreshWhisperTable()
            end

            self:CheckWhisperCompletion()
        end
    end, 0.8)

    -- Dispatch timer (1.0s): move to next entry
    self.whisperTimer = self:ScheduleTimer(function()
        self.whisperTimer = nil
        self:WhisperNextEntry()
    end, 1.0)
end

--- CHAT_MSG_SYSTEM handler for whisper errors.
function Module:OnWhisperSystemMessage(event, message)
    if not self.whisperInProgress or not message or not self.pendingWhisperTarget then
        return
    end

    for _, errPattern in ipairs(WHISPER_ERROR_PATTERNS) do
        local playerName = message:match(errPattern.pattern)
        if playerName then
            -- Match against pending target
            local entry = self:GetBuyerEntry(self.pendingWhisperTarget)
            if not entry then return end

            -- Verify the error is about our pending target
            if entry.name:lower() ~= playerName:lower()
                and entry.fullName:lower() ~= playerName:lower() then
                return
            end

            -- Cancel confirm timer (error arrived before timeout)
            if self.confirmTimer then
                self:CancelTimer(self.confirmTimer)
                self.confirmTimer = nil
            end
            self.pendingWhisperTarget = nil

            if errPattern.action == "retry_or_fail" and entry.retryCount < 1 then
                entry.retryCount = entry.retryCount + 1
                -- Direct reset (bypasses SetBuyerStatus intentionally — clearing sentAt for retry)
                entry.status = WHISPER_STATUS.WAITING
                entry.sentAt = nil
                local cs = IBTools.colorString
                print(cs .. " [Buyer Whisperer] Retrying: " .. entry.fullName)
            else
                self:SetBuyerStatus(entry.fullName, errPattern.fallbackStatus)
                self:LogWhisper(entry.fullName, errPattern.fallbackStatus)
            end

            -- Refresh UI
            if self.whisperWindow and self.whisperWindow:IsShown() and self.RefreshWhisperTable then
                self:RefreshWhisperTable()
            end

            self:CheckWhisperCompletion()
            return
        end
    end
end

--- Cancels the whisper process.
function Module:CancelWhispering()
    if not self.whisperInProgress then return end
    if self.whisperTimer then
        self:CancelTimer(self.whisperTimer)
        self.whisperTimer = nil
    end
    if self.confirmTimer then
        self:CancelTimer(self.confirmTimer)
        self.confirmTimer = nil
    end
    self:UnregisterWhisperEvents()
    self.whisperInProgress = false
    self.pendingWhisperTarget = nil
    local cs = IBTools.colorString
    print(cs .. " [Buyer Whisperer] Cancelled.")
end

--- Checks if all entries have reached terminal state.
function Module:CheckWhisperCompletion()
    local stats = self:GetBuyerStats()
    local terminal = stats.sent + stats.failed + stats.offline
    if terminal >= stats.total then
        if self.whisperTimer then
            self:CancelTimer(self.whisperTimer)
            self.whisperTimer = nil
        end
        if self.confirmTimer then
            self:CancelTimer(self.confirmTimer)
            self.confirmTimer = nil
        end
        self:UnregisterWhisperEvents()
        self.whisperInProgress = false
        self.pendingWhisperTarget = nil

        local cs = IBTools.colorString
        print(cs .. " [Buyer Whisperer] Complete. " .. stats.sent .. " sent, " .. (stats.failed + stats.offline) .. " failed.")

        -- HIGH ISSUE FIX: Refresh table and button states when done
        if self.whisperWindow and self.whisperWindow:IsShown() and self.RefreshWhisperTable then
            self:RefreshWhisperTable()
        end
    end
end

--- Logs a whisper to persistent whisper log. Caps at 200 entries.
function Module:LogWhisper(targetName, status)
    local log = IBTools.db.char.whisperLog
    if not log then
        IBTools.db.char.whisperLog = {}
        log = IBTools.db.char.whisperLog
    end

    local entry = self:GetBuyerEntry(targetName)
    local msg = entry and entry.message or ""

    log[#log + 1] = {
        timestamp = time(),
        targetName = targetName,
        message = msg:sub(1, 100),
        status = status,
    }

    if #log > 200 then
        table.remove(log, 1)
    end
end

------------------------------------------------------------------------
-- Module Lifecycle
------------------------------------------------------------------------

function Module:OnInitialize()
end

function Module:OnEnable()
    -- Runtime state (session-only, not persisted)
    self.buyerList = {}
    self.whisperWindow = nil
    self.whisperInProgress = false
    self.whisperTimer = nil
    self.confirmTimer = nil
    self.pendingWhisperTarget = nil

    -- Restore saved template or default
    self.defaultTemplate = IBTools.db.char.whisperTemplate or DEFAULT_WHISPER_TEMPLATE
    self.serviceName = "Boost"

    local cs = IBTools.colorString
    print(cs .. " [Buyer Whisperer] loaded.")
end

function Module:OnDisable()
    if self.whisperInProgress then
        if self.whisperTimer then
            self:CancelTimer(self.whisperTimer)
            self.whisperTimer = nil
        end
        if self.confirmTimer then
            self:CancelTimer(self.confirmTimer)
            self.confirmTimer = nil
        end
        self:UnregisterWhisperEvents()
    end
    self.buyerList = {}
    self.whisperInProgress = false
    self.pendingWhisperTarget = nil
end

------------------------------------------------------------------------
-- UI Definitions (Story 3.3)
------------------------------------------------------------------------

function Module:DrawWhisperWindow()
    local StdUi = LibStub("StdUi")

    -- AC1: Window creation
    local window = StdUi:Window(UIParent, 450, 470, "|cff00d4ffInfinityBoost|r Buyer Whisperer")
    window:SetPoint("CENTER")
    window:SetFrameLevel(IBTools:GetNextFrameLevel())
    StdUi:MakeDraggable(window)
    _G["IBBuyerWhispererWindow"] = window
    tinsert(UISpecialFrames, "IBBuyerWhispererWindow")

    -- Position persistence (migrate legacy named-key dict to array format)
    local pos = IBTools.db.char.windowPositions and IBTools.db.char.windowPositions.whisper
    if pos and pos.point then
        pos = { pos.point, pos.relativePoint, pos.xOfs, pos.yOfs, nil, nil }
        IBTools.db.char.windowPositions.whisper = pos
    end
    if pos and pos[1] then
        window:ClearAllPoints()
        window:SetPoint(pos[1], UIParent, pos[2], pos[3], pos[4])
        if pos[5] and pos[6] then
            window:SetSize(pos[5], pos[6])
        end
    end
    window:HookScript("OnDragStop", function(self)
        self:StopMovingOrSizing()
        local point, _, relativePoint, xOfs, yOfs = self:GetPoint()
        IBTools.db.char.windowPositions = IBTools.db.char.windowPositions or {}
        local p = IBTools.db.char.windowPositions.whisper
        local w = p and p[5] or nil
        local h = p and p[6] or nil
        IBTools.db.char.windowPositions.whisper = { point, relativePoint, xOfs, yOfs, w, h }
    end)

    -- Resizable with ScrollTable row recalculation
    IBTools:MakeWindowResizable(window, {
        positionKey = "whisper",
        minW = 450, minH = 470, maxW = 600, maxH = 650,
        onResize = function(frame, w, h)
            if Module.whisperScrollTable then
                local TOP_OFFSET = 296
                local BOTTOM_MARGIN = 15
                local newRows = math.max(3, math.floor((h - TOP_OFFSET - BOTTOM_MARGIN) / 20))
                if newRows ~= Module.whisperScrollTable.numberOfRows then
                    Module.whisperScrollTable:SetDisplayRows(newRows, 20)
                end
                IBTools:ScaleScrollTableColumns(Module.whisperScrollTable, w - 20)
            end
        end,
    })

    local contentWidth = 430
    local yOffset = -40

    -- AC2: Template Editor
    local templateLabel = StdUi:Label(window, "Default Template:")
    templateLabel:SetPoint("TOPLEFT", window, "TOPLEFT", 10, yOffset)

    local infoFrame = CreateFrame("Frame", nil, window)
    infoFrame:SetSize(16, 16)
    infoFrame:SetPoint("LEFT", templateLabel, "RIGHT", 5, 0)
    local infoIcon = infoFrame:CreateTexture(nil, "OVERLAY")
    infoIcon:SetAllPoints()
    infoIcon:SetTexture("Interface\\FriendsFrame\\InformationIcon")
    infoFrame:SetScript("OnEnter", function(self)
        GameTooltip:SetOwner(self, "ANCHOR_RIGHT")
        GameTooltip:AddLine("Template Variables", 1, 1, 1)
        GameTooltip:AddLine("{buyer} - The buyer's name", nil, nil, nil, true)
        GameTooltip:AddLine("{booster} - Your name", nil, nil, nil, true)
        GameTooltip:AddLine("{service} - The service name (default: Boost)", nil, nil, nil, true)
        GameTooltip:AddLine("{realm} - Your realm", nil, nil, nil, true)
        GameTooltip:Show()
    end)
    infoFrame:SetScript("OnLeave", function() GameTooltip:Hide() end)

    yOffset = yOffset - 18
    local templateBox = StdUi:EditBox(window, contentWidth, 25)
    templateBox:SetPoint("TOPLEFT", window, "TOPLEFT", 10, yOffset)
    templateBox:SetText(self.defaultTemplate)
    templateBox:HookScript("OnEditFocusLost", function(editBox)
        local newText = editBox:GetText() or DEFAULT_WHISPER_TEMPLATE
        self.defaultTemplate = newText
        -- MEDIUM ISSUE FIX: Save to DB
        IBTools.db.char.whisperTemplate = newText
    end)

    yOffset = yOffset - 35
    -- AC3: Buyer Input
    local inputLabel = StdUi:Label(window, "Buyers (name or name:custom message):")
    inputLabel:SetPoint("TOPLEFT", window, "TOPLEFT", 10, yOffset)

    yOffset = yOffset - 18
    local inputBox = StdUi:MultiLineBox(window, contentWidth, 80)
    inputBox:SetPoint("TOPLEFT", window, "TOPLEFT", 10, yOffset)

    yOffset = yOffset - 90
    -- AC4: Action Buttons
    local startBtn = StdUi:Button(window, 100, 24, "Start")
    startBtn:SetPoint("TOPLEFT", window, "TOPLEFT", 10, yOffset)

    local cancelBtn = StdUi:Button(window, 100, 24, "Cancel")
    cancelBtn:SetPoint("LEFT", startBtn, "RIGHT", 10, 0)

    yOffset = yOffset - 35
    -- AC6: Progress Header
    local progressLabel = StdUi:Label(window, "Progress: 0/0 sent")
    progressLabel:SetPoint("TOPLEFT", window, "TOPLEFT", 10, yOffset)

    yOffset = yOffset - 40
    -- AC5: Progress Table
    local cols = {
        { name = "Name", width = 150, align = "LEFT", index = "name" },
        { name = "Status", width = 80, align = "LEFT", index = "status",
            color = function(st, value, rowData, columnData)
                local c = STATUS_COLORS[value] or {r=1, g=1, b=1, a=1}
                return c.r, c.g, c.b, c.a
            end
        },
        { name = "Message", width = 180, align = "LEFT", index = "message" }
    }
    local scrollTable = StdUi:ScrollTable(window, cols, 8, 20)
    scrollTable:SetPoint("TOPLEFT", window, "TOPLEFT", 10, yOffset)
    scrollTable:SetPoint("TOPRIGHT", window, "TOPRIGHT", -10, yOffset)

    -- Callbacks
    startBtn:SetScript("OnClick", function()
        local text = inputBox:GetValue()
        local parsed = self:ParseBuyerInput(text)
        self:BuildBuyerList(parsed)
        self:StartWhispering()
        self:RefreshWhisperTable()
    end)

    cancelBtn:SetScript("OnClick", function()
        self:CancelWhispering()
        self:RefreshWhisperTable()
    end)

    inputBox.editBox:HookScript("OnTextChanged", function()
        self:UpdateWhisperButtonStates()
    end)

    -- Store refs
    self.whisperWindow = window
    self.whisperTemplateBox = templateBox
    self.whisperInputBox = inputBox
    self.whisperStartBtn = startBtn
    self.whisperCancelBtn = cancelBtn
    self.whisperProgressLabel = progressLabel
    self.whisperScrollTable = scrollTable

    self:UpdateWhisperButtonStates()
    self:RefreshWhisperTable()
end

function Module:BuildWhisperTableData()
    local data = {}
    for _, entry in ipairs(self.buyerList) do
        -- LOW ISSUE FIX: Removed string.sub(), letting StdUi clip it natively.
        table.insert(data, {
            name = entry.fullName,
            status = entry.status,
            message = entry.message or ""
        })
    end
    return data
end

function Module:RefreshWhisperTable()
    if not self.whisperWindow then return end

    local data = self:BuildWhisperTableData()
    self.whisperScrollTable:SetData(data)

    local stats = self:GetBuyerStats()
    local completed = stats.sent + stats.failed + stats.offline
    self.whisperProgressLabel:SetText(string.format("Progress: %d/%d sent", completed, stats.total))

    self:UpdateWhisperButtonStates()
end

function Module:UpdateWhisperButtonStates()
    if not self.whisperWindow then return end

    local text = self.whisperInputBox.editBox:GetText()
    local hasInput = text and text ~= ""

    if self.whisperInProgress then
        self.whisperStartBtn:Disable()
        self.whisperCancelBtn:Enable()
    else
        if hasInput then
            self.whisperStartBtn:Enable()
        else
            self.whisperStartBtn:Disable()
        end
        self.whisperCancelBtn:Disable()
    end
end

--- Pre-fill the whisper input with target names and optionally custom messages.
--- Called by IBMacros ProcessImport routing for [IBWhisper:1] and [IBOrder:1].
--- @param targets table Array of {name="Name-Realm", message="text"} or {name="Name-Realm"}
function Module:PreFillTargets(targets)
    if not targets or #targets == 0 then return end
    if not self.whisperWindow then
        self:DrawWhisperWindow()
    end
    local lines = {}
    for _, t in ipairs(targets) do
        if t.message and t.message ~= "" then
            lines[#lines + 1] = t.name .. ":" .. t.message
        else
            lines[#lines + 1] = t.name
        end
    end
    if self.whisperInputBox and self.whisperInputBox.editBox then
        self.whisperInputBox.editBox:SetText(table.concat(lines, "\n"))
    end
end

--- Toggles the whisper window. Called by /ib whisper dispatch.
function Module:Toggle()
    if not self.whisperWindow then
        self:DrawWhisperWindow()
    end

    if self.whisperWindow:IsShown() then
        self.whisperWindow:Hide()
    else
        self.whisperWindow:Show()
        -- On open: populate template field, clear/refresh as appropriate
        self.whisperTemplateBox:SetText(self.defaultTemplate)
        if not self.whisperInProgress then
            self.whisperInputBox.editBox:SetText("")
            self:ClearBuyerList()
        end
        self:RefreshWhisperTable()
    end
end
