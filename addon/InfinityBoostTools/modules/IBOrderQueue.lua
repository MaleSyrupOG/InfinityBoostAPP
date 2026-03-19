-- IBOrderQueue - Multi-Order Queue
-- Queue multiple [IBOrder:1] import strings, process one at a time
-- by routing to Inviter + Whisperer, and advance through the queue.
local IBTools = LibStub("AceAddon-3.0"):GetAddon("InfinityBoostTools")
local Module = IBTools:NewModule("IBOrderQueue", "AceEvent-3.0")

------------------------------------------------------------------------
-- Base64 Codec (shared implementation)
------------------------------------------------------------------------

local B64_CHARS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
local B64_DECODE = {}
for i = 1, 64 do B64_DECODE[B64_CHARS:sub(i, i)] = i - 1 end

local function b64decode(data)
    data = data:gsub("[^%w%+%/%=]", "")
    local out = {}
    for i = 1, #data, 4 do
        local a = B64_DECODE[data:sub(i, i)] or 0
        local b = B64_DECODE[data:sub(i + 1, i + 1)] or 0
        local c = B64_DECODE[data:sub(i + 2, i + 2)] or 0
        local d = B64_DECODE[data:sub(i + 3, i + 3)] or 0
        local n = a * 262144 + b * 4096 + c * 64 + d
        out[#out + 1] = string.char(math.floor(n / 65536) % 256)
        if data:sub(i + 2, i + 2) ~= "=" then
            out[#out + 1] = string.char(math.floor(n / 256) % 256)
        end
        if data:sub(i + 3, i + 3) ~= "=" then
            out[#out + 1] = string.char(n % 256)
        end
    end
    return table.concat(out)
end

------------------------------------------------------------------------
-- JSON Codec (minimal recursive-descent parser)
------------------------------------------------------------------------

local function _jsonSkipWS(s, pos) return s:match("^%s*()", pos) end

local function _jsonParseString(s, pos)
    if s:sub(pos, pos) ~= '"' then return nil, pos end
    local out = {}
    local i = pos + 1
    while i <= #s do
        local ch = s:sub(i, i)
        if ch == '"' then return table.concat(out), i + 1
        elseif ch == "\\" then
            i = i + 1; local esc = s:sub(i, i)
            if esc == '"' or esc == "\\" or esc == "/" then out[#out + 1] = esc
            elseif esc == "n" then out[#out + 1] = "\n"
            elseif esc == "r" then out[#out + 1] = "\r"
            elseif esc == "t" then out[#out + 1] = "\t"
            else out[#out + 1] = esc end
        else out[#out + 1] = ch end
        i = i + 1
    end
    return nil, pos
end

local _jsonParseValue

local function _jsonParseArray(s, pos, depth)
    if s:sub(pos, pos) ~= "[" then return nil, pos end
    pos = _jsonSkipWS(s, pos + 1)
    local arr = {}
    if s:sub(pos, pos) == "]" then return arr, pos + 1 end
    while true do
        local val; val, pos = _jsonParseValue(s, pos, depth)
        arr[#arr + 1] = val
        pos = _jsonSkipWS(s, pos)
        if s:sub(pos, pos) == "]" then return arr, pos + 1 end
        if s:sub(pos, pos) ~= "," then return arr, pos end
        pos = _jsonSkipWS(s, pos + 1)
    end
end

local function _jsonParseObject(s, pos, depth)
    if s:sub(pos, pos) ~= "{" then return nil, pos end
    pos = _jsonSkipWS(s, pos + 1)
    local obj = {}
    if s:sub(pos, pos) == "}" then return obj, pos + 1 end
    while true do
        local key; key, pos = _jsonParseString(s, pos)
        if not key then return obj, pos end
        pos = _jsonSkipWS(s, pos)
        if s:sub(pos, pos) ~= ":" then return obj, pos end
        pos = _jsonSkipWS(s, pos + 1)
        local val; val, pos = _jsonParseValue(s, pos, depth)
        obj[key] = val
        pos = _jsonSkipWS(s, pos)
        if s:sub(pos, pos) == "}" then return obj, pos + 1 end
        if s:sub(pos, pos) ~= "," then return obj, pos end
        pos = _jsonSkipWS(s, pos + 1)
    end
end

function _jsonParseValue(s, pos, depth)
    depth = (depth or 0) + 1
    if depth > 20 then return nil, pos end
    pos = _jsonSkipWS(s, pos)
    local ch = s:sub(pos, pos)
    if ch == '"' then return _jsonParseString(s, pos)
    elseif ch == '{' then return _jsonParseObject(s, pos, depth)
    elseif ch == '[' then return _jsonParseArray(s, pos, depth)
    elseif s:sub(pos, pos + 3) == "true" then return true, pos + 4
    elseif s:sub(pos, pos + 4) == "false" then return false, pos + 5
    elseif s:sub(pos, pos + 3) == "null" then return nil, pos + 4
    else
        local numStr = s:match("^-?%d+%.?%d*[eE]?[%+%-]?%d*", pos)
        if numStr then return tonumber(numStr), pos + #numStr end
        return nil, pos
    end
end

local function jsonDecode(s)
    if not s or s == "" then return nil end
    local val, _ = _jsonParseValue(s, 1)
    return val
end

------------------------------------------------------------------------
-- Module Lifecycle
------------------------------------------------------------------------

function Module:OnInitialize()
end

function Module:OnEnable()
    self.queue = {}       -- Array of decoded order data
    self.queueIndex = 0   -- Current position (1-based, 0 = none active)
    self.queueWindow = nil

    local cs = IBTools.colorString
    print(cs .. " [Order Queue] loaded.")
end

function Module:OnDisable()
end

function Module:Toggle()
    if self.queueWindow and self.queueWindow:IsShown() then
        self.queueWindow:Hide()
        return
    end

    if not self.queueWindow then
        self:DrawQueueWindow()
    end

    self:RefreshQueueDisplay()
    self.queueWindow:Show()
end

------------------------------------------------------------------------
-- Queue Management
------------------------------------------------------------------------

--- Add an order import string to the queue.
--- @param importString string  The raw [IBOrder:1] encoded string
function Module:AddToQueue(importString)
    if not importString or importString == "" then return end

    -- Try to decode the import string
    local orderData = self:DecodeOrderString(importString)
    if not orderData then
        local cs = IBTools.colorString
        print(cs .. " [Order Queue] Invalid order import string.")
        return
    end

    self.queue[#self.queue + 1] = orderData

    -- If this is the first item, auto-activate it
    if self.queueIndex == 0 then
        self.queueIndex = 1
    end

    -- Persist to DB
    IBTools.db.char.orderQueue = self.queue
    IBTools.db.char.orderQueueIndex = self.queueIndex

    if self.queueWindow and self.queueWindow:IsShown() then
        self:RefreshQueueDisplay()
    end

    local cs = IBTools.colorString
    local orderNum = orderData.order_number or orderData.num or "#" .. #self.queue
    print(cs .. " [Order Queue] Added order " .. orderNum .. " (Queue: " .. #self.queue .. ").")
end

--- Decode an [IBOrder:1] import string to a Lua table.
function Module:DecodeOrderString(importString)
    -- Extract the base64 payload between [IBOrder:1] tags
    local payload = importString:match("%[IBOrder:1%](.+)")
    if not payload then
        -- Try direct base64
        payload = importString
    end

    payload = payload:match("^%s*(.-)%s*$")
    if not payload or payload == "" then return nil end

    local decoded = b64decode(payload)
    if not decoded or decoded == "" then return nil end

    return jsonDecode(decoded)
end

--- Process the current order (route to Inviter + Whisperer).
function Module:ProcessCurrentOrder()
    if self.queueIndex < 1 or self.queueIndex > #self.queue then
        local cs = IBTools.colorString
        print(cs .. " [Order Queue] No order to process.")
        return
    end

    local order = self.queue[self.queueIndex]
    if not order then return end

    local cs = IBTools.colorString

    -- Route to IBMacros order import if available
    local macrosMod = IBTools:GetModule("IBMacros", true)
    if macrosMod and macrosMod.ProcessImport then
        -- Route the order data directly through the import pipeline
        local inviter = IBTools:GetModule("IBGroupInviter", true)
        local whisperer = IBTools:GetModule("IBBuyerWhisperer", true)

        if inviter and order.buyer then
            local names = {}
            local buyerName = order.buyer.name
            if order.buyer.realm then
                buyerName = buyerName .. "-" .. order.buyer.realm
            end
            names[#names + 1] = buyerName

            if order.boosters then
                for _, b in ipairs(order.boosters) do
                    local bName = b.name
                    if b.realm then bName = bName .. "-" .. b.realm end
                    names[#names + 1] = bName
                end
            end

            inviter:PreFillNames(names)
            if not inviter.inviteWindow then inviter:Toggle() end
            if inviter.inviteWindow then inviter.inviteWindow:Show() end
        end

        if whisperer and order.buyer and order.whisper_template then
            local buyerName = order.buyer.name
            if order.buyer.realm then
                buyerName = buyerName .. "-" .. order.buyer.realm
            end
            whisperer:PreFillTargets({{ name = buyerName, message = order.whisper_template }})
            if not whisperer.whisperWindow then whisperer:Toggle() end
            if whisperer.whisperWindow then whisperer.whisperWindow:Show() end
        end

        local orderNum = order.order_number or "?"
        print(cs .. " [Order Queue] Processing order " .. orderNum .. " (" .. self.queueIndex .. "/" .. #self.queue .. ").")
    end
end

--- Advance to the next order in the queue.
function Module:NextOrder()
    if self.queueIndex >= #self.queue then
        local cs = IBTools.colorString
        print(cs .. " [Order Queue] No more orders in queue.")
        return
    end

    self.queueIndex = self.queueIndex + 1
    IBTools.db.char.orderQueueIndex = self.queueIndex

    self:ProcessCurrentOrder()

    if self.queueWindow and self.queueWindow:IsShown() then
        self:RefreshQueueDisplay()
    end
end

--- Remove a specific order from the queue.
function Module:RemoveOrder(index)
    if index < 1 or index > #self.queue then return end

    table.remove(self.queue, index)

    -- Adjust current index
    if self.queueIndex > #self.queue then
        self.queueIndex = math.max(#self.queue, 0)
    elseif index < self.queueIndex then
        self.queueIndex = self.queueIndex - 1
    end

    IBTools.db.char.orderQueue = self.queue
    IBTools.db.char.orderQueueIndex = self.queueIndex

    if self.queueWindow and self.queueWindow:IsShown() then
        self:RefreshQueueDisplay()
    end
end

--- Clear the entire queue.
function Module:ClearQueue()
    self.queue = {}
    self.queueIndex = 0
    IBTools.db.char.orderQueue = {}
    IBTools.db.char.orderQueueIndex = 0

    if self.queueWindow and self.queueWindow:IsShown() then
        self:RefreshQueueDisplay()
    end
end

------------------------------------------------------------------------
-- UI: Queue Window
------------------------------------------------------------------------

function Module:DrawQueueWindow()
    local StdUi = LibStub("StdUi")
    local window = StdUi:Window(UIParent, 450, 400, "|cff00d4ffInfinityBoost|r Order Queue")
    window:SetFrameLevel(IBTools:GetNextFrameLevel())
    window:SetClampedToScreen(true)

    _G["IBOrderQueueWindow"] = window
    tinsert(UISpecialFrames, "IBOrderQueueWindow")

    local pos = IBTools.db.char.windowPositions.orderqueue
    if pos and pos[1] then
        window:ClearAllPoints()
        window:SetPoint(pos[1], UIParent, pos[2], pos[3], pos[4])
    else
        window:SetPoint("CENTER", UIParent, "CENTER", 0, 0)
    end
    window:HookScript("OnDragStop", function(frame)
        local point, _, relativePoint, xOfs, yOfs = frame:GetPoint()
        IBTools.db.char.windowPositions.orderqueue = { point, relativePoint, xOfs, yOfs }
    end)

    -- Progress label
    local progressLabel = StdUi:Label(window, "", 12, nil, 300, 14)
    progressLabel:SetPoint("TOPLEFT", window, "TOPLEFT", 15, -30)
    self.progressLabel = progressLabel

    -- Add order button (opens input dialog)
    local addBtn = StdUi:Button(window, 80, 22, "Add Order")
    addBtn:SetPoint("TOPRIGHT", window, "TOPRIGHT", -15, -27)
    addBtn:SetScript("OnClick", function()
        Module:ShowAddOrderDialog()
    end)

    -- Queue list scroll area
    local scrollContainer = CreateFrame("ScrollFrame", "IBOrderQueueScroll", window, "UIPanelScrollFrameTemplate")
    scrollContainer:SetSize(420, 260)
    scrollContainer:SetPoint("TOPLEFT", window, "TOPLEFT", 15, -50)

    local scrollContent = CreateFrame("Frame", nil, scrollContainer)
    scrollContent:SetSize(420, 1)
    scrollContainer:SetScrollChild(scrollContent)

    self.scrollContent = scrollContent
    self.queueRows = {}

    -- Bottom buttons
    local processBtn = StdUi:Button(window, 100, 25, "Process Current")
    processBtn:SetPoint("BOTTOMLEFT", window, "BOTTOMLEFT", 15, 10)
    processBtn:SetScript("OnClick", function() Module:ProcessCurrentOrder() end)
    self.processBtn = processBtn

    local nextBtn = StdUi:Button(window, 100, 25, "Next Order")
    nextBtn:SetPoint("LEFT", processBtn, "RIGHT", 10, 0)
    nextBtn:SetScript("OnClick", function() Module:NextOrder() end)
    self.nextBtn = nextBtn

    local clearBtn = StdUi:Button(window, 80, 25, "Clear All")
    clearBtn:SetPoint("BOTTOMRIGHT", window, "BOTTOMRIGHT", -15, 10)
    clearBtn:SetScript("OnClick", function()
        StaticPopup_Show("IB_ORDERQUEUE_CLEAR")
    end)

    StaticPopupDialogs["IB_ORDERQUEUE_CLEAR"] = {
        text = "Clear the entire order queue?",
        button1 = "Clear",
        button2 = "Cancel",
        OnAccept = function()
            Module:ClearQueue()
        end,
        timeout = 0,
        whileDead = true,
        hideOnEscape = true,
    }

    self.queueWindow = window
    window:Hide()
end

------------------------------------------------------------------------
-- Add Order Dialog
------------------------------------------------------------------------

function Module:ShowAddOrderDialog()
    if not self.addDialog then
        local StdUi = LibStub("StdUi")
        local dialog = StdUi:Window(UIParent, 420, 200, "Add Order to Queue")
        dialog:SetFrameStrata("DIALOG")
        dialog:SetFrameLevel(IBTools:GetNextFrameLevel())
        dialog:SetClampedToScreen(true)
        dialog:SetPoint("CENTER", UIParent, "CENTER", 0, 50)

        _G["IBOrderQueueAddDialog"] = dialog
        tinsert(UISpecialFrames, "IBOrderQueueAddDialog")

        local instrLabel = StdUi:Label(dialog, "Paste an [IBOrder:1] import string:", nil, nil, 390, 14)
        instrLabel:SetPoint("TOPLEFT", dialog, "TOPLEFT", 15, -35)

        local inputBox = StdUi:MultiLineBox(dialog, 390, 80)
        inputBox:SetPoint("TOPLEFT", dialog, "TOPLEFT", 15, -53)

        local errorLabel = StdUi:Label(dialog, "", nil, nil, 390, 14)
        errorLabel:SetPoint("TOPLEFT", inputBox, "BOTTOMLEFT", 0, -5)
        errorLabel:SetTextColor(1.0, 0.2, 0.2, 1.0)

        local addBtn = StdUi:Button(dialog, 80, 25, "Add")
        addBtn:SetPoint("BOTTOMRIGHT", dialog, "BOTTOMRIGHT", -15, 10)
        addBtn:SetScript("OnClick", function()
            local text = inputBox.editBox:GetText() or ""
            if text == "" then
                errorLabel:SetText("Paste an order import string.")
                return
            end
            Module:AddToQueue(text)
            inputBox.editBox:SetText("")
            errorLabel:SetText("")
            dialog:Hide()
        end)

        local cancelBtn = StdUi:Button(dialog, 80, 25, "Cancel")
        cancelBtn:SetPoint("BOTTOMLEFT", dialog, "BOTTOMLEFT", 15, 10)
        cancelBtn:SetScript("OnClick", function() dialog:Hide() end)

        self.addDialog = dialog
        self.addInputBox = inputBox
        self.addErrorLabel = errorLabel
    end

    self.addInputBox.editBox:SetText("")
    self.addErrorLabel:SetText("")
    self.addDialog:Show()
    self.addInputBox.editBox:SetFocus()
end

------------------------------------------------------------------------
-- Refresh Queue Display
------------------------------------------------------------------------

function Module:RefreshQueueDisplay()
    if not self.scrollContent then return end

    -- Load from DB if runtime is empty
    if #self.queue == 0 and IBTools.db.char.orderQueue then
        self.queue = IBTools.db.char.orderQueue
        self.queueIndex = IBTools.db.char.orderQueueIndex or 0
    end

    -- Update progress label
    if self.progressLabel then
        if #self.queue == 0 then
            self.progressLabel:SetText("|cff888888Queue empty|r")
        else
            self.progressLabel:SetText("|cff00d4ffOrder " .. self.queueIndex .. "/" .. #self.queue .. "|r")
        end
    end

    -- Enable/disable buttons
    if self.processBtn then
        if self.queueIndex >= 1 and self.queueIndex <= #self.queue then
            self.processBtn:Enable()
        else
            self.processBtn:Disable()
        end
    end
    if self.nextBtn then
        if self.queueIndex < #self.queue then
            self.nextBtn:Enable()
        else
            self.nextBtn:Disable()
        end
    end

    -- Hide old rows
    for _, row in ipairs(self.queueRows) do
        row:Hide()
    end

    local ROW_HEIGHT = 28
    local totalHeight = 0

    for i, order in ipairs(self.queue) do
        if not self.queueRows[i] then
            local row = CreateFrame("Button", nil, self.scrollContent)
            row:SetSize(420, ROW_HEIGHT)
            row:RegisterForClicks("LeftButtonUp", "RightButtonUp")
            row:SetHighlightTexture("Interface\\QuestFrame\\UI-QuestTitleHighlight", "ADD")
            row.labels = {}
            self.queueRows[i] = row
        end

        local row = self.queueRows[i]
        row:ClearAllPoints()
        row:SetPoint("TOPLEFT", self.scrollContent, "TOPLEFT", 0, -totalHeight)
        row._queueIndex = i

        row:SetScript("OnClick", function(btn, button)
            if button == "RightButton" then
                Module:RemoveOrder(btn._queueIndex)
            else
                Module.queueIndex = btn._queueIndex
                IBTools.db.char.orderQueueIndex = Module.queueIndex
                Module:ProcessCurrentOrder()
                Module:RefreshQueueDisplay()
            end
        end)

        row:SetScript("OnEnter", function(btn)
            GameTooltip:SetOwner(btn, "ANCHOR_RIGHT")
            GameTooltip:AddLine("Click: Process this order")
            GameTooltip:AddLine("Right-click: Remove from queue")
            GameTooltip:Show()
        end)
        row:SetScript("OnLeave", function() GameTooltip:Hide() end)

        -- Display order info
        local orderNum = order.order_number or order.num or "?"
        local buyer = ""
        if order.buyer then
            buyer = order.buyer.name or ""
            if order.buyer.realm then buyer = buyer .. "-" .. order.buyer.realm end
        end
        local service = order.service_name or order.service or ""

        local isActive = (i == self.queueIndex)
        local prefix = isActive and "|cff00d4ff> " or "  "
        local suffix = isActive and "|r" or ""

        if not row.labels[1] then
            row.labels[1] = row:CreateFontString(nil, "OVERLAY", "GameFontNormal")
            row.labels[1]:SetJustifyH("LEFT")
            row.labels[1]:SetPoint("TOPLEFT", row, "TOPLEFT", 5, -4)
            row.labels[1]:SetPoint("RIGHT", row, "RIGHT", -5, 0)
        end

        local displayText = prefix .. "#" .. i .. " " .. orderNum
        if buyer ~= "" then displayText = displayText .. " | " .. buyer end
        if service ~= "" then displayText = displayText .. " | " .. service end
        displayText = displayText .. suffix

        row.labels[1]:SetText(displayText)
        row.labels[1]:Show()

        -- Highlight current order row
        if isActive then
            if not row.activeBg then
                row.activeBg = row:CreateTexture(nil, "BACKGROUND")
                row.activeBg:SetAllPoints()
                row.activeBg:SetColorTexture(0, 0.83, 1, 0.1)
            end
            row.activeBg:Show()
        elseif row.activeBg then
            row.activeBg:Hide()
        end

        row:Show()
        totalHeight = totalHeight + ROW_HEIGHT
    end

    self.scrollContent:SetHeight(math.max(totalHeight, 1))
end
