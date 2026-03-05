-- IBGoldPanel - Current gold display panel (Story 7.1)
-- Shows current character gold with optional alt gold overview.
-- Updates in real-time via PLAYER_MONEY event.
local IBTools = LibStub("AceAddon-3.0"):GetAddon("InfinityBoostTools")
local Module = IBTools:NewModule("IBGoldPanel", "AceEvent-3.0")

-- Max visible alt rows before overflow indicator (fits within 400px cap)
local MAX_VISIBLE_ALTS = 13
local ALT_ROW_HEIGHT = 20
local ALT_LIST_TOP = -100
local COLLAPSED_HEIGHT = 100

------------------------------------------------------------------------
-- Helpers
------------------------------------------------------------------------

local function SafeGetMoney()
    local money = GetMoney()
    if type(money) ~= "number" then return 0 end
    return money
end

------------------------------------------------------------------------
-- Module Lifecycle (Task 5)
------------------------------------------------------------------------

function Module:OnInitialize()
end

function Module:OnEnable()
    -- Task 1.1 / 4.1: Register PLAYER_MONEY for real-time gold updates
    self:RegisterEvent("PLAYER_MONEY", "OnPlayerMoney")

    -- Task 1.2: Snapshot character identity for alt view
    IBTools.db.char.goldCharName = UnitName("player")
    IBTools.db.char.goldCharRealm = GetRealmName()

    -- Task 1.1: Snapshot initial gold
    IBTools.db.char.currentGold = SafeGetMoney()

    local cs = IBTools.colorString
    print(cs .. " [Gold Panel] loaded.")
end

function Module:OnDisable()
    self:UnregisterEvent("PLAYER_MONEY")
end

function Module:Toggle()
    if self.goldWindow and self.goldWindow:IsShown() then
        self.goldWindow:Hide()
        return
    end

    if not self.goldWindow then
        self:DrawGoldPanel()
    end

    -- Refresh display on every show
    self:RefreshGoldDisplay()
    self.goldWindow:Show()
end

------------------------------------------------------------------------
-- Real-time Updates (Task 4)
------------------------------------------------------------------------

function Module:OnPlayerMoney()
    -- Task 4.2: Update persisted gold value
    IBTools.db.char.currentGold = SafeGetMoney()

    -- Task 4.2 / 4.3: Refresh display if window is visible
    if self.goldWindow and self.goldWindow:IsShown() then
        self:RefreshGoldDisplay()
    end
end

------------------------------------------------------------------------
-- UI: Gold Panel Window (Task 2)
------------------------------------------------------------------------

function Module:DrawGoldPanel()
    local StdUi = LibStub("StdUi")

    -- Task 2.1: Create StdUi window (250x100 baseline)
    local window = StdUi:Window(UIParent, 250, COLLAPSED_HEIGHT, "|cff00d4ffInfinityBoost|r Gold Panel")
    window:SetFrameLevel(IBTools:GetNextFrameLevel())
    window:SetClampedToScreen(true)
    window:EnableMouse(true)
    window:SetMovable(true)
    window:RegisterForDrag("LeftButton")
    window:SetScript("OnDragStart", function(self) self:StartMoving() end)
    window:SetScript("OnDragStop", function(self)
        self:StopMovingOrSizing()
        local point, _, relPoint, x, y = self:GetPoint()
        local p = IBTools.db.char.windowPositions.goldpanel
        local w = p and p[5] or nil
        local h = p and p[6] or nil
        IBTools.db.char.windowPositions.goldpanel = { point, relPoint, x, y, w, h }
    end)

    -- Task 2.2: Register for ESC-to-close
    _G["IBGoldPanelWindow"] = window
    tinsert(UISpecialFrames, "IBGoldPanelWindow")

    -- Task 2.3: Load saved position and size
    local pos = IBTools.db.char.windowPositions.goldpanel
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

    -- Resizable with dynamic alt list (skip height save — height is programmatic)
    IBTools:MakeWindowResizable(window, {
        positionKey = "goldpanel",
        minW = 200, minH = 100, maxW = 400, maxH = 600,
        onResize = function(frame, w, h)
            if Module.showingAlts and not Module._inRefresh then
                Module._inRefresh = true
                Module:RefreshAltList(true)
                Module._inRefresh = nil
            end
        end,
    })

    -- Task 2.4: Main gold label — 18px font for prominence
    local goldLabel = window:CreateFontString(nil, "OVERLAY", "GameFontNormalLarge")
    local fontPath, _, fontFlags = GameFontNormalLarge:GetFont()
    if fontPath then
        goldLabel:SetFont(fontPath, 18, fontFlags or "")
    end
    goldLabel:SetPoint("TOP", window, "TOP", 0, -30)
    goldLabel:SetJustifyH("CENTER")
    self.goldLabel = goldLabel

    -- Task 2.5: Character info label — dimmed color below gold
    local charLabel = window:CreateFontString(nil, "OVERLAY", "GameFontNormal")
    charLabel:SetPoint("TOP", goldLabel, "BOTTOM", 0, -4)
    charLabel:SetJustifyH("CENTER")
    charLabel:SetTextColor(0.53, 0.53, 0.53)
    self.charLabel = charLabel

    -- Task 2.6: "Show Alts" checkbox — anchored relative to charLabel (M3 fix)
    local showAlts = StdUi:Checkbox(window, "Show Alts")
    showAlts:SetPoint("TOPLEFT", window, "TOPLEFT", 10, -78)
    showAlts:SetChecked(false)
    showAlts.OnValueChanged = function(_, checked)
        Module:OnShowAltsChanged(checked)
    end
    self.showAltsCheckbox = showAlts

    -- Pooled UI objects for alt display (H2 fix: reuse instead of recreate)
    self.altRowPool = {}
    self.altSeparator = nil
    self.altTotalSeparator = nil
    self.totalLabel = nil
    self.overflowLabel = nil
    self.showingAlts = false
    self.altPoolUsed = 0

    self.goldWindow = window
    window:Hide()
