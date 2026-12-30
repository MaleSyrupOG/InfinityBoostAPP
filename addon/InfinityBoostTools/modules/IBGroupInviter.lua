-- IBGroupInviter - Group invitation management
-- Data model, name parsing, invite list CRUD (Story 2.1)
-- Invitation engine with event-driven state machine (Story 2.2)
-- UI window with progress table (Story 2.3)
local IBTools = LibStub("AceAddon-3.0"):GetAddon("InfinityBoostTools")
local Module = IBTools:NewModule("IBGroupInviter", "AceEvent-3.0", "AceTimer-3.0")

------------------------------------------------------------------------
-- Status Constants
------------------------------------------------------------------------

local INVITE_STATUS = {
    WAITING   = "Waiting",
    INVITED   = "Invited",
    JOINED    = "Joined",
    DECLINED  = "Declined",
    OFFLINE   = "Offline",
    NOT_FOUND = "NotFound",
    OTHER_FACTION = "Other faction",
}

local RealmOfAName = IBTools.RealmOfAName

------------------------------------------------------------------------
-- Name Parsing (Story 2.1)
------------------------------------------------------------------------

--- Parses raw text input into an array of {name, realm, fullName} entries.
--- Accepts one name per line, comma-separated, or mixed. Deduplicates by fullName.
--- Auto-appends current realm if not specified.
function Module:ParseInviteInput(text)
    if not text or text:match("^%s*$") then
        return {}
    end

    local currentRealm = RealmOfAName(GetRealmName())
    local results = {}
    local seen = {}

    -- Split on newlines and commas
    for token in text:gmatch("[^,\n\r]+") do
        token = token:match("^%s*(.-)%s*$") -- trim
        if token ~= "" then
            local name, realm

            -- Try Name-Realm format (lazy match on name, greedy on realm)
            local parsedName, parsedRealm = token:match("^(.-)%s*-%s*(.+)$")
            if parsedName and parsedName ~= "" and parsedRealm and parsedRealm ~= "" then
                name = parsedName:match("^%s*(.-)%s*$")
                realm = RealmOfAName(parsedRealm)
            else
                -- No realm specified — use current realm
                name = token
                realm = currentRealm
            end

            -- Strip spaces from name (WoW names are single words)
            name = name:gsub("%s+", "")

            if name ~= "" then
                local fullName = name .. "-" .. realm
                local key = fullName:lower()
                if not seen[key] then
                    seen[key] = true
                    results[#results + 1] = {
                        name = name,
                        realm = realm,
                        fullName = fullName,
                    }
                end
            end
        end
    end

    return results
end

------------------------------------------------------------------------
-- Invite List Management (Story 2.1)
------------------------------------------------------------------------

--- Creates the invite list from parsed entries. All entries start as Waiting.
--- Whoever invites is in the list of their own order or run: they are in the group already.
--- Who plays the other faction does not wait for an invite: the game may refuse it, unless they are BattleTag friends. The import says
--- the faction of each one, if they have said it. A name that a person writes has none, and is invited.
function Module:BuildInviteList(parsedEntries)
    local me = IBTools:WhoAmI():lower()
    local mine = (UnitFactionGroup("player") or ""):lower()
    if mine ~= "alliance" and mine ~= "horde" then mine = nil end -- a Pandaren who has not chosen yet
    self.inviteList = {}
    for _, entry in ipairs(parsedEntries) do
        if entry.fullName:lower() ~= me then
            local theirs = self.factions[entry.fullName:lower()]
            self.inviteList[#self.inviteList + 1] = {
                name = entry.name,
                realm = entry.realm,
                fullName = entry.fullName,
                status = mine and theirs and theirs ~= mine and INVITE_STATUS.OTHER_FACTION or INVITE_STATUS.WAITING,
                invitedAt = nil,
            }
        end
    end
    return self.inviteList
end

