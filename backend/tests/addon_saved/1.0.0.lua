-- What the first version of the addon in this repository, 1.0.0 of March of 2026, writes with two macros: its own files, over
-- addon_game.lua. That version asked its library for something that is not there (GetParent), so its macros were given it to be saved.
InfinityBoostToolsDB = {["char"]={["Brunobank - Ragnaros"]={["stats"]={["macrosSentTotal"]=7},["windowPositions"]={["macro"]={[1]="CENTER",[2]="CENTER",[3]=10,[4]=20}}}},["global"]={["minimapIcon"]={["hide"]=true},["macroSettings"]={["defaultCooldown"]=45},["macro"]={[1]={["channels"]={[1]="Trade"},["isMainMacro"]=true,["createdAt"]=1772700000,["icon"]="",["enabled"]=true,["tags"]={[1]="m+"},["macro"]="local pname = UnitName(\"player\")\
local __msg = \"WTS Mythic+ 10, fast and safe! Whisper \" .. pname .. \"!\"\
if type(__msg) ~= 'string' then __msg = tostring(__msg or '') end\
SendChatMessage(__msg, \"CHANNEL\", nil, GetChannelName(\"Trade\"))",["text"]="WTS Mythic+ 10, fast and safe! Whisper <pname>!",["defaultCD"]=90,["countdown"]=0,["id"]="3dc4723c",["localvars"]="local pname = UnitName(\"player\")",["channel"]="Trade",["macrotext"]="WTS Mythic+ 10, fast and safe! Whisper ..pname..!",["charactercount"]=234,["useCount"]=0},[2]={["channels"]={[1]="Trade"},["isMainMacro"]=false,["createdAt"]=1772700000,["icon"]="",["enabled"]=true,["tags"]={},["macro"]="\
local __msg = \"Vendo el Palacio del Sueño\"\
if type(__msg) ~= 'string' then __msg = tostring(__msg or '') end\
SendChatMessage(__msg, \"SAY\")",["text"]="Vendo el Palacio del Sueño",["defaultCD"]=60,["countdown"]=0,["id"]="901e45cc",["localvars"]="",["channel"]="Say",["macrotext"]="Vendo el Palacio del Sueño",["charactercount"]=140,["useCount"]=0}}},["profileKeys"]={["Brunobank - Ragnaros"]="Default"}}
IBMacrosDB = {["syncPassword"]="ourword",["syncInterval"]=3}
