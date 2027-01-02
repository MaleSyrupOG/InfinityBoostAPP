"""The windows of the addon (addon/InfinityBoostTools/modules/IBUI.lua and the modules that use it), as a person uses them: with the mouse, the
keys and what is on the screen, over the copy of the game of addon_game.lua. It draws nothing, but it knows where each thing is, what covers
what and which methods a frame has.

Covers:
- Every window opens with its command or its button, whole on the screen, and stays there. Nothing covers what can be pressed. Its X and Escape
  close it, and it opens where it was left and as big as it was left, with the rows that it takes, also as an older version left it
- The window that somebody touched last, or asked for, is whole over the others, and what is below it is not read through it
- Every button that can be pressed does it without an error, and each one does what it says
- What is written or pasted goes in and out of the boxes whole. A long text scrolls with who writes it
- The table: 500 rows with the frames of a few, the right ones when it scrolls, sorted by a column, with the light, the colours and the
  selection on the right row, and new data while it is open
- It looks as it did: the colours, the sizes and the fonts were measured with the library that it had before

Its look in the real game was not seen: nobody can know it from here.
"""

from __future__ import annotations

import re

import pytest

from tests.addon import FOLDER, Addon, coded, gold_list
from tests.test_addon import ONE_MACRO, TWO_MACROS

MACROS, EDITOR = "IBMacrosMainWindow", "IBMacrosEditorWindow"
# How each one is opened, and the name with which its place is written down (some have none). "Window: Button" is to press it there
WINDOWS = {
    "IBCopyDialog": (["/ib verify"], None),
    MACROS: (["/ib macro"], "macros"),
    EDITOR: (["/ib macro", f"{MACROS}: Add Macro"], "macroeditor"),
    "IBMacrosParamDialog": (["/ib macro", f"{MACROS}: Add Macro", f"{EDITOR}: Insert Variable", "IBMacrosVarDropdown: Item (Item ID)"], None),
    "IBMacroTemplatesWindow": (["/ib macro", f"{MACROS}: Templates"], None),
    "IBMacrosSyncSettings": (["/ib macro", f"{MACROS}: Sync, with the right button"], None),
    "IBMacrosExportDialog": (["/ib stats export"], None),
    "IBMacrosImportDialog": (["/ib import"], None),
    "IBGroupInviterWindow": (["/ib invite"], "groupinviter"),
    "IBBuyerWhispererWindow": (["/ib whisper"], "buyerwhisperer"),
    "IBMailSenderWindow": (["/ib mail"], "mailsender"),
    "IBGoldListWindow": (["/ib gold-list"], "goldList"),
    "IBArrivedMailWindow": (["/ib arrived"], "arrivedMail"),
    "IBMailLogWindow": (["/ib maillog"], "mailLog"),
    "IBTradeLogWindow": (["/ib tradelog"], "tradelog"),
    "IBGoldPanelWindow": (["/ib gold"], "goldpanel"),
    "IBLiveOrdersWindow": (["/ib orders"], "liveorders"),
    "IBOrderQueueWindow": (["/ib queue"], "orderqueue"),
    "IBOrderQueueAddDialog": (["/ib queue", "IBOrderQueueWindow: Add Order"], None),
    "IBProfitTrackerWindow": (["/ib profit"], "profittracker"),
    "IBPayoutCalcWindow": (["/ib payoutcalc"], "payoutcalc"),
    "IBMacroStatsWindow": (["/ib macrostats"], "macrostats"),
    "IBGoldChartWindow": (["/ib goldchart"], "goldchart"),
    "IBQuickImportWindow": (["/ib quickimport"], "quickimport"),
    "IBStatsWindow": (["/ib stats"], "stats"),
    "IBSettingsWindow": (["/ib settings"], "settings"),
}
KEPT = [name for name, (_, key) in WINDOWS.items() if key]
# The ones whose size a person changes, with their table. The height of the Gold Panel is the one of what it shows
TABLES = {
    MACROS: ("IBMacros", "macroTable"), "IBGroupInviterWindow": ("IBGroupInviter", "inviteScrollTable"),
    "IBBuyerWhispererWindow": ("IBBuyerWhisperer", "whisperScrollTable"), "IBMailSenderWindow": ("IBMailSender", "scrollTable"),
    "IBMailLogWindow": ("IBMailLog", "logScrollTable"), "IBTradeLogWindow": ("IBTradeLog", "logScrollTable"),
}


def _plain(text) -> str:
    return re.sub(r"\|c[0-9a-f]{8}|\|r", "", text or "")


