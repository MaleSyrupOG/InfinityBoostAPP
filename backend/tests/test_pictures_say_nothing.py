"""A picture that somebody sends is saved without what their phone wrote in it: where they were, when and with what.

Covers:
- It goes from the evidence of a dispute and from the pictures of an order, whoever sends them and from where, and the rest is the same picture
- It still goes the right way up: that is the only thing that is kept of what the phone wrote
- What a phone saves after the end of a picture, such as another picture or a video, goes too
- A GIF goes on moving, as many times as it did, without what somebody wrote in it
- A file that only begins like a picture is not one, and neither is one in many more blocks than a picture needs
- A picture that is too large to be open is refused, and it says so: a small file can have more pixels than a computer has memory
"""

from __future__ import annotations

import base64
import struct
import zlib

import pytest

from app import picture_notes
from app.models.operations import Dispute, DisputeCategory
from app.models.marketing import Bundle
from app.picture_notes import MOST_BLOCKS, MOST_PIXELS
from app.upload_validation import validate_evidence_upload, validate_image_upload
from tests.test_team_invitations import _ok, as_user, build, invite, invited, person  # noqa: F401  most of them are fixtures
from tests.test_team_recovery import team  # noqa: F401  a fixture

pytestmark = pytest.mark.asyncio(loop_scope="session")

# Three pixels by two, as a program writes them, without anything else
JPEG = base64.b64decode(
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDABsSFBcUERsXFhceHBsgKEIrKCUlKFE6PTBCYFVlZF9VXVtqeJmBanGQc1tdhbWGkJ6jq62rZ4C8ybqmx5moq6T/2wBDARweHigjKE4rK06k"
    "bl1upKSkpKSkpKSkpKSkpKSkpKSkpKSkpKSkpKSkpKSkpKSkpKSkpKSkpKSkpKSkpKSkpKT/wAARCAACAAMDASIAAhEBAxEB/8QAFQABAQAAAAAAAAAAAAAAAAAAAAT/xAAXEAEBAQEA"
    "AAAAAAAAAAAAAAAAAREh/8QAFQEBAQAAAAAAAAAAAAAAAAAAAwX/xAAXEQADAQAAAAAAAAAAAAAAAAAAATEC/9oADAMBAAIRAxEAPwCGcmQAGqyuof/Z"
)
# It is drawn in several times, with blocks between them
JPEG_IN_PARTS = base64.b64decode(
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAFA3PEY8MlBGQUZaVVBfeMiCeG5uePWvuZHI////////////////////////////////////////////////////wgALCAABAAIBAREA/8QA"
    "FAABAAAAAAAAAAAAAAAAAAAAA//aAAgBAQAAAAEP/8QAFBABAAAAAAAAAAAAAAAAAAAAAP/aAAgBAQABBQJ//8QAFBABAAAAAAAAAAAAAAAAAAAAAP/aAAgBAQAGPwJ//8QAFBABAAAA"
    "AAAAAAAAAAAAAAAAAP/aAAgBAQABPyF//9oACAEBAAAAEP8A/8QAFBABAAAAAAAAAAAAAAAAAAAAAP/aAAgBAQABPxB//9k="
)
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAMAAAACCAIAAAASFvFNAAAAGUlEQVR4nGNkYPh/Qk6egYGB8YScHAMYAAAp3wMLsgsR9wAAAABJRU5ErkJggg==")
WEBP = base64.b64decode("UklGRiIAAABXRUJQVlA4TBUAAAAvAkAAAA8wHoP8j//5Dx7c4CCi/yEA")
# Two pictures of one pixel, one after the other for ever, as a program writes them
GIF = (
    b"GIF89a\x01\0\x01\0\x80\0\0\xff\0\0\0\0\xff" b"!\xff\x0bNETSCAPE2.0\x03\x01\0\0\0"
    b"!\xf9\x04\0\x0a\0\0\0,\0\0\0\0\x01\0\x01\0\0\x02\x02D\x01\0" b"!\xf9\x04\0\x0a\0\0\0,\0\0\0\0\x01\0\x01\0\x80\0\xff\0\0\0\0\x02\x02D\x01\0;"
)
HOME = b"41.3874 N 2.1686 E"


def _notes(way: int | None = 6, order: str = ">") -> bytes:
    """What a phone writes: which way up it was held, and where it was."""
    marks = [(0x010F, 2, len(HOME), 100), *([(0x0112, 3, 1, way << 16 if order == ">" else way)] if way else []), (0x8825, 4, 1, 60)]
    first = struct.pack(order + "H", len(marks)) + b"".join(struct.pack(order + "HHII", *one) for one in marks) + b"\0" * 4
    return ((b"MM\0*" if order == ">" else b"II*\0") + struct.pack(order + "I", 8) + first).ljust(100, b"\0") + HOME