--- Says once who is not invited and how they get in.
function Module:TellOtherFaction()
    local names = {}
    for _, entry in ipairs(self.inviteList) do
        if entry.status == INVITE_STATUS.OTHER_FACTION then names[#names + 1] = entry.fullName end
    end
    if #names == 0 then return end
    local other = UnitFactionGroup("player") == "Horde" and "Alliance" or "Horde"
    print(IBTools.colorString .. " [Group Inviter] Not invited, because they play " .. other .. ": " .. table.concat(names, ", ")
        .. ". The game may not let you invite them: put your group in the Group Finder and they apply to it, or become BattleTag friends and invite them by hand.")
end

--- Finds an invite entry by fullName (case-insensitive).
function Module:GetInviteEntry(fullName)
    if not fullName then return nil end
    local key = fullName:lower()
    for _, entry in ipairs(self.inviteList) do
        if entry.fullName:lower() == key then
            return entry
        end
    end
    return nil
end

--- Updates the status of an invite entry and records the timestamp.
--- Returns false if entry not found or status is invalid.
function Module:SetEntryStatus(fullName, status)
    -- Validate status against known constants
    local valid = false
    for _, v in pairs(INVITE_STATUS) do
        if v == status then valid = true; break end
    end
    if not valid then return false end

    local entry = self:GetInviteEntry(fullName)
    if not entry then return false end

    entry.status = status
    if status == INVITE_STATUS.INVITED then
        entry.invitedAt = time()
    end
    return true
end

--- Returns aggregate stats for the current invite list.
function Module:GetInviteStats()
    local stats = {
        total = #self.inviteList,
        waiting = 0,
        invited = 0,
        joined = 0,
        declined = 0,
        offline = 0,
        notFound = 0,
        otherFaction = 0,
    }
    for _, entry in ipairs(self.inviteList) do
        if entry.status == INVITE_STATUS.WAITING then
            stats.waiting = stats.waiting + 1
        elseif entry.status == INVITE_STATUS.INVITED then
            stats.invited = stats.invited + 1
        elseif entry.status == INVITE_STATUS.JOINED then
            stats.joined = stats.joined + 1
        elseif entry.status == INVITE_STATUS.DECLINED then
            stats.declined = stats.declined + 1
        elseif entry.status == INVITE_STATUS.OFFLINE then
            stats.offline = stats.offline + 1
        elseif entry.status == INVITE_STATUS.NOT_FOUND then
            stats.notFound = stats.notFound + 1
        elseif entry.status == INVITE_STATUS.OTHER_FACTION then
            stats.otherFaction = stats.otherFaction + 1
        end
    end
    stats.failed = stats.declined + stats.offline + stats.notFound
    return stats
end

--- Returns array of entries with failed status (Declined, Offline, NotFound).
function Module:GetFailedEntries()
    local failed = {}
    for _, entry in ipairs(self.inviteList) do
        if entry.status == INVITE_STATUS.DECLINED
            or entry.status == INVITE_STATUS.OFFLINE
            or entry.status == INVITE_STATUS.NOT_FOUND then
            failed[#failed + 1] = entry
        end
    end
    return failed
end

------------------------------------------------------------------------
-- Invitation Engine (Story 2.2)
------------------------------------------------------------------------

--- System message patterns for invite response detection (English client).
local SYSTEM_MSG_PATTERNS = {
    { pattern = "(.+) declines your group invitation", status = INVITE_STATUS.DECLINED },
    { pattern = "(.+) is already in a group", status = INVITE_STATUS.DECLINED },
    { pattern = "(.+) is not online", status = INVITE_STATUS.OFFLINE },
    { pattern = "No player named '(.+)' is currently playing", status = INVITE_STATUS.NOT_FOUND },
}

--- Checks if the group is at capacity.
--- Returns true if full (party=5, raid=40).
function Module:CheckGroupFull()
    local numMembers = GetNumGroupMembers()
    if numMembers == 0 then return false end -- solo, not in group yet
    local maxSize = IsInRaid() and 40 or 5
    return numMembers >= maxSize
end

--- How many people of the list can still come. The ones of the other faction come by themselves.
local function ToCome(list)
    local waiting, invited, others = 0, 0, 0
    for _, entry in ipairs(list) do
        if entry.status == INVITE_STATUS.WAITING then
            waiting = waiting + 1
        elseif entry.status == INVITE_STATUS.INVITED then
            invited = invited + 1
        elseif entry.status == INVITE_STATUS.OTHER_FACTION then
            others = others + 1
        end
    end
    return waiting, invited, others
end

--- More people than a party takes, like the ones of a raid run: the party is turned into a raid, and the others are invited then.
--- The game does it only for the leader, once somebody has accepted. Until then a party takes four invitations.
--- Returns true while the next one has to wait. ConvertToRaid is what the button of the raid window of the game calls, and oRA3 calls it
--- from a timer as here. It was not seen in the real game.
function Module:WaitForRaid()
    if IsInRaid() then return false end
    local waiting, invited, others = ToCome(self.inviteList)
    local here = math.max(GetNumGroupMembers(), 1)
    if here + invited + waiting + others <= 5 then return false end

    if IsInGroup() and UnitIsGroupLeader("player") then
        C_PartyInfo.ConvertToRaid()
        return true
    end
    if IsInGroup() and not self.toldWhoLeads then
        self.toldWhoLeads = true
        print(IBTools.colorString .. " [Group Inviter] More than 5 people have to come: only the leader of the party can turn it into a raid.")
    end
    return here + invited >= 5
end

--- Registers events for tracking invite responses.
function Module:RegisterInviteEvents()
    self:RegisterEvent("GROUP_ROSTER_UPDATE", "OnGroupRosterUpdate")
    self:RegisterEvent("CHAT_MSG_SYSTEM", "OnSystemMessage")
end

--- Unregisters invite tracking events.
function Module:UnregisterInviteEvents()
    self:UnregisterEvent("GROUP_ROSTER_UPDATE")
    self:UnregisterEvent("CHAT_MSG_SYSTEM")
end

--- Starts the sequential invitation process. Cancels any existing process first.
function Module:StartInviting()
    if #self.inviteList == 0 then
        local cs = IBTools.colorString
        print(cs .. " [Group Inviter] No players to invite.")
        return
    end

    -- Cancel existing process if re-entering (e.g., from ReinviteFailedEntries)
    if self.inviteInProgress then
        if self.inviteTimer then
            self:CancelTimer(self.inviteTimer)
            self.inviteTimer = nil
        end
        self:UnregisterInviteEvents()
    end

    self.inviteInProgress = true
    self.invitePaused = false
    self.toldWhoLeads = false
    self:RegisterInviteEvents()

    local cs = IBTools.colorString
    local stats = self:GetInviteStats()
    if stats.waiting == 0 then -- all of them play the other faction
        self:CheckCompletion()
        return
    end
    print(cs .. " [Group Inviter] Starting invites for " .. stats.waiting .. " player(s)...")

    self:InviteNextEntry()
end

--- Finds and invites the next Waiting entry. Schedules itself with 0.5s delay.
function Module:InviteNextEntry()
    if not self.inviteInProgress or self.invitePaused then return end

    if self:WaitForRaid() then
        self.inviteTimer = self:ScheduleTimer(function()
            self.inviteTimer = nil
            self:InviteNextEntry()
        end, 1)
        return
    end

    -- Check group capacity
    if self:CheckGroupFull() then
        self.invitePaused = true
        local numMembers = GetNumGroupMembers()
        local maxSize = IsInRaid() and 40 or 5
        local cs = IBTools.colorString
        print(cs .. " [Group Inviter] Group full (" .. numMembers .. "/" .. maxSize .. "). Pausing.")
        return
    end

    -- Find next Waiting entry
    local nextEntry = nil
    for _, entry in ipairs(self.inviteList) do
        if entry.status == INVITE_STATUS.WAITING then
            nextEntry = entry
            break
        end
    end

    if not nextEntry then
        -- No more Waiting entries — dispatch complete, but events continue monitoring
        return
    end

    -- Send invite
    C_PartyInfo.InviteUnit(nextEntry.fullName)
    self:SetEntryStatus(nextEntry.fullName, INVITE_STATUS.INVITED)

    -- Track invite stats
    local stats = IBTools.db.char.stats
    stats.invitesSentToday = (stats.invitesSentToday or 0) + 1
    stats.invitesSentTotal = (stats.invitesSentTotal or 0) + 1

    local cs = IBTools.colorString
    print(cs .. " [Group Inviter] Invited: " .. nextEntry.fullName)

    -- Refresh UI if window visible (Story 2.3 will implement)
    if self.inviteWindow and self.inviteWindow:IsShown() and self.RefreshInviteTable then
        self:RefreshInviteTable()
    end

    -- Schedule next invite after 0.5s delay
    self.inviteTimer = self:ScheduleTimer(function()
        self.inviteTimer = nil
        self:InviteNextEntry()
    end, 0.5)
end

--- Pauses the invitation process. Events continue tracking responses.
function Module:PauseInviting()
    if not self.inviteInProgress then return end
    self.invitePaused = true
    if self.inviteTimer then
        self:CancelTimer(self.inviteTimer)
        self.inviteTimer = nil
    end
    local cs = IBTools.colorString
    print(cs .. " [Group Inviter] Paused.")
end

--- Resumes a paused invitation process.
function Module:ResumeInviting()
    if not self.inviteInProgress then return end
    self.invitePaused = false
    local cs = IBTools.colorString
    print(cs .. " [Group Inviter] Resumed.")
    self:InviteNextEntry()
end

--- Cancels the invitation process entirely.
function Module:CancelInviting()
    if not self.inviteInProgress then return end
    if self.inviteTimer then
        self:CancelTimer(self.inviteTimer)
        self.inviteTimer = nil
    end
    self:UnregisterInviteEvents()
    self.inviteInProgress = false
    self.invitePaused = false
    local cs = IBTools.colorString
    print(cs .. " [Group Inviter] Cancelled.")
end

--- Resets all failed entries to Waiting and restarts inviting.
function Module:ReinviteFailedEntries()
    local failed = self:GetFailedEntries()
    if #failed == 0 then
        local cs = IBTools.colorString
        print(cs .. " [Group Inviter] No failed entries to reinvite.")
        return
    end
    for _, entry in ipairs(failed) do
        -- Direct reset (bypasses SetEntryStatus intentionally — clearing timestamps, not setting them)
        entry.status = INVITE_STATUS.WAITING
        entry.invitedAt = nil
    end
    local cs = IBTools.colorString
    print(cs .. " [Group Inviter] Reset " .. #failed .. " failed entry(s) for reinvite.")
    self:StartInviting()
end

--- CHAT_MSG_SYSTEM handler — detects invite response messages.
function Module:OnSystemMessage(event, message)
    if not self.inviteInProgress or not message then return end

    for _, msgPattern in ipairs(SYSTEM_MSG_PATTERNS) do
        local playerName = message:match(msgPattern.pattern)
        if playerName then
            -- Try exact fullName match first, then name-only match
            local matched = false
            for _, entry in ipairs(self.inviteList) do
                if entry.status == INVITE_STATUS.INVITED then
                    if entry.fullName:lower() == playerName:lower()
                        or entry.name:lower() == playerName:lower() then
                        self:SetEntryStatus(entry.fullName, msgPattern.status)
                        matched = true
                        break
                    end
                end
            end

            if matched then
                -- Refresh UI if visible
                if self.inviteWindow and self.inviteWindow:IsShown() and self.RefreshInviteTable then
                    self:RefreshInviteTable()
                end
                self:CheckCompletion()
            end
            return
        end
    end
end

--- GROUP_ROSTER_UPDATE handler — detects players who joined the group.
function Module:OnGroupRosterUpdate()
    if not self.inviteInProgress then return end

    local numMembers = GetNumGroupMembers()
    if numMembers <= 1 then return end

    local changed = false
    local inRaid = IsInRaid()

    for i = 1, numMembers do
        local memberName, memberFullName
        if inRaid then
            -- GetRaidRosterInfo returns "Name" (same-realm) or "Name-Realm" (cross-realm)
            local raidName = GetRaidRosterInfo(i)
            if raidName then
                memberName = raidName:match("^(.-)%-") or raidName
                memberFullName = raidName
            end
        else
            local unit
            if i < numMembers then
                unit = "party" .. i
            else
                unit = "player"
            end
            -- UnitName returns (name, realm) — realm is nil for same-realm
            local name, realm = UnitName(unit)
            if name then
                memberName = name
                if realm and realm ~= "" then
                    memberFullName = name .. "-" .. RealmOfAName(realm)
                else
                    memberFullName = name
                end
            end
        end

        if memberName then
            for _, entry in ipairs(self.inviteList) do
                if entry.status == INVITE_STATUS.INVITED or entry.status == INVITE_STATUS.OTHER_FACTION then
                    if entry.fullName:lower() == memberFullName:lower()
                        or entry.name:lower() == memberName:lower() then
                        self:SetEntryStatus(entry.fullName, INVITE_STATUS.JOINED)
                        changed = true
                    end
                end
            end
        end
    end

    if changed then
        -- Refresh UI if visible
        if self.inviteWindow and self.inviteWindow:IsShown() and self.RefreshInviteTable then
            self:RefreshInviteTable()
        end
        self:CheckCompletion()

        -- Check if group full after joins — auto-pause if needed. Not one that is going to be a raid
        if self:CheckGroupFull() and not self.invitePaused and not (UnitIsGroupLeader("player") and self:WaitForRaid()) then
            self.invitePaused = true
            local maxSize = inRaid and 40 or 5
            local cs = IBTools.colorString
            print(cs .. " [Group Inviter] Group full (" .. numMembers .. "/" .. maxSize .. "). Pausing.")
        end
    end
end

--- Checks if all entries have reached a terminal state.
function Module:CheckCompletion()
    local stats = self:GetInviteStats()
    -- Terminal states: Joined + Declined + Offline + NotFound + Other faction, who can come later and nobody waits for them
    local terminal = stats.joined + stats.failed + stats.otherFaction
    if terminal >= stats.total then
        self:UnregisterInviteEvents()
        if self.inviteTimer then
            self:CancelTimer(self.inviteTimer)
            self.inviteTimer = nil
        end
        self.inviteInProgress = false
        self.invitePaused = false
        self:UpdateInviteButtonStates() -- other names can be there already

        local cs = IBTools.colorString
        print(cs .. " [Group Inviter] Complete. " .. stats.joined .. " joined, " .. stats.failed .. " failed"
            .. (stats.otherFaction > 0 and ", " .. stats.otherFaction .. " of the other faction." or "."))
    end
end

------------------------------------------------------------------------
-- UI: Invitation Window (Story 2.3)
------------------------------------------------------------------------

--- Status → color mapping for table display.
local STATUS_COLORS = {
    [INVITE_STATUS.WAITING]   = { r = 0.5, g = 0.5, b = 0.5, a = 1.0 },
    [INVITE_STATUS.INVITED]   = { r = 1.0, g = 1.0, b = 0.0, a = 1.0 },
    [INVITE_STATUS.JOINED]    = { r = 0.0, g = 1.0, b = 0.0, a = 1.0 },
    [INVITE_STATUS.DECLINED]  = { r = 1.0, g = 0.0, b = 0.0, a = 1.0 },
    [INVITE_STATUS.OFFLINE]   = { r = 1.0, g = 0.53, b = 0.0, a = 1.0 },
    [INVITE_STATUS.NOT_FOUND] = { r = 1.0, g = 0.0, b = 0.0, a = 1.0 },
    [INVITE_STATUS.OTHER_FACTION] = { r = 1.0, g = 0.53, b = 0.0, a = 1.0 },
}

--- Formats elapsed seconds since invitedAt as "M:SS".
local function FormatElapsed(invitedAt)
    if not invitedAt then return "" end
    local elapsed = time() - invitedAt
    if elapsed < 0 then elapsed = 0 end
    local mins = math.floor(elapsed / 60)
    local secs = elapsed % 60
    return string.format("%d:%02d", mins, secs)
end

--- Builds the invite window UI. Called once, reused by Toggle.
function Module:DrawInviteWindow()
    local UI = IBTools.UI

    local window = UI:Window(UIParent, 450, 400, "|cff00d4ffInfinityBoost|r Group Inviter")
    IBTools:RegisterWindow(window, "groupinviter")
    window:SetClampedToScreen(true)

    -- ESC registration
    _G["IBGroupInviterWindow"] = window
    tinsert(UISpecialFrames, "IBGroupInviterWindow")

    -- Resizable with ScrollTable row recalculation
    IBTools:MakeWindowResizable(window, {
        positionKey = "groupinviter",
        minW = 450, minH = 400, maxW = 600, maxH = 600,
        onResize = function(frame, w, h)
            if Module.inviteScrollTable then
                local TOP_OFFSET = 213
                local BOTTOM_MARGIN = 40
                local newRows = math.max(3, math.floor((h - TOP_OFFSET - BOTTOM_MARGIN) / 18))
                if newRows ~= Module.inviteScrollTable.numberOfRows then
                    Module.inviteScrollTable:SetDisplayRows(newRows, 18)
                end
                IBTools:ScaleScrollTableColumns(Module.inviteScrollTable, w - 30)
            end
        end,
    })

    local contentWidth = 420
    local yOffset = -35

    -- Name input label + field
    local inputLabel = UI:Label(window, "Paste names: one per line or comma-separated (Name or Name-Realm):", nil, nil, contentWidth, 14)
    inputLabel:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)
    yOffset = yOffset - 18

    local nameInput = UI:MultiLineBox(window, contentWidth, 80)
    nameInput:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)
    yOffset = yOffset - 88

    -- Re-evaluate button states when user types
    nameInput.editBox:HookScript("OnTextChanged", function(_, userInput)
        if not userInput then return end
        self:UpdateInviteButtonStates()
    end)

    -- Action buttons row
    local btnHeight = 22
    local btnSpacing = 6

    local parseBtn = UI:Button(window, 110, btnHeight, "Parse & Invite")
    parseBtn:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)
    parseBtn:SetScript("OnClick", function()
        local text = nameInput.editBox:GetText() or ""
        local parsed = self:ParseInviteInput(text)
        if #parsed == 0 then
            local cs = IBTools.colorString
            print(cs .. " [Group Inviter] No valid names found in input.")
            return
        end
        self:BuildInviteList(parsed)
        self:TellOtherFaction()
        self:StartInviting()
        self:RefreshInviteTable()
    end)

    self.parseBtn = parseBtn

    local pauseBtn = UI:Button(window, 80, btnHeight, "Pause")
    pauseBtn:SetPoint("LEFT", parseBtn, "RIGHT", btnSpacing, 0)
    pauseBtn:SetScript("OnClick", function()
        if self.invitePaused then
            self:ResumeInviting()
        else
            self:PauseInviting()
        end
        self:UpdateInviteButtonStates()
    end)

    local cancelBtn = UI:Button(window, 80, btnHeight, "Cancel")
    cancelBtn:SetPoint("LEFT", pauseBtn, "RIGHT", btnSpacing, 0)
    cancelBtn:SetScript("OnClick", function()
        self:CancelInviting()
        -- Preserve invite list to show final state (don't clear)
        self:RefreshInviteTable()
    end)

    yOffset = yOffset - 32

    -- Progress header
    local progressLabel = UI:Label(window, "Progress: 0/0 joined", nil, nil, contentWidth, 14)
    progressLabel:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)
    yOffset = yOffset - 40  -- 14px label + ~20px ScrollTable built-in header row + padding

    -- Progress table (ScrollTable renders its own header row above data rows)
    local columns = {
        { name = "Name", index = "name", width = 200, align = "LEFT" },
        {
            name = "Status", index = "statusText", width = 100, align = "CENTER",
            color = function(st, value, rowData, columnData)
                return rowData._statusColor or STATUS_COLORS[INVITE_STATUS.WAITING]
            end,
        },
        { name = "Time", index = "elapsed", width = 80, align = "CENTER" },
    }

    local scrollTable = UI:ScrollTable(window, columns, 8, 18)
    scrollTable:SetPoint("TOPLEFT", window, "TOPLEFT", 15, yOffset)
    scrollTable:SetPoint("TOPRIGHT", window, "TOPRIGHT", -15, yOffset)

    -- Reinvite Failed button (below table)
    local reinviteBtn = UI:Button(window, 120, btnHeight, "Reinvite Failed")
    reinviteBtn:SetPoint("BOTTOMLEFT", window, "BOTTOMLEFT", 15, 12)
    reinviteBtn:SetScript("OnClick", function()
        self:ReinviteFailedEntries()
        -- ReinviteFailedEntries → StartInviting → InviteNextEntry already refreshes table
    end)

    -- Store references
    self.inviteWindow = window
    self.nameInput = nameInput
    self.parseBtn = parseBtn
    self.pauseBtn = pauseBtn
    self.cancelBtn = cancelBtn
    self.reinviteBtn = reinviteBtn
    self.progressLabel = progressLabel
    self.inviteScrollTable = scrollTable
