"""The codes of the API go to the real addon and the ones of the addon come back to the API, so the two never disagree about them.

The addon runs its own files over a small copy of the game (addon.py), and its own behaviour is in test_addon.py. Here the gold goes the
whole way: from who has it, by mail, to who writes it down.
"""

from __future__ import annotations

from datetime import timezone

import pytest
from sqlalchemy import select

from app.models.booster_character import BoosterCharacter
from app.models.order import Order, OrderStatus
from app.models.transaction import Transaction
from tests.addon import Addon
from tests.test_advertiser_collects import account, made, places, us  # noqa: F401  fixtures
from tests.test_booster_payments import owes  # noqa: F401  fixture
from tests.test_gold_by_mail import open_them, export, with_them  # noqa: F401  fixtures
from tests.test_roll_expiry import _now
from tests.test_team_invitations import _ok, as_user, person  # noqa: F401  fixtures

pytestmark = pytest.mark.asyncio(loop_scope="session")


def _clock() -> int:
    return int(_now().replace(tzinfo=timezone.utc).timestamp())


def _enters(name: str, realm: str, saved: str = "") -> Addon:
    one = Addon(saved, name=name, realm=realm, now=_clock())
    one.unlock()
    return one


def _gets(who: Addon, *senders: Addon) -> None:
    """The mails that they sent arrive."""
    who.put(*(
        {"sender": f"{mail.by}-{sender.game.realm}", "subject": mail.subject, "copper": mail.copper, "at": mail.at}
        for sender in senders for mail in sender.game.sent.values() if mail.to.startswith(f"{who.game.name}-")))


async def test_an_order_is_handed_over_with_the_addon(as_user, us, places, with_them, db_session):  # noqa: F811
    """From the list of its advertiser until an admin says yes to it, and once more with everything pasted again."""
    first, second = await with_them(), await with_them(gold_paid=50_000)
    bruno, goldie = as_user(us.bruno), as_user(us.goldie)
    game = _enters("Brunobank", "Ragnaros")
    game.game.open()
    game.load((await _ok(bruno.get("/addon/hand-overs")))["code"])
    game.send()
    assert sorted(game.sent) == sorted([
        ("Goldvault-Draenor", first.verification_code, 80_000), ("Goldvault-Draenor", second.verification_code, 30_000)])

    said = await _ok(bruno.post("/addon/sent", json={"code": game.code}))
    assert (said["says"], said["left"]) == ("2 written down.", "You have no gold left to hand over.")

    vault = _enters("Goldvault", "Draenor")
    _gets(vault, game)
    vault.look()
    vault.do("/ib arrived")
    vault.IBArrivedMail.newBtn.Click(vault.IBArrivedMail.newBtn)
    code = vault.IBArrivedMail.codeBox.editBox.GetText(vault.IBArrivedMail.codeBox.editBox)
    seen = (await _ok(goldie.post("/addon/arrived", json={"code": code})))["mails"]
    for thing in list(db_session.identity_map.values()):
        await db_session.refresh(thing)
    assert [(row["given_by"], row["tick"], row["outcomes"][0]["happens"]) for row in seen] == [
        ("advertiser", True, "The order starts. Bruno keeps 20,000g.")] * 2

    written = await _ok(goldie.post("/addon/arrived/write", json={"character": "Goldvault-Draenor", "mails": [{
        **{name: row[name] for name in ("sender", "code", "copper", "at", "given_by", "arrived_before")}} for row in seen]}))

    assert written["says"] == "2 written down."
    for order in (first, second):
        await db_session.refresh(order)
        assert (order.status, order.gold_paid) == (OrderStatus.CONFIRMED, 100_000)

    again = await _ok(goldie.post("/addon/arrived", json={"code": code}))
    assert [(row["tick"], bool(row["doubts"])) for row in again["mails"]] == [(False, True)] * 2
    for thing in list(db_session.identity_map.values()):
        await db_session.refresh(thing)
    assert [row["outcome"] for row in (await _ok(bruno.post("/addon/sent", json={"code": game.code})))["rows"]] == ["already"] * 2
    assert (await _ok(bruno.get("/addon/hand-overs")))["code"] is None


async def test_the_rest_of_an_order_is_another_mail(as_user, us, places, with_them, db_session):  # noqa: F811
    """An admin had a part of it after the first one was sent: what is left now has another id, so the addon sends it."""
    order = await with_them()
    bruno = as_user(us.bruno)
    game = _enters("Brunobank", "Ragnaros")
    game.game.open()
    game.load((await _ok(bruno.get("/addon/hand-overs")))["code"])
    game.send()
    order.gold_paid, order.handed_over_at = 50_000, None
    await db_session.commit()

    game.load((await _ok(bruno.get("/addon/hand-overs")))["code"])
    game.send()

    assert [gold for *_, gold in game.sent] == [80_000, 30_000]


async def test_the_payouts_of_payout_export(export, open_them, owes, as_user, us, db_session):  # noqa: F811
    """With names as the ones that people have."""
    db_session.add_all([
        BoosterCharacter(discord_id=who.discord_id, character_name=name, character_realm=realm, region="eu", faction="horde")
        for who, name, realm in ((us.boris, "Бориска", "Ревущий фьорд"), (us.bruno, "Brünhöld", "Aggra (Português)"))])
    us.bruno.roles = [*us.bruno.roles, "booster"]
    await db_session.commit()
    asked = [await owes(us.boris, 65_000), await owes(us.bruno, 5_000)]
    ids = [one for item in asked for one in item["order_ids"]]
    numbers = {str(one): number for one, number in await db_session.execute(select(Order.id, Order.order_number).where(Order.id.in_(ids)))}
    game = _enters("Goldvault", "Draenor")
    game.game.open()

    game.load((await open_them(await export(*(numbers[one] for one in ids))))["code"])
    game.send()

    assert game.sent == [
        ("Бориска-Ревущийфьорд", f"InfinityBoost {numbers[ids[0]]}", 65_000), ("Brünhöld-Aggra(Português)", f"InfinityBoost {numbers[ids[1]]}", 5_000)]
    said = await _ok(as_user(us.goldie).post("/addon/sent", json={"code": game.code}))
    assert (said["says"], said["left"]) == ("2 written down.", "No payout that you opened is left to send.")
    assert await db_session.scalar(select(Transaction.id)) is None  # each one says that it arrived with their own code


async def test_the_longest_list_fits_in_the_addon():
    """Fifty mails with the longest names: the addon takes the list, and the code of what was sent fits in a command of Discord."""
    import uuid

    from app.services.addon_codes import Mail, RowOf, gold_code, read_sent

    game = Addon(name="Брунобанкист", realm="Гордунни", gold=9_999_999)
    game.unlock()
    game.game.open()
    code = gold_code([
        Mail(RowOf("booster", payout=uuid.uuid4()), "Брунобанкист-Борейская тундра", 199_999, "InfinityBoost WOW-0001, WOW-0002, WOW-0003, WOW-0004 +5")
        for _ in range(50)])

    assert "Open a mailbox" in game.load(code) or game.can("send"), game.notice
    game.send(120)

    assert len(game.sent) == 50 and len(game.code) <= 6_000
    assert len(read_sent(game.code).sent) == 50
