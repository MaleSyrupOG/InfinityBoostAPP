"""scripts/addon_zip.py makes the zip of the addon that people install and that goes to CurseForge: one folder, with what the game loads and
nothing else. What the game loads is read here by itself (addon.py), so a file that the script forgets is missed."""

from __future__ import annotations

import importlib.util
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

    assert [path.relative_to(inside) for path in loads] == [path.relative_to(FOLDER) for path in FILES] and len(loads) > 80
    assert all(path.read_bytes() == (FOLDER / path.relative_to(inside)).read_bytes() for path in loads)


def test_nothing_else_is(unzipped):
    """Neither a library that nobody names, nor the papers of the ones that are there."""
    names = _names(unzipped / "InfinityBoostTools")

    assert {name for name in names if name.endswith(".lua")} == {path.relative_to(FOLDER).as_posix() for path in FILES}
    assert {name for name in names if not name.endswith((".lua", ".xml"))} == {"InfinityBoostTools.toc", "media/IBLogoNew.tga"}
    assert {"Bindings.xml", "embeds.xml", "libs/StdUi/StdUi.xml"} <= names and "libs/LibDBIcon-1.0/lib.xml" not in names


def test_a_file_that_is_not_there_makes_no_zip(tmp_path):
    """Somebody wrote its name in the .toc and forgot it: the addon would be broken for everybody."""
    copy = shutil.copytree(FOLDER, tmp_path / "InfinityBoostTools")
    (copy / "modules" / "IBMacros.lua").unlink()

    with pytest.raises(SystemExit, match=r"modules\\IBMacros\.lua"):
        addon_zip.make(copy, tmp_path / "made")

    assert not (tmp_path / "made").exists()
