-- IBScrollTableViewer - Shared scroll-table viewer factory
-- Provides reusable UI construction for log viewers (Mail Log, Trade Log, etc.)
-- Eliminates ~90% duplicated code between IBMailLog and IBTradeLog.
local IBTools = LibStub("AceAddon-3.0"):GetAddon("InfinityBoostTools")

------------------------------------------------------------------------
-- UTF-8-safe string truncation
------------------------------------------------------------------------

--- Truncate a string to maxLen characters, respecting UTF-8 byte boundaries.
--- @param str string
--- @param maxLen number
--- @return string
function IBTools.Truncate(str, maxLen)
    if #str <= maxLen then return str end
    local cutoff = maxLen - 2
    -- Walk back to a valid UTF-8 lead byte (avoid splitting multi-byte chars)
    while cutoff > 0 and str:byte(cutoff) >= 128 and str:byte(cutoff) < 192 do
        cutoff = cutoff - 1
    end
    return str:sub(1, cutoff) .. ".."
end

------------------------------------------------------------------------
-- Shared log-data iteration and merge
------------------------------------------------------------------------

--- Iterates log entries for a module, handling single-char and all-chars merge.
--- @param module table  The Ace module (must have .showAllCharacters, .searchBox)
--- @param config table  { dbLogKey = "mailLog", processEntry = function(entry, charPrefix, searchText) }
--- @return table  Array of row data sorted by _timestamp descending
function IBTools:BuildLogData(module, config)
    local searchText = (module.searchBox and module.searchBox:GetText() or ""):lower()
    local data = {}

    if module.showAllCharacters then
        for profileKey, charData in pairs(IBTools.db.sv.char or {}) do
            local charLog = charData[config.dbLogKey]
            if charLog then
                local charName = profileKey:match("^(.-)%s*%-") or profileKey
                local prefix = "[" .. charName .. "]"
                for i = 1, #charLog do
                    local row = config.processEntry(charLog[i], prefix, searchText)
                    if row then
                        data[#data + 1] = row
                    end
                end
            end
        end
    else
        local log = IBTools.db.char[config.dbLogKey] or {}
        for i = 1, #log do
            local row = config.processEntry(log[i], nil, searchText)
            if row then
                data[#data + 1] = row
            end
        end
    end

    -- Default sort: timestamp descending (newest first)
    table.sort(data, function(a, b)
        return (a._timestamp or 0) > (b._timestamp or 0)
    end)

    return data
end

------------------------------------------------------------------------
-- Resizable window helper
------------------------------------------------------------------------

--- Scales ScrollTable columns to fill available width.
--- Only the widest column absorbs extra space; other columns stay at original widths.
--- @param scrollTable table  StdUi ScrollTable
--- @param availableWidth number  Pixel width available for columns
function IBTools:ScaleScrollTableColumns(scrollTable, availableWidth)
    if not scrollTable or not scrollTable.columns then return end
    -- Save original widths on first call
    if not scrollTable._origColWidths then
        scrollTable._origColWidths = {}
        scrollTable._origTotalWidth = 0
        scrollTable._origWidestIdx = 1
        local maxW = 0
        for i, col in ipairs(scrollTable.columns) do
            scrollTable._origColWidths[i] = col.width
            scrollTable._origTotalWidth = scrollTable._origTotalWidth + col.width
            if col.width > maxW then
                maxW = col.width
                scrollTable._origWidestIdx = i
            end
        end
    end
    if scrollTable._origTotalWidth == 0 then return end
    local usable = availableWidth - 33
    if usable <= 0 then return end
    local extra = usable - scrollTable._origTotalWidth
    for i, col in ipairs(scrollTable.columns) do
        if i == scrollTable._origWidestIdx then
            col:SetWidth(math.max(scrollTable._origColWidths[i], scrollTable._origColWidths[i] + extra))
        else
            col:SetWidth(scrollTable._origColWidths[i])
        end
    end
end

--- Makes a window resizable with a bottom-right drag handle and size persistence.
--- @param window Frame  The StdUi window frame
--- @param opts table  { positionKey, minW, minH, maxW, maxH, onResize }
function IBTools:MakeWindowResizable(window, opts)
    -- StdUi Window objects expose MakeResizable; bail if missing
    if not window.MakeResizable then return end

    local ok, err = pcall(function()
        window:MakeResizable("BOTTOMRIGHT")
    end)
    if not ok then
        print("|cffff0000[IBTools] MakeResizable failed: " .. tostring(err) .. "|r")
        return
    end

    -- SetResizeBounds (WoW 10.0+); fall back to deprecated API if unavailable
    if window.SetResizeBounds then
        window:SetResizeBounds(opts.minW, opts.minH, opts.maxW, opts.maxH)
    elseif window.SetMinResize then
        window:SetMinResize(opts.minW, opts.minH)
        window:SetMaxResize(opts.maxW, opts.maxH)
    end

    -- Clamp current size to min bounds (fixes previously saved undersized dimensions)
    local curW, curH = window:GetWidth(), window:GetHeight()
    if curW < opts.minW or curH < opts.minH then
        window:SetSize(math.max(curW, opts.minW), math.max(curH, opts.minH))
    end

    window:HookScript("OnSizeChanged", function(frame, width, height)
        -- Visual update fires immediately for responsive feel
        if opts.onResize then opts.onResize(frame, width, height) end
        -- DB save is debounced to avoid spamming during drag
        if frame._resizeTimer then frame._resizeTimer:Cancel() end
        frame._resizeTimer = C_Timer.NewTimer(0.2, function()
            frame._resizeTimer = nil
            if not frame._skipSizeSave then
                local pos = IBTools.db.char.windowPositions[opts.positionKey]
                if pos then
                    pos[5] = math.floor(frame:GetWidth())
                    pos[6] = math.floor(frame:GetHeight())
                end
            end
        end)
    end)
end

------------------------------------------------------------------------
-- Scroll-table viewer factory
------------------------------------------------------------------------

--- Creates a complete scroll-table log viewer window for a module.
--- @param module table  The Ace module to attach widgets to
--- @param config table  Configuration:
---   title            string   Appended to "|cff00d4ffInfinityBoost|r " for window title
---   globalName       string   _G key and UISpecialFrames entry
---   positionKey      string   IBTools.db.char.windowPositions sub-key
---   columns          table    StdUi ScrollTable column definitions
---   tooltipBuilder   function(rowData)  Populates GameTooltip lines (called after ClearLines)
---   clearDialogKey      string  StaticPopupDialogs key for "Clear Log"
---   clearAllDialogKey   string  StaticPopupDialogs key for "Clear All"
function IBTools:CreateScrollTableViewer(module, config)
    local StdUi = LibStub("StdUi")

    -- Window (700x450)
    local window = StdUi:Window(UIParent, 700, 450, "|cff00d4ffInfinityBoost|r " .. config.title)
    window:SetFrameLevel(IBTools:GetNextFrameLevel())
    window:SetClampedToScreen(true)
    _G[config.globalName] = window
    tinsert(UISpecialFrames, config.globalName)

    -- Position persistence (6-element format: point, relativePoint, xOfs, yOfs, width, height)
    -- Handles legacy 5-element format: {point, "UIParent", relativePoint, xOfs, yOfs}
    local pos = IBTools.db.char.windowPositions[config.positionKey]
    if pos and #pos == 5 then
        pos = { pos[1], pos[3], pos[4], pos[5], nil, nil }
        IBTools.db.char.windowPositions[config.positionKey] = pos
    end
    if pos and pos[1] then
        window:ClearAllPoints()
        window:SetPoint(pos[1], UIParent, pos[2], pos[3], pos[4])
        if pos[5] and pos[6] then
            window:SetSize(pos[5], pos[6])
        end
    else
        window:SetPoint("CENTER", UIParent, "CENTER", 0, 0)
    end

    window:HookScript("OnDragStop", function(frame)
        local point, _, relativePoint, xOfs, yOfs = frame:GetPoint()
        local p = IBTools.db.char.windowPositions[config.positionKey]
        local w = p and p[5] or nil
        local h = p and p[6] or nil
        IBTools.db.char.windowPositions[config.positionKey] = { point, relativePoint, xOfs, yOfs, w, h }
    end)

    -- Resizable window with ScrollTable row recalculation
    IBTools:MakeWindowResizable(window, {
        positionKey = config.positionKey,
        minW = 700, minH = 300, maxW = 1100, maxH = 700,
        onResize = function(frame, w, h)
            if module.logScrollTable then
                local TOP_OFFSET = 91
                local BOTTOM_MARGIN = 40
                local newRows = math.max(5, math.floor((h - TOP_OFFSET - BOTTOM_MARGIN) / 20))
                if newRows ~= module.logScrollTable.numberOfRows then
                    module.logScrollTable:SetDisplayRows(newRows, 20)
                end
                IBTools:ScaleScrollTableColumns(module.logScrollTable, w - 20)
            end
        end,
    })

    -- Fire initial resize if size was restored from saved data
    if pos and pos[5] and pos[6] then
        C_Timer.After(0, function()
            if module.logScrollTable then
                local TOP_OFFSET = 91
                local BOTTOM_MARGIN = 40
                local newRows = math.max(5, math.floor((pos[6] - TOP_OFFSET - BOTTOM_MARGIN) / 20))
                module.logScrollTable:SetDisplayRows(newRows, 20)
                IBTools:ScaleScrollTableColumns(module.logScrollTable, pos[5] - 20)
            end
        end)
    end

    module.logWindow = window
    module.showAllCharacters = false

    local yOffset = -35

    -- Search bar (300px, 24h, 300ms debounce)
    local searchBox = StdUi:EditBox(window, 300, 24, "")
    searchBox:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)

    local searchPlaceholder = StdUi:Label(searchBox, "Search...", nil, nil, 280, 14)
    searchPlaceholder:SetPoint("LEFT", searchBox, "LEFT", 6, 0)
    searchPlaceholder:SetTextColor(0.5, 0.5, 0.5, 0.7)
    module.searchPlaceholder = searchPlaceholder

    searchBox:HookScript("OnTextChanged", function(_, userInput)
        local text = searchBox:GetText() or ""
        if text == "" then
            searchPlaceholder:Show()
        else
            searchPlaceholder:Hide()
        end
        if not userInput then return end
        if module.searchTimer then
            module.searchTimer:Cancel()
            module.searchTimer = nil
        end
        module.searchTimer = C_Timer.NewTimer(0.3, function()
            module.searchTimer = nil
            module:RefreshLogTable()
        end)
    end)
    module.searchBox = searchBox

    -- "All Characters" checkbox
    local allCharsCheck = StdUi:Checkbox(window, "All Characters")
    allCharsCheck:SetPoint("LEFT", searchBox, "RIGHT", 15, 0)
    allCharsCheck:SetChecked(false)
    allCharsCheck:HookScript("OnClick", function()
        module.showAllCharacters = allCharsCheck:GetChecked()
        module:RefreshLogTable()
    end)
    module.allCharsCheck = allCharsCheck

    yOffset = yOffset - 56  -- 24px search bar + 20px ScrollTable header + 12px padding

    -- ScrollTable (14 rows, 20px row height)
    local scrollTable = StdUi:ScrollTable(window, config.columns, 14, 20)
    scrollTable:SetPoint("TOPLEFT", window, "TOPLEFT", 10, yOffset)
    scrollTable:SetPoint("TOPRIGHT", window, "TOPRIGHT", -10, yOffset)
    module.logScrollTable = scrollTable

    -- Row tooltip via RegisterEvents
    local events = {
        OnEnter = function(st, cellFrame, rowFrame, rowData, columnData, rowIndex)
            st:SetHighLightColor(rowFrame, st.stdUi.config.highlight.color)
            GameTooltip:SetOwner(rowFrame, "ANCHOR_CURSOR")
            GameTooltip:ClearLines()
            config.tooltipBuilder(rowData)
            GameTooltip:Show()
            return true
        end,
        OnLeave = function(st, cellFrame, rowFrame, rowData, columnData, rowIndex)
            if rowIndex ~= st.selected or not st.selectionEnabled then
                st:SetHighLightColor(rowFrame, nil)
            end
            GameTooltip:Hide()
            return true
        end,
    }

    -- Optional OnClick (mail log uses row selection; trade log does not)
    if config.onRowClick then
        events.OnClick = config.onRowClick
    end

    scrollTable:RegisterEvents(events, nil, true)

    -- Summary label (bottom-left)
    local summaryLabel = StdUi:Label(window, "", nil, nil, 450, 14)
    summaryLabel:SetPoint("BOTTOMLEFT", window, "BOTTOMLEFT", 15, 12)
    module.summaryLabel = summaryLabel

    -- Clear buttons (bottom-right)
    local btnHeight = 25
    local clearAllBtn = StdUi:Button(window, 80, btnHeight, "Clear All")
    clearAllBtn:SetPoint("BOTTOMRIGHT", window, "BOTTOMRIGHT", -15, 8)
    clearAllBtn:SetScript("OnClick", function()
        StaticPopup_Show(config.clearAllDialogKey)
    end)

    local clearBtn = StdUi:Button(window, 100, btnHeight, "Clear Log")
    clearBtn:SetPoint("RIGHT", clearAllBtn, "LEFT", -6, 0)
    clearBtn:SetScript("OnClick", function()
        StaticPopup_Show(config.clearDialogKey)
    end)

    window:Hide()
end
