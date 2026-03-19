-- IBMacroStats - Macro Performance Tracking
-- Hooks into IBMacros after macro send, tracks keywords from sent macros,
-- listens for incoming whispers within a 5-minute window, and matches
-- whisper content against tracked keywords to measure response rates.
local IBTools = LibStub("AceAddon-3.0"):GetAddon("InfinityBoostTools")
local Module = IBTools:NewModule("IBMacroStats", "AceEvent-3.0", "AceTimer-3.0")

------------------------------------------------------------------------
-- Constants
------------------------------------------------------------------------

local RESPONSE_WINDOW_SECONDS = 300  -- 5 minutes
local KEYWORD_MIN_LENGTH = 4         -- ignore very short words

------------------------------------------------------------------------
-- Module Lifecycle
------------------------------------------------------------------------

function Module:OnInitialize()
end

function Module:OnEnable()
    -- Runtime tracking state
    self.activeTracks = {}  -- { macroId = { keywords = {}, sentAt = time(), responses = 0 } }
    self.statsWindow = nil

    -- Listen for incoming whispers
    self:RegisterEvent("CHAT_MSG_WHISPER", "OnWhisperReceived")

    -- Periodic cleanup of expired tracking windows
    self.cleanupTimer = self:ScheduleRepeatingTimer("CleanupExpiredTracks", 30)

    local cs = IBTools.colorString
    print(cs .. " [Macro Stats] loaded.")
end

function Module:OnDisable()
    self:UnregisterEvent("CHAT_MSG_WHISPER")
    if self.cleanupTimer then
        self:CancelTimer(self.cleanupTimer)
        self.cleanupTimer = nil
    end
end

function Module:Toggle()
    if self.statsWindow and self.statsWindow:IsShown() then
        self.statsWindow:Hide()
        return
    end

    if not self.statsWindow then
        self:DrawStatsWindow()
    end

    self:RefreshStatsDisplay()
    self.statsWindow:Show()
end

------------------------------------------------------------------------
-- Keyword Extraction
------------------------------------------------------------------------

