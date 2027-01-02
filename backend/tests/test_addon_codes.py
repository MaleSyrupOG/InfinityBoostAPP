"""The codes that go to the addon of the game and come back from it (services/addon_codes.py).

Covers:
- The list of mails has what each one needs, and no code of a receipt
- What somebody pastes is refused with words, whatever it is: no code, another one, a part of one, a wrong number, a mail that is there
  twice or 10 MB. Never with a 500
- 50 mails fit in what the option of a command takes, and a subject in what the game takes
"""

from __future__ import annotations

import base64
import json
import uuid

import pytest
from fastapi import HTTPException

from app.services import addon_codes
from app.services.addon_codes import ARRIVED, GOLD, LONGEST, SENT, Mail, RowOf, gold_code, read_arrived, read_sent, subject_of, what_it_pays

NOW = 1_798_600_000
A_MAIL = {"id": "o:WOW-0012:0", "gold": 80_000, "at": NOW}
CODE = {"list": "0123456789ab", "character": "Brunobank-Ragnaros", "sent": [A_MAIL]}
MAIL_IN = {"sender": "Brunobank-Ragnaros", "code": "PAY-7F3K9Q2M", "copper": 800_000_000, "at": NOW}
ARRIVED_CODE = {"character": "Goldvault-Draenor", "mails": [MAIL_IN]}


def made(prefix: str, said) -> str:
    text = said if isinstance(said, bytes) else json.dumps(said, ensure_ascii=False).encode()
    return prefix + base64.b64encode(text).decode()


def _why(read, text: str) -> str:
    with pytest.raises(HTTPException) as refused:
        read(text)
    assert refused.value.status_code == 400
    return refused.value.detail


def test_the_list_has_what_each_mail_needs():
    payout = uuid.uuid4()
    code = gold_code([
        Mail(RowOf("booster", payout=payout), "Zânkor-Aggra(Português)", 65_000, "InfinityBoost WOW-0012"),
        Mail(RowOf("order", order_number="WOW-0015", arrived=50_000), "Goldvault-Draenor", 30_000, "PAY-7F3K9Q2M"),
    ])

    assert code.startswith(GOLD)
    raw = base64.b64decode(code.removeprefix(GOLD)).decode()
    assert "Zânkor" in raw  # as it is written: the addon reads no other way of writing it
    said = json.loads(raw)
    assert said["rows"] == [
        {"id": f"b:{payout.hex}", "to": "Zânkor-Aggra(Português)", "gold": 65_000, "subject": "InfinityBoost WOW-0012"},
        {"id": "o:WOW-0015:50000", "to": "Goldvault-Draenor", "gold": 30_000, "subject": "PAY-7F3K9Q2M"},
    ]
    assert len(said["list"]) == 12


@pytest.mark.parametrize("one", [
    RowOf("booster", payout=uuid.uuid4()), RowOf("advertiser", payout=uuid.uuid4()), RowOf("order", order_number="WOW-0012", arrived=5),
])
def test_an_id_says_what_the_row_pays(one):
    assert what_it_pays(str(one)) == one


@pytest.mark.parametrize("text", ["", "b:123", "x:" + "0" * 32, "o:WOW-0012", "o:wow:1:2", "o:WOW-0012:٣", "b:" + "g" * 32])
def test_any_other_id_is_of_nothing(text):
    assert what_it_pays(text) is None


def test_what_comes_back_is_read():
    assert read_sent(made(SENT, CODE)).sent[0].gold == 80_000
    mail, = read_arrived(made(ARRIVED, ARRIVED_CODE)).mails
    assert (mail.sender, mail.copper, f"{mail.arrived_at:%Y}") == ("Brunobank-Ragnaros", 800_000_000, "2026")


def test_a_chat_can_break_it_in_lines():
    code = made(SENT, CODE)

    assert read_sent(f"\n  {code[:40]}\n{code[40:]}  ") == read_sent(code)


AGAIN = "Copy all of it again from the addon."


