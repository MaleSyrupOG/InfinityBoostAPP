"""A picture without what the phone or the program wrote in it: where it was taken, when and with what.

Its file is a row of blocks. The ones that are needed to show it stay, each one as it came, and any other goes: a new kind of note too. So
does what comes after its end, where a phone saves another picture or a video. Nothing is drawn for it, so a picture that is huge once it is
open costs nothing here. Whoever opens it does draw it, so how many pixels it has is read too.

Only one thing of the notes changes how it looks, and it is written again without the others: which way up it goes.
"""
import re
import struct
import zlib
from functools import partial

# Of a JPEG, what is not one of these: the marks of its drawing (C0-CF, DA-DF), and of the programs only its colours and how they are mixed
_JPEG_SHOWS = {*range(0xC0, 0xD0), *range(0xDA, 0xE0)}
_JPEG_SIZES = {*range(0xC0, 0xD0)} - {0xC4, 0xC8, 0xCC}  # of those, the ones that say how large it is
_JPEG_COLOURS = {0xE0: b"JFIF\0", 0xE2: b"ICC_PROFILE\0", 0xEE: b"Adobe"}
_NEXT_BLOCK = re.compile(rb"\xff[^\x00\xd0-\xd7]")  # inside a drawing, 0xFF is one of its bytes with these after it
_PNG_SHOWS = {
    b"IHDR", b"PLTE", b"IDAT", b"IEND", b"tRNS", b"gAMA", b"cHRM", b"sRGB", b"iCCP", b"cICP", b"mDCV", b"cLLI", b"sBIT", b"bKGD", b"hIST", b"pHYs",
    b"sPLT", b"acTL", b"fcTL", b"fdAT",
}
_WEBP_SHOWS = {b"VP8 ", b"VP8L", b"VP8X", b"ALPH", b"ANIM", b"ANMF", b"ICCP"}
_GIF_SHOWS = {b"NETSCAPE2.0", b"ANIMEXTS1.0", b"ICCRGBG1012"}  # of the programs: how many times it is shown, and its colours

# A picture is gone over by the only process of the API, which answers nobody else meanwhile. The most that one of 10 MB has: 25 a JPEG that is drawn
# in several times and with its small copies, 1,300 a PNG, and 43,000 a GIF, which is in parts of 255 bytes. A GIF of ten minutes, with 15,000 small
# pictures, has 60,000.
MOST_BLOCKS = 100_000
# An 8K screen has 33 million, and the photo of a phone of 50 megapixels up to 50.4
MOST_PIXELS = 52_000_000


class TooManyPixels(ValueError):
    """It is a picture, and whoever sends it can make it smaller. What it says is for them."""


class _Blocks:
    """The ones that have been read of one picture."""

    def __init__(self) -> None:
        self.read = 0

    def one_more(self) -> None:
        self.read += 1
        if self.read > MOST_BLOCKS:
            raise ValueError("No picture is made of as many")


_little = partial(int.from_bytes, byteorder="little")


def _refuse_if_huge(width: int, height: int) -> None:
    if width * height > MOST_PIXELS:
        raise TooManyPixels(
            f"This picture is too large: {width:,} x {height:,} pixels, and {MOST_PIXELS // 1_000_000} million is the most. Make it smaller and send it again"
        )


def _way_up(notes: bytes, blocks: _Blocks) -> int | None:
    """What they say of it, if it is not as it is saved."""
    order = {b"II": "<", b"MM": ">"}.get(notes[:2])
    if not order:
        return None
    try:
        first, = struct.unpack_from(f"{order}I", notes, 4)
        many, = struct.unpack_from(f"{order}H", notes, first)
        for at in range(first + 2, first + 2 + many * 12, 12):
            blocks.one_more()
            mark, _, _, way = struct.unpack_from(f"{order}HHIH", notes, at)
            if mark == 0x0112:
                return way if 2 <= way <= 8 else None
    except struct.error:  # they say that they go on, and they do not
        pass
    return None


def _only_the_way_up(way: int) -> bytes:
    return b"MM\0*" + struct.pack(">IHHHIHHI", 8, 1, 0x0112, 3, 1, way, 0, 0)


def _jpeg(content: bytes) -> bytes:
    kept, way, is_drawn, at, blocks = [], None, False, 2, _Blocks()
    while (found := content.find(b"\xff", at)) >= 0 and found + 4 <= len(content):
        blocks.one_more()
        at, mark = found, content[found + 1]
        if mark == 0xD9:
            break
        if mark == 0xFF:
            at += 1
            continue
        end = at + 2 + int.from_bytes(content[at + 2:at + 4], "big")
        inside = content[at + 4:end]
        if mark == 0xDA:
            is_drawn, after = True, _NEXT_BLOCK.search(content, end)
            end = after.start() if after else len(content)
        elif mark in _JPEG_SIZES:
            _refuse_if_huge(int.from_bytes(inside[3:5]), int.from_bytes(inside[1:3]))
        if mark in _JPEG_SHOWS or inside.startswith(_JPEG_COLOURS.get(mark, b"\0nothing")):
            kept.append(content[at:end])
        elif mark == 0xE1 and inside.startswith(b"Exif\0\0"):
            way = way or _way_up(inside[6:], blocks)
        at = end
    if not is_drawn:
        raise ValueError("Nothing is drawn in it")
    if way:
        notes = b"Exif\0\0" + _only_the_way_up(way)
        kept.insert(0, b"\xff\xe1" + struct.pack(">H", len(notes) + 2) + notes)
    return b"\xff\xd8" + b"".join(kept) + b"\xff\xd9"


