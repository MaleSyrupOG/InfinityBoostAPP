-- IBPayoutCalc - Payout Calculator
-- Calculates booster payout at configurable rate, shows breakdown popup,
-- and offers "Send to Mail" routing to IBMailSender.
local IBTools = LibStub("AceAddon-3.0"):GetAddon("InfinityBoostTools")
local Module = IBTools:NewModule("IBPayoutCalc", "AceEvent-3.0")

------------------------------------------------------------------------
-- Helpers
------------------------------------------------------------------------

local function ParseGoldInput(str)
    if not str or str == "" then return 0 end
    str = str:lower():gsub(",", ""):gsub("g", ""):match("^%s*(.-)%s*$")

    local baseStr, suffix = str:match("^(%d+%.?%d*)([km])$")
    if baseStr and suffix then
        local num = tonumber(baseStr)
        if suffix == "k" then return math.floor(num * 1000) end
        if suffix == "m" then return math.floor(num * 1000000) end
    end

    local amount = tonumber(str)
    if amount then return math.floor(amount) end
    return 0
end

------------------------------------------------------------------------
-- Module Lifecycle
------------------------------------------------------------------------

function Module:OnInitialize()
end

function Module:OnEnable()
    self.calcWindow = nil
    self.breakdownPopup = nil
    local cs = IBTools.colorString
    print(cs .. " [Payout Calc] loaded.")
end

function Module:OnDisable()
end

function Module:Toggle()
    if self.calcWindow and self.calcWindow:IsShown() then
        self.calcWindow:Hide()
        return
    end

    if not self.calcWindow then
        self:DrawCalcWindow()
    end

    self.calcWindow:Show()
end

------------------------------------------------------------------------
-- Show for a specific order (called from IBLiveOrders shift-click)
------------------------------------------------------------------------

function Module:ShowForOrder(order)
    if not self.calcWindow then
        self:DrawCalcWindow()
    end

    local goldAmount = tonumber(order.gold) or 0
    local boosterName = order.cust or order.customer or ""

    if self.totalInput then
        self.totalInput:SetText(tostring(goldAmount))
    end
    if self.boosterInput then
        self.boosterInput:SetText(boosterName)
    end

    self:CalculateAndShow(goldAmount)
    self.calcWindow:Show()
end

------------------------------------------------------------------------
-- UI: Calculator Window
------------------------------------------------------------------------

function Module:DrawCalcWindow()
    local StdUi = LibStub("StdUi")
    local window = StdUi:Window(UIParent, 350, 320, "|cff00d4ffInfinityBoost|r Payout Calculator")
    window:SetFrameLevel(IBTools:GetNextFrameLevel())
    window:SetClampedToScreen(true)

    _G["IBPayoutCalcWindow"] = window
    tinsert(UISpecialFrames, "IBPayoutCalcWindow")

    local pos = IBTools.db.char.windowPositions.payoutcalc
    if pos and pos[1] then
        window:ClearAllPoints()
        window:SetPoint(pos[1], UIParent, pos[2], pos[3], pos[4])
    else
        window:SetPoint("CENTER", UIParent, "CENTER", 0, 50)
    end
    window:HookScript("OnDragStop", function(frame)
        local point, _, relativePoint, xOfs, yOfs = frame:GetPoint()
        IBTools.db.char.windowPositions.payoutcalc = { point, relativePoint, xOfs, yOfs }
    end)

    local yOffset = -35

    -- Booster name input
    local boosterLabel = StdUi:Label(window, "Booster Name:")
    boosterLabel:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)

    local boosterInput = StdUi:EditBox(window, 200, 24, "")
    boosterInput:SetPoint("LEFT", boosterLabel, "RIGHT", 10, 0)
    self.boosterInput = boosterInput
    yOffset = yOffset - 32

    -- Total gold input
    local totalLabel = StdUi:Label(window, "Total Gold (order):")
    totalLabel:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)

    local totalInput = StdUi:EditBox(window, 120, 24, "")
    totalInput:SetPoint("LEFT", totalLabel, "RIGHT", 10, 0)
    self.totalInput = totalInput
    yOffset = yOffset - 32

    -- Rate display
    local rate = self:GetBoosterRate()
    local rateLabel = StdUi:Label(window, string.format("Booster Rate: |cff00d4ff%.0f%%|r", rate * 100))
    rateLabel:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)
    self.rateLabel = rateLabel
    yOffset = yOffset - 28

    -- Calculate button
    local calcBtn = StdUi:Button(window, 100, 25, "Calculate")
    calcBtn:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)
    calcBtn:SetScript("OnClick", function()
        local amount = ParseGoldInput(totalInput:GetText())
        Module:CalculateAndShow(amount)
    end)
    yOffset = yOffset - 35

    -- Breakdown section (initially hidden)
    local breakdownBg = CreateFrame("Frame", nil, window, "BackdropTemplate")
    breakdownBg:SetSize(320, 100)
    breakdownBg:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)
    StdUi:ApplyBackdrop(breakdownBg)
    breakdownBg:Hide()
    self.breakdownBg = breakdownBg

    local totalResultLabel = StdUi:Label(breakdownBg, "", 12)
    totalResultLabel:SetPoint("TOPLEFT", breakdownBg, "TOPLEFT", 10, -10)
    self.totalResultLabel = totalResultLabel

    local boosterShareLabel = StdUi:Label(breakdownBg, "", 12)
    boosterShareLabel:SetPoint("TOPLEFT", breakdownBg, "TOPLEFT", 10, -30)
    self.boosterShareLabel = boosterShareLabel

    local platformShareLabel = StdUi:Label(breakdownBg, "", 12)
    platformShareLabel:SetPoint("TOPLEFT", breakdownBg, "TOPLEFT", 10, -50)
    self.platformShareLabel = platformShareLabel

    local arrowLabel = StdUi:Label(breakdownBg, "", 11)
    arrowLabel:SetPoint("TOPLEFT", breakdownBg, "TOPLEFT", 10, -75)
    self.arrowLabel = arrowLabel

    yOffset = yOffset - 110

    -- Send to Mail button
    local mailBtn = StdUi:Button(window, 120, 25, "Send to Mail")
    mailBtn:SetPoint("BOTTOMLEFT", window, "BOTTOMLEFT", 15, 10)
    mailBtn:Disable()
    mailBtn:SetScript("OnClick", function()
        Module:SendToMail()
    end)
    self.mailBtn = mailBtn

    -- Close button
    local closeBtn = StdUi:Button(window, 80, 25, "Close")
    closeBtn:SetPoint("BOTTOMRIGHT", window, "BOTTOMRIGHT", -15, 10)
    closeBtn:SetScript("OnClick", function() window:Hide() end)

    self.calcWindow = window
    window:Hide()
