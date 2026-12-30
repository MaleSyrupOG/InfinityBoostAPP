-- IBUI - The windows of the addon and what is inside them, made with what the game gives: CreateFrame and BackdropTemplate.
-- Each module asks for IBTools.UI. Everything is a frame of the game, with its own methods, and this besides:
--
--   Window(parent, width, height, title)          It is dragged from anywhere on the screen, never out of it, and has an X.
--                                                 window.titlePanel.label is its title. window:MakeResizable(corner) puts a handle there,
--                                                 and gives it. The one that is touched, or that says window:Show(), is over the others
--   Frame(parent, width, height)                  Nothing to see
--   Label(parent, text, size, font, width, height)  White. Without a size it keeps the font of the game, which has every alphabet
--   Button(parent, width, height, text)           Enable and Disable change how it looks
--   EditBox(parent, width, height, text)          Escape leaves it. While somebody writes there is a button, which Enter presses too
--   MultiLineBox(parent, width, height, text)     box.editBox is where somebody writes. box:SetText(text) and box:GetValue()
--   Checkbox(parent, text, width, height)         check.OnValueChanged(check, yes) when somebody presses it
--   Dropdown(parent, width, height, options)      options: { { text = , value = } }. SetValue, GetValue and
--                                                 dropdown.OnValueChanged(dropdown, value) each time it is given one
--   Slider(parent, width, height, value, vertical, least, most)
--   ScrollFrame(parent, width, height)            What goes inside is a child of panel.scrollChild
--   ScrollTable(parent, columns, rows, rowHeight) At its function
--   ApplyBackdrop(frame)                          The background of a button. The frame needs BackdropTemplate
--   FrameTooltip(frame, text, _, corner)          Shown next to that corner of the frame while the mouse is on it
--   Confirm(title, text, buttons)                 buttons: { ok = { text = , onClick = function(button) }, cancel = ... }. It gives the
--                                                 window back, with window.buttons.ok. A button has button.window, to close it

local IBTools = LibStub("AceAddon-3.0"):GetAddon("InfinityBoostTools")
local UI = {}
IBTools.UI = UI

local FLAT = "Interface\\Buttons\\WHITE8X8"
local BACKDROP = { bgFile = FLAT, edgeFile = FLAT, edgeSize = 1 }
local DARK = { r = 0.0588, g = 0.0588, b = 0, a = 0.95 } -- windows, lists and what scrolls. With less, the window below is read too
local RAISED = { r = 0.2, g = 0.2, b = 0.2, a = 1 } -- what is pressed or written in
local OFF = { r = 0.15, g = 0.15, b = 0.15, a = 1 }
local BLACK, GOLD = { r = 0, g = 0, b = 0, a = 1 }, { r = 1, g = 0.9, b = 0, a = 1 }
local BAR = 16 -- the width of a scroll bar

-- Whoever has ElvUI sees its background, also here, and as opaque as ours at least
local fade = ElvUI and ElvUI[1] and ElvUI[1].media and ElvUI[1].media.backdropfadecolor
if fade then DARK = { r = fade[1], g = fade[2], b = fade[3], a = math.max(fade[4] or 1, DARK.a) } end

UI.HIGHLIGHT = { r = 1, g = 0.9, b = 0, a = 0.4 } -- the row, the option or the header under the mouse

local function Colour(c) return c.r, c.g, c.b, c.a or 1 end

local function Paint(frame, colour, border)
    frame:SetBackdrop(BACKDROP)
    frame:SetBackdropColor(Colour(colour))
    frame:SetBackdropBorderColor(Colour(border or BLACK))
end

local function Panel(kind, parent, width, height, colour)
    local panel = CreateFrame(kind, nil, parent, "BackdropTemplate")
    panel:SetSize(width or 0, height or 0)
    Paint(panel, colour)
    return panel
end

--- The border of `panel` is gold while the mouse is on `frame`, if it can be used.
local function Glows(frame, panel)
    local function Border(colour)
        return function()
            if not frame.IsEnabled or frame:IsEnabled() then panel:SetBackdropBorderColor(Colour(colour)) end
        end
    end
    frame:HookScript("OnEnter", Border(GOLD))
    frame:HookScript("OnLeave", Border(BLACK))
end

function UI:ApplyBackdrop(frame)
    Paint(frame, RAISED)