def _png(content: bytes) -> bytes:
    kept, way, names, at, blocks = [], None, set(), 8, _Blocks()
    while at + 12 <= len(content) and b"IEND" not in names:
        blocks.one_more()
        size, name = struct.unpack_from(">I4s", content, at)
        end = at + 12 + size
        if end > len(content):
            break
        if name == b"IHDR":
            _refuse_if_huge(int.from_bytes(content[at + 8:at + 12]), int.from_bytes(content[at + 12:at + 16]))
        if name in _PNG_SHOWS:
            kept.append(content[at:end])
        elif name == b"eXIf":
            way = way or _way_up(content[at + 8:end - 4], blocks)
        names.add(name)
        at = end
    if not {b"IHDR", b"IDAT"} <= names:
        raise ValueError("Nothing is drawn in it")
    if way:
        notes = b"eXIf" + _only_the_way_up(way)
        kept.insert(1, struct.pack(">I", len(notes) - 4) + notes + struct.pack(">I", zlib.crc32(notes)))
    return content[:8] + b"".join(kept)


def _refuse_a_huge_webp(name: bytes, begins: bytes) -> None:
    """Each kind of its blocks says it in its own way, and any of them can be the one that is drawn. Most say one less than there are."""
    if name == b"VP8 ":  # the two bits over each number are something else
        _refuse_if_huge(_little(begins[6:8]) & 0x3FFF, _little(begins[8:10]) & 0x3FFF)
    elif name == b"VP8L":  # 14 bits each, one after the other
        both = _little(begins[1:5])
        _refuse_if_huge((both & 0x3FFF) + 1, (both >> 14 & 0x3FFF) + 1)
    elif name in (b"VP8X", b"ANMF"):
        first = 4 if name == b"VP8X" else 6
        _refuse_if_huge(_little(begins[first:first + 3]) + 1, _little(begins[first + 3:first + 6]) + 1)


def _webp(content: bytes) -> bytes:
    kept, way, names, at, blocks = [], None, set(), 12, _Blocks()
    whole = min(len(content), 8 + int.from_bytes(content[4:8], "little"))
    while at + 8 <= whole:
        blocks.one_more()
        name, size = struct.unpack_from("<4sI", content, at)
        end = at + 8 + size + size % 2
        if at + 8 + size > whole:
            break
        if name == b"VP8X" and size < 10:  # it says how big the picture is, and what is in it
            raise ValueError("Nothing is drawn in it")
        _refuse_a_huge_webp(name, content[at + 8:at + 20])
        if name in _WEBP_SHOWS:
            kept.append(content[at:end])
            names.add(name)
        elif name == b"EXIF":
            way = way or _way_up(content[at + 8:end].removeprefix(b"Exif\0\0"), blocks)
        at = end
    if not names & {b"VP8 ", b"VP8L", b"ANMF"}:
        raise ValueError("Nothing is drawn in it")
    if kept[0][:4] == b"VP8X":  # it says which other blocks there are: the notes are 0x08 and 0x04
        way_too = 0x08 if way else 0
        kept[0] = kept[0][:8] + bytes((kept[0][8] & ~0x0C | way_too,)) + kept[0][9:]
        if way:
            notes = _only_the_way_up(way)
            kept.append(b"EXIF" + struct.pack("<I", len(notes)) + notes)
    parts = b"WEBP" + b"".join(kept)
    return b"RIFF" + struct.pack("<I", len(parts)) + parts


def _colours_of_a_gif(flags: int) -> int:
    """How long its list of colours is. None is nothing."""
    return 3 * 2 ** ((flags & 7) + 1) if flags & 0x80 else 0


def _parts_of_a_gif(content: bytes, at: int, blocks: _Blocks) -> tuple[int, bool]:
    """What a block says goes in parts, each one with its length before, until one of nothing. Where they end, and if they are all there."""
    while at < len(content):
        blocks.one_more()
        size = content[at]
        if not size:
            return at + 1, True
        if at + 1 + size > len(content):
            break
        at += 1 + size
    return at, False


def _gif(content: bytes) -> bytes:
    at = 13 + _colours_of_a_gif(content[10]) if len(content) > 13 else len(content)
    blocks = _Blocks()
    kept, its_time, is_drawn = [content[:at]], b"", False  # its_time: how long the next picture is there. It goes before it
    while at < len(content):
        mark = content[at]
        if mark == 0x2C and at + 10 < len(content):  # one of its pictures
            _refuse_if_huge(_little(content[at + 5:at + 7]), _little(content[at + 7:at + 9]))
            begins = at + 11 + _colours_of_a_gif(content[at + 9])
            end, is_whole = _parts_of_a_gif(content, begins, blocks)
            if end <= begins:
                break
            kept += [its_time, content[at:end], b"" if is_whole else b"\0"]
            its_time, is_drawn = b"", is_drawn or end > begins + 1
        elif mark == 0x21:
            end, is_whole = _parts_of_a_gif(content, at + 2, blocks)
            kind = content[at + 1:at + 2]
            if kind == b"\xf9":
                its_time = content[at:end]
            elif kind == b"\x01":  # a text over it, which has its own time
                its_time = b""
            elif kind == b"\xff" and is_whole and content[at + 3:at + 14] in _GIF_SHOWS:
                kept.append(content[at:end])
        else:
            break
        if not is_whole:
            break
        at = end
    if not is_drawn:
        raise ValueError("Nothing is drawn in it")
    _refuse_if_huge(_little(content[6:8]), _little(content[8:10]))
    return b"".join(kept) + b";"


_KINDS = {"image/jpeg": _jpeg, "image/png": _png, "image/webp": _webp, "image/gif": _gif}


def without_notes(content: bytes, mime: str) -> bytes:
    """The same picture. Raises ValueError if there is none in it, or none that somebody can open."""
    return _KINDS[mime](content)
