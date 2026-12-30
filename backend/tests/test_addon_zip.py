"""scripts/addon_zip.py makes the zip of the addon that people install and that goes to CurseForge: one folder, with what the game loads and
nothing else, and the licences of the libraries. What the game loads is read here by itself (addon.py), so a file that the script forgets is
missed."""

from __future__ import annotations

import importlib.util
import re
import shutil
from pathlib import Path
from zipfile import ZipFile

import pytest

from tests.addon import FILES, FOLDER, VERSION, _files

REPOSITORY = Path(__file__).resolve().parents[2]  # in the container it is `/`, with the files that checks.yaml puts there
_spec = importlib.util.spec_from_file_location("addon_zip", REPOSITORY / "scripts" / "addon_zip.py")
addon_zip = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(addon_zip)


@pytest.fixture(scope="module")
def unzipped(tmp_path_factory) -> Path:
    """The folder where the game keeps the addons, with the zip in it."""
    folder = tmp_path_factory.mktemp("AddOns")
    made = addon_zip.make(FOLDER, tmp_path_factory.mktemp("made"))
    assert made.name == f"InfinityBoostTools-v{VERSION}.zip"
    with ZipFile(made) as file:
        assert file.testzip() is None and len(file.namelist()) == len(set(file.namelist()))
        file.extractall(folder)
    return folder


def _names(folder: Path) -> set[str]:
    return {path.relative_to(folder).as_posix() for path in folder.rglob("*") if path.is_file()}


def test_it_is_one_folder(unzipped):
    assert [path.name for path in unzipped.iterdir()] == ["InfinityBoostTools"]


def test_everything_that_the_addon_names_is_inside(unzipped):
    """What the .toc and embeds.xml name, and what those name."""
    inside = unzipped / "InfinityBoostTools"

    loads = _files(inside / "InfinityBoostTools.toc")

    assert [path.relative_to(inside) for path in loads] == [path.relative_to(FOLDER) for path in FILES] and len(loads) > 30
    assert all(path.read_bytes() == (FOLDER / path.relative_to(inside)).read_bytes() for path in loads)


def test_nothing_else_is(unzipped):
    """Neither a library that nobody names, nor the papers of the ones that are there."""
    names = _names(unzipped / "InfinityBoostTools")

    assert {name for name in names if name.endswith(".lua")} == {path.relative_to(FOLDER).as_posix() for path in FILES}
    assert {name for name in names if not name.endswith((".lua", ".xml"))} == {
        "InfinityBoostTools.toc", "media/IBLogoNew.tga", "libs/LICENSES.txt"}
    assert {"Bindings.xml", "embeds.xml", "libs/AceAddon-3.0/AceAddon-3.0.xml"} <= names and "libs/LibDBIcon-1.0/lib.xml" not in names


LIBRARIES = sorted(path.name for path in (FOLDER / "libs").iterdir() if path.is_dir())


def test_each_library_is_there_for_something():
    """The addon asks for it, or another library does. One that is only loaded is more to download, and one more licence to keep."""
    asks = {}
    for path in FILES:
        code = re.sub(r"--\[(=*)\[.*?\]\1\]|--[^\n]*", "", path.read_text(encoding="utf-8"), flags=re.S)
        inside = path.relative_to(FOLDER).parts
        asks.setdefault(inside[1] if inside[0] == "libs" else "the addon", []).append(code)

    for name in LIBRARIES:
        others = "".join(code for who, codes in asks.items() if who != name for code in codes)
        assert re.search(rf"""["']{re.escape(name)}["']|\b{re.escape(name)}\(""", others), f"nothing asks for {name}"


# RecordMacroSend is where Macro Performance would hear of a macro that is sent. The other two are for the tests
FOR_SOMEBODY_ELSE = {"RecordMacroSend", "GetPredefinedVariables", "shownRows"}


def test_nothing_of_the_modules_is_there_for_nobody():
    """A function that nobody calls, and a field that is written and that nobody reads."""
    ours, theirs = ("\n".join(re.sub(r"--[^\n]*", "", path.read_text(encoding="utf-8")) for path in FILES if ("libs" in path.parts) is inside)
                    for inside in (False, True))
    written = r"\bfunction [\w.]+[.:](\w+)\(|(?<=[\w)\]])\.(\w+) =(?!=)"

    names = {one or other for one, other in re.findall(written, ours)}
    read = set(re.findall(r"\w+", re.sub(written, "", ours) + theirs))  # the libraries call OnInitialize

    assert names - read == FOR_SOMEBODY_ELSE and len(names) > 300


def test_the_library_without_a_licence_is_not_there(unzipped):
    """The windows were made with StdUi, whose author names none, so it cannot be given to anybody. They are of modules/IBUI.lua now."""
    addon = unzipped / "InfinityBoostTools"

    assert "modules/IBUI.lua" in _names(addon)
    assert [name for name in _names(FOLDER) | _names(addon) if "stdui" in name.lower()] == []
    for folder in (FOLDER, addon):
        texts = [path for path in folder.rglob("*") if path.suffix in (".lua", ".xml", ".toc", ".txt")]
        assert [path.name for path in texts if "stdui" in path.read_text(encoding="utf-8").lower()] == []


def test_the_licence_of_each_library_is_inside(unzipped):
    """Ace3 asks for its text to go with it, and has none in its files. LibDeflate and LibSerialize have theirs at the top."""
    inside = unzipped / "InfinityBoostTools" / "libs"
    licences = (inside / "LICENSES.txt").read_text(encoding="utf-8")

    assert [name for name in LIBRARIES if not re.search(rf"^(?:\S.*)?\b{re.escape(name)}\b.*\n +https://\S+", licences, re.M)] == []
    assert "Copyright (c) 2007, Ace3 Development Team" in licences and "Redistributions of source code must retain" in licences
    deflate = (inside / "LibDeflate" / "LibDeflate.lua").read_text(encoding="utf-8")
    assert "@license zlib License" in deflate and "This notice may not be removed or altered from any source distribution." in deflate
    assert "Permission is hereby granted, free of charge" in (inside / "LibSerialize" / "LibSerialize.lua").read_text(encoding="utf-8")


@pytest.mark.parametrize("file", ["modules/IBMacros.lua", "libs/LICENSES.txt"])
def test_a_file_that_is_not_there_makes_no_zip(file, tmp_path):
    """Somebody wrote its name in the .toc and forgot it: the addon would be broken for everybody."""
    copy = shutil.copytree(FOLDER, tmp_path / "InfinityBoostTools")
    (copy / file).unlink()

    with pytest.raises(SystemExit, match=re.escape(Path(file).name)):
        addon_zip.make(copy, tmp_path / "made")

    assert not (tmp_path / "made").exists()