end

function UI:Frame(parent, width, height)
    local frame = CreateFrame("Frame", nil, parent)
    frame:SetSize(width or 0, height or 0)
    return frame
end

function UI:Label(parent, text, size, font, width, height)
    local label = parent:CreateFontString(nil, "OVERLAY", font or "GameFontNormal")
    if size then
        local file, _, flags = label:GetFont()
        label:SetFont(file, size, flags)
    end
    label:SetTextColor(1, 1, 1, 1)
    label:SetJustifyH("LEFT")
    label:SetJustifyV("MIDDLE")
    label:SetSize(width or 0, height or 0)
    label:SetText(text or "")
    return label
end

------------------------------------------------------------------------
-- Buttons
------------------------------------------------------------------------

function UI:Button(parent, width, height, text)
    local button = Panel("Button", parent, width, height, RAISED)
    local label = self:Label(button, text)
    label:SetPoint("TOPLEFT", 2, -2)
    label:SetPoint("BOTTOMRIGHT", -2, 2)
    label:SetJustifyH("CENTER")
    label:SetWordWrap(false)
    button:SetFontString(label)
    Glows(button, button)
    button:SetScript("OnEnable", function()
        Paint(button, RAISED)
        label:SetTextColor(1, 1, 1, 1)
    end)
    button:SetScript("OnDisable", function()
        Paint(button, OFF, { r = 0.4, g = 0.4, b = 0.4 })
        label:SetTextColor(0.55, 0.55, 0.55, 1)
    end)
    return button
end

function UI:Checkbox(parent, text, width, height)
    local check = CreateFrame("CheckButton", nil, parent)
    -- The box is of the button itself: the game would draw its tick below another frame
    local border, inside = check:CreateTexture(nil, "BACKGROUND"), check:CreateTexture(nil, "BORDER")
    border:SetColorTexture(Colour(BLACK))
    border:SetSize(16, 16)
    border:SetPoint("LEFT")
    inside:SetColorTexture(Colour(RAISED))
    inside:SetPoint("TOPLEFT", border, "TOPLEFT", 1, -1)
    inside:SetPoint("BOTTOMRIGHT", border, "BOTTOMRIGHT", -1, 1)
    check:SetCheckedTexture("Interface\\Buttons\\UI-CheckBox-Check")
    check:GetCheckedTexture():ClearAllPoints()
    check:GetCheckedTexture():SetAllPoints(border)

    local label = self:Label(check, text)
    label:SetPoint("LEFT", border, "RIGHT", 5, 0)
    check:SetSize(width or label:GetStringWidth() + 31, height or 20)

    check:SetScript("OnEnter", function() border:SetColorTexture(Colour(GOLD)) end)
    check:SetScript("OnLeave", function() border:SetColorTexture(Colour(BLACK)) end)
    check:SetScript("OnClick", function()
        if check.OnValueChanged then check:OnValueChanged(check:GetChecked()) end
    end)
    return check
end

local openList -- one at a time: over another one, a press could choose something of the wrong one