@pytest.mark.parametrize("text, says", [
    ("", f"This is not the code that goes here, which starts with {SENT}. {AGAIN}"),
    ("I sent it", f"This is not the code that goes here, which starts with {SENT}. {AGAIN}"),
    ("[IBSent:2]abcd", f"This is not the code that goes here, which starts with {SENT}. {AGAIN}"),
    (made(GOLD, CODE), f"This code {addon_codes.WHAT_IT_IS[GOLD]}."),
    (made(ARRIVED, ARRIVED_CODE), f"This code {addon_codes.WHAT_IT_IS[ARRIVED]}."),
    (SENT, f"A part of this code is missing or changed. {AGAIN}"),
    (SENT + "%%%%", f"A part of this code is missing or changed. {AGAIN}"),
    (made(SENT, CODE)[:-9], f"A part of this code is missing or changed. {AGAIN}"),
    (made(SENT, b"\xff\xfe"), f"A part of this code is missing or changed. {AGAIN}"),
    (made(SENT, b"[" * 9_000), f"A part of this code is missing or changed. {AGAIN}"),
    (made(SENT, b'{"list": ' + b"9" * 9_000 + b"}"), f"A part of this code is missing or changed. {AGAIN}"),
    (made(SENT, []), f"This code is not one of the addon. {AGAIN}"),
    (made(SENT, {**CODE, "sent": []}), f"This code has no mail in it. {AGAIN}"),
    (made(SENT, {**CODE, "sent": [{**A_MAIL, "id": f"o:WOW-{n:04}:0"} for n in range(51)]}), f"This code has more than 50 mails. {AGAIN}"),
    (made(SENT, {**CODE, "sent": [A_MAIL, A_MAIL]}), f"Mail 2 of this code is in it twice. {AGAIN}"),
    (made(SENT, {**CODE, "sent": "all"}), f"This code has sent missing or wrong. {AGAIN}"),
    (made(SENT, {**CODE, "character": "a\x00b"}), f"This code has character missing or wrong. {AGAIN}"),
    *[(made(SENT, {**CODE, "sent": [{**A_MAIL, "gold": wrong}]}), f"Mail 1 of this code has gold missing or wrong. {AGAIN}")
      for wrong in ("80000", 0, -5, 1.5, True, None, 10**12, float("nan"), float("inf"))],
    (made(SENT, {**CODE, "sent": [{**A_MAIL, "at": 10**18}]}), f"Mail 1 of this code has at missing or wrong. {AGAIN}"),
    ("x" * (LONGEST + 1), f"This is too long to be a code of the addon, which has 20,000 characters at most. {AGAIN}"),
], ids=str)
def test_what_is_no_code_is_refused_with_words(text, says):
    assert _why(read_sent, text) == says


@pytest.mark.parametrize("change", [
    {"code": "PAY-"}, {"code": "pay-7f3k"}, {"code": "WOW-0012"}, {"code": "PAY-\ud800"}, {"copper": 0}, {"sender": ""}, {"sender": "\ud800"},
], ids=str)
def test_what_arrived_is_read_with_the_same_care(change):
    said = json.dumps({**ARRIVED_CODE, "mails": [{**MAIL_IN, **change}]}).encode()

    assert _why(read_arrived, made(ARRIVED, said)).startswith("Mail 1 of this code has ")


def test_nothing_too_long_is_decoded(monkeypatch):
    monkeypatch.setattr(addon_codes.base64, "b64decode", lambda *_a, **_k: pytest.fail("It was decoded"))

    assert "too long" in _why(read_sent, SENT + "A" * 10_000_000)


def test_the_longest_one_fits_in_a_command():
    """An option of a command of Discord takes 6,000 characters."""
    longest = made(SENT, {
        "list": "0123456789ab", "character": "Брунобанкист-Гордунни", "sent": [
            {"id": str(RowOf("booster", payout=uuid.uuid4())), "gold": 9_999_999, "at": NOW} for _ in range(50)
        ],
    })

    assert len(read_sent(longest).sent) == 50 and len(longest) <= 6_000


def test_the_longest_list_is_read_by_the_addon():
    """It refuses more than 50,000 characters."""
    row = Mail(RowOf("booster", payout=uuid.uuid4()), "Брунобанкист-" + "Г" * 40, 9_999_999, "Г" * 64)

    assert len(gold_code([row] * 50)) < 50_000


@pytest.mark.parametrize("numbers, says", [
    ([], "InfinityBoost"), (["WOW-0012"], "InfinityBoost WOW-0012"), (["WOW-0012", "WOW-0015"], "InfinityBoost WOW-0012, WOW-0015"),
    ([f"WOW-{n:04}" for n in range(1, 10)], "InfinityBoost WOW-0001, WOW-0002, WOW-0003, WOW-0004 +5"),
])
def test_a_subject_says_as_many_orders_as_it_takes(numbers, says):
    assert subject_of(numbers) == says and len(says) <= 64
