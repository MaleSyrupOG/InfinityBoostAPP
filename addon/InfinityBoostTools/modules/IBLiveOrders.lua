-- IBLiveOrders - Live Order Dashboard
-- Receives chunked Base64 JSON from the companion app via /ib liveupdate,
-- reassembles multi-part messages, decodes into an order table, and displays
-- a persistent dashboard with click-to-import routing.
local IBTools = LibStub("AceAddon-3.0"):GetAddon("InfinityBoostTools")
local Module = IBTools:NewModule("IBLiveOrders", "AceEvent-3.0", "AceTimer-3.0")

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

local function _jsonSkipWS(s, pos)
    return s:match("^%s*()", pos)
end

local function _jsonParseString(s, pos)
    if s:sub(pos, pos) ~= '"' then return nil, pos end
    local out = {}
    local i = pos + 1
    while i <= #s do
        local ch = s:sub(i, i)
        if ch == '"' then return table.concat(out), i + 1
        elseif ch == "\\" then
            i = i + 1
            local esc = s:sub(i, i)
            if esc == '"' or esc == "\\" or esc == "/" then out[#out + 1] = esc
            elseif esc == "n" then out[#out + 1] = "\n"
            elseif esc == "r" then out[#out + 1] = "\r"
            elseif esc == "t" then out[#out + 1] = "\t"
            else out[#out + 1] = esc end
        else
            out[#out + 1] = ch
        end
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
        local val
        val, pos = _jsonParseValue(s, pos, depth)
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
        local key
        key, pos = _jsonParseString(s, pos)
        if not key then return obj, pos end
        pos = _jsonSkipWS(s, pos)
        if s:sub(pos, pos) ~= ":" then return obj, pos end
        pos = _jsonSkipWS(s, pos + 1)
        local val
        val, pos = _jsonParseValue(s, pos, depth)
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
-- Status Colors
------------------------------------------------------------------------

local STATUS_COLORS = {
    pending     = { r = 0.8, g = 0.8, b = 0.0 },
    in_progress = { r = 0.0, g = 0.83, b = 1.0 },
    completed   = { r = 0.0, g = 1.0, b = 0.0 },
    cancelled   = { r = 1.0, g = 0.0, b = 0.0 },
    disputed    = { r = 1.0, g = 0.53, b = 0.0 },
    assigned    = { r = 0.6, g = 0.6, b = 1.0 },
}

local function GetStatusColor(status)
    local s = (status or ""):lower():gsub(" ", "_")
    return STATUS_COLORS[s] or { r = 0.5, g = 0.5, b = 0.5 }
end

local function ColorizeStatus(status)
    local c = GetStatusColor(status)
    return string.format("|cff%02x%02x%02x%s|r",
        math.floor(c.r * 255), math.floor(c.g * 255), math.floor(c.b * 255),
        status or "?")
end

------------------------------------------------------------------------
-- Chunk Reassembly
------------------------------------------------------------------------

-- Pending chunks: { totalChunks = N, received = { [idx] = data }, timestamp = time() }
local pendingChunks = nil

local function ResetChunks()
    pendingChunks = nil
end

--- Processes a raw liveupdate argument string.
--- Returns decoded Lua table on success, nil on partial/error.
local function ProcessLiveUpdatePayload(args)
    if not args or args == "" then return nil end

    -- Check for chunk header: "1/3 <data>"
    local chunkIdx, chunkTotal, chunkData = args:match("^(%d+)/(%d+)%s+(.+)$")
    if chunkIdx and chunkTotal then
        chunkIdx = tonumber(chunkIdx)
        chunkTotal = tonumber(chunkTotal)

        -- Start new assembly if needed or if stale (>30s old)
        if not pendingChunks or pendingChunks.totalChunks ~= chunkTotal
            or (time() - pendingChunks.timestamp) > 30 then
            pendingChunks = {
                totalChunks = chunkTotal,
                received = {},
                timestamp = time(),
            }
        end

        pendingChunks.received[chunkIdx] = chunkData

        -- Check if all chunks received
        local allReceived = true
        for i = 1, chunkTotal do
            if not pendingChunks.received[i] then
                allReceived = false
                break
            end
        end

        if not allReceived then
            return nil -- waiting for more chunks
        end

        -- Reassemble
        local parts = {}
        for i = 1, chunkTotal do
            parts[#parts + 1] = pendingChunks.received[i]
        end
        local fullPayload = table.concat(parts)
        ResetChunks()

        local decoded = b64decode(fullPayload)
        return jsonDecode(decoded)
    end

    -- Single message (no chunk header)
    local decoded = b64decode(args)
    return jsonDecode(decoded)
end

------------------------------------------------------------------------
-- Module Lifecycle
------------------------------------------------------------------------

function Module:OnInitialize()
end

function Module:OnEnable()
    self.orders = {}
    self.orderWindow = nil
    self.orderRows = {}
    self.lastUpdateTime = 0

    local cs = IBTools.colorString
    print(cs .. " [Live Orders] loaded.")
end

function Module:OnDisable()
    if self.refreshTimer then
        self:CancelTimer(self.refreshTimer)
        self.refreshTimer = nil
    end
end

function Module:Toggle()
    if self.orderWindow and self.orderWindow:IsShown() then
        self.orderWindow:Hide()
        return
    end

    if not self.orderWindow then
        self:DrawOrderWindow()
    end

    self:RefreshOrderDisplay()
    self.orderWindow:Show()
end

------------------------------------------------------------------------
-- Live Update Handler (called from slash command dispatcher)
------------------------------------------------------------------------

function Module:HandleLiveUpdate(args)
    local data = ProcessLiveUpdatePayload(args)
    if not data then return end -- partial chunk or decode error

    if type(data) == "table" then
        self.orders = data
        self.lastUpdateTime = time()
        IBTools.db.char.liveOrders = data
        IBTools.db.char.liveOrdersLastUpdate = self.lastUpdateTime

        if self.orderWindow and self.orderWindow:IsShown() then
            self:RefreshOrderDisplay()
        end

        local cs = IBTools.colorString
        local count = #data
        print(cs .. " [Live Orders] Updated: " .. count .. " order(s).")
    end
end

------------------------------------------------------------------------
-- UI: Order Dashboard Window
------------------------------------------------------------------------

function Module:DrawOrderWindow()
    local StdUi = LibStub("StdUi")
    local window = StdUi:Window(UIParent, 700, 450, "|cff00d4ffInfinityBoost|r Live Orders")
    window:SetFrameLevel(IBTools:GetNextFrameLevel())
    window:SetClampedToScreen(true)

    _G["IBLiveOrdersWindow"] = window
    tinsert(UISpecialFrames, "IBLiveOrdersWindow")

    local pos = IBTools.db.char.windowPositions.liveorders
    if pos and pos[1] then
        window:ClearAllPoints()
        window:SetPoint(pos[1], UIParent, pos[2], pos[3], pos[4])
    else
        window:SetPoint("CENTER", UIParent, "CENTER", 0, 0)
    end
    window:HookScript("OnDragStop", function(frame)
        local point, _, relativePoint, xOfs, yOfs = frame:GetPoint()
        IBTools.db.char.windowPositions.liveorders = { point, relativePoint, xOfs, yOfs }
    end)

    -- Last updated label
    local updateLabel = StdUi:Label(window, "|cff888888Last updated: never|r", 10, nil, 300, 14)
    updateLabel:SetPoint("TOPLEFT", window, "TOPLEFT", 15, -30)
    self.updateLabel = updateLabel

    -- Order count label
    local countLabel = StdUi:Label(window, "", 10, nil, 150, 14)
    countLabel:SetPoint("TOPRIGHT", window, "TOPRIGHT", -100, -30)
    self.countLabel = countLabel

    -- Refresh button
    local refreshBtn = StdUi:Button(window, 75, 22, "Refresh")
    refreshBtn:SetPoint("TOPRIGHT", window, "TOPRIGHT", -15, -27)
    refreshBtn:SetScript("OnClick", function()
        Module:RefreshOrderDisplay()
        local cs = IBTools.colorString
        print(cs .. " [Live Orders] Display refreshed.")
    end)

    -- Column headers
    local headerY = -48
    local colDefs = {
        { label = "Order #",  width = 80,  x = 15 },
        { label = "Service",  width = 180, x = 95 },
        { label = "Customer", width = 120, x = 275 },
        { label = "Status",   width = 100, x = 395 },
        { label = "Gold",     width = 100, x = 495 },
    }

    for _, col in ipairs(colDefs) do
        local lbl = StdUi:Label(window, "|cffaaaaaa" .. col.label .. "|r", 10)
        lbl:SetPoint("TOPLEFT", window, "TOPLEFT", col.x, headerY)
    end

    -- Separator under header
    local headerSep = window:CreateTexture(nil, "ARTWORK")
    headerSep:SetColorTexture(0.3, 0.3, 0.3, 0.8)
    headerSep:SetHeight(1)
    headerSep:SetPoint("TOPLEFT", window, "TOPLEFT", 15, headerY - 14)
    headerSep:SetPoint("TOPRIGHT", window, "TOPRIGHT", -15, headerY - 14)

    -- Scrollable order list
    local scrollContainer = CreateFrame("ScrollFrame", "IBLiveOrdersScroll", window, "UIPanelScrollFrameTemplate")
    scrollContainer:SetSize(670, 340)
    scrollContainer:SetPoint("TOPLEFT", window, "TOPLEFT", 15, headerY - 16)

    local scrollContent = CreateFrame("Frame", nil, scrollContainer)
    scrollContent:SetSize(670, 1)
    scrollContainer:SetScrollChild(scrollContent)

    self.scrollContent = scrollContent
    self.orderWindow = window
    self.colDefs = colDefs
    window:Hide()
end

------------------------------------------------------------------------
-- Refresh Display
------------------------------------------------------------------------

function Module:RefreshOrderDisplay()
    if not self.scrollContent then return end

    -- Load from DB if runtime cache is empty
    if #self.orders == 0 and IBTools.db.char.liveOrders then
        self.orders = IBTools.db.char.liveOrders
        self.lastUpdateTime = IBTools.db.char.liveOrdersLastUpdate or 0
    end

    -- Update timestamp label
    if self.updateLabel then
        if self.lastUpdateTime > 0 then
            local elapsed = time() - self.lastUpdateTime
            local minutes = math.floor(elapsed / 60)
            if minutes < 1 then
                self.updateLabel:SetText("|cff00ff00Last updated: just now|r")
            else
                self.updateLabel:SetText("|cff888888Last updated: " .. minutes .. " min ago|r")
            end
        else
            self.updateLabel:SetText("|cff888888Last updated: never|r")
        end
    end

    -- Update count label
    if self.countLabel then
        self.countLabel:SetText("|cff00d4ff" .. #self.orders .. " order(s)|r")
    end

    -- Hide old rows
    for _, row in ipairs(self.orderRows) do
        row:Hide()
    end

    local ROW_HEIGHT = 22
    local totalHeight = 0

    for i, order in ipairs(self.orders) do
        if not self.orderRows[i] then
            local row = CreateFrame("Button", nil, self.scrollContent)
            row:SetSize(670, ROW_HEIGHT)
            row:RegisterForClicks("LeftButtonUp")
            row:SetHighlightTexture("Interface\\QuestFrame\\UI-QuestTitleHighlight", "ADD")
            row.labels = {}
            self.orderRows[i] = row
        end

        local row = self.orderRows[i]
        row:ClearAllPoints()
        row:SetPoint("TOPLEFT", self.scrollContent, "TOPLEFT", 0, -totalHeight)
        row._orderData = order
        row:SetScript("OnClick", function(btn)
            if btn._orderData then
                Module:OnOrderClick(btn._orderData)
            end
        end)

        -- Tooltip
        row:SetScript("OnEnter", function(btn)
            if btn._orderData then
                GameTooltip:SetOwner(btn, "ANCHOR_RIGHT")
                GameTooltip:AddLine("|cff00d4ffOrder: " .. (btn._orderData.num or btn._orderData.id or "?") .. "|r")
                GameTooltip:AddLine("Click to import to Inviter + Whisperer")
                GameTooltip:AddLine("Shift-click to open Payout Calculator")
                GameTooltip:Show()
            end
        end)
        row:SetScript("OnLeave", function() GameTooltip:Hide() end)

        -- Column data
        local colData = {
            { text = tostring(order.num or order.id or "?"), x = 0 },
            { text = tostring(order.svc or order.service or ""), x = 80 },
            { text = tostring(order.cust or order.customer or ""), x = 260 },
            { text = ColorizeStatus(tostring(order.st or order.status or "?")), x = 380 },
            { text = "|cffffd700" .. IBTools:FormatGoldShort(tonumber(order.gold) or 0) .. "|r", x = 480 },
        }

        for j, col in ipairs(colData) do
            if not row.labels[j] then
                row.labels[j] = row:CreateFontString(nil, "OVERLAY", "GameFontNormal")
                row.labels[j]:SetJustifyH("LEFT")
            end
            row.labels[j]:ClearAllPoints()
            row.labels[j]:SetPoint("TOPLEFT", row, "TOPLEFT", col.x, -3)
            row.labels[j]:SetText(col.text)
            row.labels[j]:Show()
        end

        row:Show()
        totalHeight = totalHeight + ROW_HEIGHT
    end

    self.scrollContent:SetHeight(math.max(totalHeight, 1))
end

------------------------------------------------------------------------
-- Order Click: Import to Inviter + Whisperer
------------------------------------------------------------------------

function Module:OnOrderClick(order)
    if IsShiftKeyDown() then
        -- Open Payout Calculator for this order
        local payoutMod = IBTools:GetModule("IBPayoutCalc", true)
        if payoutMod and payoutMod.ShowForOrder then
            payoutMod:ShowForOrder(order)
        end
        return
    end

    local cs = IBTools.colorString
    local customerName = order.cust or order.customer or ""
    local orderNum = order.num or order.id or "?"

    if customerName == "" then
        print(cs .. " [Live Orders] No customer name on this order.")
        return
    end

    -- Route to Group Inviter
    local inviter = IBTools:GetModule("IBGroupInviter", true)
    if inviter and inviter.PreFillNames then
        inviter:PreFillNames({ customerName })
        if not inviter.inviteWindow then inviter:Toggle() end
        if inviter.inviteWindow then inviter.inviteWindow:Show() end
    end

    -- Route to Buyer Whisperer
    local whisperer = IBTools:GetModule("IBBuyerWhisperer", true)
    if whisperer and whisperer.PreFillTargets then
        whisperer:PreFillTargets({{ name = customerName }})
        if not whisperer.whisperWindow then whisperer:Toggle() end
        if whisperer.whisperWindow then whisperer.whisperWindow:Show() end
    end

    print(cs .. " [Live Orders] Imported order " .. orderNum .. " (" .. customerName .. ").")
end
