-- IBProfitTracker - Profit Tracker
-- Reads tradeLog + mailLog from IBTools.db.char and calculates gold in/out
-- for today, last 7 days, and last 30 days. Color-coded summary display.
local IBTools = LibStub("AceAddon-3.0"):GetAddon("InfinityBoostTools")
local Module = IBTools:NewModule("IBProfitTracker", "AceEvent-3.0", "AceTimer-3.0")

------------------------------------------------------------------------
-- Constants
------------------------------------------------------------------------

local PERIOD_TODAY = "today"
local PERIOD_WEEK  = "week"
local PERIOD_MONTH = "month"

local PERIOD_LABELS = {
    [PERIOD_TODAY] = "Today",
    [PERIOD_WEEK]  = "Last 7 Days",
    [PERIOD_MONTH] = "Last 30 Days",
}

local PERIOD_DAYS = {
    [PERIOD_TODAY] = 0,
    [PERIOD_WEEK]  = 7,
    [PERIOD_MONTH] = 30,
}

------------------------------------------------------------------------
-- Module Lifecycle
------------------------------------------------------------------------

function Module:OnInitialize()
end

function Module:OnEnable()
    self.profitWindow = nil
    self.selectedPeriod = PERIOD_TODAY
    local cs = IBTools.colorString
    print(cs .. " [Profit Tracker] loaded.")
end

function Module:OnDisable()
end

function Module:Toggle()
    if self.profitWindow and self.profitWindow:IsShown() then
        self.profitWindow:Hide()
        return
    end

    if not self.profitWindow then
        self:DrawProfitWindow()
    end

    self:RefreshDisplay()
    self.profitWindow:Show()
end

------------------------------------------------------------------------
-- Data Aggregation
------------------------------------------------------------------------

local function DayStart(daysAgo)
    -- Returns the timestamp for midnight UTC N days ago
    local now = time()
    local todayMidnight = now - (now % 86400)
    return todayMidnight - (daysAgo * 86400)
end

local function IsToday(timestamp)
    local now = time()
    local todayMidnight = now - (now % 86400)
    return timestamp >= todayMidnight
end

--- The mails of the log, each one once: an old version wrote some of them twice.
local function Mails()
    return IBTools:GetModule("IBMailLog"):EachOnce(IBTools.db.char.mailLog or {})
end

--- Aggregate gold in and gold out from trade log and mail log.
--- @param daysBack number  0 = today only, 7 = last 7 days, 30 = last 30 days
--- @param mails table|nil  Mails(), if somebody has it already
--- @return number goldIn, number goldOut
function Module:AggregateGold(daysBack, mails)
    local cutoff
    if daysBack == 0 then
        cutoff = time() - (time() % 86400)
    else
        cutoff = DayStart(daysBack)
    end

    local copperIn, copperOut = 0, 0

    -- Process trade log
    local tradeLog = IBTools.db.char.tradeLog or {}
    for _, entry in ipairs(tradeLog) do
        local ts = entry.timestamp or 0
        if ts >= cutoff then
            copperIn = copperIn + (entry.theirGold or 0)
            copperOut = copperOut + (entry.myGold or 0)
        end
    end

    -- Process mail log: what arrived is gold in, and what was sent is gold out. A mail that came back is in both
    local CopperOf = IBTools:GetModule("IBMailLog").CopperOf
    for _, entry in ipairs(mails or Mails()) do
        local ts = entry.timestamp or 0
        if ts >= cutoff then
            if entry.direction == "received" then
                copperIn = copperIn + CopperOf(entry)
            else
                copperOut = copperOut + CopperOf(entry)
            end
        end
    end

    -- The window shows gold
    return math.floor(copperIn / 10000), math.floor(copperOut / 10000)
end

------------------------------------------------------------------------
-- UI: Profit Tracker Window
------------------------------------------------------------------------