end

--- Builds table data array from the current invite list.
function Module:BuildInviteTableData()
    local data = {}
    for _, entry in ipairs(self.inviteList) do
        data[#data + 1] = {
            name = entry.fullName,
            statusText = entry.status,
            elapsed = FormatElapsed(entry.invitedAt),
            _statusColor = STATUS_COLORS[entry.status] or STATUS_COLORS[INVITE_STATUS.WAITING],
        }
    end
    return data
end

--- Refreshes the invite progress table, header, and button states.
--- Schedules a 1s auto-refresh timer to keep elapsed time column live.
function Module:RefreshInviteTable()
    if not self.inviteScrollTable then return end

    local data = self:BuildInviteTableData()
    self.inviteScrollTable:SetData(data)

    -- Update progress header
    local stats = self:GetInviteStats()
    if self.progressLabel then
        self.progressLabel:SetText("Progress: " .. stats.joined .. "/" .. stats.total .. " joined")
    end

    self:UpdateInviteButtonStates()

    -- Auto-refresh timer for elapsed time column (1s interval while in progress + window shown)
    if self.tableRefreshTimer then
        self:CancelTimer(self.tableRefreshTimer)
        self.tableRefreshTimer = nil
    end
    if self.inviteInProgress and self.inviteWindow and self.inviteWindow:IsShown() then
        self.tableRefreshTimer = self:ScheduleTimer(function()
            self.tableRefreshTimer = nil
            if self.inviteInProgress and self.inviteWindow and self.inviteWindow:IsShown() then
                self:RefreshInviteTable()
            end
        end, 1.0)
    end