function UI:Dropdown(parent, width, height, options)
    local OPTION = 20
    local dropdown = self:Button(parent, width, height, "")
    dropdown:GetFontString():SetJustifyH("LEFT")
    dropdown:GetFontString():SetPoint("BOTTOMRIGHT", -18, 2)
    local arrow = dropdown:CreateTexture(nil, "ARTWORK")
    arrow:SetTexture("Interface\\Buttons\\SquareButtonTextures")
    arrow:SetTexCoord(0.453125, 0.640625, 0.203125, 0.015625) -- the one that looks down
    arrow:SetSize(15, 15)
    arrow:SetPoint("RIGHT", -2, 0)

    local list = Panel("Frame", dropdown, width, #options * OPTION + 4, DARK)
    list:SetPoint("TOPLEFT", dropdown, "BOTTOMLEFT", 0, 1)
    list:SetFrameLevel(dropdown:GetFrameLevel() + 10) -- over the rest of its window, and with it below another one
    list:EnableMouse(true)
    list:Hide()
    list:SetScript("OnHide", function() list:Hide() end) -- its window closed: it is not open when that one comes back

    for i, option in ipairs(options) do
        local line = CreateFrame("Button", nil, list)
        line:SetSize(width - 4, OPTION)
        line:SetPoint("TOPLEFT", 2, -2 - (i - 1) * OPTION)
        line:SetHighlightTexture(FLAT)
        line:GetHighlightTexture():SetVertexColor(Colour(UI.HIGHLIGHT))
        self:Label(line, option.text):SetPoint("LEFT", 2, 0)
        line:SetScript("OnClick", function()
            list:Hide()
            dropdown:SetValue(option.value)
        end)
    end
    dropdown:SetScript("OnClick", function()
        if openList and openList ~= list then openList:Hide() end
        openList = list
        list:SetShown(not list:IsShown())
    end)

    function dropdown:GetValue() return self.value end
    function dropdown:SetValue(value)
        self.value = value
        self:SetText("")
        for _, option in ipairs(options) do
            if option.value == value then self:SetText(option.text) end
        end
        if self.OnValueChanged then self:OnValueChanged(value) end
    end
    return dropdown
end

------------------------------------------------------------------------
-- What slides
------------------------------------------------------------------------

local function Thumb(slider, width, height)
    local thumb = slider:CreateTexture(nil, "ARTWORK")
    thumb:SetColorTexture(Colour(OFF))
    thumb:SetSize(width, height)
    slider:SetThumbTexture(thumb)
    Panel("Frame", slider, 0, 0, RAISED):SetAllPoints(thumb) -- a texture has no border
    return thumb
end

function UI:Slider(parent, width, height, value, vertical, least, most)
    local slider = Panel("Slider", parent, width, height, DARK)
    slider:EnableMouse(true)
    slider:SetOrientation(vertical and "VERTICAL" or "HORIZONTAL")
    Thumb(slider, vertical and width or 20, vertical and 20 or height)
    slider:SetMinMaxValues(least or 0, most or 100)
    slider:SetValue(value or least or 0)
    return slider
end

--- The bar on the right of a panel. `onMove(value)`: somebody dragged it, pressed one of its buttons or turned the wheel over the panel,
--- which move it by bar.step, or by half of its height without one. bar:SetMost(most) says how far it goes.
local function ScrollBar(panel, onMove)
    local bar = UI:Slider(panel, BAR, 0, 0, true, 0, 0)
    bar:HookScript("OnSizeChanged", function(_, _, height) bar:GetThumbTexture():SetHeight(Clamp(height / 2, 4, 20)) end)
    bar:SetPoint("TOPRIGHT", -2, -1 - BAR)
    bar:SetPoint("BOTTOMRIGHT", -2, 1 + BAR)

    local function By(steps) bar:SetValue(bar:GetValue() + steps * (bar.step or bar:GetHeight() / 2)) end
    local function Arrow(corner, y, steps, top, bottom)
        local button = UI:Button(panel, BAR, BAR, "")
        button:SetPoint(corner, -2, y)
        local arrow = button:CreateTexture(nil, "ARTWORK")
        arrow:SetTexture("Interface\\Buttons\\Arrow-Up-Down")
        arrow:SetTexCoord(0, 1, top, bottom)
        arrow:SetSize(BAR, BAR / 2)
        arrow:SetPoint("CENTER")
        button:SetScript("OnClick", function() By(steps) end)
        button:Disable()
        return button
    end
    local up, down = Arrow("TOPRIGHT", -2, -1, 0.5, 1), Arrow("BOTTOMRIGHT", 2, 1, 1, 0.5)

    local function Look()
        local value, _, most = bar:GetValue(), bar:GetMinMaxValues()
        up:SetEnabled(value > 0)
        down:SetEnabled(value < most)
    end
    function bar:SetMost(most)
        self:SetMinMaxValues(0, most)
        self:SetValue(math.min(self:GetValue(), most))
        Look()
    end
    bar:SetScript("OnValueChanged", function(_, value)
        Look()
        onMove(value)
    end)
    panel:EnableMouseWheel(true)
    panel:SetScript("OnMouseWheel", function(_, turns) By(-turns) end)
    return bar
end

--- A frame of that kind that moves inside `panel`, as far as what it has, and what cuts it.
local function Scrolls(panel, kind)
    local area = CreateFrame("ScrollFrame", nil, panel)
    local child = CreateFrame(kind, nil, area)
    child:SetWidth(panel:GetWidth() - 4 - BAR)
    area:SetScrollChild(child)
    panel.scrollBar = ScrollBar(panel, function(value) area:SetVerticalScroll(value) end)
    area:SetScript("OnScrollRangeChanged", function(_, _, range) panel.scrollBar:SetMost(math.floor((range or 0) + 0.5)) end)
    area:SetScript("OnSizeChanged", function(_, width) child:SetWidth(width) end)
    area:SetPoint("TOPLEFT", 2, -2)
    area:SetPoint("BOTTOMRIGHT", -2 - BAR, 2)
    return child, area
end

function UI:ScrollFrame(parent, width, height)
    local panel = Panel("Frame", parent, width, height, DARK)
    panel.scrollChild = Scrolls(panel, "Frame")
    panel.scrollChild:SetHeight(1) -- the game looks for how far down the ones inside go
    return panel
end

------------------------------------------------------------------------
-- Where somebody writes
------------------------------------------------------------------------

local function Writes(box, text)
    box:SetFontObject("ChatFontNormal")
    box:SetTextInsets(3, 3, 3, 3)
    box:SetAutoFocus(false)
    box:SetScript("OnEscapePressed", function() box:ClearFocus() end)
    if text then box:SetText(text) end
end

function UI:EditBox(parent, width, height, text)
    local box = Panel("EditBox", parent, width, height, RAISED)
    Writes(box, text)
    Glows(box, box)
    local done = self:Button(box, 40, height - 4, OKAY)
    done:SetPoint("RIGHT", -2, 0)
    done:Hide()
    done:SetScript("OnClick", function() done:Hide() end)
    box:SetScript("OnEnterPressed", function() done:Hide() end)
    box:SetScript("OnTextChanged", function(_, byPerson) done:SetShown(byPerson) end)
    return box
end

function UI:MultiLineBox(parent, width, height, text)
    local panel = Panel("Frame", parent, width, height, RAISED)
    local box, area = Scrolls(panel, "EditBox")
    panel.editBox = box
    box:SetMultiLine(true)
    Writes(box, text)
    Glows(box, panel)
    Glows(area, panel)
    area:EnableMouse(true) -- below the last line there is no box
    area:SetScript("OnMouseDown", function() box:SetFocus() end)

    -- Whoever writes sees where they are, and a text that the addon puts is seen from its first line. The game says how far it scrolls after
    -- it moves the cursor to a new line, so it is looked at then too
    local top, bottom
    local function Follow()
        if not top or not box:HasFocus() then return end
        local at, height = area:GetVerticalScroll(), area:GetHeight()
        if top < at then panel.scrollBar:SetValue(top) elseif bottom > at + height then panel.scrollBar:SetValue(bottom - height) end
    end
    box:SetScript("OnCursorChanged", function(_, _, y, _, line)
        top, bottom = -y, line - y
        Follow()
    end)
    area:HookScript("OnScrollRangeChanged", Follow)
    box:SetScript("OnTextSet", function() if not box:HasFocus() then panel.scrollBar:SetValue(0) end end)

    function panel:SetText(what) box:SetText(what) end
    function panel:GetValue() return box:GetText() end
    return panel
end

------------------------------------------------------------------------
-- Windows
------------------------------------------------------------------------

local function MakeResizable(window, corner)
    local handle = CreateFrame("Button", nil, window)
    handle:SetSize(10, 10)
    handle:SetPoint(corner)
    handle:SetNormalTexture("Interface\\ChatFrame\\UI-ChatIM-SizeGrabber-Up")
    handle:SetHighlightTexture("Interface\\ChatFrame\\UI-ChatIM-SizeGrabber-Up")
    handle:SetPushedTexture("Interface\\ChatFrame\\UI-ChatIM-SizeGrabber-Down")
    handle:SetScript("OnMouseDown", function() window:StartSizing(corner) end)
    handle:SetScript("OnMouseUp", function() window:StopMovingOrSizing() end)
    window:SetResizable(true)
    return handle
end

function UI:Window(parent, width, height, title)
    local window = Panel("Frame", parent, width, height, DARK)
    window:SetMovable(true)
    window:SetToplevel(true) -- the game brings it over the others, with all that is inside, when somebody touches any part of it
    -- And whoever asks for it sees it. One that is open already, behind the others, tells no OnShow
    hooksecurefunc(window, "Show", function() window:Raise() end)
    window:SetClampedToScreen(true) -- also where it was left on a bigger screen
    window:EnableMouse(true)
    window:RegisterForDrag("LeftButton")
    window:SetScript("OnDragStart", function() window:StartMoving() end)
    window:SetScript("OnDragStop", function() window:StopMovingOrSizing() end) -- IBTools:RegisterWindow writes after it where it was left

    window.titlePanel = self:Frame(window, 0, 20)
    window.titlePanel:SetPoint("TOPLEFT", 30, -10)
    window.titlePanel:SetPoint("TOPRIGHT", -30, -10)
    local label = self:Label(window.titlePanel, title, 16, "GameFontNormalLarge")
    label:SetTextColor(1, 0.9, 0, 1)
    label:SetJustifyH("CENTER")
    label:SetAllPoints()
    window.titlePanel.label = label

    window.closeBtn = self:Button(window, 16, 16, "X")
    window.closeBtn:SetPoint("TOPRIGHT", -10, -10)
    window.closeBtn:SetScript("OnClick", function() window:Hide() end)

    window.MakeResizable = MakeResizable
    return window
end

function UI:FrameTooltip(frame, text, _, corner)
    local tip = Panel("Frame", frame, 0, 0, DARK)
    local label = self:Label(tip, text)
    label:SetTextColor(1, 0.82, 0, 1)
    label:SetPoint("CENTER")
    tip:SetSize(label:GetStringWidth() + 20, label:GetStringHeight() + 20)
    tip:SetPoint(corner == "TOPLEFT" and "BOTTOMRIGHT" or "TOPRIGHT", frame, corner)
    tip:SetFrameStrata("TOOLTIP")
    tip:SetClampedToScreen(true)
    tip:Hide()
    tip:SetScript("OnHide", function() tip:Hide() end)
    frame:EnableMouse(true)
    frame:HookScript("OnEnter", function() tip:Show() end)
    frame:HookScript("OnLeave", function() tip:Hide() end)
end

local questions, asked = {}, 0 -- by their title: the same question is not there twice

function UI:Confirm(title, text, buttons)
    local window = questions[title]
    if not window then
        window = self:Window(UIParent, 400, 100, title)
        window:SetFrameStrata("FULLSCREEN_DIALOG") -- over the window that asks
        window.messageLabel = self:Label(window, "", nil, nil, 380)
        window.messageLabel:SetPoint("TOP", 0, -35)
        window.messageLabel:SetJustifyH("CENTER")
        window.buttons = {}
        for _, name in ipairs({ "ok", "cancel" }) do
            local button = self:Button(window, 100, 20, "")
            button.window = window
            button:SetPoint(name == "ok" and "BOTTOMRIGHT" or "BOTTOMLEFT", window, "BOTTOM", name == "ok" and -3 or 2, 10)
            window.buttons[name] = button
        end
        questions[title] = window
        asked = asked + 1
        _G["IBQuestion" .. asked] = window
        tinsert(UISpecialFrames, "IBQuestion" .. asked)
    end
    window.messageLabel:SetText(text)
    window:SetHeight(math.max(100, 75 + window.messageLabel:GetStringHeight()))
    for name, button in pairs(window.buttons) do
        button:SetText(buttons[name].text)
        button:SetScript("OnClick", buttons[name].onClick)
    end
    window:ClearAllPoints()
    window:SetPoint("CENTER")
    window:Show()
    return window
end

------------------------------------------------------------------------
-- The table
------------------------------------------------------------------------
-- UI:ScrollTable(parent, columns, rows, rowHeight). It has as many rows as are seen, and they show others when it scrolls. Its headers are above
-- it, 20 high.
--
-- A column: name, width, align, and what a cell says: row[index], or format(row[index], row, column). `color`: { r, g, b, a }, or
-- color(table, value, row, column), which gives one or nothing. A click on its header sorts by it, except with sortable = false or without
-- index and compareSort: first by defaultSort, or by "asc". "asc" is the greatest first and "dsc" the smallest first, which is what the
-- compareSort(table, one, other, column) of the modules look at. column:SetWidth(width) changes it.
--
-- table:SetData(rows)                     Also while it is open: it stays where it was, sorted as it was
-- table:GetRow(index)                     An index is the place in what SetData was given, whatever the order that is seen
-- table:SetDisplayRows(rows, rowHeight)   And table.numberOfRows
-- table:EnableSelection(yes)              The row that is selected is seen. GetSelection, SetSelection(index) and ClearSelection
-- table:RegisterEvents(events)            events.OnEnter, OnLeave and OnClick(table, nil, frame, row, nil, index, button). If it gives true, the
--                                         table does not do what it does by itself: the light under the mouse, and to select
-- table:SetHighLightColor(frame, colour)  Or nothing, to take it away

local Table = {}

function Table:GetRow(index) return self.data[index] end
function Table:GetSelection() return self.selected end
function Table:ClearSelection() self:SetSelection(nil) end
function Table:RegisterEvents(events) self.events = events end

function Table:SetSelection(index)
    self.selected = index
    self:Refresh()
end

function Table:EnableSelection(yes)
    self.selectionEnabled = yes
    self:Refresh()
end

function Table:SetHighLightColor(frame, colour)
    if colour then
        frame.light:SetColorTexture(Colour(colour))
    else
        frame.light:SetColorTexture(0, 0, 0, 0)
    end
end

function Table:Fire(name, frame, button)
    local event = self.events[name]
    return event and event(self, nil, frame, frame.data, nil, frame.index, button)
end

function Table:Enter(frame)
    frame.over = frame.data
    if not self:Fire("OnEnter", frame) then self:SetHighLightColor(frame, UI.HIGHLIGHT) end
end

function Table:Leave(frame)
    if not frame.over then return end
    frame.over = nil
    if not self:Fire("OnLeave", frame) then
        self:SetHighLightColor(frame, self.selectionEnabled and frame.index == self.selected and UI.HIGHLIGHT or nil)
    end
end

function Table:Press(frame, button)
    if self:Fire("OnClick", frame, button) then return end
    if self.selectionEnabled and button == "LeftButton" then
        self:SetSelection(frame.index ~= self.selected and frame.index or nil)
    end
end

function Table:NewRow(i)
    local frame = CreateFrame("Button", nil, self)
    frame.light = frame:CreateTexture(nil, "BACKGROUND")
    frame.light:SetAllPoints()
    frame.cells = {}
    for n, column in ipairs(self.columns) do -- each one below its header
        local cell = UI:Label(frame, "", nil, nil, column.width - 4)
        cell:SetJustifyH(column.align or "LEFT")
        cell:SetWordWrap(false)
        cell:SetPoint("LEFT", frame.cells[n - 1] or frame, n > 1 and "RIGHT" or "LEFT", 4, 0)
        frame.cells[n] = cell
    end
    frame:RegisterForClicks("AnyUp")
    frame:SetScript("OnEnter", function() self:Enter(frame) end)
    frame:SetScript("OnLeave", function() self:Leave(frame) end)
    frame:SetScript("OnHide", function() self:Leave(frame) end) -- the mouse was there when the row, or the window, went away
    frame:SetScript("OnClick", function(_, button) self:Press(frame, button) end)
    self.rows[i] = frame
    return frame
end

function Table:SetDisplayRows(rows, rowHeight)
    self.numberOfRows, self.rowHeight = rows, rowHeight
    self:SetHeight(rows * rowHeight + 10)
    for i = 1, math.max(rows, #self.rows) do
        local frame = self.rows[i] or self:NewRow(i)
        frame:SetHeight(rowHeight)
        frame:SetPoint("TOPLEFT", 3, -3 - (i - 1) * rowHeight)
        frame:SetPoint("TOPRIGHT", -3 - BAR, -3 - (i - 1) * rowHeight)
    end
    self:Refresh()
end

local function Before(one, other)
    local a, b = tonumber(one), tonumber(other)
    if a and b then return a < b end
    if a or b then return a ~= nil end -- the numbers first, or "9", "10" and "1a" would have no order
    return tostring(one or "") < tostring(other or "")
end

--- The order that is seen. What is alike stays as it came.
function Table:Sort()
    self.order = {}
    for i = 1, #self.data do self.order[i] = i end
    for n, column in ipairs(self.columns) do
        if column.sort then
            local compare = column.compareSort or function(_, one, other)
                local a, b = self.data[one][column.index], self.data[other][column.index]
                if column.sort == "asc" then return Before(b, a) else return Before(a, b) end
            end
            table.sort(self.order, function(one, other)
                if compare(self, one, other, n) then return true end
                if compare(self, other, one, n) then return false end
                return one < other
            end)
        end
    end
end

function Table:SortBy(n)
    local column = self.columns[n]
    if column.sortable == false or not column.index and not column.compareSort then return end
    local was = column.sort
    for i, other in ipairs(self.columns) do
        other.sort = nil
        self.heads[i].arrow:Hide()
    end
    column.sort = was and (was == "asc" and "dsc" or "asc") or column.defaultSort or "asc"
    self.heads[n].arrow:SetTexCoord(0, 0.5625, column.sort == "asc" and 0 or 1, column.sort == "asc" and 1 or 0)
    self.heads[n].arrow:Show()
    self:Sort()
    self:Refresh()
end

function Table:SetData(data)
    self.data = data
    if self.selected and not data[self.selected] then self.selected = nil end
    self:Sort()
    self:Refresh()
end

function Table:Refresh()
    self.scrollBar:SetMost(math.max(0, #self.data - self.numberOfRows))
    local first = math.floor(self.scrollBar:GetValue() + 0.5)
    for i, frame in ipairs(self.rows) do
        local index = i <= self.numberOfRows and self.order[first + i] or nil
        local row = index and self.data[index]
        if row then
            frame.index, frame.data = index, row
            for n, column in ipairs(self.columns) do
                local value = column.index and row[column.index]
                local text = value
                if column.format then text = column.format(value, row, column) end
                local colour = column.color
                if type(colour) == "function" then colour = colour(self, value, row, column) end
                frame.cells[n]:SetText(text == nil and "" or tostring(text))
                frame.cells[n]:SetTextColor(Colour(colour or { r = 1, g = 1, b = 1 }))
            end
            if not frame.over then
                self:SetHighLightColor(frame, self.selectionEnabled and index == self.selected and UI.HIGHLIGHT or nil)
            elseif frame.over ~= row then
                self:Enter(frame) -- the mouse did not move, and what is under it is another one
            end
            frame:Show()
        else
            frame:Hide()
        end
    end
end

function UI:ScrollTable(parent, columns, rows, rowHeight)
    local st = Panel("Frame", parent, 0, 0, DARK)
    for name, method in pairs(Table) do st[name] = method end
    st.columns, st.rows, st.heads, st.data, st.order, st.events, st.numberOfRows = columns, {}, {}, {}, {}, {}, 0

    local width = 33 -- the sides and the bar
    for n, column in ipairs(columns) do
        local head = CreateFrame("Button", nil, st)
        head:SetSize(column.width, 20)
        if n == 1 then
            head:SetPoint("BOTTOMLEFT", st, "TOPLEFT", 5, 0)
        else
            head:SetPoint("LEFT", st.heads[n - 1], "RIGHT")
        end
        head:SetHighlightTexture(FLAT)
        head:GetHighlightTexture():SetVertexColor(Colour(UI.HIGHLIGHT))
        local label = self:Label(head, column.name)
        label:SetJustifyH(column.align or "LEFT")
        label:SetWordWrap(false)
        label:SetPoint("LEFT", 2, 0)
        label:SetPoint("RIGHT", -2, 0)
        head.arrow = head:CreateTexture(nil, "ARTWORK")
        head.arrow:SetTexture("Interface\\Buttons\\UI-SortArrow")
        head.arrow:SetSize(8, 8)
        local right = (column.align or "LEFT") == "LEFT"
        head.arrow:SetPoint(right and "RIGHT" or "LEFT", right and -2 or 2, 0)
        head.arrow:Hide()
        head:SetScript("OnClick", function() st:SortBy(n) end)
        st.heads[n] = head

        width = width + column.width
        function column:SetWidth(to)
            self.width = to
            head:SetWidth(to)
            for _, frame in ipairs(st.rows) do frame.cells[n]:SetWidth(to - 4) end
        end
    end
    st:SetWidth(width)

    st.scrollBar = ScrollBar(st, function() st:Refresh() end)
    st.scrollBar.step = 1
    st.scrollBar:SetValueStep(1)
    st.scrollBar:SetObeyStepOnDrag(true)
    st:SetDisplayRows(rows, rowHeight)
    return st
end