function Module:DrawProfitWindow()
    local StdUi = LibStub("StdUi")
    local window = StdUi:Window(UIParent, 420, 350, "|cff00d4ffInfinityBoost|r Profit Tracker")
    window:SetFrameLevel(IBTools:GetNextFrameLevel())
    IBTools:RegisterWindow(window, "profittracker")
    window:SetClampedToScreen(true)

    _G["IBProfitTrackerWindow"] = window
    tinsert(UISpecialFrames, "IBProfitTrackerWindow")

    local yOffset = -35

    -- Period tabs
    local tabWidth = 120
    local periods = { PERIOD_TODAY, PERIOD_WEEK, PERIOD_MONTH }
    self.tabButtons = {}

    for i, period in ipairs(periods) do
        local btn = StdUi:Button(window, tabWidth, 24, PERIOD_LABELS[period])
        btn:SetPoint("TOPLEFT", window, "TOPLEFT", 15 + (i - 1) * (tabWidth + 5), yOffset)
        btn:SetScript("OnClick", function()
            Module.selectedPeriod = period
            Module:RefreshDisplay()
        end)
        self.tabButtons[period] = btn
    end
    yOffset = yOffset - 35

    -- Summary section background
    local summaryBg = CreateFrame("Frame", nil, window, "BackdropTemplate")
    summaryBg:SetSize(390, 180)
    summaryBg:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)
    StdUi:ApplyBackdrop(summaryBg)
    self.summaryBg = summaryBg

    -- Period title
    local periodTitle = StdUi:Label(summaryBg, "", 14)
    periodTitle:SetPoint("TOPLEFT", summaryBg, "TOPLEFT", 15, -10)
    self.periodTitle = periodTitle

    -- Gold In row
    local goldInIcon = StdUi:Label(summaryBg, "|cff00ff00Gold In|r", 12)
    goldInIcon:SetPoint("TOPLEFT", summaryBg, "TOPLEFT", 15, -40)
    local goldInValue = StdUi:Label(summaryBg, "", 14)
    goldInValue:SetPoint("TOPRIGHT", summaryBg, "TOPRIGHT", -15, -40)
    goldInValue:SetJustifyH("RIGHT")
    self.goldInValue = goldInValue

    -- Gold Out row
    local goldOutIcon = StdUi:Label(summaryBg, "|cffff4444Gold Out|r", 12)
    goldOutIcon:SetPoint("TOPLEFT", summaryBg, "TOPLEFT", 15, -65)
    local goldOutValue = StdUi:Label(summaryBg, "", 14)
    goldOutValue:SetPoint("TOPRIGHT", summaryBg, "TOPRIGHT", -15, -65)
    goldOutValue:SetJustifyH("RIGHT")
    self.goldOutValue = goldOutValue

    -- Separator
    local sep = summaryBg:CreateTexture(nil, "ARTWORK")
    sep:SetColorTexture(0.4, 0.4, 0.4, 0.8)
    sep:SetHeight(1)
    sep:SetPoint("TOPLEFT", summaryBg, "TOPLEFT", 15, -88)
    sep:SetPoint("TOPRIGHT", summaryBg, "TOPRIGHT", -15, -88)

    -- Net Profit row
    local netIcon = StdUi:Label(summaryBg, "|cffffffffNet Profit|r", 13)
    netIcon:SetPoint("TOPLEFT", summaryBg, "TOPLEFT", 15, -100)
    local netValue = StdUi:Label(summaryBg, "", 16)
    netValue:SetPoint("TOPRIGHT", summaryBg, "TOPRIGHT", -15, -100)
    netValue:SetJustifyH("RIGHT")
    self.netValue = netValue

    -- Trade count
    local tradeCountLabel = StdUi:Label(summaryBg, "", 11)
    tradeCountLabel:SetPoint("TOPLEFT", summaryBg, "TOPLEFT", 15, -130)
    self.tradeCountLabel = tradeCountLabel

    -- Mail count
    local mailCountLabel = StdUi:Label(summaryBg, "", 11)
    mailCountLabel:SetPoint("TOPLEFT", summaryBg, "TOPLEFT", 15, -148)
    self.mailCountLabel = mailCountLabel

    -- Refresh button
    local refreshBtn = StdUi:Button(window, 80, 25, "Refresh")
    refreshBtn:SetPoint("BOTTOMRIGHT", window, "BOTTOMRIGHT", -15, 10)
    refreshBtn:SetScript("OnClick", function()
        Module:RefreshDisplay()
    end)

    self.profitWindow = window
    window:Hide()
end

------------------------------------------------------------------------
-- Refresh Display
------------------------------------------------------------------------

function Module:RefreshDisplay()
    if not self.profitWindow then return end

    local period = self.selectedPeriod or PERIOD_TODAY
    local daysBack = PERIOD_DAYS[period] or 0

    -- Highlight active tab
    for p, btn in pairs(self.tabButtons) do
        if p == period then
            btn:SetAlpha(1.0)
        else
            btn:SetAlpha(0.5)
        end
    end

    -- Set period title
    if self.periodTitle then
        self.periodTitle:SetText("|cff00d4ff" .. (PERIOD_LABELS[period] or "Today") .. "|r")
    end

    local mails = Mails()
    local goldIn, goldOut = self:AggregateGold(daysBack, mails)
    local net = goldIn - goldOut

    -- Update values
    if self.goldInValue then
        self.goldInValue:SetText("|cff00ff00+" .. IBTools:FormatGoldShort(goldIn) .. "|r")
    end
    if self.goldOutValue then
        self.goldOutValue:SetText("|cffff4444-" .. IBTools:FormatGoldShort(goldOut) .. "|r")
    end
    if self.netValue then
        if net >= 0 then
            self.netValue:SetText("|cff00ff00+" .. IBTools:FormatGoldShort(net) .. "|r")
        else
            self.netValue:SetText("|cffff4444-" .. IBTools:FormatGoldShort(math.abs(net)) .. "|r")
        end
    end

    -- Count entries
    local cutoff
    if daysBack == 0 then
        cutoff = time() - (time() % 86400)
    else
        cutoff = DayStart(daysBack)
    end

    local tradeCount = 0
    for _, entry in ipairs(IBTools.db.char.tradeLog or {}) do
        if (entry.timestamp or 0) >= cutoff then
            tradeCount = tradeCount + 1
        end
    end

    local mailCount = 0
    for _, entry in ipairs(mails) do
        if (entry.timestamp or 0) >= cutoff and entry.direction ~= "received" then
            mailCount = mailCount + 1
        end
    end

    if self.tradeCountLabel then
        self.tradeCountLabel:SetText("|cff888888Trades: " .. tradeCount .. "|r")
    end
    if self.mailCountLabel then
        self.mailCountLabel:SetText("|cff888888Mails sent: " .. mailCount .. "|r")
    end
end