end

------------------------------------------------------------------------
-- Refresh Display (Task 4.2 / 4.3)
------------------------------------------------------------------------

function Module:RefreshGoldDisplay()
    if not self.goldLabel then return end

    -- Task 2.4: Update main gold display (M4 fix: SafeGetMoney)
    local currentGold = SafeGetMoney()
    self.goldLabel:SetText(IBTools:FormatRawCurrencyColored(currentGold))

    -- Task 2.5: Update character info
    local charName = UnitName("player")
    local realm = GetRealmName()
    self.charLabel:SetText("|cff888888" .. charName .. " - " .. realm .. "|r")

    -- Task 4.3: Refresh alt list if visible
    if self.showingAlts then
        self:RefreshAltList()
    end
end

------------------------------------------------------------------------
-- Alt Gold Display (Task 3)
------------------------------------------------------------------------

function Module:OnShowAltsChanged(checked)
    self.showingAlts = checked
    if checked then
        self:RefreshAltList()
    else
        self:HideAltDisplay()
        self.goldWindow._skipSizeSave = true
        self.goldWindow:SetHeight(COLLAPSED_HEIGHT)
        self.goldWindow._skipSizeSave = nil
    end
end

function Module:BuildAltData()
    -- Task 3.2: Iterate AceDB raw SavedVariables for all characters
    local alts = {}
    for profileKey, charData in pairs(IBTools.db.sv.char or {}) do
        local gold = charData.currentGold or 0
        local charName = charData.goldCharName or profileKey:match("^(.-)%s*%-") or profileKey
        local realm = charData.goldCharRealm or profileKey:match("%-(.+)$") or ""
        alts[#alts + 1] = {
            name = charName,
            realm = realm,
            gold = gold,
        }
    end

    -- Task 3.3: Sort by gold descending
    table.sort(alts, function(a, b) return a.gold > b.gold end)

    return alts
end

-- H2 fix: Get or create a pooled FontString for alt rows
function Module:GetAltRowLabel(index)
    if self.altRowPool[index] then
        self.altRowPool[index]:Show()
        return self.altRowPool[index]
    end

    local row = self.goldWindow:CreateFontString(nil, "OVERLAY", "GameFontNormal")
    row:SetJustifyH("LEFT")
    self.altRowPool[index] = row
    return row
end

-- H2 fix: Get or create a pooled separator texture
function Module:GetOrCreateSeparator(ref)
    if self[ref] then
        self[ref]:Show()
        return self[ref]
    end

    local sep = self.goldWindow:CreateTexture(nil, "ARTWORK")
    sep:SetColorTexture(0.3, 0.3, 0.3, 0.8)
    sep:SetHeight(1)
    self[ref] = sep
    return sep
end