--- Extract significant keywords from macro text (stripped of WoW formatting codes).
local function ExtractKeywords(macroText)
    if not macroText or macroText == "" then return {} end

    -- Strip color codes and other formatting
    local clean = macroText:gsub("|c%x%x%x%x%x%x%x%x", ""):gsub("|r", ""):gsub("|H.-|h", ""):gsub("|h", "")
    -- Strip Lua interpolation markers
    clean = clean:gsub("%.%.", " "):gsub('"', " "):gsub("'", " ")

    local keywords = {}
    local seen = {}

    for word in clean:gmatch("[%w']+") do
        local lower = word:lower()
        if #lower >= KEYWORD_MIN_LENGTH and not seen[lower] then
            -- Skip common stop words
            local stopWords = {
                ["your"] = true, ["with"] = true, ["from"] = true, ["this"] = true,
                ["that"] = true, ["have"] = true, ["will"] = true, ["been"] = true,
                ["they"] = true, ["their"] = true, ["what"] = true, ["when"] = true,
                ["where"] = true, ["which"] = true, ["about"] = true, ["would"] = true,
                ["there"] = true, ["could"] = true, ["other"] = true, ["into"] = true,
                ["than"] = true, ["then"] = true, ["them"] = true, ["each"] = true,
                ["make"] = true, ["like"] = true, ["just"] = true, ["over"] = true,
            }
            if not stopWords[lower] then
                seen[lower] = true
                keywords[#keywords + 1] = lower
            end
        end
    end

    return keywords
end

------------------------------------------------------------------------
-- Tracking API (called from IBMacros after send)
------------------------------------------------------------------------

--- Record a macro send event for performance tracking.
--- @param macroId string  The macro's unique ID
--- @param macroText string  The interpolated macro text that was sent
--- @param macroName string  Display name for the macro
function Module:RecordMacroSend(macroId, macroText, macroName)
    if not macroId or not macroText then return end

    local keywords = ExtractKeywords(macroText)
    if #keywords == 0 then return end

    self.activeTracks[macroId] = {
        keywords = keywords,
        sentAt = time(),
        responses = 0,
        name = macroName or macroId,
    }

    -- Update persisted performance data
    local perf = IBTools.db.char.macroPerformance
    if not perf[macroId] then
        perf[macroId] = {
            name = macroName or macroId,
            totalSends = 0,
            totalResponses = 0,
        }
    end
    perf[macroId].totalSends = perf[macroId].totalSends + 1
    perf[macroId].name = macroName or perf[macroId].name
end

------------------------------------------------------------------------
-- Whisper Matching
------------------------------------------------------------------------

function Module:OnWhisperReceived(_, message, sender)
    if not message or message == "" then return end

    local msgLower = message:lower()
    local now = time()

    for macroId, track in pairs(self.activeTracks) do
        -- Only match within the response window
        if (now - track.sentAt) <= RESPONSE_WINDOW_SECONDS then
            local matched = false
            for _, keyword in ipairs(track.keywords) do
                if msgLower:find(keyword, 1, true) then
                    matched = true
                    break
                end
            end

            if matched then
                track.responses = track.responses + 1

                -- Update persisted data
                local perf = IBTools.db.char.macroPerformance
                if perf[macroId] then
                    perf[macroId].totalResponses = perf[macroId].totalResponses + 1
                end

                -- Only count once per whisper per macro
                break
            end
        end
    end
end

------------------------------------------------------------------------
-- Cleanup Expired Tracks
------------------------------------------------------------------------

function Module:CleanupExpiredTracks()
    local now = time()
    for macroId, track in pairs(self.activeTracks) do
        if (now - track.sentAt) > RESPONSE_WINDOW_SECONDS then
            self.activeTracks[macroId] = nil
        end
    end
end

------------------------------------------------------------------------
-- UI: Stats Window
------------------------------------------------------------------------

function Module:DrawStatsWindow()
    local StdUi = LibStub("StdUi")
    local window = StdUi:Window(UIParent, 500, 400, "|cff00d4ffInfinityBoost|r Macro Performance")
    window:SetFrameLevel(IBTools:GetNextFrameLevel())
    window:SetClampedToScreen(true)

    _G["IBMacroStatsWindow"] = window
    tinsert(UISpecialFrames, "IBMacroStatsWindow")

    local pos = IBTools.db.char.windowPositions.macrostats
    if pos and pos[1] then
        window:ClearAllPoints()
        window:SetPoint(pos[1], UIParent, pos[2], pos[3], pos[4])
    else
        window:SetPoint("CENTER", UIParent, "CENTER", 0, 0)
    end
    window:HookScript("OnDragStop", function(frame)
        local point, _, relativePoint, xOfs, yOfs = frame:GetPoint()
        IBTools.db.char.windowPositions.macrostats = { point, relativePoint, xOfs, yOfs }
    end)

    -- Column headers
    local headerY = -35
    local colHeaders = {
        { label = "Macro",     x = 15 },
        { label = "Sends",     x = 220 },
        { label = "Responses", x = 290 },
        { label = "Rate",      x = 380 },
    }

    for _, col in ipairs(colHeaders) do
        local lbl = StdUi:Label(window, "|cffaaaaaa" .. col.label .. "|r", 10)
        lbl:SetPoint("TOPLEFT", window, "TOPLEFT", col.x, headerY)
    end

    -- Separator
    local sep = window:CreateTexture(nil, "ARTWORK")
    sep:SetColorTexture(0.3, 0.3, 0.3, 0.8)
    sep:SetHeight(1)
    sep:SetPoint("TOPLEFT", window, "TOPLEFT", 15, headerY - 14)
    sep:SetPoint("TOPRIGHT", window, "TOPRIGHT", -15, headerY - 14)

    -- Scroll container
    local scrollContainer = CreateFrame("ScrollFrame", "IBMacroStatsScroll", window, "UIPanelScrollFrameTemplate")
    scrollContainer:SetSize(470, 300)
    scrollContainer:SetPoint("TOPLEFT", window, "TOPLEFT", 15, headerY - 16)

    local scrollContent = CreateFrame("Frame", nil, scrollContainer)
    scrollContent:SetSize(470, 1)
    scrollContainer:SetScrollChild(scrollContent)

    self.scrollContent = scrollContent
    self.statRows = {}

    -- Refresh button
    local refreshBtn = StdUi:Button(window, 80, 25, "Refresh")
    refreshBtn:SetPoint("BOTTOMRIGHT", window, "BOTTOMRIGHT", -15, 10)
    refreshBtn:SetScript("OnClick", function() Module:RefreshStatsDisplay() end)

    -- Reset button
    local resetBtn = StdUi:Button(window, 80, 25, "Reset All")
    resetBtn:SetPoint("BOTTOMLEFT", window, "BOTTOMLEFT", 15, 10)
    resetBtn:SetScript("OnClick", function()
        StaticPopup_Show("IB_MACROSTATS_RESET")
    end)

    StaticPopupDialogs["IB_MACROSTATS_RESET"] = {
        text = "Reset all macro performance data? This cannot be undone.",
        button1 = "Reset",
        button2 = "Cancel",
        OnAccept = function()
            IBTools.db.char.macroPerformance = {}
            Module.activeTracks = {}
            Module:RefreshStatsDisplay()
        end,
        timeout = 0,
        whileDead = true,
        hideOnEscape = true,
    }

    self.statsWindow = window
    window:Hide()
end

------------------------------------------------------------------------
-- Refresh Stats Display
------------------------------------------------------------------------

function Module:RefreshStatsDisplay()
    if not self.scrollContent then return end

    -- Hide old rows
    for _, row in ipairs(self.statRows) do
        row:Hide()
    end

    local perf = IBTools.db.char.macroPerformance or {}
    local ROW_HEIGHT = 20
    local totalHeight = 0
    local rowIdx = 0

    -- Sort by total sends descending
    local sorted = {}
    for macroId, data in pairs(perf) do
        sorted[#sorted + 1] = {
            id = macroId,
            name = data.name or macroId,
            sends = data.totalSends or 0,
            responses = data.totalResponses or 0,
        }
    end
    table.sort(sorted, function(a, b) return a.sends > b.sends end)

    for _, entry in ipairs(sorted) do
        rowIdx = rowIdx + 1

        if not self.statRows[rowIdx] then
            local row = CreateFrame("Frame", nil, self.scrollContent)
            row:SetSize(470, ROW_HEIGHT)
            row.labels = {}
            self.statRows[rowIdx] = row
        end

        local row = self.statRows[rowIdx]
        row:ClearAllPoints()
        row:SetPoint("TOPLEFT", self.scrollContent, "TOPLEFT", 0, -totalHeight)

        local rate = entry.sends > 0 and (entry.responses / entry.sends * 100) or 0
        local rateColor = rate >= 5 and "|cff00ff00" or (rate >= 1 and "|cffffff00" or "|cffff4444")

        local colData = {
            { text = IBTools.Truncate(entry.name, 28), x = 0 },
            { text = tostring(entry.sends), x = 205 },
            { text = tostring(entry.responses), x = 275 },
            { text = rateColor .. string.format("%.1f%%", rate) .. "|r", x = 365 },
        }

        for j, col in ipairs(colData) do
            if not row.labels[j] then
                row.labels[j] = row:CreateFontString(nil, "OVERLAY", "GameFontNormal")
                row.labels[j]:SetJustifyH("LEFT")
            end
            row.labels[j]:ClearAllPoints()
            row.labels[j]:SetPoint("TOPLEFT", row, "TOPLEFT", col.x, -2)
            row.labels[j]:SetText(col.text)
            row.labels[j]:Show()
        end

        row:Show()
        totalHeight = totalHeight + ROW_HEIGHT
    end

    if rowIdx == 0 then
        -- Show placeholder text
        if not self._noDataLabel then
            self._noDataLabel = self.scrollContent:CreateFontString(nil, "OVERLAY", "GameFontNormal")
            self._noDataLabel:SetPoint("TOPLEFT", self.scrollContent, "TOPLEFT", 0, -20)
        end
        self._noDataLabel:SetText("|cff888888No macro performance data yet. Send macros to start tracking.|r")
        self._noDataLabel:Show()
    elseif self._noDataLabel then
        self._noDataLabel:Hide()
    end

    self.scrollContent:SetHeight(math.max(totalHeight, 1))
end
