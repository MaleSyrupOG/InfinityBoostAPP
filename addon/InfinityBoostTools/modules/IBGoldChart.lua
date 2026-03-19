-- IBGoldChart - Gold History Chart
-- Reads IBTools.db.char.stats.dailyHistory (30-day rolling) and draws
-- a bar chart with green bars (gold in) and red bars (gold out).
-- Period selector: 7, 14, or 30 days. Shows totals and daily average.
local IBTools = LibStub("AceAddon-3.0"):GetAddon("InfinityBoostTools")
local Module = IBTools:NewModule("IBGoldChart", "AceEvent-3.0")

------------------------------------------------------------------------
-- Constants
------------------------------------------------------------------------

local CHART_PERIODS = {
    { label = "7 Days",  days = 7 },
    { label = "14 Days", days = 14 },
    { label = "30 Days", days = 30 },
}

local BAR_GAP = 2
local CHART_TOP_MARGIN = 20
local CHART_BOTTOM_MARGIN = 25

------------------------------------------------------------------------
-- Module Lifecycle
------------------------------------------------------------------------

function Module:OnInitialize()
end

function Module:OnEnable()
    self.chartWindow = nil
    self.selectedDays = 7
    self.bars = {}
    local cs = IBTools.colorString
    print(cs .. " [Gold Chart] loaded.")
end

function Module:OnDisable()
end

function Module:Toggle()
    if self.chartWindow and self.chartWindow:IsShown() then
        self.chartWindow:Hide()
        return
    end

    if not self.chartWindow then
        self:DrawChartWindow()
    end

    self:RefreshChart()
    self.chartWindow:Show()
end

------------------------------------------------------------------------
-- Data Access
------------------------------------------------------------------------

--- Get daily history including today's live data.
local function GetHistory()
    return IBTools:GetDailyHistory()
end

--- Get the last N days of history.
local function GetHistoryForDays(days)
    local full = GetHistory()
    local count = math.min(days, #full)
    local result = {}
    for i = #full - count + 1, #full do
        result[#result + 1] = full[i]
    end
    return result
end

------------------------------------------------------------------------
-- UI: Chart Window
------------------------------------------------------------------------

function Module:DrawChartWindow()
    local StdUi = LibStub("StdUi")
    local window = StdUi:Window(UIParent, 650, 420, "|cff00d4ffInfinityBoost|r Gold Chart")
    window:SetFrameLevel(IBTools:GetNextFrameLevel())
    window:SetClampedToScreen(true)

    _G["IBGoldChartWindow"] = window
    tinsert(UISpecialFrames, "IBGoldChartWindow")

    local pos = IBTools.db.char.windowPositions.goldchart
    if pos and pos[1] then
        window:ClearAllPoints()
        window:SetPoint(pos[1], UIParent, pos[2], pos[3], pos[4])
    else
        window:SetPoint("CENTER", UIParent, "CENTER", 0, 0)
    end
    window:HookScript("OnDragStop", function(frame)
        local point, _, relativePoint, xOfs, yOfs = frame:GetPoint()
        IBTools.db.char.windowPositions.goldchart = { point, relativePoint, xOfs, yOfs }
    end)

    local yOffset = -30

    -- Period selector buttons
    self.periodButtons = {}
    for i, periodDef in ipairs(CHART_PERIODS) do
        local btn = StdUi:Button(window, 70, 22, periodDef.label)
        btn:SetPoint("TOPLEFT", window, "TOPLEFT", 15 + (i - 1) * 75, yOffset)
        btn:SetScript("OnClick", function()
            Module.selectedDays = periodDef.days
            Module:RefreshChart()
        end)
        self.periodButtons[i] = btn
    end
    yOffset = yOffset - 28

    -- Summary labels
    local totalInLabel = StdUi:Label(window, "", 11, nil, 200, 14)
    totalInLabel:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)
    self.totalInLabel = totalInLabel

    local totalOutLabel = StdUi:Label(window, "", 11, nil, 200, 14)
    totalOutLabel:SetPoint("TOPLEFT", window, "TOPLEFT", 220, yOffset)
    self.totalOutLabel = totalOutLabel

    local avgLabel = StdUi:Label(window, "", 11, nil, 200, 14)
    avgLabel:SetPoint("TOPLEFT", window, "TOPLEFT", 430, yOffset)
    self.avgLabel = avgLabel
    yOffset = yOffset - 20

    -- Max value label
    local maxLabel = window:CreateFontString(nil, "OVERLAY", "GameFontNormalSmall")
    maxLabel:SetPoint("TOPLEFT", window, "TOPLEFT", 17, yOffset)
    maxLabel:SetTextColor(0.6, 0.6, 0.6)
    self.maxLabel = maxLabel

    -- Chart container
    local chartHeight = 220
    local chartFrame = CreateFrame("Frame", nil, window, "BackdropTemplate")
    chartFrame:SetSize(620, chartHeight + CHART_BOTTOM_MARGIN + CHART_TOP_MARGIN)
    chartFrame:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)
    StdUi:ApplyBackdrop(chartFrame)
    self.chartFrame = chartFrame
    self.chartHeight = chartHeight
    yOffset = yOffset - chartHeight - CHART_BOTTOM_MARGIN - CHART_TOP_MARGIN - 10

    -- Legend
    local legendGreen = window:CreateTexture(nil, "ARTWORK")
    legendGreen:SetSize(12, 12)
    legendGreen:SetColorTexture(0, 0.8, 0.2, 0.9)
    legendGreen:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)

    local legendGreenLabel = StdUi:Label(window, "Gold In", 10)
    legendGreenLabel:SetPoint("LEFT", legendGreen, "RIGHT", 4, 0)

    local legendRed = window:CreateTexture(nil, "ARTWORK")
    legendRed:SetSize(12, 12)
    legendRed:SetColorTexture(0.8, 0.2, 0.2, 0.9)
    legendRed:SetPoint("LEFT", legendGreenLabel, "RIGHT", 15, 0)

    local legendRedLabel = StdUi:Label(window, "Gold Out", 10)
    legendRedLabel:SetPoint("LEFT", legendRed, "RIGHT", 4, 0)

    -- Close button
    local closeBtn = StdUi:Button(window, 80, 25, "Close")
    closeBtn:SetPoint("BOTTOMRIGHT", window, "BOTTOMRIGHT", -15, 10)
    closeBtn:SetScript("OnClick", function() window:Hide() end)

    self.chartWindow = window
    window:Hide()
