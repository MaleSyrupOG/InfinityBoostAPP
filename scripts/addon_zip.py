"""Makes the zip of the addon: the one that people install, and the one that goes to CurseForge.

    python scripts/addon_zip.py [folder]    writes InfinityBoostTools-v<version>.zip in that folder, or in dist/

It has one folder, InfinityBoostTools, with what the game loads and nothing else: the .toc, what it names and what the .xml files name
inside it, the key bindings, which the game looks for by itself, and the pictures of the addon that one of those files names. The licences of
its libraries go with them. If one of them is not there, no zip is made.
"""
import re
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
ADDON = ROOT / "addon" / "InfinityBoostTools"
OUT = ROOT / "dist"  # git does not look at it
LICENCES = "libs/LICENSES.txt"


def _find(folder: Path, name: str, named_in: Path) -> Path:
    """A file by its name, as the game does: with either slash, and capitals or not."""
    path = folder
    for part in re.split(r"[\\/]+", name):
        path = next((one for one in path.iterdir() if one.name.lower() == part.lower()), None) if path.is_dir() else None
        if path is None:
            raise SystemExit(f"{named_in.name} names {name}, and it is not there. No zip was made.")
    return path


def what_it_loads(addon: Path) -> list[Path]:
    found: dict[Path, None] = {}  # each one once, in order

    def take(path: Path) -> None:
        kind = path.suffix.lower()
        if path in found:
            return
        found[path] = None
        if kind not in (".toc", ".xml", ".lua"):
            return
        text = path.read_text(encoding="utf-8")
        if kind == ".xml":
            for name in re.findall(r'<(?:Script|Include)\s+file="([^"]+)"', re.sub(r"<!--.*?-->", "", text, flags=re.S)):
                take(_find(path.parent, name, path))
            return
        if kind == ".toc":
            for line in text.splitlines():
                if line.strip() and not line.startswith("#"):
                    take(_find(addon, line.strip(), path))
        # A picture is named by its whole path in the game, with its .tga or without it
        for name in re.findall(rf"Interface[\\/]+AddOns[\\/]+{addon.name}[\\/]+([\w\\/.\-]+)", text):
            take(_find(addon, name if name.lower().endswith(".tga") else f"{name}.tga", path))

    take(addon / f"{addon.name}.toc")
    if (bindings := addon / "Bindings.xml").exists():
        take(bindings)
    return list(found)


def make(addon: Path = ADDON, folder: Path = OUT) -> Path:
    files = [*what_it_loads(addon), _find(addon, LICENCES, Path(__file__))]
    version = re.search(r"^## Version: *(\S+)", files[0].read_text(encoding="utf-8"), re.M)[1]
    folder.mkdir(parents=True, exist_ok=True)
    made = folder / f"{addon.name}-v{version}.zip"
    with ZipFile(made, "w", ZIP_DEFLATED) as zipped:
        for path in files:
            zipped.write(path, path.relative_to(addon.parent).as_posix())
    return made


if __name__ == "__main__":
    print(make(folder=Path(sys.argv[1]) if len(sys.argv) > 1 else OUT))
