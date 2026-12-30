-- IBQuickImport - Quick Import Bar
-- Small floating EditBox that stays on screen. User pastes text,
-- module says what it is and gives it to the import of IBMacros
-- (ProcessImport), as if it were pasted in /ib import.
local IBTools = LibStub("AceAddon-3.0"):GetAddon("InfinityBoostTools")
local Module = IBTools:NewModule("IBQuickImport", "AceEvent-3.0")

------------------------------------------------------------------------
-- Import Pattern Detection
------------------------------------------------------------------------

--- How the code of a text is called, or nil. The table of IBMacros says it for /ib import too.
local function DetectImportType(text)
    local _, _, _, code = IBTools:GetModule("IBMacros"):WhichCode(text or "")
    return code and code.label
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
    local UI = IBTools.UI

    local window = UI:Window(UIParent, 350, 80, "|cff00d4ffIB|r Quick Import")
    IBTools:RegisterWindow(window, "quickimport")
    window:SetClampedToScreen(true)

    _G["IBQuickImportWindow"] = window
    tinsert(UISpecialFrames, "IBQuickImportWindow")

    -- EditBox for pasting
    local importBox = UI:EditBox(window, 320, 28, "")
    importBox:SetPoint("TOPLEFT", window, "TOPLEFT", 15, -30)
    importBox:SetMaxLetters(50100)  -- what IBMacros reads, with its prefix: a raid run is longer than 4,096

    -- Status label below the edit box
    local statusLabel = UI:Label(window, "|cff888888Paste an import string...|r", 10, nil, 320, 14)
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
    local macrosMod = IBTools:GetModule("IBMacros")
    macrosMod:ShowImportDialog("Quick Import")
    macrosMod.importMlBox.editBox:SetText(text)
    macrosMod:ProcessImport()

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