end

------------------------------------------------------------------------
-- Refresh Chart
------------------------------------------------------------------------

function Module:RefreshChart()
    if not self.chartFrame then return end

    local days = self.selectedDays or 7
    local history = GetHistoryForDays(days)

    -- Highlight active period button
    for i, periodDef in ipairs(CHART_PERIODS) do
        if self.periodButtons[i] then
            self.periodButtons[i]:SetAlpha(periodDef.days == days and 1.0 or 0.5)
        end
    end

    -- Calculate totals and max values
    local totalIn = 0
    local totalOut = 0
    local maxVal = 1

    for _, entry in ipairs(history) do
        local goldIn = entry.goldReceived or 0
        local goldOut = entry.goldSent or 0
        totalIn = totalIn + goldIn
        totalOut = totalOut + goldOut
        if goldIn > maxVal then maxVal = goldIn end
        if goldOut > maxVal then maxVal = goldOut end
    end

    local numDays = math.max(#history, 1)
    local avgNet = math.floor((totalIn - totalOut) / numDays)

    -- Update summary labels
    if self.totalInLabel then
        self.totalInLabel:SetText("|cff00ff00Total In: " .. IBTools:FormatGoldShort(totalIn) .. "|r")
    end
    if self.totalOutLabel then
        self.totalOutLabel:SetText("|cffff4444Total Out: " .. IBTools:FormatGoldShort(totalOut) .. "|r")
    end
    if self.avgLabel then
        local avgColor = avgNet >= 0 and "|cff00ff00" or "|cffff4444"
        self.avgLabel:SetText(avgColor .. "Daily Avg: " .. IBTools:FormatGoldShort(math.abs(avgNet)) .. "|r")
    end
    if self.maxLabel then
        self.maxLabel:SetText(IBTools:FormatGoldShort(maxVal))
    end

    -- Calculate bar dimensions
    local chartWidth = self.chartFrame:GetWidth() - 10  -- padding
    local chartHeight = self.chartHeight
    -- Each day gets two bars (in + out) side by side
    local pairWidth = math.floor(chartWidth / days)
    local barWidth = math.max(math.floor((pairWidth - BAR_GAP * 2) / 2), 2)

    -- Hide all existing bars
    for _, barData in ipairs(self.bars) do
        barData.inBar:Hide()
        barData.outBar:Hide()
        if barData.dateLabel then barData.dateLabel:Hide() end
    end

    -- Create/update bars
    for i = 1, days do
        if not self.bars[i] then
            local inBar = self.chartFrame:CreateTexture(nil, "ARTWORK")
            local outBar = self.chartFrame:CreateTexture(nil, "ARTWORK")
            local dateLabel = self.chartFrame:CreateFontString(nil, "OVERLAY", "GameFontNormalSmall")
            dateLabel:SetTextColor(0.5, 0.5, 0.5)

            -- Create invisible frames for tooltips
            local inFrame = CreateFrame("Frame", nil, self.chartFrame)
            inFrame:EnableMouse(true)
            inFrame:SetScript("OnEnter", function(f)
                if f._tip then
                    GameTooltip:SetOwner(f, "ANCHOR_TOP")
                    GameTooltip:AddLine(f._tipDate, 1, 1, 1)
                    GameTooltip:AddLine("|cff00ff00Gold In: " .. f._tip .. "|r")
                    GameTooltip:Show()
                end
            end)
            inFrame:SetScript("OnLeave", function() GameTooltip:Hide() end)

            local outFrame = CreateFrame("Frame", nil, self.chartFrame)
            outFrame:EnableMouse(true)
            outFrame:SetScript("OnEnter", function(f)
                if f._tip then
                    GameTooltip:SetOwner(f, "ANCHOR_TOP")
                    GameTooltip:AddLine(f._tipDate, 1, 1, 1)
                    GameTooltip:AddLine("|cffff4444Gold Out: " .. f._tip .. "|r")
                    GameTooltip:Show()
                end
            end)
            outFrame:SetScript("OnLeave", function() GameTooltip:Hide() end)

            self.bars[i] = {
                inBar = inBar,
                outBar = outBar,
                inFrame = inFrame,
                outFrame = outFrame,
                dateLabel = dateLabel,
            }
        end

        local barData = self.bars[i]
        local entry = history[i]

        if entry then
            local goldIn = entry.goldReceived or 0
            local goldOut = entry.goldSent or 0

            local inHeight = math.max(2, (goldIn / maxVal) * chartHeight)
            local outHeight = math.max(2, (goldOut / maxVal) * chartHeight)

            local xBase = 5 + (i - 1) * pairWidth

            -- Green bar (gold in)
            barData.inBar:ClearAllPoints()
            barData.inBar:SetSize(barWidth, inHeight)
            barData.inBar:SetPoint("BOTTOMLEFT", self.chartFrame, "BOTTOMLEFT", xBase, CHART_BOTTOM_MARGIN)
            barData.inBar:SetColorTexture(0, 0.8, 0.2, 0.9)
            barData.inBar:Show()

            barData.inFrame:ClearAllPoints()
            barData.inFrame:SetSize(barWidth, inHeight)
            barData.inFrame:SetPoint("BOTTOMLEFT", self.chartFrame, "BOTTOMLEFT", xBase, CHART_BOTTOM_MARGIN)
            barData.inFrame._tip = IBTools:FormatGoldShort(goldIn)
            barData.inFrame._tipDate = entry.date or "?"

            -- Red bar (gold out)
            barData.outBar:ClearAllPoints()
            barData.outBar:SetSize(barWidth, outHeight)
            barData.outBar:SetPoint("BOTTOMLEFT", self.chartFrame, "BOTTOMLEFT", xBase + barWidth + BAR_GAP, CHART_BOTTOM_MARGIN)
            barData.outBar:SetColorTexture(0.8, 0.2, 0.2, 0.9)
            barData.outBar:Show()

            barData.outFrame:ClearAllPoints()
            barData.outFrame:SetSize(barWidth, outHeight)
            barData.outFrame:SetPoint("BOTTOMLEFT", self.chartFrame, "BOTTOMLEFT", xBase + barWidth + BAR_GAP, CHART_BOTTOM_MARGIN)
            barData.outFrame._tip = IBTools:FormatGoldShort(goldOut)
            barData.outFrame._tipDate = entry.date or "?"

            -- Date label (show every few days to avoid overlap)
            local showLabel = false
            if days <= 7 then
                showLabel = true
            elseif days <= 14 then
                showLabel = (i % 2 == 1)
            else
                showLabel = (i % 5 == 1) or (i == days)
            end

            if showLabel and entry.date then
                local shortDate = entry.date:sub(6)  -- "MM-DD"
                barData.dateLabel:ClearAllPoints()
                barData.dateLabel:SetPoint("BOTTOM", self.chartFrame, "BOTTOMLEFT", xBase + barWidth, 3)
                barData.dateLabel:SetText(shortDate)
                barData.dateLabel:Show()
            end
        end
    end
end