class Person(Addon):
    """Somebody in front of the screen."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.unlock()
        self.tools = self.lua.globals().InfinityBoostTools

    def frame(self, name: str):
        return self.lua.globals()[name]

    def know(self, frame):
        return self.game.know(frame)

    def inside(self, frame) -> list:
        """Every frame in it, the ones of its frames too."""
        return [one for child in self.know(frame).children.values() for one in (child, *self.inside(child))]

    def seen(self, frame) -> bool:
        return bool(frame.IsVisible(frame))

    def says(self, frame) -> str:
        """What is written in a label, a button or a box."""
        return _plain(frame.GetText(frame))

    def find(self, window: str, text: str):
        """The button that says it."""
        def labels(one) -> list[str]:
            return [self.says(piece) for piece in self.know(one).regions.values() if self.know(piece).kind == "FontString"]

        found = [one for one in self.inside(self.frame(window))
                 if self.know(one).kind in ("Button", "CheckButton") and self.seen(one) and text in labels(one)]
        assert len(found) == 1, f"{len(found)} buttons say {text!r} in {window}"
        return found[0]

    def push(self, window: str, text: str, button: str = "LeftButton") -> None:
        self.game.click(self.find(window, text), button)

    def can_push(self, window: str, text: str) -> bool:
        one = self.find(window, text)
        return bool(one.IsEnabled(one))

    def open(self, name: str):
        if name == "IBCopyDialog":
            self.tools.db.char.verified = False
        self.follow(WINDOWS[name][0])
        return self.frame(name)

    def follow(self, steps: list[str]) -> None:
        """As they are written in WINDOWS."""
        for step in steps:
            if step.startswith("/ib"):
                self.do(step)
            else:
                window, text = step.split(": ")
                text, _, right = text.partition(", with the ")
                self.push(window, text, "RightButton" if right else "LeftButton")
            self.wait(0.1)

    def type(self, box, text: str) -> None:
        """Press the box, or what is seen of one with several lines, and paste. What was there goes away."""
        self.game.pressAt(*self.game.middle(self.know(box).scrolledBy or box))
        assert box.HasFocus(box)
        box.Paste(box, text)

    def whole(self, frame) -> bool:
        """All of it is on the screen."""
        return 0 <= frame.GetLeft(frame) < frame.GetRight(frame) <= 1920 and 0 <= frame.GetBottom(frame) < frame.GetTop(frame) <= 1080

    def place(self, frame) -> tuple[float, float]:
        return frame.GetLeft(frame), frame.GetTop(frame)

    def size(self, frame) -> tuple[float, float]:
        return frame.GetWidth(frame), frame.GetHeight(frame)

    def table(self, name: str):
        module, table = TABLES[name]
        return getattr(self, module)[table]

    def questions(self) -> list:
        """The ones of the addon that are open."""
        return [one for one in self.know(self.lua.globals().UIParent).children.values() if one.buttons and self.seen(one)]


@pytest.fixture
def person() -> Person:
    return Person()


# --------------------------------------------------------------------------------------------------- every window


@pytest.mark.parametrize("name", WINDOWS)
def test_it_opens_and_closes(name, person):
    window = person.open(name)

    assert person.seen(window) and person.whole(window)
    assert person.says(window.titlePanel.label)

    person.game.click(window.closeBtn)
    assert not person.seen(window)

    window.Show(window)
    for _ in range(2):  # whoever writes in a box leaves it first
        if person.seen(window):
            person.game.key("ESCAPE")
    assert not person.seen(window)


@pytest.mark.parametrize("name", WINDOWS)
def test_nothing_covers_what_can_be_pressed(name, person):
    window = person.open(name)
    covered = person.lua.eval("""function(window)
        local covered = {}
        local function Look(frame)
            local one = Game.know(frame)
            local x, y = frame:GetCenter()
            local cut = false
            local above = one.parent
            while above and above ~= window do
                if Game.know(above).child then cut = cut or not (y < above:GetTop() and y > above:GetBottom()) end
                above = Game.know(above).parent
            end
            if one.mouse and one.kind ~= "Frame" and frame:IsVisible() and not cut then
                local top = Game.at(x, y, "mouse")
                if top ~= frame then covered[#covered + 1] = one.kind .. " " .. tostring(frame.GetText and frame:GetText()) end
            end
            for _, child in ipairs(one.children) do Look(child) end
        end
        Look(window)
        return table.concat(covered, ", ")
    end""")(window)

    # The box of several lines is as high as its text, and what surrounds it takes the press for it
    assert [one for one in covered.split(", ") if one and not one.startswith("ScrollFrame")] == []


@pytest.mark.parametrize("name", KEPT)
def test_it_opens_where_it_was_left(name, person):
    window = person.open(name)
    left, top = person.place(window)
    size = window.GetWidth(window), window.GetHeight(window)

    assert person.game.drag(window, 60, -40)

    assert person.place(window) == (left + 60, top - 40)
    later = Person(person.leave())
    again = later.open(name)
    assert later.place(again) == (left + 60, top - 40)
    assert (again.GetWidth(again), again.GetHeight(again)) == size


def test_and_where_an_older_version_left_it():
    """The place and the size, as version 1.3.1 wrote them."""
    saved = """InfinityBoostToolsDB = { char = { ["Brunobank - Ragnaros"] = { windowPositions = {
        goldList = { "TOPLEFT", "TOPLEFT", 100, -120 }, mailLog = { "BOTTOMRIGHT", "BOTTOMRIGHT", -30, 40, 900, 600 } } } } }"""
    person = Person(saved)

    assert person.place(person.open("IBGoldListWindow")) == (100, 1080 - 120)
    log = person.open("IBMailLogWindow")
    assert (log.GetRight(log), log.GetBottom(log), log.GetWidth(log), log.GetHeight(log)) == (1890, 40, 900, 600)


@pytest.mark.parametrize("moves", [False, True], ids=["it was not moved", "it was moved"])
@pytest.mark.parametrize("name", [*TABLES, EDITOR])
def test_it_opens_as_big_as_it_was_left(name, moves, person):
    window = person.open(name)
    before = person.size(window)
    if moves:
        assert person.game.drag(window, 60, -40)
    assert person.game.stretch(window, 40, -30)

    size, place = person.size(window), person.place(window)
    assert size == (before[0] + 40, before[1] + 30)
    later = Person(person.leave())
    again = later.open(name)
    assert (later.size(again), later.place(again)) == (size, place)


@pytest.mark.parametrize("name", TABLES)
def test_it_opens_with_the_rows_that_its_size_takes(name, person):
    window, st = person.open(name), person.table(name)
    before = st.numberOfRows
    person.game.stretch(window, 60, -100)
    rows, widths = st.numberOfRows, [column.width for column in st.columns.values()]
    assert rows >= before + 4

    later = Person(person.leave())
    window, st = later.open(name), later.table(name)
    assert (st.numberOfRows, [column.width for column in st.columns.values()]) == (rows, widths)
    last = st.rows[rows]
    assert last.GetBottom(last) >= st.GetBottom(st) > window.GetBottom(window)


@pytest.mark.parametrize("name", TABLES)
def test_who_only_moves_it_loses_no_row(name, person):
    window = person.open(name)
    before = person.table(name).numberOfRows
    person.game.drag(window, 60, -40)

    later = Person(person.leave())
    later.open(name)
    assert later.table(name).numberOfRows >= before


@pytest.mark.parametrize("name, before", [
    ("IBGroupInviterWindow", "inviter"), ("IBBuyerWhispererWindow", "whisper"), ("IBMailSenderWindow", "mailSender")])
@pytest.mark.parametrize("saved, now, place, size", [
    ("100, -120, 520, 480", None, (100, 960), (520, 480)),
    ("100, -120, 520, 480", "300, -200, 450, 470", (300, 880), (520, 480)),  # it was moved since then. Its size was still written there
    ("100, -120", None, (100, 960), None),
    ("100, -120", "300, -200, 520, 480", (300, 880), (520, 480)),
], ids=["only that", "moved since", "never resized", "moved since and never resized"])
def test_what_was_saved_with_the_name_of_before_counts(name, before, saved, now, place, size):
    """Until version 1.4.0 the size of these three had another name than their place."""
    key = WINDOWS[name][1]
    kept = f'{before} = {{ "TOPLEFT", "TOPLEFT", {saved} }},' + (f'{key} = {{ "TOPLEFT", "TOPLEFT", {now} }}' if now else "")
    person = Person(f'InfinityBoostToolsDB = {{ char = {{ ["Brunobank - Ragnaros"] = {{ windowPositions = {{ {kept} }} }} }} }}')
    size = size or person.size(Person().open(name))

    for _ in range(2):  # and the next time too
        window = person.open(name)
        assert (person.place(window), person.size(window)) == (place, size)
        assert list(person.tools.db.char.windowPositions) == [key]
        person = Person(person.leave())


@pytest.mark.parametrize("name, before", [
    ("IBGroupInviterWindow", "inviter"), ("IBBuyerWhispererWindow", "whisper"), ("IBMailLogWindow", "mailLog")])
def test_the_first_way_in_which_a_place_was_written_gives_no_error(name, before):
    """With the name of what it hangs from in the middle. A later version wrote the size of the window over the last number of its place."""
    def left(*numbers: int) -> Person:
        kept = f'{before} = {{ "TOPLEFT", "UIParent", "TOPLEFT", {", ".join(map(str, numbers))} }}'
        return Person(f'InfinityBoostToolsDB = {{ char = {{ ["Brunobank - Ragnaros"] = {{ windowPositions = {{ {kept} }} }} }} }}')

    default = Person()
    window = default.open(name)
    (x, y), (width, height) = default.place(window), default.size(window)
    for saved, place, size in (
        ((100, -120), (100, 960), (width, height)),
        ((100, width + 40, height + 30), (x - 20, y + 15), (width + 40, height + 30)),  # nobody knows where: in the middle
    ):
        person = left(*saved)
        for _ in range(2):  # and the next time too
            window = person.open(name)
            assert (person.place(window), person.size(window)) == (place, size)
            person = Person(person.leave())


def _put(person: Person, window, at: int) -> None:
    window.ClearAllPoints(window)
    window.SetPoint(window, "TOPLEFT", at, -at)
    window.Show(window)


def test_the_window_that_was_touched_last_is_whole_over_the_others(person):
    """Nothing of the one below is seen through it, whichever the two are."""
    settings = person.open("IBSettingsWindow")
    windows = {"IBSettingsWindow": settings}
    for name in WINDOWS:
        if name == "IBSettingsWindow":
            continue
        for other in windows.values():
            other.Hide(other)
        settings.Show(settings)
        windows[name] = person.open(name)
        person.unlock()  # /ib verify is for who did not
        assert person.game.through(windows[name], settings) == "", name  # also the first time, when it is made
    names = [*windows]
    assert {window.GetFrameStrata(window) for window in windows.values()} == {"MEDIUM"}  # one in another strata would always be over

    for n, name in enumerate(names):
        for second in (names[n - 1], names[(n + 1) % len(names)]):
            for window in windows.values():
                window.Hide(window)
            _put(person, windows[name], 100)
            _put(person, windows[second], 140)
            assert person.game.through(windows[second], windows[name]) == "", (second, name)  # it opened last

            person.game.pressAt(105, 1080 - 105)  # the corner of the first one, which is still seen
            assert person.game.through(windows[name], windows[second]) == "", (name, second)


@pytest.mark.parametrize("touches", [
    lambda person, window: person.game.drag(window, 5, 5),
    lambda person, window: person.push("IBSettingsWindow", "Show minimap icon"),
    lambda person, window: person.type(person.tools._settingsCdBox, "30"),
    lambda person, window: person.game.click(person.tools._settingsChanDropdown),
], ids=["it is dragged", "a box is ticked", "somebody writes in it", "a list is opened"])
def test_it_is_touched_anywhere(touches, person):
    settings = person.open("IBSettingsWindow")
    _put(person, settings, 100)
    statistics = person.open("IBStatsWindow")
    statistics.ClearAllPoints(statistics)
    statistics.SetPoint(statistics, "TOPLEFT", 400, -100)
    assert person.game.through(statistics, settings) == ""

    touches(person, settings)

    assert person.game.through(settings, statistics) == ""


# A small window, the one that is behind it, and how somebody asks for it again from there
AGAIN = [
    ("IBMacrosExportDialog", MACROS, [f"{MACROS}: Export"]),
    ("IBMacrosExportDialog", MACROS, [f"{MACROS}: Export, with the right button"]),
    ("IBMacrosExportDialog", "IBStatsWindow", ["/ib stats export"]),
    ("IBMacrosImportDialog", MACROS, [f"{MACROS}: Import"]),
    ("IBMacrosImportDialog", MACROS, ["/ib import"]),
    ("IBMacroTemplatesWindow", MACROS, [f"{MACROS}: Templates"]),
    ("IBMacrosSyncSettings", MACROS, [f"{MACROS}: Sync, with the right button"]),
    ("IBMacrosParamDialog", EDITOR, WINDOWS["IBMacrosParamDialog"][0][2:]),
    (EDITOR, MACROS, [f"{MACROS}: Add Macro"]),
    ("IBOrderQueueAddDialog", "IBOrderQueueWindow", ["IBOrderQueueWindow: Add Order"]),
    ("IBCopyDialog", "IBSettingsWindow", ["IBSettingsWindow: Reset & Re-verify"]),
]


@pytest.mark.parametrize("name, below, steps", AGAIN, ids=[f"{steps[-1]} over {below}" for _, below, steps in AGAIN])
def test_who_asks_again_for_a_window_sees_it(name, below, steps, person):
    """It was open all the time, behind the one that somebody touched."""
    macros = person.IBMacros
    macros.AddMacro(macros, person.lua.eval("{ macrotext = 'one', channels = { 'Say' }, defaultCD = 5 }"))
    person.follow(WINDOWS[below][0])
    if below == MACROS:
        person.game.click(macros.macroTable.rows[1])
    person.follow(steps)
    window, other = person.frame(name), person.frame(below)
    assert person.seen(window) and person.game.through(window, other) == ""

    for _ in range(2):
        person.game.pressAt(other.GetLeft(other) + 5, other.GetTop(other) - 5)
        assert person.game.through(other, window) == "" and person.game.through(window, other)
        person.follow(steps)
        assert person.seen(window) and person.game.through(window, other) == ""


def test_what_was_written_in_it_stays(person):
    """In the two that the same button closed before."""
    person.open("IBMacrosSyncSettings")
    macros = person.IBMacros
    person.type(macros.syncPwBox, "ourword")
    person.push(MACROS, "Sync", "RightButton")
    assert person.says(macros.syncPwBox) == "ourword"

    person.push(MACROS, "Templates")
    template = list(macros.GetMacroTemplates(macros).values())[-1]
    person.push("IBMacroTemplatesWindow", template.category)
    person.push("IBMacroTemplatesWindow", template.name)
    person.push(MACROS, "Templates")
    assert person.can_push("IBMacroTemplatesWindow", "Use Template") and macros.selectedTemplate.name == template.name


@pytest.mark.parametrize("text, name", [("Sync", "IBMacrosSyncSettings"), ("Export", "IBMacrosExportDialog")])
def test_the_right_button_opens_it_when_it_is_let_go(text, name, person):
    """The game brings the window of the button to the front with the press, and nobody knows from here if that is before what the press does."""
    _with_macros(person, "one")
    button = person.find(MACROS, text)

    button.Run(button, "OnMouseDown", "RightButton")
    assert person.frame(name) is None
    button.Run(button, "OnMouseUp", "RightButton")
    assert person.seen(person.frame(name))


def test_a_window_that_an_import_fills_is_seen(person):
    """Also if it was open behind another one."""
    for text, name in (
        (_payouts(("Ana", 50)), "IBMailSenderWindow"),
        (coded("[IBRoster:1]", {"players": [{"name": "Ana", "realm": "Draenor"}]}), "IBGroupInviterWindow"),
        (coded("[IBWhisper:1]", {"targets": [{"name": "Ana-Draenor", "message": "Hi"}]}), "IBBuyerWhispererWindow"),
    ):
        window, macros = person.open(name), person.open(MACROS)
        assert person.game.through(macros, window) == ""
        _import(person, text)
        assert person.game.through(window, macros) == "", name
        macros.Hide(macros)


def test_a_list_that_is_open_stays_with_its_window(person):
    settings, statistics = person.open("IBSettingsWindow"), person.open("IBStatsWindow")
    _put(person, settings, 100)
    _put(person, statistics, 250)
    dropdown = person.tools._settingsChanDropdown
    person.game.click(dropdown)
    options = [one for one in person.inside(dropdown) if person.seen(one)]
    assert len(options) == 8
    last = person.game.at(*person.game.middle(options[-1]), "mouse")
    assert person.lua.globals().rawequal(last, options[-1])  # over the other window too

    person.game.pressAt(statistics.GetRight(statistics) - 5, statistics.GetTop(statistics) - 5)

    assert person.game.through(statistics, settings) == ""


@pytest.mark.parametrize("name, field", [("IBSettingsWindow", "_settingsChanDropdown"), ("IBStatsWindow", "_statsMetricDropdown")])
def test_a_list_is_over_the_rest_of_its_window(name, field, person):
    """Two at the same level have no order in the game: the bars of the chart could be seen through it."""
    window = person.open(name)
    dropdown = person.tools[field]
    person.game.click(dropdown)
    highest = person.lua.eval("""function(window, dropdown)
        local most = 0
        local function Look(frame)
            if frame == dropdown or not frame:IsVisible() then return end
            most = math.max(most, frame:GetFrameLevel())
            for _, child in ipairs({ frame:GetChildren() }) do Look(child) end
        end
        Look(window)
        return most
    end""")(window, dropdown)

    options = [one for one in person.inside(dropdown) if person.seen(one)]
    assert len(options) > 5 and min(one.GetFrameLevel(one) for one in options) > highest


def test_one_question_over_another_one(person):
    ui = person.tools.UI
    ask = person.lua.eval("""function(ui, title)
        return ui:Confirm(title, "Yes or no?", { ok = { text = "Yes", onClick = function() end }, cancel = { text = "No", onClick = function() end } })
    end""")
    first, second = ask(ui, "The first"), ask(ui, "The second")
    assert person.game.through(second, first) == ""

    ask(ui, "The first")  # again, while it is open

    assert person.game.through(first, second) == ""


@pytest.mark.parametrize("name", WINDOWS)
def test_it_does_not_leave_the_screen(name, person):
    """Nothing would bring it back: its place is written down."""
    window = person.open(name)

    for by in (5_000, -5_000):
        assert person.game.drag(window, by, -by) and person.whole(window)


def test_nor_does_a_question(person):
    window = _question(person, "Yes or no?")

    assert person.game.drag(window, 5_000, 5_000) and person.whole(window)


def test_a_place_of_a_bigger_screen_is_brought_back():
    person = Person("""InfinityBoostToolsDB = { char = { ["Brunobank - Ragnaros"] = { windowPositions = {
        goldList = { "TOPLEFT", "TOPLEFT", 3000, -1900 } } } } }""")

    assert person.whole(person.open("IBGoldListWindow"))


def _presses(person: Person, name: str) -> list:
    """What can be pressed in it now."""
    return [one for one in person.inside(person.frame(name))
            if person.know(one).kind in ("Button", "CheckButton") and person.seen(one) and one.IsEnabled(one)]


def _with_something(name: str) -> Person:
    """That window, with a macro and a mail in what it looks at."""
    person = Person()
    person.put({"sender": "Ana", "subject": "PAY-7F3K9Q2M", "gold": 500, "at": person.game.now})
    person.look()
    macros = person.IBMacros
    macros.AddMacro(macros, person.lua.eval("{ macrotext = 'WTS Mythic+', channels = { 'Say' }, defaultCD = 5 }"))
    person.open(name)
    return person


@pytest.mark.parametrize("name", WINDOWS)
def test_no_button_gives_an_error(name):
    """Each one alone in a window that was just opened, and yes to what it asks."""
    many = len(_presses(_with_something(name), name))

    assert many >= 1
    for n in range(many):
        person = _with_something(name)
        button = _presses(person, name)[n]
        button.Click(button)
        if person.asks:
            person.yes()
        person.wait(1)


# ------------------------------------------------------------------------------------------------------- how it looks


def test_it_looks_as_it_did(person):
    window = person.open("IBSettingsWindow")
    title, close = window.titlePanel.label, window.closeBtn
    verify, again = person.find("IBSettingsWindow", "Verify Character"), person.find("IBSettingsWindow", "Reset & Re-verify")

    def look(frame) -> tuple:
        one = person.know(frame)
        return tuple(round(n, 2) for n in one.back.values()), tuple(one.border.values())

    def at(frame) -> tuple:
        (left, top), (x, y) = person.place(window), person.place(frame)
        return x - left, top - y, frame.GetWidth(frame), frame.GetHeight(frame)

    assert at(window) == (0, 0, 400, 640) and look(window) == ((0.06, 0.06, 0, 0.95), (0, 0, 0, 1))
    assert person.know(title).size == 16 and list(person.know(title).colour.values()) == [1, 0.9, 0, 1] and at(title) == (30, 10, 340, 20)
    assert at(close) == (374, 10, 16, 16) and person.says(close) == "X"
    assert at(again) == (145, 506, 120, 25) and look(again) == ((0.2, 0.2, 0.2, 1), (0, 0, 0, 1))
    assert look(verify) == ((0.15, 0.15, 0.15, 1), (0.4, 0.4, 0.4, 1)) and not verify.IsEnabled(verify)  # it is verified
    assert list(person.know(person.know(verify).label).colour.values()) == [0.55, 0.55, 0.55, 1]

    person.game.over(*person.game.middle(again))
    assert look(again)[1] == (1, 0.9, 0, 1)
    person.game.over(1, 1)
    assert look(again)[1] == (0, 0, 0, 1)

    box = person.tools._settingsPwBox
    assert at(box) == (109, 246, 120, 24) and look(box) == ((0.2, 0.2, 0.2, 1), (0, 0, 0, 1))


def test_with_elvui_the_windows_have_its_background():
    """Its colour, and as opaque as the others at least. An ElvUI that has not said its colour, or not yet, changes nothing."""
    for elvui, colour in (
        ("{ { media = { backdropfadecolor = { 0.1, 0.2, 0.3, 0.7 } } } }", [0.1, 0.2, 0.3, 0.95]),
        ("{ { media = { backdropfadecolor = { 0.1, 0.2, 0.3, 1 } } } }", [0.1, 0.2, 0.3, 1]),
        ("{ { media = { backdropfadecolor = { 0.1, 0.2, 0.3 } } } }", [0.1, 0.2, 0.3, 1]), ("{}", [0.0588, 0.0588, 0, 0.95]),
    ):
        person = Person(others=f"ElvUI = {elvui}")
        assert list(person.know(person.open("IBSettingsWindow")).back.values()) == colour


def _contrast(one: list[float], other: list[float]) -> float:
    """Of two colours, as the pages of the web count it: 1 is the same colour, and a text needs 4.5 to be read (w3.org/TR/WCAG21, 1.4.3)."""
    def light(colour) -> float:
        linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in colour]
        return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]
    more, less = sorted((light(one), light(other)), reverse=True)
    return (more + 0.05) / (less + 0.05)


@pytest.mark.parametrize("elvui", ["nil", "{ { media = { backdropfadecolor = { 0.06, 0.06, 0.06, 0.5 } } } }"], ids=["alone", "with ElvUI"])
def test_the_window_below_is_not_read_through_the_other(elvui):
    """Its white letters, next to where it has none."""
    person = Person(others=f"ElvUI = {elvui}")
    for name in WINDOWS:
        for other in filter(None, map(person.frame, WINDOWS)):
            other.Hide(other)
        *colour, opaque = person.know(person.open(name)).back.values()
        person.unlock()  # /ib verify is for who did not
        letters, between = ([opaque * c + (1 - opaque) * below for c, below in zip(colour, seen)] for seen in ((1, 1, 1), colour))
        assert _contrast(letters, between) < 1.2, name


def test_a_name_in_any_alphabet_keeps_the_font_of_the_game(person):
    """A font that is asked for by its file has the letters of one alphabet. The tables have the names of people."""
    person.open("IBMailLogWindow")
    cell = person.know(person.IBMailLog.logScrollTable.rows[1].cells[2])

    assert cell.object and person.know(cell.object).name == "GameFontNormal"


# ------------------------------------------------------------------------------------------------- what each button does


def test_the_buttons_of_the_statistics(person):
    person.tools.db.char.stats.goldSentToday = 1_500
    person.tools.db.char.stats.dailyHistory = person.lua.eval("{ { date = '2026-12-01', macrosSent = 7, goldSent = 2000 } }")
    person.open("IBStatsWindow")
    tools = person.tools
    assert person.says(tools._statsChartMaxLabel) == "7"

    metric = tools._statsMetricDropdown
    person.game.click(metric)
    person.push("IBStatsWindow", "Gold Out")
    assert metric.GetValue(metric) == "goldSent" and person.says(metric) == "Gold Out" and person.says(tools._statsChartMaxLabel) == "2k"

    person.push("IBStatsWindow", "2026-12-01")
    assert "Macros: 7 | Gold Out: 2k" in person.says(tools._statsDetailLabel)

    person.push("IBStatsWindow", "Export CSV")
    csv = person.IBMacros.exportMlBox
    assert csv.GetValue(csv).splitlines()[1] == "2026-12-01,7,2000,0,0,0,0,0"
    assert person.says(person.frame("IBMacrosExportDialog").titlePanel.label) == "Statistics CSV"
    person.push("IBMacrosExportDialog", "Close")

    person.push("IBStatsWindow", "Reset Today")
    person.yes()
    assert tools.db.char.stats.goldSentToday == 0
    person.push("IBStatsWindow", "Clear History")
    person.yes()
    assert len(tools.db.char.stats.dailyHistory) == 0

    tools.db.char.stats.goldSentToday = 9_000
    person.push("IBStatsWindow", "Refresh")
    assert person.says(tools._statsSummaryLabels[1].goldOut) == "Gold Out: 9k"


def test_the_settings_are_saved(person):
    person.open("IBSettingsWindow")
    tools, saved = person.tools, person.tools.db["global"]
    assert saved.minimapIcon.hide is False

    person.push("IBSettingsWindow", "Show minimap icon")
    assert saved.minimapIcon.hide is True
    person.push("IBSettingsWindow", "Enable macro rotation")
    assert saved.macroSettings.rotationEnabled is True
    for dropdown, says, value in ((tools._settingsChanDropdown, "Guild", "GUILD"), (tools._settingsRotDropdown, "Random", "random")):
        person.game.click(dropdown)
        person.push("IBSettingsWindow", says)
        assert (person.says(dropdown), dropdown.GetValue(dropdown)) == (says, value)
    assert (saved.macroSettings.defaultChannel, saved.macroSettings.rotationMode) == ("GUILD", "random")

    for box, text in ((tools._settingsCdBox, "45"), (tools._settingsPwBox, "ourword"), (tools._settingsIntBox, "3"), (tools._settingsTagBox, "raid"),
                      (tools._settingsMailRetBox, "500"), (tools._settingsTradeRetBox, "99")):
        person.type(box, text)
    person.game.key("ESCAPE")
    assert (saved.macroSettings.defaultCooldown, saved.syncPassword, saved.syncInterval, saved.syncTag) == (45, "ourword", 3, "raid")
    assert (tools.db.char.mailLogMaxEntries, tools.db.char.tradeLogMaxEntries) == (500, 1_000)  # 100 at least
    assert person.says(tools._settingsTradeRetBox) == "1000"

    later = Person(person.leave())
    later.open("IBSettingsWindow")
    assert later.says(later.tools._settingsChanDropdown) == "Guild"
    check = later.tools._settingsRotCheck
    assert check.GetChecked(check) is True

    person.push("IBSettingsWindow", "Reset & Re-verify")
    assert tools.db.char.verified is False and "/verify-character IBV-Brunobank" in person.says(tools._copyEditBox)
    person.push("IBCopyDialog", "Close")
    assert person.can_push("IBSettingsWindow", "Verify Character")


def test_a_list_does_not_stay_open_when_its_window_closes(person):
    window = person.open("IBSettingsWindow")
    dropdown = person.tools._settingsChanDropdown
    person.game.click(dropdown)
    options = [one for one in person.inside(dropdown) if person.seen(one)]
    assert len(options) == 8  # the list and its seven

    person.game.key("ESCAPE")
    window.Show(window)

    assert [one for one in person.inside(dropdown) if person.seen(one)] == []


def test_a_list_that_opens_closes_the_other_one(person):
    """One would be over the other, and who presses a channel could change the rotation."""
    person.open("IBSettingsWindow")
    tools, saved = person.tools, person.tools.db["global"].macroSettings
    channel, rotation, mode = tools._settingsChanDropdown, tools._settingsRotDropdown, saved.rotationMode
    person.game.click(rotation)
    person.game.click(channel)

    assert [one for one in person.inside(rotation) if person.seen(one)] == [] and len([one for one in person.inside(channel) if person.seen(one)]) == 8
    person.push("IBSettingsWindow", "Say")
    assert (saved.defaultChannel, saved.rotationMode) == ("SAY", mode)

    person.game.click(channel)
    person.game.click(channel)  # the same button closes it, and opens it again
    assert [one for one in person.inside(channel) if person.seen(one)] == []
    person.game.click(channel)
    assert len([one for one in person.inside(channel) if person.seen(one)]) == 8


def _key(person: Person) -> str:
    """Press the key of the macros. Returns what the game sends with it."""
    button = person.frame("IBMacrosKeybindButton")
    sent = button.GetAttribute(button, "macrotext")
    button.Run(button, "PostClick")
    return sent


def test_the_rotation_that_is_changed_counts_for_the_next_press(person):
    _with_macros(person, "one", "two", "three")
    macros = person.IBMacros
    macros.SetMainMacro(macros, _macro(person, 3).id)
    person.open("IBSettingsWindow")

    def sent() -> str:
        person.wait(6)  # each one waits for 5 seconds
        return _key(person)

    assert sent() == "/s three"

    person.push("IBSettingsWindow", "Enable macro rotation")
    assert "Rotation: Sequential" in person.says(macros.statusRight)  # the window of the macros is open too
    assert [sent(), sent()] == ["/s one", "/s two"]
    assert [_macro(person, n).useCount for n in (1, 2, 3)] == [1, 1, 1]

    person.game.click(person.tools._settingsRotDropdown)
    person.push("IBSettingsWindow", "Random")
    assert "Rotation: Random" in person.says(macros.statusRight)
    person.lua.execute("local n = 3 math.random = function() n = n - 1 return n end")  # the second one, and then the first one
    assert [sent(), sent()] == ["/s three", "/s two"]

    person.push("IBSettingsWindow", "Enable macro rotation")
    assert "Rotation" not in person.says(macros.statusRight) and sent() == "/s three"


@pytest.mark.parametrize("enters", ["with the rotation", "and then changes the rotation"])
def test_in_combat_the_macro_of_the_key_is_the_one_that_counts(enters, person):
    """The game lets nobody change what a key does until the combat ends. The next macro waits for it, and does not lose its turn."""
    _with_macros(person, "Cheap dungeons", "Fast raids")
    macros, rotates = person.IBMacros, "Enable macro rotation"
    on_the_key = 1 if enters == "with the rotation" else 2
    macros.SetMainMacro(macros, _macro(person, on_the_key).id)
    person.open("IBSettingsWindow")
    if on_the_key == 1:
        person.push("IBSettingsWindow", rotates)
    person.lua.execute("InCombatLockdown = function() return true end")
    if on_the_key == 2:
        person.push("IBSettingsWindow", rotates)
    text = _macro(person, on_the_key).macrotext

    for _ in range(2):
        assert _key(person) == f"/s {text}"
        person.wait(6)
    person.game.fire("CHAT_MSG_WHISPER", f"Hi, {text.split()[1]}?", "Ana-Draenor")

    assert _performance(person) == [[text, "2", "1", "50.0%"]]
    assert [_macro(person, n).useCount for n in (on_the_key, 3 - on_the_key)] == [2, 0]

    person.lua.execute("InCombatLockdown = function() return false end")
    person.game.fire("PLAYER_REGEN_ENABLED")
    assert _key(person) == f"/s {_macro(person, 3 - on_the_key).macrotext}"
    assert _macro(person, 3 - on_the_key).useCount == 1


def _performance(person: Person) -> list[list[str]]:
    """What Macro Performance shows: each macro, how often it was sent, who answered and how many of a hundred."""
    window = person.frame("IBMacroStatsWindow")
    if window is None or not person.seen(window):
        person.do("/ib macrostats")
    person.push("IBMacroStatsWindow", "Refresh")
    return [[person.says(row.labels[n]) for n in (1, 2, 3, 4)] for row in person.IBMacroStats.statRows.values() if person.seen(row)]


def test_macro_performance_has_what_was_sent(person):
    macros, whispers = person.IBMacros, lambda text: person.game.fire("CHAT_MSG_WHISPER", text, "Ana-Draenor")
    for text in ("WTS ..what..", "WTS M+ 10"):
        macros.AddMacro(macros, person.lua.table_from({
            "macrotext": text, "localvars": 'local what = "Mythic dungeons"', "channels": person.lua.table_from(["Say"]), "defaultCD": 5}))
    macros.SetMainMacro(macros, _macro(person).id)
    assert _performance(person) == [] and "No macro performance data yet" in person.says(person.IBMacroStats._noDataLabel)

    assert _key(person) == "/s WTS Mythic dungeons"
    assert _performance(person) == [["WTS <what>", "1", "0", "0.0%"]]
    whispers("How much for the DUNGEONS?")  # a word of what was sent, and not of how it is written
    whispers("Hi, do you have a guild?")
    assert _performance(person) == [["WTS <what>", "1", "1", "100.0%"]]

    _key(person)  # it waits, and nothing of it is counted
    person.wait(6)
    _key(person)
    person.wait(301)
    whispers("Are the dungeons still there?")  # too late to be for it
    macros.SetMainMacro(macros, _macro(person, 2).id)
    _key(person)  # none of its words is long enough to look for it
    assert _performance(person) == [["WTS <what>", "2", "1", "50.0%"], ["WTS M+ 10", "1", "0", "0.0%"]]
    assert person.tools.db.char.stats.macrosSentTotal == 3

    later = Person(person.leave())
    assert _performance(later) == [["WTS <what>", "2", "1", "50.0%"], ["WTS M+ 10", "1", "0", "0.0%"]]
    later.push("IBMacroStatsWindow", "Reset All")
    later.yes()
    assert _performance(later) == []


@pytest.mark.parametrize("last", [1, 2])
def test_a_whisper_is_for_the_last_macro_that_has_its_word(last, person):
    """With the rotation, several of them were sent a moment ago."""
    _with_macros(person, "Cheap boost now", "Fast boost here", "Something else")
    macros = person.IBMacros
    for n in (3 - last, last, 3):
        macros.SetMainMacro(macros, _macro(person, n).id)
        _key(person)
        person.wait(1)

    person.game.fire("CHAT_MSG_WHISPER", "a boost please", "Ana-Draenor")

    answered = [name for name, _, answers, _ in _performance(person) if answers == "1"]
    assert answered == [_macro(person, last).macrotext]


def _macro(person: Person, n: int = 1):
    return person.tools.db["global"].macro[n]


def _of_the_table(person: Person, st) -> list[list[str]]:
    """What is seen of a table."""
    return [[person.says(cell) for cell in frame.cells.values()] for frame in st.rows.values() if frame.IsShown(frame)]


def test_a_macro_from_the_button_to_the_table(person):
    """Add, write, see it before, save, choose it, edit, set as the main one, export and delete."""
    person.open(EDITOR)
    macros = person.IBMacros
    person.push(EDITOR, "Save")
    assert person.says(macros.editorErrorLabel) == "Macro text is required"

    person.type(macros.editorLocalvars.editBox, 'local who = "Zânkor"')
    person.type(macros.editorMacrotext.editBox, "WTS Mythic+ with ..who..")
    person.wait(1)
    assert "WTS Mythic+ with Zânkor" in person.says(macros.editorPreviewLabel)
    person.push(EDITOR, "Say")
    person.type(macros.editorCooldownInput, "30")
    person.push(EDITOR, "Save")
    assert not person.seen(person.frame(EDITOR))
    saved = _macro(person)
    assert (saved.macrotext, saved.defaultCD, list(saved.channels.values())) == ("WTS Mythic+ with ..who..", 30, ["Trade", "Say"])

    st = macros.macroTable
    row, = _of_the_table(person, st)
    assert row[3] == "Trade, Say" and row[4] == "30s"
    assert [person.can_push(MACROS, one) for one in ("Edit Macro", "Delete Macro", "Export", "Set Main")] == [False] * 4

    person.game.click(st.rows[1])
    assert macros.selectedMacroId == _macro(person).id
    assert [person.can_push(MACROS, one) for one in ("Edit Macro", "Delete Macro", "Export", "Set Main")] == [True] * 4

    person.push(MACROS, "Edit Macro")
    assert person.says(person.frame(EDITOR).titlePanel.label) == "Edit Macro"
    assert macros.editorMacrotext.GetValue(macros.editorMacrotext) == "WTS Mythic+ with ..who.."
    person.push(EDITOR, "Cancel")

    person.push(MACROS, "Set Main")
    assert _macro(person).isMainMacro is True
    person.push(MACROS, "Export")
    person.wait(0.1)
    box = macros.exportMlBox.editBox
    assert box.GetText(box).startswith("[IBExport:1]") and box.HasFocus(box)  # to copy it
    person.push("IBMacrosExportDialog", "Close")
    person.push(MACROS, "Export", "RightButton")
    assert box.GetText(box).startswith("[IBProfile:1]")
    person.push("IBMacrosExportDialog", "Close")

    person.push(MACROS, "Delete Macro")
    person.push(MACROS, "Delete Macro")  # the same question, once
    asks = person.questions()
    assert len(asks) == 1 and person.says(asks[0].messageLabel).startswith("Delete macro?")
    person.game.click(asks[0].buttons.cancel)
    assert len(person.tools.db["global"].macro) == 1
    person.push(MACROS, "Delete Macro")
    person.game.click(asks[0].buttons.ok)
    assert len(person.tools.db["global"].macro) == 0 and _of_the_table(person, st) == [] and not person.seen(asks[0])


def _with_macros(person: Person, *texts: str) -> None:
    macros = person.IBMacros
    for text in texts:
        macros.AddMacro(macros, person.lua.eval("{ macrotext = '%s', channels = { 'Say' }, defaultCD = 5 }" % text))
    person.do("/ib macro")


def _texts(person: Person) -> list[str]:
    return [macro.macrotext for macro in person.tools.db["global"].macro.values()]


def test_a_question_deletes_the_macro_that_it_names(person):
    """Somebody can choose another one while it is open, and that one stays, chosen."""
    _with_macros(person, "one", "two", "three")
    macros, st = person.IBMacros, person.IBMacros.macroTable
    person.game.click(st.rows[1])
    person.push(MACROS, "Delete Macro")
    question, = person.questions()
    assert person.says(question.messageLabel) == "Delete macro?\n\none"

    person.game.click(st.rows[3])
    person.game.click(question.buttons.ok)

    assert _texts(person) == ["two", "three"] and person.questions() == []
    assert macros.selectedMacroId == _macro(person, 2).id and _lit(person, st) == [2]
    person.push(MACROS, "Delete Macro")
    assert person.says(person.questions()[0].messageLabel) == "Delete macro?\n\nthree"
    person.game.click(question.buttons.ok)
    assert _texts(person) == ["two"] and macros.selectedMacroId is None and _lit(person, st) == []


def test_escape_closes_a_question(person):
    """As any other window. It is neither a yes nor a no."""
    _with_macros(person, "one", "two")
    macros = person.IBMacros
    person.game.click(macros.macroTable.rows[1])
    person.push(MACROS, "Delete Macro")
    person.game.key("ESCAPE")
    assert person.questions() == [] and _texts(person) == ["one", "two"]

    person.do("/ib import")
    person.type(macros.importMlBox.editBox, macros.EncodeProfileForExport(macros)[0])
    person.push("IBMacrosImportDialog", "Import")
    assert len(person.questions()) == 1
    for _ in range(2):  # the box where somebody wrote hears the first one
        person.game.key("ESCAPE")
    assert person.questions() == [] and _texts(person) == ["one", "two"]


def _question(person: Person, text: str):
    buttons = person.lua.eval("{ ok = { text = 'Yes', onClick = function() end }, cancel = { text = 'No', onClick = function() end } }")
    return person.tools.UI.Confirm(person.tools.UI, "A question", text, buttons)


def test_a_long_question_is_read_whole(person):
    """Its text goes below the title and above the buttons."""
    for text in ("Short", "\n".join(["A line of the question"] * 9)):
        window = _question(person, text)
        message = window.messageLabel
        assert message.GetTop(message) <= window.titlePanel.GetBottom(window.titlePanel)
        assert message.GetBottom(message) >= window.buttons.ok.GetTop(window.buttons.ok)


def test_what_is_imported_asks_over_the_window_that_reads_it(person):
    macros = person.IBMacros
    for text in ("one", "two"):
        macros.AddMacro(macros, person.lua.eval("{ macrotext = '%s', channels = { 'Say' }, defaultCD = 5 }" % text))
    person.do("/ib import")
    person.type(macros.importMlBox.editBox, macros.EncodeProfileForExport(macros)[0])
    person.push("IBMacrosImportDialog", "Import")

    person.game.click(macros.importConfirmDialog.buttons.cancel)  # Append

    assert len(person.tools.db["global"].macro) == 4 and not person.seen(person.frame("IBMacrosImportDialog"))


def test_a_variable_goes_where_the_cursor_is(person):
    person.open(EDITOR)
    macros = person.IBMacros
    text = macros.editorMacrotext.editBox
    person.type(text, "WTS  now")
    text.SetCursorPosition(text, 4)
    person.push(EDITOR, "Insert Variable")
    person.push("IBMacrosVarDropdown", "Item (Item ID)")
    person.type(macros.paramDialogInput, "a19019")  # it takes numbers only
    person.game.key("ENTER")

    assert re.fullmatch(r"WTS \.\.\w+\.\. now", text.GetText(text)) and "19019" in macros.editorLocalvars.GetValue(macros.editorLocalvars)
    assert not person.seen(person.frame("IBMacrosParamDialog"))


def test_a_template_becomes_a_macro(person):
    person.open("IBMacroTemplatesWindow")
    macros = person.IBMacros
    assert not person.can_push("IBMacroTemplatesWindow", "Use Template")
    template = next(iter(macros.GetMacroTemplates(macros).values()))

    person.push("IBMacroTemplatesWindow", template.category)
    person.push("IBMacroTemplatesWindow", template.name)
    preview = macros.templatePreviewBox
    assert template.macrotext in preview.GetValue(preview)
    person.push("IBMacroTemplatesWindow", "Use Template")

    assert _macro(person).macrotext == template.macrotext and person.seen(person.frame(EDITOR))


def test_the_settings_of_the_sync(person):
    person.open("IBMacrosSyncSettings")
    macros = person.IBMacros
    person.type(macros.syncPwBox, "ourword")
    person.game.slide(macros.syncIntSlider, 4.3)
    person.push("IBMacrosSyncSettings", "Save")

    assert (person.tools.db["global"].syncPassword, person.tools.db["global"].syncInterval) == ("ourword", 4.5)  # by halves
    person.push(MACROS, "Sync", "RightButton")
    assert macros.syncIntSlider.GetValue(macros.syncIntSlider) == 4.5


def test_what_a_button_does_is_said_next_to_it(person):
    person.open(MACROS)
    sync = person.IBMacros.syncBtn
    person.game.over(*person.game.middle(sync))
    tip = next(one for one in person.inside(sync) if person.seen(one))
    text, = person.know(tip).regions.values()

    assert person.says(text) == "Left-click: Sync main macro\nRight-click: Sync settings" and tip.GetFrameStrata(tip) == "TOOLTIP"
    assert (tip.GetRight(tip), tip.GetTop(tip)) == (sync.GetLeft(sync), sync.GetBottom(sync))
    assert text.GetLeft(text) > tip.GetLeft(tip) and text.GetBottom(text) > tip.GetBottom(tip)
    person.game.over(1, 1)
    assert not person.seen(tip)


def test_the_inviter_from_its_window(person):
    window, module = "IBGroupInviterWindow", person.IBGroupInviter
    person.open(window)
    assert not person.can_push(window, "Parse & Invite")

    person.type(module.nameInput.editBox, "Ana-Draenor\nBoris-Draenor\nEva-Draenor")
    person.push(window, "Parse & Invite")
    assert [row[:2] for row in _of_the_table(person, module.inviteScrollTable)] == [
        ["Ana-Draenor", "Invited"], ["Boris-Draenor", "Waiting"], ["Eva-Draenor", "Waiting"]]
    st = module.inviteScrollTable
    assert [list(person.know(st.rows[n].cells[2]).colour.values()) for n in (1, 2)] == [[1, 1, 0, 1], [0.5, 0.5, 0.5, 1]]

    person.push(window, "Pause")
    person.wait(30)
    assert len(person.game.invited) == 1
    person.push(window, "Resume")
    person.wait(30)
    assert len(person.game.invited) == 3
    person.game.refuses("Ana-Draenor")
    person.push(window, "Cancel")
    person.push(window, "Reinvite Failed")
    assert list(person.game.invited.values())[-1] == "Ana-Draenor"


def test_the_whispers_from_their_window(person):
    window, module = "IBBuyerWhispererWindow", person.IBBuyerWhisperer
    person.open(window)
    assert not person.can_push(window, "Start") and person.says(module.whisperTemplateBox)

    person.type(module.whisperInputBox.editBox, "Ana-Draenor:Hi Ana!\nBoris-Draenor:Hi Boris!")
    person.push(window, "Start")
    person.wait(0.1)
    assert [row[0::2] for row in _of_the_table(person, module.whisperScrollTable)] == [["Ana-Draenor", "Hi Ana!"], ["Boris-Draenor", "Hi Boris!"]]
    person.push(window, "Cancel")
    person.wait(60)
    assert [one.text for one in person.game.whispers.values()] == ["Hi Ana!"]


def test_the_mail_sender_from_its_window(person):
    window, module = "IBMailSenderWindow", person.IBMailSender
    person.game.open()
    person.open(window)
    assert not person.can_push(window, "Start Sending")

    person.type(module.mailInput.editBox, "Ana-Draenor:50k\nBoris-Draenor:1000")
    assert [row[:2] for row in _of_the_table(person, module.scrollTable)] == [["Ana-Draenor", "50000g"], ["Boris-Draenor", "1000g"]]
    person.push(window, "Start Sending")
    for _ in range(2):
        if len(person.game.popups):
            person.yes()
        person.wait(30)

    assert [(to, gold) for to, _, gold in person.sent] == [("Ana-Draenor", 50_000), ("Boris-Draenor", 1_000)]
    assert [row[2] for row in _of_the_table(person, module.scrollTable)] == ["Sent", "Sent"]


def _payouts(*rows: tuple[str, int]) -> str:
    return coded("[IBPayout:1]", {"payouts": [{"name": name, "realm": "Draenor", "amount": gold} for name, gold in rows]})


def _import(person: Person, text: str) -> None:
    person.do("/ib import")
    person.type(person.IBMacros.importMlBox.editBox, text)
    person.push("IBMacrosImportDialog", "Import")


@pytest.mark.parametrize("seen_before", [False, True], ids=["it was never open", "it was open before"])
def test_a_list_of_payouts_that_is_imported(seen_before, person):
    window, module = "IBMailSenderWindow", person.IBMailSender
    person.game.open()
    if seen_before:
        person.game.click(person.open(window).closeBtn)

    _import(person, _payouts(("Ana", 50_000), ("Boris", 1_000)))

    assert _of_the_table(person, module.scrollTable) == [["Ana-Draenor", "50000g", "Waiting"], ["Boris-Draenor", "1000g", "Waiting"]]
    person.push(window, "Start Sending")
    person.wait(30)
    assert [(to, gold) for to, _, gold in person.sent] == [("Ana-Draenor", 50_000), ("Boris-Draenor", 1_000)]


def test_a_list_of_payouts_that_comes_while_another_one_is_sent(person):
    """What is left of the first one goes before it, also if somebody closes the mailbox in the middle."""
    window, module = "IBMailSenderWindow", person.IBMailSender
    person.game.open()
    _import(person, _payouts(("Ana", 10), ("Boris", 20), ("Carl", 30)))
    person.push(window, "Start Sending")
    person.game.click(person.frame(window).closeBtn)

    _import(person, _payouts(("Dora", 40)))
    assert any("Another list is being sent" in line for line in person.said)
    assert [row[0] for row in _of_the_table(person, module.scrollTable)] == ["Ana-Draenor", "Boris-Draenor", "Carl-Draenor"]
    person.wait(0.3)
    person.game.close()
    assert [row[2] for row in _of_the_table(person, module.scrollTable)] == ["Sent", "Waiting", "Waiting"]
    person.game.open()
    person.push(window, "Start Sending")
    person.wait(30)

    assert [(to, gold) for to, _, gold in person.sent] == [("Ana-Draenor", 10), ("Boris-Draenor", 20), ("Carl-Draenor", 30)]
    assert _of_the_table(person, module.scrollTable) == [["Dora-Draenor", "40g", "Waiting"]]
    person.push(window, "Start Sending")
    person.wait(30)
    assert [(to, gold) for to, _, gold in person.sent][3:] == [("Dora-Draenor", 40)]
    assert _of_the_table(person, module.scrollTable) == [["Dora-Draenor", "40g", "Sent"]] and not person.can_push(window, "Start Sending")


def test_a_list_that_comes_does_not_hide_a_mail_that_nobody_is_sure_of(person):
    window, module = "IBMailSenderWindow", person.IBMailSender
    person.game.open()
    _import(person, _payouts(("Ana", 10)))
    person.game.answers = person.lua.table_from(["lost"])
    person.push(window, "Start Sending")
    _import(person, _payouts(("Dora", 40)))
    person.wait(60)
    assert _of_the_table(person, module.scrollTable) == [["Ana-Draenor", "10g", "Not sure"]] and not person.can_push(window, "Start Sending")

    person.game.close()  # the game goes on waiting for it until then
    person.game.open()
    person.push(window, "Did Not")
    person.push(window, "Start Sending")
    person.wait(30)

    assert [(to, gold) for to, _, gold in person.sent] == [("Ana-Draenor", 10)]
    assert _of_the_table(person, module.scrollTable) == [["Dora-Draenor", "40g", "Waiting"]]


def _not_sure(person: Person) -> None:
    """Two mails, and nobody knows if the first one was sent."""
    person.game.open()
    _import(person, _payouts(("Ana", 10), ("Boris", 20)))
    person.game.answers = person.lua.table_from(["lost"])
    person.push("IBMailSenderWindow", "Start Sending")
    person.wait(60)
    person.game.close()  # the game goes on waiting for it until then
    person.game.open()


HELD = [["Ana-Draenor", "10g", "Not sure"], ["Boris-Draenor", "20g", "Waiting"]]


@pytest.mark.parametrize("comes", [
    lambda person: _import(person, _payouts(("Dora", 40))),
    lambda person: person.IBMailSender.PreFillRecipients(person.IBMailSender, person.lua.table_from(["Dora-Draenor:40"])),  # Payout Calculator
    lambda person: person.type(person.IBMailSender.mailInput.editBox, "Dora-Draenor:40"),
], ids=["it is imported", "it comes from another window", "somebody writes it"])
def test_a_list_does_not_take_away_a_mail_that_nobody_is_sure_of(comes, person):
    window, module = "IBMailSenderWindow", person.IBMailSender
    _not_sure(person)
    assert _of_the_table(person, module.scrollTable) == HELD

    comes(person)

    assert _of_the_table(person, module.scrollTable) == HELD
    assert not person.can_push(window, "Parse") and not person.can_push(window, "Start Sending")
    person.push(window, "Sent It")
    assert _of_the_table(person, module.scrollTable) == [["Ana-Draenor", "10g", "Sent"], HELD[1]]  # what is left of it goes first
    person.push(window, "Start Sending")
    person.wait(30)
    assert _of_the_table(person, module.scrollTable) == [["Dora-Draenor", "40g", "Waiting"]]
    assert [(to, gold) for to, _, gold in person.sent] == [("Boris-Draenor", 20)]


def test_who_wants_the_new_list_presses_parse(person):
    """Once they said what happened to that mail."""
    window, module = "IBMailSenderWindow", person.IBMailSender
    _not_sure(person)
    said = len(person.said)
    _import(person, _payouts(("Dora", 40)))
    assert any("press Sent It or Did Not" in line and "Parse" in line for line in person.said[said:])

    person.push(window, "Did Not")
    assert _of_the_table(person, module.scrollTable) == [["Ana-Draenor", "10g", "Waiting"], HELD[1]]
    person.push(window, "Parse")

    assert _of_the_table(person, module.scrollTable) == [["Dora-Draenor", "40g", "Waiting"]]


def test_nor_one_that_is_on_its_way(person):
    """Cancel stops the ones that come after it, and that one still waits for its answer."""
    window, module = "IBMailSenderWindow", person.IBMailSender
    person.game.open()
    _import(person, _payouts(("Ana", 10)))
    person.push(window, "Start Sending")
    person.push(window, "Cancel")
    _import(person, _payouts(("Dora", 40)))
    assert _of_the_table(person, module.scrollTable) == [["Ana-Draenor", "10g", "Sending"]]

    person.wait(1)

    assert [(to, gold) for to, _, gold in person.sent] == [("Ana-Draenor", 10)]
    assert _of_the_table(person, module.scrollTable) == [["Dora-Draenor", "40g", "Waiting"]]


def test_the_queue_of_orders(person):
    def order(number: str, buyer: str) -> str:
        return coded("[IBOrder:1]", {"order_number": number, "buyer": {"name": buyer, "realm": "Draenor"}, "service_name": "Mythic+"})

    window, module = "IBOrderQueueWindow", person.IBOrderQueue
    person.open(window)
    for number, buyer in (("WOW-1", "Ana"), ("WOW-2", "Boris")):
        person.push(window, "Add Order")
        person.type(module.addInputBox.editBox, order(number, buyer))
        person.push("IBOrderQueueAddDialog", "Add")
    assert [person.says(module.queueRows[n].labels[1]).strip("> ") for n in (1, 2)] == [
        "#1 WOW-1 | Ana-Draenor | Mythic+", "#2 WOW-2 | Boris-Draenor | Mythic+"]

    def invites() -> str:
        """Whom it leaves in the Group Inviter, that opens over it."""
        person.game.click(person.frame("IBGroupInviterWindow").closeBtn)
        names = person.IBGroupInviter.nameInput
        return names.GetValue(names)

    person.push(window, "Next Order")
    assert invites() == "Boris-Draenor" and person.says(module.progressLabel) == "Order 2/2"
    person.game.click(module.queueRows[1])  # to go back to it
    assert invites() == "Ana-Draenor" and person.says(module.progressLabel) == "Order 1/2"
    person.game.click(module.queueRows[1], "RightButton")
    assert person.says(module.progressLabel) == "Order 1/1"
    person.push(window, "Process Current")
    assert invites() == "Boris-Draenor"
    person.push(window, "Clear All")
    person.yes()
    assert person.says(module.progressLabel) == "Queue empty"


def test_what_a_booster_is_paid(person):
    window, module = "IBPayoutCalcWindow", person.IBPayoutCalc
    person.open(window)
    assert not person.can_push(window, "Send to Mail") and not person.seen(module.breakdownBg)

    person.type(module.boosterInput, "Boris-Draenor")
    person.type(module.totalInput, "100000")
    person.push(window, "Calculate")
    assert person.says(module.boosterShareLabel) == "Booster Share (65%): 65k" and person.seen(module.breakdownBg)
    person.push(window, "Send to Mail")
    sender = person.IBMailSender
    assert sender.mailInput.GetValue(sender.mailInput) == "Boris-Draenor:65000" and person.seen(sender.mailWindow)

    person.game.click(sender.mailWindow.closeBtn)
    person.type(module.totalInput, "200000")
    person.push(window, "Calculate")
    person.push(window, "Send to Mail")  # its window was open before
    assert _of_the_table(person, sender.scrollTable) == [["Boris-Draenor", "130000g", "Waiting"]]


def test_the_days_of_the_chart_and_of_the_profit(person):
    person.tools.db.char.stats.dailyHistory = person.lua.eval("{ { date = '2026-12-01', goldReceived = 3000 } }")
    person.open("IBGoldChartWindow")
    chart = person.IBGoldChart
    assert person.says(chart.totalInLabel) == "Total In: 3k"
    person.push("IBGoldChartWindow", "30 Days")
    assert chart.selectedDays == 30
    person.push("IBGoldChartWindow", "Close")
    assert not person.seen(chart.chartWindow)

    person.open("IBProfitTrackerWindow")
    assert person.says(person.IBProfitTracker.periodTitle) == "Today"
    person.push("IBProfitTrackerWindow", "Last 7 Days")
    assert person.says(person.IBProfitTracker.periodTitle) == "Last 7 Days"


def test_the_gold_of_the_other_characters(person):
    window = person.open("IBGoldPanelWindow")
    module = person.IBGoldPanel
    assert window.GetHeight(window) == 100

    person.push("IBGoldPanelWindow", "Show Alts")
    assert window.GetHeight(window) > 100 and person.says(module.altRowPool[1]).startswith("Brunobank - Ragnaros: 1000000g")
    person.push("IBGoldPanelWindow", "Show Alts")
    assert window.GetHeight(window) == 100 and not person.seen(module.totalLabel)


def test_the_gold_panel_opens_as_low_as_it_is_without_them(person):
    """Its place and its width come back. Its height was the one of the other characters, who are not shown when it opens."""
    window = person.open("IBGoldPanelWindow")
    person.game.drag(window, 60, -40)
    person.push("IBGoldPanelWindow", "Show Alts")
    person.game.stretch(window, 50, 0)
    person.wait(1)
    left, top = person.place(window)

    later = Person(person.leave())
    again = later.open("IBGoldPanelWindow")
    assert later.place(again) == (left, top) and (again.GetWidth(again), again.GetHeight(again)) == (300, 100)


def test_the_height_that_it_gives_itself_is_nobodys(person):
    """Only the size that a person leaves is written down."""
    window = person.open("IBGoldPanelWindow")
    person.game.drag(window, 60, -40)
    person.push("IBGoldPanelWindow", "Show Alts")
    person.wait(1)

    assert person.size(window)[1] > 100 and [*person.tools.db.char.windowPositions.goldpanel.values()][4:] == [250, 100]


def test_the_small_window_reads_what_is_pasted(person):
    person.open("IBQuickImportWindow")
    module = person.IBQuickImport
    person.type(module.importBox, "nothing")
    assert person.says(module.statusLabel) == "No recognized import pattern found"
    person.type(module.importBox, coded("[IBLive:1]", [{"num": "WOW-1", "cust": "Ana-Draenor", "gold": 5}]))
    person.game.key("ENTER")
    person.yes()

    assert person.tools.db.char.liveOrders[1].num == "WOW-1"
    person.open("IBLiveOrdersWindow")
    assert person.says(person.IBLiveOrders.countLabel) == "1 order(s)"


ANA = {"name": "Ana", "realm": "Draenor"}
# Every code that can be pasted in the addon, by the name that Quick Import gives it
CODES = {
    "Macro": ONE_MACRO, "Macro Profile": TWO_MACROS,
    "Price List": coded("[IBDiscord:1]", {"macros": [{"macrotext": "WTS Mythic+ 10", "channel": "Trade", "channels": ["Trade"]}]}),
    "Order": coded("[IBOrder:1]", {"order_number": "WOW-1", "buyer": ANA, "whisper_template": "Hi!"}),
    "Payout": _payouts(("Ana", 50)), "Gold List": gold_list(("o:WOW-1:0", "Ana-Draenor", 50, "PAY-7F3K9Q2M")),
    "Roster": coded("[IBRoster:1]", {"players": [ANA]}), "Whispers": coded("[IBWhisper:1]", {"targets": [{"name": "Ana-Draenor", "message": "Hi!"}]}),
    "Live Orders": coded("[IBLive:1]", [{"num": "WOW-1", "cust": "Ana-Draenor", "gold": 5}]),
}


def _quick_import(person: Person, text: str) -> str:
    """Paste it in the small window and press Enter. Returns what it said of it."""
    person.do("/ib quickimport")
    module = person.IBQuickImport
    person.type(module.importBox, text)
    said = person.says(module.statusLabel)
    person.game.key("ENTER")
    if person.asks:
        person.yes()
    person.wait(2)  # it goes away by itself
    return said


def _what_came(person: Person) -> dict:
    """What a code leaves in the addon, after Append if it asks."""
    for question in person.questions():
        person.game.click(question.buttons.cancel)
    boxes = (person.IBGroupInviter.nameInput, person.IBBuyerWhisperer.whisperInputBox, person.IBMailSender.mailInput)
    return {
        "macros": _texts(person), "written": [box and box.GetValue(box) for box in boxes],
        "gold": [row.subject for row in (person.IBGoldList.shownRows or {}).values()], "live": [one.num for one in person.tools.db.char.liveOrders.values()],
        "open": {name for name in WINDOWS if person.frame(name) is not None and person.seen(person.frame(name))},
    }


@pytest.mark.parametrize("name", CODES)
def test_quick_import_takes_what_import_takes(name):
    one, other = Person(), Person()

    _import(one, CODES[name])
    assert _quick_import(other, CODES[name]) == f"Detected: {name} — Press Enter to import"

    came = _what_came(one)
    assert came == _what_came(other) and came != _what_came(Person()) and "IBMacrosImportDialog" not in came["open"]


def test_there_is_no_other_code():
    """The table of IBMacros says them for both."""
    table = re.search(r"^local CODES = \{\n(.+?)\n\}\n", (FOLDER / "modules" / "IBMacros.lua").read_text(encoding="utf-8"), re.S | re.M)[1]

    assert sorted(re.findall(r"^ +(\w+) +=", table, re.M)) == sorted(re.match(r"\[IB(\w+):1\]", code)[1] for code in CODES.values())


NO_CODE = "Unrecognized import format. Copy the whole code, from its [IB...:1]."


@pytest.mark.parametrize("text, why", [
    ("[IBSent:1]abcd", "Unknown import type: [IBSent]. This version of the addon does not take it."),
    ("Look: [IBOrder:1]abcd", NO_CODE), ("nothing", NO_CODE), ("[IBOrder:1]", NO_CODE),
])
def test_what_is_no_code_for_the_addon(text, why, person):
    assert _quick_import(person, text) == "No recognized import pattern found"
    _import(person, text)

    assert person.says(person.IBMacros.importErrorLabel) == why


def test_a_code_that_is_broken_says_why(person):
    """In the window of the import, from the two places."""
    for paste in (_import, _quick_import):
        for text, why in (("[IBOrder:2]abcd", "Unsupported version: 2. Update your addon."), ("[IBLive:1]abcd", "JSON decode failed for [IBLive:1]")):
            paste(person, text)
            assert person.seen(person.frame("IBMacrosImportDialog")) and person.says(person.IBMacros.importErrorLabel) == why


def test_the_menu_of_the_minimap_opens_each_window(person):
    tools = person.tools
    menu = tools.CreatePopupMenu(tools)
    names = [person.says(one) for one in person.inside(menu)]
    opened = []
    for name in names:
        for window in WINDOWS:
            if (frame := person.frame(window)) is not None:
                frame.Hide(frame)
        person.game.cursor = person.lua.eval("{ 300, 900 }")
        tools.ShowPopupMenu(tools)
        person.push("IBToolsPopupMenu", name)
        assert not person.seen(menu)
        opened += [window for window in WINDOWS if person.frame(window) is not None and person.seen(person.frame(window))]

    by_itself = {name for name, (steps, _) in WINDOWS.items() if len(steps) == 1} - {"IBCopyDialog", "IBMacrosExportDialog"}
    assert len(names) == 20 and sorted(opened) == sorted(by_itself)  # Buyer Alert has no window


# ------------------------------------------------------------------------------------------------------------- the boxes


LONG = "".join(chr(33 + n * 7 % 90) for n in range(50_000))


@pytest.mark.parametrize("text", ["", "Zânkor-Azjol-Nerub, Дворец Снов", "one\ntwo\n\nfour", LONG], ids=["nothing", "accents", "lines", "long"])
def test_a_text_goes_in_and_out_whole(text, person):
    person.do("/ib import")
    box = person.IBMacros.importMlBox

    box.SetText(box, text)
    assert box.GetValue(box) == text == box.editBox.GetText(box.editBox)
    person.type(box.editBox, text)
    assert box.GetValue(box) == text


def test_a_long_text_scrolls_with_who_writes_it(person):
    person.do("/ib import")
    box = person.IBMacros.importMlBox
    area, bar = person.know(box.editBox).scrolledBy, box.scrollBar

    person.type(box.editBox, "\n".join(f"line {n}" for n in range(40)))  # 40 lines of 14, in 136
    assert area.GetVerticalScroll(area) == 40 * 14 - 136 == bar.GetValue(bar)  # the last one is seen
    person.game.wheel(box, 1)
    assert area.GetVerticalScroll(area) == 40 * 14 - 136 - 53  # half of the bar, which is 106
    box.editBox.SetCursorPosition(box.editBox, 0)
    assert area.GetVerticalScroll(area) == 0

    person.game.key("ESCAPE")
    assert not box.editBox.HasFocus(box.editBox) and person.seen(person.frame("IBMacrosImportDialog"))
    person.game.slide(bar, 100)
    assert area.GetVerticalScroll(area) == 100
    box.SetText(box, "\n".join(["another"] * 40))  # what the addon puts is seen from its first line
    assert area.GetVerticalScroll(area) == 0 == bar.GetValue(bar)
    person.type(box.editBox, "short")
    assert area.GetVerticalScrollRange(area) == 0 == area.GetVerticalScroll(area)


def test_a_press_below_the_text_is_in_the_box_too(person):
    person.do("/ib import")
    box = person.IBMacros.importMlBox
    box.editBox.ClearFocus(box.editBox)

    person.game.pressAt(box.GetLeft(box) + 50, box.GetBottom(box) + 10)

    assert box.editBox.HasFocus(box.editBox)


# ------------------------------------------------------------------------------------------------------------- the table


@pytest.fixture
def log(person) -> Person:
    """Mail Log with 500 mails. The gold of each one is another order than its day."""
    person.tools.db.char.mailLog = person.lua.eval("""(function()
        local mails = {}
        for n = 1, 500 do
            mails[n] = { from = "Ana" .. n, to = "Vault", subject = "PAY-" .. n, direction = n % 2 == 0 and "received" or "sent",
                timestamp = Game.now - n * 3600, goldAmount = (n * 37) % 501 * 10000, copperAmount = (n * 37) % 501 * 10000, itemsAttached = 0 }
        end
        return mails
    end)()""")
    person.do("/ib maillog")
    return person


def _subjects(log: Person) -> list[str]:
    return [row[2] for row in _of_the_table(log, log.IBMailLog.logScrollTable)]


def test_five_hundred_rows_have_the_frames_of_the_ones_that_are_seen(log):
    before = log.game.count()
    st = log.IBMailLog.logScrollTable

    assert len(st.data) == 500 and len(st.rows) == 14 == st.numberOfRows
    assert _subjects(log) == [f"PAY-{n}" for n in range(1, 15)]
    log.game.wheel(st, -1)
    assert _subjects(log) == [f"PAY-{n}" for n in range(2, 16)]
    for _ in range(10):
        log.game.wheel(st, -1)
    assert _subjects(log)[0] == "PAY-12"
    log.game.slide(st.scrollBar, 243.4)
    assert _subjects(log)[0] == "PAY-244"
    log.game.slide(st.scrollBar, 99_999)
    log.game.wheel(st, -1)
    assert _subjects(log) == [f"PAY-{n}" for n in range(487, 501)]
    log.game.wheel(st, 1)
    assert _subjects(log)[-1] == "PAY-499"

    assert log.game.count() == before


def _head(person: Person, st, n: int) -> None:
    person.game.click(st.heads[n])


def test_a_click_on_a_header_sorts_all_of_them(log):
    st = log.IBMailLog.logScrollTable
    gold = [(n * 37 % 501, n) for n in range(1, 501)]
    arrow = log.know(st.heads[4].arrow)

    _head(log, st, 4)
    assert _subjects(log) == [f"PAY-{n}" for _, n in sorted(gold, reverse=True)[:14]]
    assert list(arrow.part.values()) == [0, 0.5625, 0, 1]  # the picture of the game as it is
    _head(log, st, 4)
    assert _subjects(log) == [f"PAY-{n}" for _, n in sorted(gold)[:14]]
    assert list(arrow.part.values()) == [0, 0.5625, 1, 0]  # and upside down
    _head(log, st, 1)  # its first click is the oldest one
    assert _subjects(log)[0] == "PAY-500"
    assert [head.arrow.IsShown(head.arrow) for head in st.heads.values()] == [True] + [False] * 5
    _head(log, st, 1)
    assert _subjects(log)[0] == "PAY-1"


def test_a_header_with_nothing_to_sort_by_does_nothing(person):
    """The gold of these two tables is written by a function. It gave an error, and so did a value that is not there."""
    ui = person.tools.UI
    make = person.lua.eval("""function(ui)
        local window = ui:Window(UIParent, 400, 300, "Test")
        window:SetPoint("CENTER")
        local st = ui:ScrollTable(window, {
            { name = "Any", width = 80, index = "any" },
            { name = "Made", width = 80, format = function(_, row) return "x" .. tostring(row.any) end },
            { name = "Not", width = 80, index = "any", sortable = false },
        }, 6, 20)
        st:SetPoint("TOPLEFT", window, "TOPLEFT", 10, -60)
        st:SetData({ { any = "9" }, { any = "10" }, { any = "1a" }, {}, { any = 2 }, { any = "b" } })
        return st
    end""")
    st = make(ui)
    given = [row[1] for row in _of_the_table(person, st)]
    assert given == ["x9", "x10", "x1a", "xnil", "x2", "xb"]

    for n in (2, 3):
        _head(person, st, n)
    assert [row[1] for row in _of_the_table(person, st)] == given
    _head(person, st, 1)
    assert [row[0] for row in _of_the_table(person, st)] == ["b", "1a", "", "10", "9", "2"]
    _head(person, st, 1)
    assert [row[0] for row in _of_the_table(person, st)] == ["2", "9", "10", "", "1a", "b"]


def _lit(person: Person, st) -> list[int]:
    """The rows with light."""
    return [n for n, frame in st.rows.items() if frame.IsShown(frame) and (person.know(frame.light).colour or {4: 0})[4] > 0]


def test_the_row_under_the_mouse(log):
    st, tooltip = log.IBMailLog.logScrollTable, log.lua.globals().GameTooltip
    log.game.over(*log.game.middle(st.rows[3]))
    assert _lit(log, st) == [3] and "Subject: PAY-3" in list(tooltip.lines.values()) and log.seen(tooltip)

    log.game.wheel(st, -1)  # the mouse is there, over another one
    assert _lit(log, st) == [3] and "Subject: PAY-4" in list(tooltip.lines.values())
    log.game.over(*log.game.middle(st.rows[5]))
    assert _lit(log, st) == [5] and "Subject: PAY-6" in list(tooltip.lines.values())
    log.game.key("ESCAPE")
    assert not log.seen(tooltip)
    log.do("/ib maillog")
    assert _lit(log, st) == []


def test_a_colour_of_its_own(log):
    """Given by a function in this one, and by a value."""
    st = log.IBMailLog.logScrollTable
    assert [[round(n, 2) for n in log.know(st.rows[n].cells[6]).colour.values()] for n in (1, 2)] == [[0, 1, 0, 1], [0, 0.83, 1, 1]]  # Sent, Received
    assert list(log.know(st.rows[1].cells[2]).colour.values()) == [1, 1, 1, 1]

    st.columns[2].color = log.lua.eval("{ r = 0.1, g = 0.2, b = 0.3 }")
    st.Refresh(st)
    assert list(log.know(st.rows[1].cells[2]).colour.values()) == [0.1, 0.2, 0.3, 1]


def test_the_row_that_is_selected_is_the_same_one_when_it_moves(log):
    st = log.IBMailLog.logScrollTable
    st.EnableSelection(st, True)
    log.game.click(st.rows[3])
    log.game.over(1, 1)
    assert st.GetSelection(st) == 3 and _lit(log, st) == [3]

    log.game.wheel(st, -1)
    log.game.wheel(st, -1)
    assert _lit(log, st) == [1] and st.GetRow(st, st.GetSelection(st)).subject == "PAY-3"
    log.game.wheel(st, -1)
    assert _lit(log, st) == []
    log.game.slide(st.scrollBar, 0)
    _head(log, st, 1)
    log.game.slide(st.scrollBar, 99_999)  # the oldest one is first now
    log.game.over(1, 1)
    assert [_subjects(log)[n - 1] for n in _lit(log, st)] == ["PAY-3"]
    log.game.click(st.rows[_lit(log, st)[0]])  # again: it is not selected any more
    log.game.over(1, 1)
    assert st.GetSelection(st) is None and _lit(log, st) == []


def test_new_data_while_it_is_open(log):
    st, module = log.IBMailLog.logScrollTable, log.IBMailLog
    log.game.slide(st.scrollBar, 200)
    module.RefreshLogTable(module)
    assert _subjects(log)[0] == "PAY-201"  # it stays where it was

    log.type(module.searchBox, "PAY-49")
    log.wait(1)
    assert _subjects(log) == ["PAY-49", *(f"PAY-{n}" for n in range(490, 500))] and log.says(module.summaryLabel).startswith("Entries: 11 ")
    assert not log.seen(module.searchPlaceholder)
    log.type(module.searchBox, "nobody")
    log.wait(1)
    assert _subjects(log) == []
    log.type(module.searchBox, "")
    log.wait(1)
    assert len(_subjects(log)) == 14 and log.seen(module.searchPlaceholder)

    log.push("IBMailLogWindow", "Clear Log")
    log.yes()
    assert _subjects(log) == []


def test_a_bigger_window_has_more_rows(log):
    window, st = log.frame("IBMailLogWindow"), log.IBMailLog.logScrollTable
    bounds = window.GetWidth(window), window.GetHeight(window)
    wide = st.columns[2].width

    assert log.game.stretch(window, 100, -100)

    assert (window.GetWidth(window), window.GetHeight(window)) == (bounds[0] + 100, bounds[1] + 100)
    assert st.numberOfRows == 20 and _subjects(log) == [f"PAY-{n}" for n in range(1, 21)]
    last = st.rows[20]
    assert last.GetBottom(last) >= st.GetBottom(st) and st.GetBottom(st) > window.GetBottom(window)
    cell, head = last.cells[2], st.heads[2]
    assert st.columns[2].width > wide and (cell.GetLeft(cell), cell.GetWidth(cell)) == (head.GetLeft(head) + 2, st.columns[2].width - 4)

    log.game.stretch(window, 0, 9_999)
    assert window.GetHeight(window) == 300 and st.numberOfRows == 8 and len(_subjects(log)) == 8
