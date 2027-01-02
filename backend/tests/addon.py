"""The addon of the game, with its real files, in Lua 5.1 and over a small copy of the game (addon_game.lua)."""

from __future__ import annotations

import base64
import json
import re
from pathlib import Path

from lupa.lua51 import LuaRuntime

HERE = Path(__file__).resolve().parent
FOLDER = HERE.parents[1] / "addon" / "InfinityBoostTools"  # in the container it is /addon (checks.yaml)
if not FOLDER.exists():
    FOLDER = Path("/addon/InfinityBoostTools")


def _file(folder: Path, name: str) -> Path:
    """The computers of the players do not look at the capitals of a name."""
    path = folder
    for part in re.split(r"[\\/]", name):
        path = next(one for one in path.iterdir() if one.name.lower() == part.lower())
    return path


def _files(path: Path) -> list[Path]:
    """What a file of the addon loads, in order."""
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".toc":
        names = [line.strip() for line in text.splitlines() if line.strip() and not line.startswith("#")]
    elif path.suffix == ".xml":
        names = re.findall(r'<(?:Script|Include)\s+file="([^"]+)"', re.sub(r"<!--.*?-->", "", text, flags=re.S))
    else:
        return [path]
    return [one for name in names for one in _files(_file(path.parent, name))]


FILES = _files(FOLDER / "InfinityBoostTools.toc")
VERSION = re.search(r"^## Version: (.+)$", (FOLDER / "InfinityBoostTools.toc").read_text(encoding="utf-8"), re.M)[1]


def coded(prefix: str, said) -> str:
    return prefix + base64.b64encode(json.dumps(said, ensure_ascii=False).encode()).decode()


def read(code: str) -> tuple[str, dict]:
    """A code of the addon: its prefix, and what it has."""
    prefix, _, text = code.partition("]")
    return f"{prefix}]", json.loads(base64.b64decode(text, validate=True))


def gold_list(*rows: tuple[str, str, int, str], name: str = "a-list") -> str:
    """[IBGold:1] of (id, to, gold, subject)."""
    return coded("[IBGold:1]", {"list": name, "rows": [
        {"id": one, "to": to, "gold": gold, "subject": subject} for one, to, gold, subject in rows]})


class Addon:
    """A character of somebody, since they enter until they leave. `saved`: what the game had written when they left before. `others`: what
    another addon leaves there before this one."""

    def __init__(
        self, saved: str = "", *, name: str = "Brunobank", realm: str = "Ragnaros", gold: int = 1_000_000, copper: int = 0, now: int | None = None,
        others: str = "",
    ):
        self.lua = LuaRuntime(unpack_returned_tuples=True)
        self.lua.execute((HERE / "addon_game.lua").read_text(encoding="utf-8"))
        self.game = self.lua.globals().Game
        self.game.name, self.game.realm, self.game.version, self.game.money = name, realm, VERSION, gold * 10_000 + copper
        if now:
            self.game.now = now
        self.lua.execute(others)
        run = self.lua.eval("function(text, name) return assert(loadstring(text, '@' .. name))('InfinityBoostTools', {}) end")
        for path in FILES:
            run(path.read_text(encoding="utf-8"), path.name)
        self.lua.execute(saved)
        self.game.login()

    def __getattr__(self, name: str):
        """A module of the addon, by its name."""
        module = self.lua.globals().InfinityBoostTools.GetModule(self.lua.globals().InfinityBoostTools, name, True)
        if module is None:
            raise AttributeError(name)
        return module

    def do(self, text: str):
        """Something of the chat, or a line of Lua."""
        return self.lua.execute(text) if not text.startswith("/ib") else self.lua.globals().SlashCmdList.IB(text.removeprefix("/ib").strip())

    def leave(self) -> str:
        """/reload, or another character: what the game writes."""
        return self.game.saved()

    def unlock(self) -> None:
        """What /ib unlock leaves in a character."""
        self.lua.globals().InfinityBoostTools.db.char.verified = True

    # ------------------------------------------------------------------------------------------ the windows, as a person

    def _labels(self, module, name: str) -> str:
        return re.sub(r"\|c[0-9a-f]{8}|\|r", "", module[name].GetText(module[name]) or "")

    def load(self, code: str) -> str:
        """/ib gold-list, paste and press Load. Returns what the window says."""
        self.do("/ib gold-list")
        module = self.IBGoldList
        module.pasteBox.editBox.Paste(module.pasteBox.editBox, code)
        module.loadBtn.Click(module.loadBtn)
        return self.notice

    def press(self, name: str) -> None:
        """A button of the window of the list: send, cancel, sentIt, didNot, older."""
        button = self.IBGoldList[f"{name}Btn"]
        assert button.IsEnabled(button), f"{name} cannot be pressed"
        button.Click(button)

    def can(self, name: str) -> bool:
        button = self.IBGoldList[f"{name}Btn"]
        return bool(button.IsEnabled(button))

    @property
    def asks(self) -> str | None:
        """The question that is open."""
        return next((re.sub(r"\|c[0-9a-f]{8}|\|r", "", popup.text) for popup in self.game.popups.values()), None)

    def yes(self) -> None:
        self.game.press(True)

    def no(self) -> None:
        self.game.press(False)

    def wait(self, seconds: float = 30) -> None:
        self.game["pass"](seconds)

    def send(self, wait: float = 30) -> None:
        """Press Send, say yes and wait."""
        self.press("send")
        self.yes()
        self.wait(wait)

    @property
    def notice(self) -> str:
        return self._labels(self.IBGoldList, "noticeLabel")

    @property
    def rows(self) -> list[tuple[str, int, str]]:
        """What the window shows of each mail: its subject, its gold and how it is."""
        return [(row.subject, row.amount, re.sub(r"\|c[0-9a-f]{8}|\|r", "", row.shown)) for row in self.IBGoldList.shownRows.values()]

    @property
    def code(self) -> str:
        """The code that it gives back."""
        box = self.IBGoldList.codeBox.editBox
        return box.GetText(box)

    def put(self, *mails: dict) -> None:
        """What is in the mailbox: sender, subject, gold (or copper) and when it arrived."""
        self.game.inbox = self.lua.table_from([
            self.lua.table_from({"copper": mail.get("gold", 0) * 10_000, **{k: v for k, v in mail.items() if k != "gold"}}) for mail in mails])

    def look(self) -> None:
        """Open the mailbox and close it."""
        self.game.open()
        self.wait(2)
        self.game.close()

    def arrived(self, everything: bool = False) -> dict | None:
        """/ib arrived, and the code of the new ones or of all of them."""
        self.do("/ib arrived")
        module = self.IBArrivedMail
        button = module.allBtn if everything else module.newBtn
        if not button.IsEnabled(button):
            return None
        button.Click(button)
        box = module.codeBox.editBox
        prefix, said = read(box.GetText(box))
        assert prefix == "[IBArrived:1]"
        return said

    @property
    def said(self) -> list[str]:
        """What it wrote in the chat, without the colours."""
        return [re.sub(r"\|c[0-9a-f]{8}|\|r", "", line) for line in self.game.said.values()]

    @property
    def sent(self) -> list[tuple[str, str, int]]:
        """The mails that left, with their gold."""
        return [(mail.to, mail.subject, mail.copper // 10_000) for mail in self.game.sent.values()]