end

--- Updates button enabled/disabled states based on current process state.
function Module:UpdateInviteButtonStates()
    local hasInput = self.nameInput and (self.nameInput.editBox:GetText() or "") ~= ""
    local inProgress = self.inviteInProgress
    local isPaused = self.invitePaused
    local hasFailed = #self:GetFailedEntries() > 0

    if self.parseBtn then
        if hasInput and not inProgress then
            self.parseBtn:Enable()
        else
            self.parseBtn:Disable()
        end
    end

    if self.pauseBtn then
        if inProgress then
            self.pauseBtn:Enable()
            self.pauseBtn:SetText(isPaused and "Resume" or "Pause")
        else
            self.pauseBtn:Disable()
            self.pauseBtn:SetText("Pause")
        end
    end

    if self.cancelBtn then
        if inProgress then
            self.cancelBtn:Enable()
        else
            self.cancelBtn:Disable()
        end
    end

    if self.reinviteBtn then
        if hasFailed and not inProgress then
            self.reinviteBtn:Enable()
        else
            self.reinviteBtn:Disable()
        end
    end
end

------------------------------------------------------------------------
-- Module Lifecycle
------------------------------------------------------------------------

function Module:OnInitialize()
end

function Module:OnEnable()
    -- Runtime state (session-only, not persisted)
    self.inviteList = {}
    self.factions = {} -- of who came in the last import, by their name
    self.inviteWindow = nil
    self.inviteInProgress = false
    self.invitePaused = false
    self.inviteTimer = nil
    self.tableRefreshTimer = nil

    local cs = IBTools.colorString
    print(cs .. " [Group Inviter] loaded.")