--- @param skipResize boolean  If true, use current height for row calc but don't set height
function Module:RefreshAltList(skipResize)
    local alts = self:BuildAltData()
    local numAlts = #alts

    -- Hide previous alt display
    self:HideAltDisplay()

    if numAlts == 0 then
        if not skipResize then
            self.goldWindow._skipSizeSave = true
            self.goldWindow:SetHeight(COLLAPSED_HEIGHT)
            self.goldWindow._skipSizeSave = nil
        end
        return
    end

    -- Dynamic max based on current window height
    local windowHeight = self.goldWindow:GetHeight()
    local dynamicMax = math.max(1, math.floor((windowHeight - 130) / ALT_ROW_HEIGHT))
    local visibleAlts = math.min(numAlts, dynamicMax)
    local hasOverflow = numAlts > dynamicMax

    -- Auto-size window height (only when not called from resize callback)
    if not skipResize then
        local rowsHeight = ALT_ROW_HEIGHT * visibleAlts
        local overflowHeight = hasOverflow and 18 or 0
        local expandedHeight = math.min(COLLAPSED_HEIGHT + rowsHeight + 30 + overflowHeight, 600)
        self.goldWindow._skipSizeSave = true
        self.goldWindow:SetHeight(expandedHeight)
        self.goldWindow._skipSizeSave = nil
    end

    -- Top separator
    local sep = self:GetOrCreateSeparator("altSeparator")
    sep:ClearAllPoints()
    sep:SetPoint("TOPLEFT", self.goldWindow, "TOPLEFT", 10, -96)
    sep:SetPoint("TOPRIGHT", self.goldWindow, "TOPRIGHT", -10, -96)

    -- Task 3.3: Render alt rows (H2 fix: reuse pooled FontStrings)
    local totalGold = 0
    self.altPoolUsed = visibleAlts

    for i = 1, numAlts do
        totalGold = totalGold + alts[i].gold
    end

    for i = 1, visibleAlts do
        local alt = alts[i]
        local row = self:GetAltRowLabel(i)
        row:ClearAllPoints()
        row:SetPoint("TOPLEFT", self.goldWindow, "TOPLEFT", 14, ALT_LIST_TOP - (i - 1) * ALT_ROW_HEIGHT)
        row:SetPoint("RIGHT", self.goldWindow, "RIGHT", -14, 0)
        row:SetText(alt.name .. " - " .. alt.realm .. ": " .. IBTools:FormatRawCurrencyColored(alt.gold))
    end

    -- M1 fix: Overflow indicator when more alts than can fit
    local bottomY = ALT_LIST_TOP - visibleAlts * ALT_ROW_HEIGHT
    if hasOverflow then
        if not self.overflowLabel then
            self.overflowLabel = self.goldWindow:CreateFontString(nil, "OVERLAY", "GameFontNormal")
            self.overflowLabel:SetJustifyH("LEFT")
            self.overflowLabel:SetTextColor(0.6, 0.6, 0.6)
        end
        self.overflowLabel:ClearAllPoints()
        self.overflowLabel:SetPoint("TOPLEFT", self.goldWindow, "TOPLEFT", 14, bottomY)
        self.overflowLabel:SetText("...and " .. (numAlts - dynamicMax) .. " more")
        self.overflowLabel:Show()
        bottomY = bottomY - 16
    end

    -- Task 3.4: Total separator and total row at bottom
    local totalSep = self:GetOrCreateSeparator("altTotalSeparator")
    totalSep:ClearAllPoints()
    totalSep:SetPoint("TOPLEFT", self.goldWindow, "TOPLEFT", 10, bottomY - 2)
    totalSep:SetPoint("TOPRIGHT", self.goldWindow, "TOPRIGHT", -10, bottomY - 2)

    if not self.totalLabel then
        self.totalLabel = self.goldWindow:CreateFontString(nil, "OVERLAY", "GameFontNormal")
        self.totalLabel:SetJustifyH("LEFT")
    end
    self.totalLabel:ClearAllPoints()
    self.totalLabel:SetPoint("TOPLEFT", self.goldWindow, "TOPLEFT", 14, bottomY - 6)
    self.totalLabel:SetPoint("RIGHT", self.goldWindow, "RIGHT", -14, 0)
    self.totalLabel:SetText("|cffffffffTotal: " .. IBTools:FormatRawCurrencyColored(totalGold) .. "|r")
    self.totalLabel:Show()
end

function Module:HideAltDisplay()
    -- Hide pooled alt row labels (but keep references for reuse)
    for i = 1, (self.altPoolUsed or 0) do
        if self.altRowPool[i] then
            self.altRowPool[i]:Hide()
        end
    end
    self.altPoolUsed = 0

    -- Hide separators (keep references for reuse)
    if self.altSeparator then
        self.altSeparator:Hide()
    end
    if self.altTotalSeparator then
        self.altTotalSeparator:Hide()
    end

    -- Hide total and overflow labels (keep references for reuse)
    if self.totalLabel then
        self.totalLabel:Hide()
    end
    if self.overflowLabel then
        self.overflowLabel:Hide()
    end
end