def _block(marker: int, inside: bytes) -> bytes:
    return bytes((0xFF, marker)) + struct.pack(">H", len(inside) + 2) + inside


def _chunk(name: bytes, inside: bytes) -> bytes:
    return struct.pack(">I", len(inside)) + name + inside + struct.pack(">I", zlib.crc32(name + inside))


def _part(name: bytes, inside: bytes) -> bytes:
    return name + struct.pack("<I", len(inside)) + inside + b"\0" * (len(inside) % 2)


COLOURS = b"ICC_PROFILE\0\1\1the colours"  # without it a picture looks different


def _jpeg(way: int | None = 6, order: str = ">", picture: bytes = JPEG) -> bytes:
    """As a phone does it, with a second picture after its end."""
    said = [_block(0xE1, b"Exif\0\0" + _notes(way, order)), _block(0xE1, b"http://ns.adobe.com/xap/1.0/\0<x>" + HOME), _block(0xE2, COLOURS),
            _block(0xE2, b"MPF\0" + HOME), _block(0xED, b"Photoshop 3.0\0" + HOME), _block(0xFE, HOME)]
    return picture[:2] + b"".join(said) + picture[2:-2] + b"\xff\xd9" + JPEG[:2] + _block(0xE1, b"Exif\0\0" + _notes()) + JPEG[2:] + b"ftypmp42" + HOME


def _png(way: int | None = 6) -> bytes:
    said = [_chunk(b"iCCP", b"P\0\0the colours"), _chunk(b"eXIf", _notes(way)), _chunk(b"tEXt", b"Place\0" + HOME), _chunk(b"iTXt", b"XML:com.adobe.xmp\0\0\0\0\0" + HOME),
            _chunk(b"zTXt", b"Place\0\0" + zlib.compress(HOME)), _chunk(b"tIME", b"\x07\xea\x0c\x1f\x05\0\0"), _chunk(b"plCe", HOME)]
    return PNG[:33] + b"".join(said) + PNG[33:] + PNG + HOME


def _webp(way: int | None = 6) -> bytes:
    size = b"\x02\0\0\x01\0\0"
    parts = _part(b"VP8X", b"\x2c\0\0\0" + size) + _part(b"ICCP", b"the colours") + WEBP[12:] + _part(b"EXIF", b"Exif\0\0" + _notes(way)) + _part(b"XMP ", HOME) + _part(b"PLCE", HOME)
    return b"RIFF" + struct.pack("<I", 4 + len(parts)) + b"WEBP" + parts + HOME


def _in_a_gif(kind: bytes, *parts: bytes) -> bytes:
    return b"!" + kind + b"".join(bytes((len(part),)) + part for part in parts) + b"\0"


def _gif() -> bytes:
    said = [
        _in_a_gif(b"\xfe", HOME, b"a" * 255, HOME), _in_a_gif(b"\xff", b"XMP DataXMP", b"<x>" + HOME), _in_a_gif(b"\xff", b"MGK8BIM0000", HOME),
        _in_a_gif(b"\xff", b"ICCRGBG1012", b"the colours"),
    ]
    # A text that is drawn over it, which no browser shows, with the time that it is there
    text = _in_a_gif(b"\xf9", b"\0\x05\0\0") + _in_a_gif(b"\x01", b"\0" * 12, HOME)
    return GIF[:19] + b"".join(said) + GIF[19:-1] + text + _in_a_gif(b"\xfe", HOME) + b";" + HOME


FROM_A_PHONE = {"JPEG": (_jpeg, "jpg"), "PNG": (_png, "png"), "WebP": (_webp, "webp")}
# What only says which way up it goes: one mark, and nothing after it
ONLY_THE_WAY = b"MM\0*\0\0\0\x08\0\x01\x01\x12\0\x03\0\0\0\x01\0\x06\0\0\0\0\0\0"


@pytest.mark.parametrize("kind", FROM_A_PHONE)
@pytest.mark.parametrize("read", [validate_image_upload, validate_evidence_upload])
def test_nothing_of_what_the_phone_wrote_is_left(read, kind):
    build_it, extension = FROM_A_PHONE[kind]

    clean, *said = read(build_it())

    assert HOME not in clean and zlib.compress(HOME) not in clean
    assert said[0] == extension and b"the colours" in clean
    assert clean.count(ONLY_THE_WAY) == 1