end

function Module:OnDisable()
    -- Cancel active invite process if running
    if self.inviteInProgress then
        if self.inviteTimer then
            self:CancelTimer(self.inviteTimer)
            self.inviteTimer = nil
        end
        self:UnregisterInviteEvents()
    end
    if self.tableRefreshTimer then
        self:CancelTimer(self.tableRefreshTimer)
        self.tableRefreshTimer = nil
    end
    self.inviteList = {}
    self.inviteInProgress = false
    self.invitePaused = false
end

--- Toggles the inviter window. Called by /ib invite dispatch.
--- Pre-fill the name input box with a list of names.
--- Called by IBMacros ProcessImport routing for [IBOrder:1] and [IBRoster:1].
--- @param names table Array of "Name-Realm" strings
--- @param factions table|nil The faction of each one, "alliance" or "horde", in the same place. A text of before 1.6.0 has none
function Module:PreFillNames(names, factions)
    if not names or #names == 0 then return end
    self.factions = {}
    for i, name in ipairs(names) do
        local who = factions and factions[i] and self:ParseInviteInput(name)[1]
        if who then self.factions[who.fullName:lower()] = factions[i] end
    end
    -- Ensure window exists
    if not self.inviteWindow then
        self:DrawInviteWindow()
    end
    if self.nameInput and self.nameInput.editBox then
        self.nameInput.editBox:SetText(table.concat(names, "\n"))
        self:UpdateInviteButtonStates() -- the box says only what a person types, and this is not: the button was off if the window was open before
    end
end

function Module:Toggle()
    if self.inviteWindow and self.inviteWindow:IsShown() then
        self.inviteWindow:Hide()
        return
    end

    if not self.inviteWindow then
        self:DrawInviteWindow()
    end

    -- On open: refresh if invite in progress, otherwise reset input
    if self.inviteInProgress then
        self:RefreshInviteTable()
    else
        if self.nameInput then
            self.nameInput.editBox:SetText("")
        end
        self.factions = {}
        if self.inviteScrollTable then
            self.inviteScrollTable:SetData({})
        end
        if self.progressLabel then
            self.progressLabel:SetText("Progress: 0/0 joined")
        end
        self:UpdateInviteButtonStates()
    end

    self.inviteWindow:Show()
end
