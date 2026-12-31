"""A picture that somebody sends is saved without what their phone wrote in it: where they were, when and with what.

Covers:
- It goes from the evidence of a dispute and from the pictures of an order, whoever sends them and from where, and the rest is the same picture
- It still goes the right way up: that is the only thing that is kept of what the phone wrote
- What a phone saves after the end of a picture, such as another picture or a video, goes too
- A GIF goes on moving, as many times as it did, without what somebody wrote in it
- A file that only begins like a picture is not one
"""

from __future__ import annotations

import base64
import struct
import zlib

import pytest

from app.models.operations import Dispute, DisputeCategory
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
