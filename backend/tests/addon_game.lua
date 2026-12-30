-- A small copy of the functions of the game that the addon uses: the mail, the money, the time, the saved variables, whom it invites and
-- what it says, and frames that draw nothing. tests/addon.py runs the real files of the addon over it. What the mail of the game does is
-- written in addon/InfinityBoostTools/modules/IBMailSender.lua, with where it was read: nothing of this was seen in the real one.

Game = {
    now = 1798600000, money = 0, name = "Brunobank", realm = "Ragnaros", postage = 30,
    mailbox = false, inbox = {}, more = 0, sent = {}, said = {}, answers = {}, waiting = nil, popups = {}, calls = {},
    group = {}, invited = {}, raid = false, leads = true, converted = 0, chat = {}, whispers = {}, cursor = { 0, 0 },
}

local timers, frames = {}, {}

-- ------------------------------------------------------------------------------------------------ what Lua has there

strtrim = function(s) return (s:gsub("^%s+", ""):gsub("%s+$", "")) end
tinsert, tremove, strsub, strlen, strfind, strmatch, format = table.insert, table.remove, string.sub, string.len, string.find, string.match, string.format
strlower, strupper, gsub, strbyte, strchar, strrep = string.lower, string.upper, string.gsub, string.byte, string.char, string.rep
floor, ceil, abs, min, max, mod, sort = math.floor, math.ceil, math.abs, math.min, math.max, math.fmod, table.sort
tContains = function(t, value) for _, one in pairs(t) do if one == value then return true end end return false end
Clamp = function(value, least, most) return max(least, min(most, value)) end
wipe = function(t) for k in pairs(t) do t[k] = nil end return t end
strsplit = function(sep, s, n)
    local parts, from = {}, 1
    while true do
        local at = s:find(sep, from, true)
        if not at or (n and #parts + 1 >= n) then parts[#parts + 1] = s:sub(from) break end
        parts[#parts + 1] = s:sub(from, at - 1)
        from = at + #sep
    end
    return unpack(parts)
end
bit = {
    band = function(a, b) local r, p = 0, 1 while a > 0 and b > 0 do if a % 2 == 1 and b % 2 == 1 then r = r + p end a, b, p = floor(a / 2), floor(b / 2), p * 2 end return r end,
    bor = function(a, b) local r, p = 0, 1 while a > 0 or b > 0 do if a % 2 == 1 or b % 2 == 1 then r = r + p end a, b, p = floor(a / 2), floor(b / 2), p * 2 end return r end,
    lshift = function(a, n) return a * 2 ^ n end, rshift = function(a, n) return floor(a / 2 ^ n) end,
}
geterrorhandler = function() return function(err) error(err, 0) end end
securecallfunction = function(f, ...) return f(...) end
xpcall = function(f, handler, ...)
    local args, n = { ... }, select("#", ...)
    local result = { pcall(function() return f(unpack(args, 1, n)) end) }
    if not result[1] then handler(result[2]) end
    return unpack(result)
end
hooksecurefunc = function(where, name, hook)
    if not hook then where, name, hook = _G, where, name end
    local original = where[name]
    where[name] = function(...) local r = { original(...) } hook(...) return unpack(r) end
end
print = function(...) Game.said[#Game.said + 1] = table.concat({ ... }, " ") end
debugstack = function() return "" end
time = function() return Game.now end
date = function(how, at) return os.date("!" .. (how or "%c"), at or Game.now) end
GetTime, GetServerTime = function() return Game.now end, function() return Game.now end

-- ---------------------------------------------------------------------------------------------------------- frames
-- Where each one is, what it shows and what a person does with it. Nothing is drawn. What the game has and this copy does not look at is in
-- QUIET. Any other method is not there, so whoever asks for it fails here too: the lists are the ones of the patch 12.1, read in
-- https://warcraft.wiki.gg/wiki/Widget_API.

local is = {} -- what the game knows of each one. What the addon writes in a frame is in the frame
local special = {} -- the ones that want to know when their size, or how far they scroll, changes
local X = { TOPLEFT = 0, LEFT = 0, BOTTOMLEFT = 0, TOP = 0.5, CENTER = 0.5, BOTTOM = 0.5, TOPRIGHT = 1, RIGHT = 1, BOTTOMRIGHT = 1 }
local Y = { BOTTOMLEFT = 0, BOTTOM = 0, BOTTOMRIGHT = 0, LEFT = 0.5, CENTER = 0.5, RIGHT = 0.5, TOPLEFT = 1, TOP = 1, TOPRIGHT = 1 }
local STRATA = { BACKGROUND = 1, LOW = 2, MEDIUM = 3, HIGH = 4, DIALOG = 5, FULLSCREEN = 6, FULLSCREEN_DIALOG = 7, TOOLTIP = 8 }

-- What is written, without its colours: a letter takes half of the size of its font
local function Letters(text) return select(2, text:gsub("|c%x%x%x%x%x%x%x%x", ""):gsub("|r", ""):gsub("[^\128-\191]", "")) end
local function TextWidth(one)
    local most = 0
    for line in (one.text .. "\n"):gmatch("(.-)\n") do most = max(most, Letters(line)) end
    return most * (one.size or 12) / 2
end
local function TextHeight(one)
    if one.text == "" then return 0 end
    local lines = 0
    for line in (one.text .. "\n"):gmatch("(.-)\n") do
        lines = lines + (one.width > 0 and one.wraps ~= false and max(1, ceil(Letters(line) * (one.size or 12) / 2 / one.width)) or 1)
    end
    return lines * (one.size or 12)
end
local function OwnWidth(one) return one.width == 0 and one.kind == "FontString" and TextWidth(one) or one.width end
local function OwnHeight(one)
    if one.height == 0 and one.kind == "FontString" or one.lines and one.kind == "EditBox" then return max(TextHeight(one), one.height) end
    return one.height
end

-- Left, bottom, right and top of a frame, or nothing: without a point it is nowhere, and it is not drawn
local function Rect(frame, known)
    if frame == UIParent then return 0, 0, 1920, 1080 end
    known = known or {}
    local seen = known[frame]
    if seen then return seen[1], seen[2], seen[3], seen[4] end
    if seen == false then return end
    known[frame] = false
    local one, left, right, x, bottom, top, y = is[frame]
    if one.scrolledBy then -- it hangs from its scroll frame, whatever its points say
        local l, _, _, t = Rect(one.scrolledBy, known)
        if not l then return end
        left, top = l, t + is[one.scrolledBy].scroll
    end
    for _, point in ipairs(one.scrolledBy and {} or one.points) do
        local l, b, r, t = Rect(point.to, known)
        if not l then return end
        local across, up = l + (r - l) * X[point.at] + point.x, b + (t - b) * Y[point.at] + point.y
        if X[point.name] == 0 then left = across elseif X[point.name] == 1 then right = across else x = across end
        if Y[point.name] == 0 then bottom = up elseif Y[point.name] == 1 then top = up else y = up end
    end
    local width, height = left and right and right - left or OwnWidth(one), bottom and top and top - bottom or OwnHeight(one)
    left = left or right and right - width or x and x - width / 2
    bottom = bottom or top and top - height or y and y - height / 2
    if not left or not bottom then return end
    if one.clamped then left, bottom = max(0, min(left, 1920 - width)), max(0, min(bottom, 1080 - height)) end
    known[frame] = { left, bottom, left + width, bottom + height }
    return left, bottom, left + width, bottom + height
end
local function Size(frame)
    local left, bottom, right, top = Rect(frame)
    if left then return right - left, top - bottom end
    return OwnWidth(is[frame]), OwnHeight(is[frame])
end
-- How far a scroll frame goes: down to the last thing that its child has, whatever the height of that child is
local function Lowest(frame)
    local one, lowest = is[frame], select(2, Rect(frame))
    for _, inside in ipairs({ one.children, one.regions }) do
        for _, piece in ipairs(inside) do
            local at = is[piece].shown and Lowest(piece)
            if at then lowest = min(lowest or at, at) end
        end
    end
    return lowest
end
local function Range(frame)
    local child = is[frame].child
    local _, bottom = Rect(frame)
    if not child or not bottom then return 0 end
    return max(0, bottom + is[frame].scroll - Lowest(child))
end

-- Something moved: whoever wants to know hears it, until nothing changes
local laying
local function Layout()
    if laying then return end
    laying = true
    for turn = 1, 30 do
        local changed = false
        for _, frame in ipairs(special) do
            local one = is[frame]
            local width, height = Size(frame)
            if one.scripts.OnSizeChanged and (width ~= one.wasWide or height ~= one.wasHigh) then
                one.wasWide, one.wasHigh, changed = width, height, true
                one.scripts.OnSizeChanged(frame, width, height)
            end
            if one.scripts.OnScrollRangeChanged and Range(frame) ~= one.wasRange then
                one.wasRange, changed = Range(frame), true
                one.scripts.OnScrollRangeChanged(frame, 0, one.wasRange)
            end
        end
        if not changed then laying = false return end
        assert(turn < 30, "the frames never stop changing their size")
    end
end

local function Run(frame, name, ...)
    local script = is[frame].scripts[name]
    if script then return script(frame, ...) end
end
local function Visible(frame)
    while frame do
        if not is[frame].shown then return false end
        frame = is[frame].parent
    end
    return true
end
-- Whoever is inside appears and disappears with it
local function Tell(frame, name)
    Run(frame, name)
    for _, child in ipairs({ unpack(is[frame].children) }) do if is[child].shown then Tell(child, name) end end
end

local function Quiet(names)
    local methods = {}
    for name in names:gmatch("%S+") do methods[name] = function() end end
    return methods
end
local Region = Quiet("SetScale SetIgnoreParentAlpha SetIgnoreParentScale SetDrawLayer")
local Texture = Quiet("SetBlendMode SetDesaturated SetHorizTile SetVertTile SetSnapToPixelGrid SetTexelSnappingBias SetRotation "
    .. "SetMask AddMaskTexture")
local Text = Quiet("SetShadowColor SetShadowOffset SetSpacing SetIndentedWordWrap SetNonSpaceWrap SetMaxLines")
local Frame = Quiet("SetClampRectInsets SetHitRectInsets SetUserPlaced SetDontSavePosition SetPropagateKeyboardInput "
    .. "EnableKeyboard SetFixedFrameStrata SetFixedFrameLevel SetClipsChildren LockHighlight UnlockHighlight SetID SetHyperlinksEnabled")
local Button = Quiet("SetPushedTextOffset SetButtonState")
local EditBox = Quiet("SetAutoFocus SetHistoryLines SetAltArrowKeyMode SetBlinkSpeed SetCountInvisibleLetters SetMaxBytes ClearHighlightText")
local Tooltip = Quiet("SetPadding SetMinimumWidth SetAnchorType")
local Animation = Quiet("SetToFinalAlpha SetLooping SetOrder SetDuration SetFromAlpha SetToAlpha SetSmoothing Play Stop SetStartDelay")
local Slider, ScrollFrame, CheckButton, Backdrop = {}, {}, {}, {}

local function Joined(...)
    local all = {}
    for _, methods in ipairs({ ... }) do for name, method in pairs(methods) do all[name] = method end end
    return all
end
local KINDS -- the methods of each kind, when all of them are written

local function NewFrame(kind, parent, template)
    local frame, button = {}, kind == "Button" or kind == "CheckButton"
    is[frame] = {
        kind = kind, parent = parent, scripts = {}, events = {}, children = {}, regions = {}, points = {}, shown = true, enabled = true, text = "",
        width = 0, height = 0, alpha = 1, scroll = 0, level = parent and is[parent].level and is[parent].level + 1 or 0, made = #frames,
        mouse = button or kind == "EditBox" or kind == "Slider", clicks = { LeftButtonUp = true },
    }
    local methods = assert(KINDS[kind], "the game has no " .. kind)
    if template and template:find("BackdropTemplate") then methods = Joined(methods, Backdrop) end
    return setmetatable(frame, { __index = methods })
end
local function Child(kind, parent, template)
    local frame = NewFrame(kind, parent, template)
    frames[#frames + 1] = frame
    if parent then table.insert(is[parent].children, frame) end
    return frame
end
local function Piece(kind, parent, layer)
    local piece = NewFrame(kind, parent)
    is[piece].layer, is[piece].level = layer or "ARTWORK", nil
    table.insert(is[parent].regions, piece)
    return piece
end

-- Its place

function Region:ClearAllPoints() is[self].points = {} Layout() end
function Region:SetPoint(name, to, at, x, y)
    if type(to) == "number" then to, at, x, y = nil, nil, to, at elseif type(at) == "number" then at, x, y = nil, at, x end
    if type(to) == "string" then to = _G[to] end
    to = to or is[self].parent or UIParent
    assert(X[name] and X[at or name] and is[to], "the game has no point like that")
    local asks = { to }
    while #asks > 0 do -- whoever hangs from it, or it from itself
        local one = table.remove(asks)
        assert(one ~= self, "the game says: Cannot anchor to a region dependent on it")
        for _, point in ipairs(is[one].points) do asks[#asks + 1] = point.to end
    end
    local point = { name = name, to = to, at = at or name, x = x or 0, y = y or 0 }
    for i, other in ipairs(is[self].points) do if other.name == name then is[self].points[i] = point return Layout() end end
    table.insert(is[self].points, point)
    Layout()
end
function Region:SetAllPoints(to)
    is[self].points = {}
    self:SetPoint("TOPLEFT", to) self:SetPoint("BOTTOMRIGHT", to)
end
function Region:GetNumPoints() return #is[self].points end
function Region:GetPoint(i)
    local point = is[self].points[i or 1]
    if point then return point.name, point.to, point.at, point.x, point.y end
end
function Region:SetWidth(width) is[self].width = assert(tonumber(width)) Layout() end
function Region:SetHeight(height) is[self].height = assert(tonumber(height)) Layout() end
function Region:SetSize(width, height) is[self].width, is[self].height = assert(tonumber(width)), assert(tonumber(height)) Layout() end
function Region:GetSize() return Size(self) end
function Region:GetWidth() return (Size(self)) end
function Region:GetHeight() return (select(2, Size(self))) end
function Region:GetLeft() return (Rect(self)) end
function Region:GetBottom() return (select(2, Rect(self))) end
function Region:GetRight() return (select(3, Rect(self))) end
function Region:GetTop() return (select(4, Rect(self))) end
function Region:GetCenter() local l, b, r, t = Rect(self) if l then return (l + r) / 2, (b + t) / 2 end end
function Region:GetScale() return 1 end
function Region:GetEffectiveScale() return 1 end
function Region:IsMouseOver()
    local left, bottom, right, top = Rect(self)
    local x, y = GetCursorPosition()
    return left ~= nil and x >= left and x <= right and y >= bottom and y <= top
end

-- What is seen of it

function Region:Show()
    if is[self].shown then return end
    is[self].shown = true
    if Visible(self) then Tell(self, "OnShow") end
end
function Region:Hide()
    if not is[self].shown then return end
    local was = Visible(self)
    is[self].shown = false
    if was then Tell(self, "OnHide") end
    if Game.focus and not Visible(Game.focus) then Game.focus:ClearFocus() end
end
function Region:SetShown(yes) if yes then self:Show() else self:Hide() end end
function Region:IsShown() return is[self].shown end
function Region:IsVisible() return Visible(self) end
function Region:SetAlpha(alpha) is[self].alpha = alpha end
function Region:GetAlpha() return is[self].alpha end
function Region:GetParent() return is[self].parent end
function Region:GetName() return is[self].name end
function Region:GetObjectType() return is[self].kind end
function Region:IsObjectType(kind) return is[self].kind == kind or kind == "Frame" and is[self].layer == nil end
function Region:GetVertexColor() return unpack(is[self].tint or { 1, 1, 1, 1 }) end
function Region:SetVertexColor(r, g, b, a) is[self].tint = { r, g, b, a or 1 } end

function Texture:SetTexture(file) is[self].file, is[self].colour = file, nil end
function Texture:GetTexture() return is[self].file end
function Texture:SetAtlas(name) is[self].file, is[self].colour = name, nil end
function Texture:SetTexCoord(...) is[self].part = { ... } end
function Texture:SetColorTexture(r, g, b, a) is[self].file, is[self].colour = nil, { r, g, b, a or 1 } end

function Text:SetFont(file, size, flags)
    is[self].font, is[self].size, is[self].object = assert(file), assert(size), nil
    assert(flags == nil or type(flags) == "string")
    return true
end
function Text:GetFont() return is[self].font, is[self].size, is[self].font and "" end
function Text:SetFontObject(font)
    if type(font) == "string" then font = assert(_G[font], "the game has no font like that") end
    is[self].object, is[self].font, is[self].size = font, is[font].font, is[font].size
    is[self].colour = is[font].colour
end
function Text:GetFontObject() return is[self].object end
function Text:SetTextColor(r, g, b, a) is[self].colour = { assert(r), assert(g), assert(b), a or 1 } end
function Text:GetTextColor() return unpack(is[self].colour or { 1, 1, 1, 1 }) end
function Text:SetJustifyH(how) assert(({ LEFT = 1, CENTER = 1, RIGHT = 1 })[how]) is[self].across = how end
function Text:SetJustifyV(how) assert(({ TOP = 1, MIDDLE = 1, BOTTOM = 1 })[how]) is[self].up = how end
function Text:GetJustifyH() return is[self].across or "CENTER" end
function Text:SetWordWrap(yes) is[self].wraps = yes and true or false end
function Text:SetFormattedText(...) self:SetText(string.format(...)) end
function Text:GetText() return is[self].text end
function Text:GetStringWidth() return TextWidth(is[self]) end
function Text:GetUnboundedStringWidth() return TextWidth(is[self]) end
function Text:GetStringHeight() return TextHeight(is[self]) end
function Text:SetText(text)
    assert(is[self].font, "the game says: Font not set")
    is[self].text = tostring(text or "")
    Layout()
end

function Backdrop:SetBackdrop(how) is[self].backdrop = how end
function Backdrop:GetBackdrop() return is[self].backdrop end
function Backdrop:SetBackdropColor(r, g, b, a) if is[self].backdrop then is[self].back = { r, g, b, a or 1 } end end
function Backdrop:SetBackdropBorderColor(r, g, b, a) if is[self].backdrop then is[self].border = { r, g, b, a or 1 } end end
function Backdrop:GetBackdropColor() return unpack(is[self].back or {}) end
function Backdrop:GetBackdropBorderColor() return unpack(is[self].border or {}) end

-- What it does

function Frame:SetScript(name, what)
    local one = is[self]
    one.scripts[name] = what
    if not what then return end
    if ({ OnEnter = 1, OnLeave = 1, OnMouseDown = 1, OnMouseUp = 1 })[name] then one.mouse = true end
    if name == "OnMouseWheel" then one.wheel = true end
    if name == "OnSizeChanged" or name == "OnScrollRangeChanged" then
        if not tContains(special, self) then special[#special + 1] = self end
        one.wasWide, one.wasHigh = Size(self)
        one.wasRange = one.wasRange or 0
    end
end
function Frame:GetScript(name) return is[self].scripts[name] end
function Frame:Run(name, ...) return Run(self, name, ...) end -- the game has neither this nor EditBox:Paste: they are what a person does
function Frame:HasScript() return true end
function Frame:HookScript(name, what)
    local before = is[self].scripts[name]
    self:SetScript(name, before and function(...) before(...) what(...) end or what)
end
function Frame:RegisterEvent(name) is[self].events[name] = true end
function Frame:UnregisterEvent(name) is[self].events[name] = nil end
function Frame:UnregisterAllEvents() is[self].events = {} end
function Frame:IsEventRegistered(name) return is[self].events[name] or false end
function Frame:EnableMouse(yes) is[self].mouse = yes and true or false end
function Frame:IsMouseEnabled() return is[self].mouse end
function Frame:EnableMouseWheel(yes) is[self].wheel = yes and true or false end
function Frame:RegisterForDrag(...) is[self].drags = tContains({ ... }, "LeftButton") end
function Frame:SetMovable(yes) is[self].movable = yes and true or false end
function Frame:IsMovable() return is[self].movable or false end
function Frame:SetResizable(yes) is[self].resizable = yes and true or false end
function Frame:IsResizable() return is[self].resizable or false end
function Frame:SetResizeBounds(...) is[self].bounds = { ... } end
function Frame:StartMoving() assert(is[self].movable, "the game says: Frame is not movable") Game.moving = self end
function Frame:StartSizing() assert(is[self].resizable, "the game says: Frame is not resizable") Game.sizing = { self } end
function Frame:StopMovingOrSizing() -- it hangs from the screen then, from where it is (warcraft.wiki.gg/wiki/API_Frame_StopMovingOrSizing)
    local sized = Game.sizing
    Game.moving, Game.sizing = nil, nil
    if sized and sized.left then
        self:ClearAllPoints()
        self:SetPoint("TOPLEFT", UIParent, "TOPLEFT", sized.left, sized.high - 1080)
    end
end
function Frame:SetClampedToScreen(yes) is[self].clamped = yes and true or false Layout() end
function Frame:SetToplevel(yes) is[self].top = yes end
function Frame:GetFrameLevel() return is[self].level end
function Frame:SetFrameLevel(level)
    local by = level - is[self].level
    is[self].level = level
    for _, child in ipairs(is[self].children) do child:SetFrameLevel(is[child].level + by) end
end
function Frame:GetFrameStrata()
    local frame = self
    while frame do
        if is[frame].strata then return is[frame].strata end
        frame = is[frame].parent
    end
    return "MEDIUM"
end
function Frame:SetFrameStrata(name)
    assert(STRATA[name], "the game has no " .. tostring(name))
    is[self].strata = name
    local function Follows(frame) for _, child in ipairs(is[frame].children) do is[child].strata = nil Follows(child) end end
    Follows(self)
end
function Frame:Raise() -- "above all other frames in its strata" (warcraft.wiki.gg/wiki/API_Frame_Raise), and what is inside goes with it
    local most, strata, mine = is[self].level, self:GetFrameStrata(), { [self] = true }
    for _, other in ipairs(frames) do -- a frame is made after the one that it is in
        if mine[is[other].parent] then
            mine[other] = true
        elseif other ~= self and Visible(other) and other:GetFrameStrata() == strata then
            most = max(most, is[other].level + 1)
        end
    end
    self:SetFrameLevel(most)
end
-- The window that somebody touches, if it said that it is one (warcraft.wiki.gg/wiki/API_Frame_SetToplevel)
local function Touch(frame)
    while frame do
        if is[frame].top then frame:Raise() end
        frame = is[frame].parent
    end
end
function Frame:SetParent(parent)
    local one = is[self]
    for i, child in ipairs(one.parent and is[one.parent].children or {}) do
        if child == self then table.remove(is[one.parent].children, i) break end
    end
    one.parent, one.strata = parent, nil
    if parent then
        table.insert(is[parent].children, self)
        self:SetFrameLevel(is[parent].level + 1)
    end
end
function Frame:GetChildren() return unpack(is[self].children) end
function Frame:GetRegions() return unpack(is[self].regions) end
function Frame:GetNumChildren() return #is[self].children end
function Frame:CreateTexture(name, layer) local one = Piece("Texture", self, layer) if name then _G[name] = one end return one end
function Frame:CreateFontString(name, layer, font)
    local one = Piece("FontString", self, layer)
    if name then _G[name] = one end
    if font then one:SetFontObject(font) end
    return one
end
function Frame:CreateMaskTexture() return Piece("Texture", self) end
function Frame:CreateAnimationGroup() return NewFrame("AnimationGroup", self) end
function Frame:SetAttribute(name, value) is[self][name .. "="] = value end
function Frame:GetAttribute(name) return is[self][name .. "="] end
function Animation:CreateAnimation() return NewFrame("Animation", self) end
function Animation:SetScript(name, what) is[self].scripts[name] = what end

local function Enabled(frame, yes)
    local was = is[frame].enabled
    is[frame].enabled = yes and true or false
    if is[frame].label then
        local font = yes and is[frame].normal or not yes and (is[frame].disabled or is[frame].normal)
        if font then is[frame].label:SetFontObject(font) end
    end
    if was ~= is[frame].enabled then Run(frame, yes and "OnEnable" or "OnDisable") end
end
for _, methods in ipairs({ Button, EditBox, Slider }) do
    function methods:Enable() Enabled(self, true) end
    function methods:Disable() Enabled(self, false) end
    function methods:SetEnabled(yes) Enabled(self, yes) end
    function methods:IsEnabled() return is[self].enabled end
end
for name, field in pairs({ Normal = "normalTexture", Pushed = "pushedTexture", Highlight = "highlightTexture", Disabled = "disabledTexture" }) do
    Button["Set" .. name .. "Texture"] = function(self, what, blend)
        if type(what) == "table" then is[self][field] = what return end
        is[self][field] = is[self][field] or Piece("Texture", self, name == "Highlight" and "HIGHLIGHT" or "ARTWORK")
        is[self][field]:SetTexture(what)
        is[self][field]:SetAllPoints(self)
    end
    Button["Get" .. name .. "Texture"] = function(self) return is[self][field] end
end
CheckButton.SetCheckedTexture = function(self, what) is[self].checkedTexture = type(what) == "table" and what or Piece("Texture", self) end
CheckButton.GetCheckedTexture = function(self) return is[self].checkedTexture end
CheckButton.SetDisabledCheckedTexture = CheckButton.SetCheckedTexture
function CheckButton:GetChecked() return is[self].checked or false end
function CheckButton:SetChecked(yes) is[self].checked = yes and true or false end
function Button:SetFontString(label) is[self].label = label end
function Button:GetFontString() return is[self].label end
function Button:SetNormalFontObject(font) is[self].normal = font if is[self].label then is[self].label:SetFontObject(font) end end
function Button:SetHighlightFontObject(font) is[self].over = font end
function Button:SetDisabledFontObject(font) is[self].disabled = font end
function Button:SetText(text)
    local one = is[self]
    if not one.label then
        one.label = Piece("FontString", self, "ARTWORK")
        one.label:SetPoint("CENTER")
        one.label:SetFontObject(assert(one.normal, "the text of this button has no font: nobody would see it"))
    end
    one.label:SetText(text)
end
function Button:SetFormattedText(...) self:SetText(string.format(...)) end
function Button:GetText() return is[self].label and is[self].label:GetText() end
function Button:GetTextWidth() return is[self].label and is[self].label:GetStringWidth() or 0 end
function Button:RegisterForClicks(...) is[self].clicks = {} for _, one in ipairs({ ... }) do is[self].clicks[one] = true end end
function Button:SetMotionScriptsWhileDisabled(yes) is[self].motion = yes end
function Button:Click(button)
    if not is[self].enabled then return end
    if is[self].kind == "CheckButton" then is[self].checked = not is[self].checked end
    Run(self, "OnClick", button or "LeftButton", false)
end

local function Cursor(box, at) -- where the letters of a box with several lines are written now
    local one = is[box]
    one.cursor = at
    if not one.lines then return end
    local size, before = one.size or 12, one.text:sub(1, at)
    local wraps = max(1, floor(Size(box) * 2 / size))
    local line, last = -1, ""
    for part in (before .. "\n"):gmatch("(.-)\n") do line, last = line + max(1, ceil(Letters(part) / wraps)), part end
    Run(box, "OnCursorChanged", Letters(last) % wraps * size / 2, -line * size, 0, size)
end
function EditBox:SetText(text)
    local one = is[self]
    assert(one.font, "nobody would see what is written in this box: it has no font")
    one.text = tostring(text or "")
    if one.most then one.text = one.text:sub(1, one.most) end
    Layout()
    Cursor(self, #one.text)
    Run(self, "OnTextSet")
    Run(self, "OnTextChanged", false)
end
function EditBox:GetText() return is[self].text end
function EditBox:GetNumLetters() return Letters(is[self].text) end
function EditBox:SetMultiLine(yes) is[self].lines = yes end
function EditBox:IsMultiLine() return is[self].lines or false end
function EditBox:SetNumeric(yes) is[self].numeric = yes end
function EditBox:IsNumeric() return is[self].numeric or false end
function EditBox:SetMaxLetters(most) is[self].most = most > 0 and most or nil end
function EditBox:SetTextInsets(...) is[self].insets = { ... } end
function EditBox:GetTextInsets() return unpack(is[self].insets or { 0, 0, 0, 0 }) end
function EditBox:HasFocus() return Game.focus == self end
function EditBox:SetFocus()
    if Game.focus == self or not is[self].enabled or not Visible(self) then return end
    if Game.focus then Game.focus:ClearFocus() end
    Game.focus = self
    Run(self, "OnEditFocusGained")
end
function EditBox:ClearFocus()
    if Game.focus ~= self then return end
    Game.focus = nil
    Run(self, "OnEditFocusLost")
end
function EditBox:HighlightText(from, to) is[self].marked = { from or 0, to or -1 } end
function EditBox:GetCursorPosition() return is[self].cursor or 0 end
function EditBox:SetCursorPosition(at) Cursor(self, at) end
function EditBox:Insert(text)
    local one = is[self]
    local at = one.cursor or 0
    one.text = one.text:sub(1, at) .. text .. one.text:sub(at + 1)
    Layout()
    Cursor(self, at + #text)
    Run(self, "OnTextChanged", true)
end
function EditBox:Paste(text) -- with Ctrl+A and Ctrl+V
    local one = is[self]
    if one.numeric then text = text:gsub("%D", "") end
    one.text = one.most and text:sub(1, one.most) or text
    Layout()
    Cursor(self, #one.text)
    Run(self, "OnTextChanged", true)
end

function Slider:SetMinMaxValues(least, most)
    is[self].least, is[self].greatest = least, most
    if is[self].value then self:SetValue(is[self].value) end
end
function Slider:GetMinMaxValues() return is[self].least or 0, is[self].greatest or 0 end
function Slider:SetValueStep(step) is[self].step = step end
function Slider:GetValueStep() return is[self].step or 0 end
function Slider:SetObeyStepOnDrag(yes) is[self].obeys = yes end
function Slider:SetStepsPerPage() end
function Slider:GetValue() return is[self].value or 0 end
function Slider:SetValue(value, byPerson)
    local one = is[self]
    if not one.least then return end
    value = Clamp(value, one.least, one.greatest)
    if value == one.value then return end
    one.value = value
    Run(self, "OnValueChanged", value, byPerson or false)
end
function Slider:SetOrientation(how) assert(how == "VERTICAL" or how == "HORIZONTAL") is[self].orientation = how end
function Slider:SetThumbTexture(what)
    if type(what) ~= "table" then local thumb = Piece("Texture", self) thumb:SetTexture(what) what = thumb end
    is[self].thumb = what
end
function Slider:GetThumbTexture() return is[self].thumb end

function ScrollFrame:SetScrollChild(child)
    is[self].child, is[child].scrolledBy = child, self
    child:SetParent(self)
    Layout()
end
function ScrollFrame:GetScrollChild() return is[self].child end
function ScrollFrame:UpdateScrollChildRect() Layout() end
function ScrollFrame:GetVerticalScroll() return is[self].scroll end
function ScrollFrame:GetVerticalScrollRange() return Range(self) end
function ScrollFrame:SetHorizontalScroll() end
function ScrollFrame:SetVerticalScroll(by) is[self].scroll = by Run(self, "OnVerticalScroll", by) end

function Tooltip:SetOwner(owner, anchor) is[self].owner, is[self].anchor, self.lines = assert(owner), anchor, {} end
function Tooltip:GetOwner() return is[self].owner end
function Tooltip:ClearLines() self.lines = {} end
function Tooltip:AddLine(text) table.insert(self.lines, text) end
function Tooltip:AddDoubleLine(left, right) table.insert(self.lines, left .. " " .. right) end
function Tooltip:SetText(text) self.lines = { text } end
function Tooltip:NumLines() return #self.lines end

local Font = Joined(Text, { GetName = Region.GetName })
KINDS = {
    Frame = Joined(Region, Frame), Button = Joined(Region, Frame, Button), CheckButton = Joined(Region, Frame, Button, CheckButton),
    EditBox = Joined(Region, Frame, Text, EditBox), Slider = Joined(Region, Frame, Slider), ScrollFrame = Joined(Region, Frame, ScrollFrame),
    GameTooltip = Joined(Region, Frame, Tooltip), Texture = Joined(Region, Texture), FontString = Joined(Region, Text), Font = Font,
    AnimationGroup = Animation, Animation = Animation,
}
KINDS.Slider.SetText, KINDS.EditBox.GetStringWidth = nil, nil

local TEMPLATES = { BackdropTemplate = true, UIPanelScrollFrameTemplate = true, SecureActionButtonTemplate = true, GameTooltipTemplate = true }
CreateFrame = function(kind, name, parent, template)
    for one in (template or ""):gmatch("[^%s,]+") do assert(TEMPLATES[one], "the game has no " .. one) end
    local frame = Child(kind, parent, template)
    is[frame].name = name
    if name then _G[name] = frame end
    return frame
end
UIParent = NewFrame("Frame") -- 1920 x 1080
Minimap, GameTooltip, DEFAULT_CHAT_FRAME = Child("Frame", UIParent), Child("GameTooltip", UIParent), Child("Frame", UIParent)
GameTooltip.lines = {}
is[GameTooltip].shown = false
Minimap:SetSize(140, 140) Minimap:SetPoint("TOPRIGHT")
for name, how in pairs({ -- the size and the colour of the fonts that the game has
    ChatFontNormal = { 14, 1, 1, 1 }, GameFontWhite = { 12, 1, 1, 1 }, GameFontDisable = { 12, 0.5, 0.5, 0.5 },
    GameFontNormal = { 12, 1, 0.82, 0 }, GameFontNormalSmall = { 10, 1, 0.82, 0 }, GameFontNormalLarge = { 16, 1, 0.82, 0 },
    GameFontHighlight = { 12, 1, 1, 1 }, GameFontHighlightSmall = { 10, 1, 1, 1 }, GameFontHighlightLarge = { 16, 1, 1, 1 },
}) do
    _G[name] = NewFrame("Font")
    is[_G[name]].name, is[_G[name]].font, is[_G[name]].size, is[_G[name]].colour = name, "Fonts\\FRIZQT__.TTF", how[1], { how[2], how[3], how[4], 1 }
end
STANDARD_TEXT_FONT, OKAY = "Fonts\\FRIZQT__.TTF", "Okay"
UISpecialFrames, SlashCmdList, StaticPopupDialogs, ColorPickerFrame = {}, {}, {}, Child("Frame", UIParent)
StaticPopup_Show = function(name, ...) Game.popups[#Game.popups + 1] = { name = name, text = string.format(StaticPopupDialogs[name].text, ...) } end
function Game.press(yes)
    local dialog = StaticPopupDialogs[table.remove(Game.popups).name]
    local what = yes and dialog.OnAccept or dialog.OnCancel
    if what then what() end
end

-- What a person does with the mouse: the frame that is on top at that place, with the button or the wheel that it listens to, or nothing

local function At(x, y, listens)
    local found
    for _, frame in ipairs(frames) do
        local one = is[frame]
        if one[listens] and Visible(frame) then
            local left, bottom, right, top = Rect(frame)
            local inside, above = left and x > left and x < right and y > bottom and y < top, one.parent
            while inside and above do -- what a scroll frame does not show cannot be pressed
                if is[above].child then
                    local l, b, r, t = Rect(above)
                    inside = x > l and x < r and y > b and y < t
                end
                above = is[above].parent
            end
            if inside then
                local over = found and (STRATA[frame:GetFrameStrata()] - STRATA[found:GetFrameStrata()])
                if not found or over > 0 or over == 0 and one.level >= is[found].level then found = frame end
            end
        end
    end
    return found
end
Game.at = At
function Game.middle(frame)
    assert(Visible(frame), "nobody sees it")
    assert(frame:GetCenter(), "it is nowhere")
    return frame:GetCenter()
end
function Game.over(x, y)
    Game.cursor = { x, y }
    local now = At(x, y, "mouse")
    if now and not is[now].enabled and not is[now].motion then now = nil end
    if now == Game.under then return now end
    if Game.under then Run(Game.under, "OnLeave", false) end
    Game.under = now
    if now then Run(now, "OnEnter", false) end
    return now
end
function Game.pressAt(x, y, button)
    button = button or "LeftButton"
    local frame = At(x, y, "mouse")
    Game.cursor = { x, y }
    if not frame then return end
    Touch(frame)
    local one = is[frame]
    Run(frame, "OnMouseDown", button)
    if one.kind == "EditBox" then frame:SetFocus() end
    if (one.kind == "Button" or one.kind == "CheckButton") and (one.clicks[button .. "Up"] or one.clicks.AnyUp) then frame:Click(button) end
    Run(frame, "OnMouseUp", button)
    return frame
end
-- What is seen of a window through another one that is over it: each frame that is not under all of the other one
function Game.through(over, below)
    local found, strata = {}, STRATA[over:GetFrameStrata()]
    local function Look(frame)
        if not is[frame].shown then return end
        local its = STRATA[frame:GetFrameStrata()]
        if its > strata or its == strata and is[frame].level >= is[over].level then
            found[#found + 1] = is[frame].kind .. " " .. tostring(frame.GetText and frame:GetText())
        end
        for _, child in ipairs(is[frame].children) do Look(child) end
    end
    Look(below)
    return table.concat(found, ", ")
end
-- `frame` is what a person wants to press: another one that covers it is an error
function Game.click(frame, button)
    local x, y = Game.middle(frame)
    local top = At(x, y, "mouse")
    assert(top == frame, "something covers it, or it does not listen to the mouse")
    return Game.pressAt(x, y, button)
end
function Game.wheel(frame, by)
    local x, y = Game.middle(frame)
    local top = assert(At(x, y, "wheel"), "nothing there listens to the wheel")
    Run(top, "OnMouseWheel", by)
end
local function Moves(frame, x, y, by, up)
    local top = assert(At(x, y, "mouse"), "nothing there listens to the mouse")
    Touch(top)
    Run(top, "OnMouseDown", "LeftButton")
    if is[top].drags then Run(top, "OnDragStart", "LeftButton") end
    local moved, sized = Game.moving, Game.sizing
    if moved then
        local left, _, _, high = Rect(moved)
        moved:ClearAllPoints()
        moved:SetPoint("TOPLEFT", UIParent, "TOPLEFT", left + by, high - 1080 + up)
        left, _, _, high = Rect(moved) -- where it stopped, if it does not leave the screen
        moved:SetPoint("TOPLEFT", UIParent, "TOPLEFT", left, high - 1080)
    elseif sized then
        local width, height = Size(sized[1])
        local bounds = is[sized[1]].bounds or { 0, 0, 9999, 9999 }
        local left, _, _, high = Rect(sized[1])
        sized.left, sized.high = left, high
        sized[1]:SetSize(Clamp(width + by, bounds[1], bounds[3]), Clamp(height - up, bounds[2], bounds[4]))
    end
    if is[top].drags then Run(top, "OnDragStop") end
    Run(top, "OnMouseUp", "LeftButton")
    assert(not Game.moving and not Game.sizing, "it goes on with the mouse")
    return moved == frame or sized ~= nil and sized[1] == frame
end
-- By the middle of its title, and by its corner
function Game.drag(frame, by, up) local x = Game.middle(frame) return Moves(frame, x, frame:GetTop() - 8, by, up) end
function Game.stretch(frame, by, up) Game.middle(frame) return Moves(frame, frame:GetRight() - 4, frame:GetBottom() + 4, by, up) end
function Game.slide(slider, value)
    local one = is[slider]
    if one.obeys and (one.step or 0) > 0 then value = one.least + floor((value - one.least) / one.step + 0.5) * one.step end
    slider:SetValue(value, true)
end
-- A key: the box where somebody writes hears it first. Escape closes the windows of UISpecialFrames after that
function Game.key(name)
    if Game.focus then return Run(Game.focus, name == "ESCAPE" and "OnEscapePressed" or "OnEnterPressed") end
    if name ~= "ESCAPE" then return end
    for _, one in ipairs(UISpecialFrames) do if _G[one] and _G[one]:IsShown() then _G[one]:Hide() end end
end
function Game.count() return #frames end
function Game.know(frame) return is[frame] end

-- -------------------------------------------------------------------------------------------------------- the time

local function After(seconds, what)
    local timer = { at = Game.now + seconds, what = what }
    function timer:Cancel() self.off = true end
    function timer:IsCancelled() return self.off end
    timers[#timers + 1] = timer
    return timer
end
C_Timer = {
    After = function(seconds, what) After(seconds, what) end,
    NewTimer = After,
    NewTicker = function(seconds, what)
        local ticker
        local function again() if not ticker.off then what(ticker) ticker.at = Game.now + seconds timers[#timers + 1] = ticker end end
        ticker = After(seconds, again)
        return ticker
    end,
}
function Game.pass(seconds)
    local till = Game.now + seconds
    while true do
        local next, at
        for i, timer in ipairs(timers) do if timer.at <= till and (not next or timer.at < timers[at].at) then next, at = timer, i end end
        if not next then break end
        table.remove(timers, at)
        Game.now = max(Game.now, next.at)
        if not next.off then next.what() end
    end
    Game.now = till
end

function Game.fire(event, ...)
    for _, frame in ipairs({ unpack(frames) }) do if is[frame].events[event] then Run(frame, "OnEvent", event, ...) end end
end

-- ---------------------------------------------------------------------------------------------- who, where and with what

IsLoggedIn = function() return Game.loggedIn end
GetRealmName = function() return Game.realm end
GetNormalizedRealmName = function() return (Game.realm:gsub("[%s%-]", "")) end
UnitFactionGroup, UnitClass, UnitRace = function() return Game.faction or "Horde", Game.faction or "Horde" end, function() return "Mage", "MAGE", 8 end, function() return "Orc", "Orc" end
GetCurrentRegion, GetLocale, GetMoney = function() return 3 end, function() return "enUS" end, function() return Game.money end
GetCVar, InCombatLockdown = function() return "0" end, function() return false end
C_AddOns = { GetAddOnMetadata = function(_, what) return what == "Version" and Game.version or nil end, IsAddOnLoaded = function() return false end }

-- The group: the others who are in it. A party takes four of them, with the ones who have not answered yet, and a raid 39
UnitIsGroupLeader = function() return Game.leads end
IsInGroup, IsInRaid = function() return #Game.group > 0 end, function() return Game.raid end
GetNumGroupMembers = function() return #Game.group > 0 and #Game.group + 1 or 0 end
UnitName = function(unit)
    if unit == "player" or not unit then return Game.name end
    if unit == "NPC" then return Game.trader end -- who is on the other side of a trade
    local name, realm = strsplit("-", Game.group[tonumber(unit:match("%d+"))] or "", 2)
    return name, realm
end
GetRaidRosterInfo = function(i) return i == 1 and Game.name or Game.group[i - 1] end
local asked = 0
C_PartyInfo = {
    InviteUnit = function(name)
        assert(#Game.group + asked < (Game.raid and 39 or 4), "the game says that the group is full")
        asked = asked + 1
        Game.invited[#Game.invited + 1] = name
    end,
    ConvertToRaid = function()
        assert(Game.leads and #Game.group > 0 and not Game.raid, "the game does not turn this into a raid")
        Game.raid, Game.converted = true, Game.converted + 1
        After(0.2, function() Game.fire("GROUP_ROSTER_UPDATE") end)
    end,
}
function Game.accepts(name) asked = asked - 1 Game.group[#Game.group + 1] = name Game.fire("GROUP_ROSTER_UPDATE") end
function Game.refuses(name) asked = asked - 1 Game.fire("CHAT_MSG_SYSTEM", name .. " declines your group invitation.") end

-- A trade: `gives` and `gets` in copper. The game says that both accepted, that it is done and that its window closed
ERR_TRADE_COMPLETE, ERR_TRADE_CANCELLED = "Trade complete.", "Trade cancelled."
local gives, gets = 0, 0
GetPlayerTradeMoney, GetTargetTradeMoney = function() return gives end, function() return gets end
GetTradePlayerItemLink, GetTradePlayerItemInfo, GetTradeTargetItemLink, GetTradeTargetItemInfo = function() end, function() end, function() end, function() end
function Game.trade(who, itGives, itGets, cancelled)
    Game.trader, gives, gets = who, itGives, itGets
    Game.fire("TRADE_SHOW")
    Game.fire("TRADE_ACCEPT_UPDATE", 1, 0)
    Game.fire("TRADE_ACCEPT_UPDATE", 1, 1)
    Game.fire("UI_INFO_MESSAGE", 0, cancelled and ERR_TRADE_CANCELLED or ERR_TRADE_COMPLETE)
    Game.fire("TRADE_CLOSED")
    Game.trader = nil
end

SendChatMessage = function(text, how, _, to)
    assert(#text <= 255, "the game does not send more than 255 letters")
    Game.whispers[#Game.whispers + 1] = { to = to, text = text, how = how }
    Game.chat[#Game.chat + 1] = { text = text, where = how, to = to }
end
GetChannelName = function(name) return 2, "2. " .. name end
PlaySound, Ambiguate = function() end, function(name) return (strsplit("-", name, 2)) end -- Buyer Alert, with a whisper that arrives
C_Item = { GetItemInfo = function(id) return "Item " .. id, "[Item " .. id .. "]" end }
GetCursorPosition = function() return unpack(Game.cursor) end
IsMouseButtonDown, IsShiftKeyDown = function() return Game.pressed end, function() return false end
RAID_CLASS_COLORS, CUSTOM_CLASS_COLORS, LE_PARTY_CATEGORY_HOME = {}, nil, 1
Enum = {}

-- --------------------------------------------------------------------------------------------------------- the mail

MailFrame = Child("Frame", UIParent)
MailFrame:Hide()

local money, attached = 0, false
SetSendMailMoney = function(copper) if copper > Game.money or Game.refusesMoney then return false end money = copper return true end
SetSendMailCOD = function() end
GetSendMailMoney = function() return money end
GetSendMailPrice = function() return Game.postage end
ClearSendMail = function() money, attached = 0, false end
function Game.attach() attached = true end
C_Mail = { IsCommandPending = function() return Game.waiting ~= nil end }

-- What the game does with each one, in order, and `ok` with the rest: `ok`; `failed`, it says so; `silent`, it goes and nothing says it; `lost`, it
-- does not go and nothing says it; `late`, it goes and says it after a minute; `stranger`, it asks first; `blocked`, it wants a press.
SendMail = function(to, subject, body)
    Game.calls[#Game.calls + 1] = { to = to, subject = subject, copper = money }
    if Game.waiting or not Game.mailbox then return end
    local mail = { to = to, subject = subject, copper = money, by = Game.name, at = Game.now, item = attached }
    local how = table.remove(Game.answers, 1) or "ok"
    if how == "blocked" then Game.fire("ADDON_ACTION_BLOCKED", "InfinityBoostTools", "SendMail()") return end
    Game.waiting = mail
    local function goes()
        Game.sent[#Game.sent + 1] = mail
        Game.money = Game.money - mail.copper - Game.postage
        money = 0
        Game.fire("PLAYER_MONEY")
    end
    local function answers() if Game.waiting == mail then Game.waiting = nil Game.fire("MAIL_SEND_SUCCESS") end end
    if how == "ok" then After(0.2, function() goes() answers() end)
    elseif how == "failed" then After(0.2, function() Game.waiting = nil Game.fire("MAIL_FAILED") end)
    elseif how == "silent" then After(0.2, goes)
    elseif how == "late" then After(60, function() goes() answers() end)
    elseif how == "stranger" then
        Game.accept = function() goes() answers() end
        Game.fire("SECURE_TRANSFER_CONFIRM_SEND_MAIL")
    end
end

function Game.open()
    Game.mailbox = true
    MailFrame:Show()
    Game.fire("MAIL_SHOW")
    After(0.3, function() Game.fire("MAIL_INBOX_UPDATE") end)
    Game.pass(1)
end
function Game.close()
    Game.mailbox, Game.waiting = false, nil
    MailFrame:Hide()
    Game.fire("MAIL_CLOSED")
end

-- A mail stays for 30 days since it arrived
GetInboxNumItems = function() return #Game.inbox, #Game.inbox + Game.more end
GetInboxHeaderInfo = function(i)
    local mail = Game.inbox[i]
    return nil, nil, mail.sender, mail.subject, mail.copper, 0, 30 - (Game.now - mail.at) / 86400, mail.items, false, mail.returned, false, true, false
end

-- ------------------------------------------------------------------------------------------------- it begins, and it ends

function Game.login()
    Game.fire("ADDON_LOADED", "InfinityBoostTools")
    Game.loggedIn = true
    Game.fire("PLAYER_LOGIN")
    Game.fire("PLAYER_ENTERING_WORLD", true, false)
    Game.pass(0.1)
end

-- As the file that the game writes: only what is text, a number, yes or no, or a table of those
local function Written(value)
    if type(value) == "table" then
        local parts = {}
        for k, v in pairs(value) do
            if type(v) ~= "function" and type(v) ~= "userdata" then parts[#parts + 1] = "[" .. Written(k) .. "]=" .. Written(v) end
        end
        return "{" .. table.concat(parts, ",") .. "}"
    end
    return type(value) == "string" and string.format("%q", value) or type(value) == "number" and string.format("%.17g", value) or tostring(value)
end
function Game.saved()
    Game.fire("PLAYER_LOGOUT")
    return "InfinityBoostToolsDB = " .. Written(InfinityBoostToolsDB) .. "\nIBMacrosDB = " .. Written(IBMacrosDB)
end