end

------------------------------------------------------------------------
-- Calculation Logic
------------------------------------------------------------------------

function Module:GetBoosterRate()
    if IBTools.db and IBTools.db.global and IBTools.db.global.payoutSettings then
        return IBTools.db.global.payoutSettings.boosterRate or 0.65
    end
    return 0.65
end

function Module:CalculateAndShow(totalGold)
    if not totalGold or totalGold <= 0 then
        if self.breakdownBg then self.breakdownBg:Hide() end
        if self.mailBtn then self.mailBtn:Disable() end
        return
    end

    local rate = self:GetBoosterRate()
    local boosterShare = math.floor(totalGold * rate)
    local platformShare = totalGold - boosterShare

    -- Store for mail routing
    self._lastBoosterShare = boosterShare
    self._lastTotalGold = totalGold

    -- Update breakdown display
    if self.totalResultLabel then
        self.totalResultLabel:SetText("|cffffffffOrder Total:|r |cffffd700" .. IBTools:FormatGoldShort(totalGold) .. "|r")
    end
    if self.boosterShareLabel then
        self.boosterShareLabel:SetText("|cff00ff00Booster Share (" .. math.floor(rate * 100) .. "%):|r |cffffd700" .. IBTools:FormatGoldShort(boosterShare) .. "|r")
    end
    if self.platformShareLabel then
        self.platformShareLabel:SetText("|cffff4444Platform Share (" .. math.floor((1 - rate) * 100) .. "%):|r |cffffd700" .. IBTools:FormatGoldShort(platformShare) .. "|r")
    end
    if self.arrowLabel then
        self.arrowLabel:SetText("|cff888888Booster receives " .. IBTools:FormatGoldShort(boosterShare) .. " gold|r")
    end

    if self.breakdownBg then self.breakdownBg:Show() end
    if self.mailBtn then self.mailBtn:Enable() end
end

------------------------------------------------------------------------
-- Send to Mail
------------------------------------------------------------------------

function Module:SendToMail()
    local boosterName = self.boosterInput and self.boosterInput:GetText() or ""
    local boosterShare = self._lastBoosterShare or 0

    if boosterName == "" or boosterShare <= 0 then
        local cs = IBTools.colorString
        print(cs .. " [Payout Calc] Enter a booster name and calculate first.")
        return
    end

    local mailMod = IBTools:GetModule("IBMailSender", true)
    if mailMod and mailMod.PreFillRecipients then
        local line = boosterName .. ":" .. tostring(boosterShare)
        mailMod:PreFillRecipients({ line })
        if not mailMod.mailWindow then mailMod:Toggle() end
        if mailMod.mailWindow then mailMod.mailWindow:Show() end

        local cs = IBTools.colorString
        print(cs .. " [Payout Calc] Sent " .. IBTools:FormatGoldShort(boosterShare) .. " payout to Mail Sender for " .. boosterName .. ".")
    end
end
