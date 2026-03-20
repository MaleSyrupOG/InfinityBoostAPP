-- IBQuickImport - Quick Import Bar
-- Small floating EditBox that stays on screen. User pastes text,
-- module detects [IB...:1] import patterns and auto-routes to the
-- correct import handler (IBMacros ProcessImport).
local IBTools = LibStub("AceAddon-3.0"):GetAddon("InfinityBoostTools")
local Module = IBTools:NewModule("IBQuickImport", "AceEvent-3.0")

------------------------------------------------------------------------
-- Import Pattern Detection
------------------------------------------------------------------------

-- Known import prefixes from IBMacros (single, profile, order, payout, etc.)
local IMPORT_PATTERNS = {
    { pattern = "%[IBLive:1%]",     label = "Live Orders" },
    { pattern = "%[IBMacro:1%]",    label = "Macro" },
    { pattern = "%[IBProfile:1%]",  label = "Macro Profile" },
    { pattern = "%[IBOrder:1%]",    label = "Order" },
    { pattern = "%[IBPayout:1%]",   label = "Payout" },
    { pattern = "%[IBRoster:1%]",   label = "Roster" },
    { pattern = "%[IBPriceList:1%]", label = "Price List" },
}

local function DetectImportType(text)
    if not text or text == "" then return nil end
    for _, entry in ipairs(IMPORT_PATTERNS) do
        if text:find(entry.pattern) then
            return entry.label
        end
    end
    return nil
end

------------------------------------------------------------------------
-- Module Lifecycle
------------------------------------------------------------------------

function Module:OnInitialize()
end

function Module:OnEnable()
    self.quickImportWindow = nil
    local cs = IBTools.colorString
    print(cs .. " [Quick Import] loaded.")
end

function Module:OnDisable()
end

function Module:Toggle()
    if self.quickImportWindow and self.quickImportWindow:IsShown() then
        self.quickImportWindow:Hide()
        return
    end

    if not self.quickImportWindow then
        self:DrawQuickImportBar()
    end

    self.quickImportWindow:Show()
    if self.importBox then
        self.importBox:SetText("")
        self.importBox:SetFocus()
    end
end

------------------------------------------------------------------------
-- UI: Quick Import Bar
------------------------------------------------------------------------

function Module:DrawQuickImportBar()
    local StdUi = LibStub("StdUi")

    local window = StdUi:Window(UIParent, 350, 80, "|cff00d4ffIB|r Quick Import")
    window:SetFrameLevel(IBTools:GetNextFrameLevel())
    window:SetClampedToScreen(true)
    window:SetFrameStrata("HIGH")

    _G["IBQuickImportWindow"] = window
    tinsert(UISpecialFrames, "IBQuickImportWindow")

    local pos = IBTools.db.char.windowPositions.quickimport
    if pos and pos[1] then
        window:ClearAllPoints()
        window:SetPoint(pos[1], UIParent, pos[2], pos[3], pos[4])
    else
        window:SetPoint("TOP", UIParent, "TOP", 0, -100)
    end
    window:HookScript("OnDragStop", function(frame)
        local point, _, relativePoint, xOfs, yOfs = frame:GetPoint()
        IBTools.db.char.windowPositions.quickimport = { point, relativePoint, xOfs, yOfs }
    end)

    -- EditBox for pasting
    local importBox = StdUi:EditBox(window, 320, 28, "")
    importBox:SetPoint("TOPLEFT", window, "TOPLEFT", 15, -30)
    importBox:SetMaxLetters(4096)

    -- Status label below the edit box
    local statusLabel = StdUi:Label(window, "|cff888888Paste an import string...|r", 10, nil, 320, 14)
    statusLabel:SetPoint("TOPLEFT", importBox, "BOTTOMLEFT", 0, -3)
    self.statusLabel = statusLabel

    -- On text change: detect pattern
    importBox:SetScript("OnTextChanged", function(box, userInput)
        if not userInput then return end
        local text = box:GetText() or ""
        if text == "" then
            statusLabel:SetText("|cff888888Paste an import string...|r")
            return
        end

        local importType = DetectImportType(text)
        if importType then
            statusLabel:SetText("|cff00ff00Detected: " .. importType .. " — Press Enter to import|r")
        else
            statusLabel:SetText("|cffff4444No recognized import pattern found|r")
        end
    end)

    -- On Enter: process import
    importBox:SetScript("OnEnterPressed", function(box)
        local text = box:GetText() or ""
        if text == "" then return end

        local importType = DetectImportType(text)
        if not importType then
            statusLabel:SetText("|cffff4444No recognized import pattern|r")
            return
        end

        Module:ConfirmImport(text, importType)
    end)

    -- On Escape: close
    importBox:SetScript("OnEscapePressed", function(box)
        box:ClearFocus()
        window:Hide()
    end)

    self.importBox = importBox
    self.quickImportWindow = window
    window:Hide()
end

------------------------------------------------------------------------
-- Confirmation and Routing
------------------------------------------------------------------------

function Module:ConfirmImport(text, importType)
    StaticPopupDialogs["IB_QUICKIMPORT_CONFIRM"] = {
        text = "Import detected: |cff00d4ff" .. importType .. "|r\n\nProceed with import?",
        button1 = "Import",
        button2 = "Cancel",
        OnAccept = function()
            Module:ExecuteImport(text)
        end,
        timeout = 0,
        whileDead = true,
        hideOnEscape = true,
    }
    StaticPopup_Show("IB_QUICKIMPORT_CONFIRM")
end

function Module:ExecuteImport(text)
    -- Route [IBLive:1] data directly to IBLiveOrders
    if text:find("%[IBLive:1%]") then
        local liveModule = IBTools:GetModule("IBLiveOrders", true)
        if liveModule and liveModule.HandleLiveUpdate then
            local payload = text:gsub("%[IBLive:1%]", "")
            liveModule:HandleLiveUpdate(payload)
            local cs = IBTools.colorString
            print(cs .. " [Quick Import] Live order data imported.")
        else
            local cs = IBTools.colorString
            print(cs .. " [Quick Import] IBLiveOrders module not available.")
        end
    else
        -- Route all other patterns through IBMacros import pipeline
        local macrosMod = IBTools:GetModule("IBMacros", true)
        if not macrosMod then
            local cs = IBTools.colorString
            print(cs .. " [Quick Import] IBMacros module not available.")
            return
        end

        if macrosMod.ShowImportDialog then
            macrosMod:ShowImportDialog("Quick Import")
            if macrosMod.importMlBox and macrosMod.importMlBox.editBox then
                macrosMod.importMlBox.editBox:SetText(text)
            end
            if macrosMod.ProcessImport then
                macrosMod:ProcessImport()
            end
        end
    end

    -- Clear the quick import bar
    if self.importBox then
        self.importBox:SetText("")
    end
    if self.statusLabel then
        self.statusLabel:SetText("|cff00ff00Import sent to handler.|r")
    end

    -- Hide after short delay
    C_Timer.After(1.5, function()
        if Module.quickImportWindow and Module.quickImportWindow:IsShown() then
            Module.quickImportWindow:Hide()
        end
    end)
end
