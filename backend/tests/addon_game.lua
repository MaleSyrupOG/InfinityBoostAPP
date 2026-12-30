-- A small copy of the functions of the game that the addon uses: the mail, the money, the time, the saved variables, whom it invites and
-- what it says, and frames that draw nothing. tests/addon.py runs the real files of the addon over it. What the mail of the game does is
-- written in addon/InfinityBoostTools/modules/IBMailSender.lua, with where it was read: nothing of this was seen in the real one.

Game = {
    now = 1798600000, money = 0, name = "Brunobank", realm = "Ragnaros", postage = 30,
    mailbox = false, inbox = {}, more = 0, sent = {}, said = {}, answers = {}, waiting = nil, popups = {}, calls = {},
    group = {}, invited = {}, raid = false, leads = true, converted = 0, chat = {}, whispers = {},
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

local numbers = { GetWidth = 400, GetHeight = 300, GetStringWidth = 50, GetStringHeight = 14, GetFrameLevel = 1, GetNumPoints = 0, GetScale = 1,
    GetEffectiveScale = 1, GetVerticalScroll = 0, GetVerticalScrollRange = 0, GetValue = 0, GetAlpha = 1, GetLeft = 0, GetTop = 0, GetRight = 0,
    GetBottom = 0, GetNumLetters = 0, GetCursorPosition = 0, GetID = 0 }
local Frame = {}

local function NewFrame(kind, parent)
    local frame = { kind = kind, parent = parent, scripts = {}, events = {}, shown = true, enabled = true, written = "" }
    frames[#frames + 1] = frame
    return setmetatable(frame, { __index = function(_, name)
        if Frame[name] then return Frame[name] end
        if numbers[name] then return function() return numbers[name] end end
        -- Any other method of a frame does nothing. A field that nobody wrote is not there
        if type(name) == "string" and name:match("^[A-Z]") then return function() end end
    end })
end

function Frame:SetScript(name, what) self.scripts[name] = what end
function Frame:GetScript(name) return self.scripts[name] end
function Frame:HasScript() return true end
function Frame:HookScript(name, what)
    local before = self.scripts[name]
    self.scripts[name] = before and function(...) before(...) what(...) end or what
end
function Frame:Run(name, ...) if self.scripts[name] then return self.scripts[name](self, ...) end end
function Frame:RegisterEvent(name) self.events[name] = true end
function Frame:UnregisterEvent(name) self.events[name] = nil end
function Frame:UnregisterAllEvents() self.events = {} end
function Frame:Show() local was = self.shown self.shown = true if not was then self:Run("OnShow") end end
function Frame:Hide() local was = self.shown self.shown = false if was then self:Run("OnHide") end end
function Frame:SetShown(yes) if yes then self:Show() else self:Hide() end end
function Frame:IsShown() return self.shown end
function Frame:IsVisible() return self.shown end
function Frame:Enable() self.enabled = true end
function Frame:Disable() self.enabled = false end
function Frame:SetEnabled(yes) self.enabled = yes and true or false end
function Frame:IsEnabled() return self.enabled end
function Frame:Click() if self.enabled then self:Run("OnClick", "LeftButton") end end
function Frame:SetText(text) self.written = tostring(text or "") self:Run("OnTextChanged", false) end
function Frame:SetMaxLetters(most) self.most = most > 0 and most or nil end
function Frame:Paste(text) self.written = self.most and text:sub(1, self.most) or text self:Run("OnTextChanged", true) end
function Frame:GetText() return self.written end
function Frame:SetFormattedText(...) self:SetText(string.format(...)) end
function Frame:GetParent() return self.parent end
function Frame:GetFont() return "Fonts\\FRIZQT__.TTF", 12, "" end
function Frame:GetPoint() end
function Frame:GetMinMaxValues() return 0, 100 end
function Frame:GetChildren() end
function Frame:GetName() end
function Frame:GetChecked() return self.checked end
function Frame:SetChecked(yes) self.checked = yes end
function Frame:CreateTexture() return NewFrame("Texture", self) end
function Frame:CreateFontString() return NewFrame("FontString", self) end
function Frame:CreateAnimationGroup() return NewFrame("AnimationGroup", self) end
function Frame:CreateAnimation() return NewFrame("Animation", self) end
function Frame:GetFontString() self.label = self.label or NewFrame("FontString", self) return self.label end
function Frame:GetNormalTexture() return NewFrame("Texture", self) end
Frame.GetPushedTexture, Frame.GetHighlightTexture, Frame.GetDisabledTexture = Frame.GetNormalTexture, Frame.GetNormalTexture, Frame.GetNormalTexture
Frame.GetThumbTexture, Frame.GetCheckedTexture, Frame.GetStatusBarTexture = Frame.GetNormalTexture, Frame.GetNormalTexture, Frame.GetNormalTexture

CreateFrame = function(kind, name, parent)
    local frame = NewFrame(kind, parent)
    if name then _G[name] = frame end
    return frame
end
UIParent, Minimap, GameTooltip, DEFAULT_CHAT_FRAME = NewFrame("Frame"), NewFrame("Frame"), NewFrame("GameTooltip"), NewFrame("Frame")
ChatFontNormal = NewFrame("Font")
for _, name in ipairs({ "Normal", "NormalSmall", "NormalLarge", "Highlight", "HighlightSmall", "HighlightLarge", "Disable" }) do
    _G["GameFont" .. name] = NewFrame("Font")
end
UISpecialFrames, SlashCmdList, StaticPopupDialogs, ColorPickerFrame = {}, {}, {}, NewFrame("Frame")
StaticPopup_Show = function(name, ...) Game.popups[#Game.popups + 1] = { name = name, text = string.format(StaticPopupDialogs[name].text, ...) } end
function Game.press(yes)
    local dialog = StaticPopupDialogs[table.remove(Game.popups).name]
    local what = yes and dialog.OnAccept or dialog.OnCancel
    if what then what() end
end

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
    for _, frame in ipairs({ unpack(frames) }) do if frame.events[event] then frame:Run("OnEvent", event, ...) end end
end

-- ---------------------------------------------------------------------------------------------- who, where and with what

IsLoggedIn = function() return Game.loggedIn end
GetRealmName = function() return Game.realm end
GetNormalizedRealmName = function() return (Game.realm:gsub("[%s%-]", "")) end
UnitFactionGroup, UnitClass, UnitRace = function() return "Horde", "Horde" end, function() return "Mage", "MAGE", 8 end, function() return "Orc", "Orc" end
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
C_Item = { GetItemInfo = function(id) return "Item " .. id, "[Item " .. id .. "]" end }
GetCursorPosition, IsMouseButtonDown, IsShiftKeyDown = function() return 0, 0 end, function() return Game.pressed end, function() return false end
RAID_CLASS_COLORS, CUSTOM_CLASS_COLORS, LE_PARTY_CATEGORY_HOME = {}, nil, 1
Enum = {}

-- --------------------------------------------------------------------------------------------------------- the mail

MailFrame = NewFrame("Frame")
MailFrame.shown = false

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
    Game.mailbox, MailFrame.shown = true, true
    Game.fire("MAIL_SHOW")
    After(0.3, function() Game.fire("MAIL_INBOX_UPDATE") end)
    Game.pass(1)
end
function Game.close() Game.mailbox, MailFrame.shown, Game.waiting = false, false, nil Game.fire("MAIL_CLOSED") end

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