@pytest.mark.parametrize("read", [validate_image_upload, validate_evidence_upload])
def test_a_gif_goes_on_moving_without_what_was_written_in_it(read):
    clean, extension, *_ = read(_gif())

    assert HOME not in clean and extension == "gif"
    assert clean == GIF[:19] + _in_a_gif(b"\xff", b"ICCRGBG1012", b"the colours") + GIF[19:]


def test_a_gif_that_was_cut_keeps_what_came():
    """Its first picture is whole, and of the second one there is a part."""
    clean, _ = validate_image_upload(_gif()[:-len(HOME) * 3 - 40])

    assert HOME not in clean and clean.startswith(GIF[:19]) and clean.endswith(b";") and clean.count(b"\x02\x02D\x01\0") >= 1


def test_a_picture_with_nothing_to_take_out_is_the_same():
    for picture in (JPEG, JPEG_IN_PARTS, PNG, WEBP, GIF, GIF.replace(b"NETSCAPE2.0", b"ANIMEXTS1.0")):
        assert validate_image_upload(picture)[0] == picture


def test_without_the_notes_it_is_the_picture_of_before():
    """Which nobody turned, so there is nothing to keep of them."""
    assert validate_image_upload(_jpeg(None))[0] == JPEG[:2] + _block(0xE2, COLOURS) + JPEG[2:]
    assert validate_image_upload(_jpeg(1))[0] == JPEG[:2] + _block(0xE2, COLOURS) + JPEG[2:]
    assert validate_image_upload(_png(None))[0] == PNG[:33] + _chunk(b"iCCP", b"P\0\0the colours") + PNG[33:]
    clean = validate_image_upload(_webp(None))[0]
    assert clean[20] == 0x20 and struct.unpack_from("<I", clean, 4)[0] == len(clean) - 8  # it says that it has colours, and no notes


@pytest.mark.parametrize("way", range(2, 9))
@pytest.mark.parametrize("order", [">", "<"])
def test_it_goes_the_right_way_up(order, way):
    clean, _ = validate_image_upload(_jpeg(way, order))

    assert clean.startswith(b"\xff\xd8" + _block(0xE1, b"Exif\0\0" + ONLY_THE_WAY[:-6].replace(b"\0\x06", bytes((0, way))) + ONLY_THE_WAY[-6:]))


def test_what_is_drawn_in_several_times_stays_whole():
    clean = validate_image_upload(_jpeg(None, picture=JPEG_IN_PARTS))[0]

    assert clean == JPEG_IN_PARTS[:2] + _block(0xE2, COLOURS) + JPEG_IN_PARTS[2:]


@pytest.mark.parametrize("notes", [b"", b"MM", b"XX\0*\0\0\0\x08", b"MM\0*\xff\xff\xff\xff", b"MM\0*\0\0\0\x08\xff\xff\x01"], ids=repr)
def test_notes_that_nobody_can_read_only_go(notes):
    clean, _ = validate_image_upload(JPEG[:2] + _block(0xE1, b"Exif\0\0" + notes) + JPEG[2:])

    assert clean == JPEG


@pytest.mark.parametrize("sent", [
    JPEG[:4] + HOME, b"\xff\xd8\xff\xe0" + b"\0" * 50, PNG[:33], PNG[:8] + HOME, b"RIFF\x04\0\0\0WEBP", b"RIFF\xff\xff\xff\xffWEBPVP8 \xff\xff\xff\xff" + HOME,
    *(b"RIFF" + struct.pack("<I", 4 + len(parts)) + b"WEBP" + parts for parts in (_part(b"VP8X", b"\0" * size) + WEBP[12:] for size in (0, 9))),
    GIF[:19], GIF[:6] + HOME, b"GIF89a\x01\0\x01\0\0\0\0;", b"GIF89a" + b"\xff" * 40, GIF[:19] + _in_a_gif(b"\xfe", HOME) + b";",
], ids=["a JPEG that ends", "a JPEG of zeros", "a PNG without its picture", "a PNG of a text", "an empty WebP", "a WebP that is not all there", "a WebP that says nothing", "a WebP that does not say its size",
        "a GIF without a picture", "a GIF of a text", "a GIF that ends", "a GIF of ones", "a GIF with only what was written"])
@pytest.mark.parametrize("read", [validate_image_upload, validate_evidence_upload])
def test_a_file_that_only_begins_like_a_picture_is_not_one(read, sent):
    with pytest.raises(ValueError, match="Upload failed. Please try a different file."):
        read(sent)


def test_a_picture_that_was_cut_keeps_what_came():
    """The browser shows the half that there is."""
    sent = _jpeg()
    clean, _ = validate_image_upload(sent[:sent.index(b"\xff\xda") + 16])

    assert HOME not in clean and b"\xff\xda" in clean


# ------------------------------------------------------------------------------------- how much of it there is

LARGE = 10 * 1024 * 1024


def _riff(parts: bytes) -> bytes:
    return b"RIFF" + struct.pack("<I", 4 + len(parts)) + b"WEBP" + parts


def _one_picture_of_a_gif(*parts: bytes) -> bytes:
    return b"," + b"\0" * 4 + b"\1\0\1\0\0\2" + b"".join(bytes((len(part),)) + part for part in parts) + b"\0"


# Each one is made when it is asked for: together they are 80 MB
IN_CRUMBS = {
    "a JPEG of empty blocks": lambda: JPEG[:2] + b"\xff\xdb\0\2" * (LARGE // 4) + b"\xff\xda\0\2\0", "a JPEG of empty drawings": lambda: JPEG[:2] + b"\xff\xda\0\0" * (LARGE // 4),
    "a JPEG of ones": lambda: JPEG[:3] + b"\xff" * LARGE,
    "a JPEG with too many notes": lambda: JPEG[:2] + _block(0xE1, b"Exif\0\0MM\0*\0\0\0\x08\xff\xff" + b"\0" * 65_000) * 160 + JPEG[2:],
    "a PNG of empty pieces": lambda: PNG[:33] + _chunk(b"IDAT", b"") * (LARGE // 12), "a WebP of empty pictures": lambda: _riff(b"VP8 \0\0\0\0" * (LARGE // 8)),
    "a GIF of empty times": lambda: GIF[:19] + b"!\xf9\0" * (LARGE // 3), "a GIF in parts of one": lambda: GIF[:19] + _one_picture_of_a_gif()[:-1] + b"\1a" * (LARGE // 2) + b"\0;",
}


@pytest.mark.parametrize("make", IN_CRUMBS.values(), ids=IN_CRUMBS)
def test_a_picture_is_not_made_of_crumbs(make, monkeypatch):
    """Nobody else is answered while it is read, so it is not read to its end."""
    read, sent = [], make()

    class Blocks(picture_notes._Blocks):
        def __init__(self):
            super().__init__()
            read.append(self)
    monkeypatch.setattr(picture_notes, "_Blocks", Blocks)

    with pytest.raises(ValueError, match="Upload failed. Please try a different file."):
        validate_image_upload(sent, len(sent))

    assert [one.read for one in read] == [MOST_BLOCKS + 1]


def test_the_largest_pictures_have_room():
    """As the programs write them: a PNG in pieces of 8 KB, a GIF in parts of 255 bytes and with thousands of pictures, a JPEG with its marks for
    whoever reads only a part of it, and with small copies of itself in its notes."""
    a_part = bytes(range(1, 255)) * 33
    png = PNG[:33] + _chunk(b"IDAT", a_part[:8192]) * (LARGE // 8204) + PNG[-12:]
    gif = GIF[:19] + (GIF[38:46] + _one_picture_of_a_gif(*[a_part[:255]] * 16, b"the end")) * 2_500 + b";"
    small = GIF[:19] + (GIF[38:46] + _one_picture_of_a_gif(b"the end")) * 15_000 + b";"
    drawn = b"".join(a_part[:4000] + bytes((0xFF, 0xD0 + number % 8)) for number in range(2_000)) + b"\xff\0"
    webp = _riff(_part(b"VP8 ", WEBP * (LARGE // len(WEBP) - 10)))
    jpeg = JPEG[:-2] + drawn + JPEG[-2:]

    for picture in (png, gif, small, webp, jpeg):
        assert validate_evidence_upload(picture)[0] == picture and len(picture) < LARGE
    assert validate_evidence_upload(JPEG[:2] + _block(0xE1, b"Exif\0\0" + _notes() + JPEG * 100) + _block(0xE2, b"MPF\0" + JPEG * 100) * 20 + jpeg[2:])[0].endswith(jpeg[2:])


def _of(width: int, height: int) -> dict[str, bytes]:
    """The pictures of these tests, each one saying that it is so large."""
    def put(picture: bytes, at: int, size: bytes) -> bytes:
        return picture[:at] + size + picture[at + len(size):]
    big, less = struct.pack(">HH", height & 0xFFFF, width & 0xFFFF), [(one - 1).to_bytes(3, "little") for one in (width, height)]
    little = struct.pack("<HH", width & 0xFFFF, height & 0xFFFF)
    lossy = struct.pack("<HH", width & 0x3FFF | 0x4000, height & 0x3FFF | 0x8000)
    return {
        "PNG": put(PNG, 16, struct.pack(">II", width, height)),
        "JPEG": put(JPEG, JPEG.index(b"\xff\xc0") + 5, big), "JPEG in parts": put(JPEG_IN_PARTS, JPEG_IN_PARTS.index(b"\xff\xc2") + 5, big),
        "GIF": put(GIF, 6, little), "a picture of a GIF": put(GIF, GIF.rindex(b",") + 5, little),
        "WebP": put(WEBP, 21, (((height - 1) << 14 | (width - 1)) & 0xFFFFFFF).to_bytes(4, "little")),
        "WebP with less detail": _riff(_part(b"VP8 ", b"\x30\1\0\x9d\1\x2a" + lossy + b"\0" * 20)),
        "WebP with more than a picture": _riff(_part(b"VP8X", b"\0" * 4 + b"".join(less)) + WEBP[12:]),
        "WebP that moves": _riff(_part(b"VP8X", b"\2" + b"\0" * 9) + _part(b"ANMF", b"\0" * 6 + b"".join(less) + b"\0" * 4 + WEBP[12:])),
    }


HUGE = _of(16_000, 16_000)


@pytest.mark.parametrize("kind", HUGE)
@pytest.mark.parametrize("read", [validate_image_upload, validate_evidence_upload])
def test_a_picture_has_as_many_pixels_as_a_screen_or_a_phone(read, kind):
    """An 8K screen, and the photo of a phone of 50 megapixels. The page of a dispute opens each picture of it by itself."""
    for width, height in ((7680, 4320), (4320, 7680), (8192, 6144)):
        read(_of(width, height)[kind])
    with pytest.raises(ValueError) as refused:
        read(HUGE[kind])

    assert MOST_PIXELS < 2 * 7680 * 4320
    assert str(refused.value) == "This picture is too large: 16,000 x 16,000 pixels, and 52 million is the most. Make it smaller and send it again"


# ------------------------------------------------------------------------------------------- by each door


@pytest.mark.parametrize("kind", [*FROM_A_PHONE, "GIF"])
async def test_whoever_opens_it_reads_nothing_of_the_phone(kind, team, as_user, bot_client, client, customer_user, booster_user, db_session):  # noqa: F811
    order, *_ = await team()
    picture = {"file": ("photo", _gif() if kind == "GIF" else FROM_A_PHONE[kind][0](), "application/octet-stream")}
    dispute = Dispute(order_id=order.id, customer_id=customer_user.id, category=DisputeCategory.OTHER, subject="Late", description="Nobody came")
    db_session.add(dispute)
    await db_session.commit()

    of_the_customer = await _ok(as_user(customer_user).post(f"/operations/disputes/{dispute.id}/evidence", files=picture))
    of_the_booster = await _ok(as_user(booster_user).post(f"/orders/{order.id}/screenshots", files=picture))
    in_discord = await _ok(bot_client.post(f"/bot/orders/{order.order_number}/progress/picture", files=picture, data={
        "booster_discord_id": booster_user.discord_id, "message": "Half way",
    }))
    shown = await _ok(as_user(customer_user).get(f"/orders/{order.id}/screenshots"))

    assert in_discord["success"] and len(shown) == 2
    for url in (of_the_customer["file_url"], of_the_booster["image_url"], *(one["image_url"] for one in shown)):
        saved = (await client.get(url)).content
        assert HOME not in saved and (saved.startswith(b"GIF89a") if kind == "GIF" else ONLY_THE_WAY in saved), url


async def test_a_picture_that_is_too_large_hears_why_by_each_door(team, as_user, bot_client, admin_client, customer_user, booster_user, db_session, test_service):  # noqa: F811
    order, *_ = await team()
    dispute = Dispute(order_id=order.id, customer_id=customer_user.id, category=DisputeCategory.OTHER, subject="Late", description="Nobody came")
    bundle = Bundle(name="All of it", description="Two services", discount_type="percentage", discount_value=10)
    db_session.add_all([dispute, bundle])
    await db_session.commit()
    picture = {"file": ("photo", HUGE["PNG"], "image/png")}

    answers = [
        await as_user(customer_user).post(f"/operations/disputes/{dispute.id}/evidence", files=picture),
        await as_user(booster_user).post(f"/orders/{order.id}/screenshots", files=picture),
        await bot_client.post(f"/bot/orders/{order.order_number}/progress/picture", files=picture, data={
            "booster_discord_id": booster_user.discord_id, "message": "Half way",
        }),
        *[await admin_client.post(f"{path}/image", files=picture) for path in (f"/services/{test_service.id}", f"/marketing/bundles/{bundle.id}")],
    ]

    assert {(one.status_code, one.json()["detail"].partition(":")[0]) for one in answers} == {(400, "This picture is too large")}
