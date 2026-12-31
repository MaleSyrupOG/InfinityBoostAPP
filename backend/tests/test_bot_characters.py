"""Tests for bot character linking and verification endpoints."""

import asyncio
import uuid

import pytest
from fastapi import HTTPException
from sqlalchemy import delete, select

from app.models.audit import AuditAction, AuditLog
from app.models.booster_character import BoosterCharacter
from app.services.character_service import admin_link_character, link_character, others_who_have, verify_character

pytestmark = pytest.mark.asyncio(loop_scope="session")


class TestLinkCharacter:
    """POST /bot/characters/link"""

    async def test_link_character_success(self, bot_client):
        discord_id = f"link_test_{__import__('uuid').uuid4().hex[:8]}"
        resp = await bot_client.post(
            "/bot/characters/link",
            json={
                "discord_id": discord_id,
                "character_name": "TestChar",
                "character_realm": "Ragnaros",
                "region": "EU",
                "faction": "Horde",
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["discord_id"] == discord_id
        assert body["character_name"] == "TestChar"
        assert body["character_realm"] == "Ragnaros"
        assert body["region"] == "eu"
        assert body["faction"] == "horde"
        assert body["verified"] is False
        assert body["linked_by"] == "self"

    async def test_link_character_duplicate_rejected(self, bot_client):
        discord_id = f"dup_test_{__import__('uuid').uuid4().hex[:8]}"
        payload = {
            "discord_id": discord_id,
            "character_name": "Duper",
            "character_realm": "Silvermoon",
            "region": "EU",
            "faction": "Alliance",
        }
        resp1 = await bot_client.post("/bot/characters/link", json=payload)
        assert resp1.status_code == 200

        resp2 = await bot_client.post("/bot/characters/link", json=payload)
        assert resp2.status_code == 409
        assert "already have" in resp2.json()["detail"]

    async def test_link_character_invalid_region(self, bot_client):
        discord_id = f"bad_region_{__import__('uuid').uuid4().hex[:8]}"
        resp = await bot_client.post(
            "/bot/characters/link",
            json={
                "discord_id": discord_id,
                "character_name": "BadRegion",
                "character_realm": "Test",
                "region": "INVALID",
                "faction": "Horde",
            },
        )
        assert resp.status_code == 400
        assert "Invalid region" in resp.json()["detail"]

    async def test_link_character_invalid_faction(self, bot_client):
        discord_id = f"bad_faction_{__import__('uuid').uuid4().hex[:8]}"
        resp = await bot_client.post(
            "/bot/characters/link",
            json={
                "discord_id": discord_id,
                "character_name": "BadFaction",
                "character_realm": "Test",
                "region": "EU",
                "faction": "Undead",
            },
        )
        assert resp.status_code == 400
        assert "Invalid faction" in resp.json()["detail"]


class TestVerifyCharacter:
    """POST /bot/characters/verify"""

    async def test_verify_new_character(self, bot_client):
        discord_id = f"verify_new_{__import__('uuid').uuid4().hex[:8]}"
        resp = await bot_client.post(
            "/bot/characters/verify",
            json={
                "discord_id": discord_id,
                "character_name": "Verified",
                "character_realm": "Draenor",
                "region": "EU",
                "faction": "Horde",
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["verified"] is True
        assert body["verified_at"] is not None
        assert body["linked_by"] == "self"

    async def test_verify_upgrades_unverified_link(self, bot_client):
        discord_id = f"upgrade_{__import__('uuid').uuid4().hex[:8]}"
        # First: quick-link (unverified)
        await bot_client.post(
            "/bot/characters/link",
            json={
                "discord_id": discord_id,
                "character_name": "OldName",
                "character_realm": "OldRealm",
                "region": "US",
                "faction": "Alliance",
            },
        )
        # Then: verify (upgrades and overwrites)
        resp = await bot_client.post(
            "/bot/characters/verify",
            json={
                "discord_id": discord_id,
                "character_name": "NewName",
                "character_realm": "NewRealm",
                "region": "EU",
                "faction": "Horde",
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["character_name"] == "NewName"
        assert body["character_realm"] == "NewRealm"
        assert body["verified"] is True

    async def test_verify_already_verified_rejected(self, bot_client):
        discord_id = f"already_v_{__import__('uuid').uuid4().hex[:8]}"
        await bot_client.post(
            "/bot/characters/verify",
            json={
                "discord_id": discord_id,
                "character_name": "First",
                "character_realm": "Realm",
                "region": "EU",
                "faction": "Horde",
            },
        )
        resp = await bot_client.post(
            "/bot/characters/verify",
            json={
                "discord_id": discord_id,
                "character_name": "Second",
                "character_realm": "Realm",
                "region": "EU",
                "faction": "Horde",
            },
        )
        assert resp.status_code == 409
        assert "already have" in resp.json()["detail"]


def _token(name: str, realm: str, region: str = "EU", faction: str = "Horde") -> dict:
    """What the bot reads in the token of /ib verify."""
    return {"character_name": name, "character_realm": realm, "region": region, "faction": faction}


class TestVerifyAgain:
    """POST /bot/characters/verify, for somebody who is verified: on a new computer the addon is locked again, and so it is after Reset &
    Re-verify. The bot gives the code each time that this answers 200."""

    async def _verified(self, bot_client, by: str, name: str, realm: str) -> dict:
        who = f"again_{__import__('uuid').uuid4().hex[:8]}"
        # An admin writes the name by hand, and what is saved from before can have a region and a faction that nobody said
        resp = await bot_client.post(f"/bot/characters/{by}", json={"discord_id": who, **_token(name, realm)})
        assert resp.status_code == 200 and resp.json()["verified"] is True
        return {name: value for name, value in resp.json().items() if name != "taken_from"}  # only /admin-link says it

    @pytest.mark.parametrize("by, name, realm, token", [
        ("verify", "Zânkor", "Azjol-Nerub", _token("Zânkor", "Azjol-Nerub")),
        ("admin-link", "Zânkor", "Azjol-Nerub", _token("Zânkor", "Azjol-Nerub", "US", "Alliance")),
        ("admin-link", "zânkor", "azjol nerub", _token("Zânkor", "Azjol-Nerub")),
        ("admin-link", "Бориска", "ревущий фьорд", _token("Бориска", "Ревущий фьорд")),
    ], ids=["they did it", "an admin did it", "written by hand", "in another alphabet"])
    async def test_the_same_character_is_taken_and_nothing_changes(self, by, name, realm, token, bot_client, db_session):
        before = await self._verified(bot_client, by, name, realm)
        when = select(BoosterCharacter.updated_at).where(BoosterCharacter.discord_id == before["discord_id"])
        written = await db_session.scalar(when)

        for _ in range(2):
            resp = await bot_client.post("/bot/characters/verify", json={"discord_id": before["discord_id"], **token})
            assert (resp.status_code, resp.json()) == (200, before)

        assert (await bot_client.get(f"/bot/characters/{before['discord_id']}")).json() == before
        assert await db_session.scalar(when) == written

    @pytest.mark.parametrize("token", [
        _token("Boris", "Draenor"), _token("Zânkor", "Draenor"), _token("Boris", "Ragnaros"),
    ], ids=["another one", "the same name in another realm", "another name in that realm"])
    async def test_another_character_says_how_to_change_it(self, token, bot_client):
        before = await self._verified(bot_client, "verify", "Zânkor", "Ragnaros")

        resp = await bot_client.post("/bot/characters/verify", json={"discord_id": before["discord_id"], **token})

        assert resp.status_code == 409
        assert "You already have Zânkor-Ragnaros verified" in resp.json()["detail"] and "/admin-link" in resp.json()["detail"]
        assert (await bot_client.get(f"/bot/characters/{before['discord_id']}")).json() == before

    async def test_the_character_of_somebody_else_is_refused(self, bot_client):
        theirs = await self._verified(bot_client, "verify", "Zânkor", "Ragnaros")
        before = await self._verified(bot_client, "verify", "Boris", "Draenor")
        chosen = await bot_client.post("/bot/characters/payment-alt", json={
            "discord_id": before["discord_id"], "character_name": "Zânkor", "character_realm": "Ragnaros"})
        assert chosen.status_code == 200  # where their gold goes is not who they are

        resp = await bot_client.post("/bot/characters/verify", json={"discord_id": before["discord_id"], **_token("Zânkor", "Ragnaros")})

        assert resp.status_code == 409 and "You already have Boris-Draenor verified" in resp.json()["detail"]
        assert (await bot_client.get(f"/bot/characters/{before['discord_id']}")).json() == chosen.json()
        assert (await bot_client.get(f"/bot/characters/{theirs['discord_id']}")).json() == theirs


class TestGetCharacter:
    """GET /bot/characters/{discord_id}"""

    async def test_get_existing_character(self, bot_client):
        discord_id = f"get_test_{__import__('uuid').uuid4().hex[:8]}"
        await bot_client.post(
            "/bot/characters/link",
            json={
                "discord_id": discord_id,
                "character_name": "Getter",
                "character_realm": "Stormrage",
                "region": "US",
                "faction": "Alliance",
            },
        )
        resp = await bot_client.get(f"/bot/characters/{discord_id}")
        assert resp.status_code == 200
        assert resp.json()["character_name"] == "Getter"

    async def test_get_nonexistent_returns_404(self, bot_client):
        resp = await bot_client.get("/bot/characters/nonexistent_user_999")
        assert resp.status_code == 404


class TestAdminLink:
    """POST /bot/characters/admin-link"""

    @pytest.mark.parametrize("without", ["region", "faction"])
    async def test_the_admin_says_the_region_and_the_faction(self, without, bot_client):
        """They were EU and Horde for whoever left them out, and /my-character showed them as if they were true."""
        said = {"discord_id": "nobody_said_it", "character_name": "AdminChar", "character_realm": "Kazzak", "region": "US", "faction": "Alliance"}

        resp = await bot_client.post("/bot/characters/admin-link", json={name: value for name, value in said.items() if name != without})

        assert (resp.status_code, resp.json()["detail"][0]["loc"][-1]) == (422, without)
        assert (await bot_client.get("/bot/characters/nobody_said_it")).status_code == 404

    async def test_admin_link_new_character(self, bot_client):
        discord_id = f"admin_new_{__import__('uuid').uuid4().hex[:8]}"
        resp = await bot_client.post(
            "/bot/characters/admin-link",
            json={
                "discord_id": discord_id,
                "character_name": "AdminChar",
                "character_realm": "Kazzak",
                "region": "EU",
                "faction": "Horde",
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["verified"] is True
        assert body["linked_by"] == "admin"
        assert body["region"] == "eu"
        assert body["faction"] == "horde"

    async def test_admin_link_overwrites_existing(self, bot_client):
        discord_id = f"admin_ow_{__import__('uuid').uuid4().hex[:8]}"
        # First: user self-verifies
        await bot_client.post(
            "/bot/characters/verify",
            json={
                "discord_id": discord_id,
                "character_name": "OldMain",
                "character_realm": "OldRealm",
                "region": "EU",
                "faction": "Horde",
            },
        )
        # Admin overrides
        resp = await bot_client.post(
            "/bot/characters/admin-link",
            json={
                "discord_id": discord_id,
                "character_name": "NewMain",
                "character_realm": "NewRealm",
                "region": "US",
                "faction": "Alliance",
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["character_name"] == "NewMain"
        assert body["linked_by"] == "admin"


class TestUnlinkCharacter:
    """DELETE /bot/characters/{discord_id}"""

    async def test_unlink_existing(self, bot_client, caplog):
        discord_id = f"unlink_{__import__('uuid').uuid4().hex[:8]}"
        await bot_client.post(
            "/bot/characters/link",
            json={
                "discord_id": discord_id,
                "character_name": "ToDelete",
                "character_realm": "Realm",
                "region": "EU",
                "faction": "Horde",
            },
        )
        with caplog.at_level("INFO"):
            resp = await bot_client.delete(f"/bot/characters/{discord_id}")
        assert resp.status_code == 200
        assert resp.json()["detail"] == "Character unlinked"
        written, = [line for line in caplog.messages if line.startswith("Character unlinked: ")]
        assert uuid.UUID(written.rpartition(" ")[2])  # which one, and not whose

        # Confirm deleted
        resp2 = await bot_client.get(f"/bot/characters/{discord_id}")
        assert resp2.status_code == 404

    async def test_unlink_nonexistent_returns_404(self, bot_client):
        resp = await bot_client.delete("/bot/characters/nonexistent_unlink_999")
        assert resp.status_code == 404


class TestAuthRequired:
    """Endpoints require X-Bot-Key header."""

    async def test_no_auth_header_returns_401(self, test_app):
        import httpx
        transport = httpx.ASGITransport(app=test_app)
        async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
            resp = await client.get("/bot/characters/someone")
            assert resp.status_code == 401


ANA, EVA, OWNER = "300000000000000001", "300000000000000002", "300000000000000003"
OF_ANOTHER = "{} is linked to another account. If it is yours, ask an admin to change it with /admin-link"


@pytest.fixture
def link(bot_client):
    """Link a character, or answer what the bot reads."""
    async def ask(how: str, who: str, name: str = "Zânkor", realm: str = "Azjol-Nerub", region: str = "EU"):
        return await bot_client.post(f"/bot/characters/{how}", json={"discord_id": who, **_token(name, realm, region)})
    return ask


class TestOneCharacterIsOfOnePerson:
    """The orders invite it, and the payouts go to it."""

    @pytest.mark.parametrize("how", ["link", "verify"])
    @pytest.mark.parametrize("first", ["link", "verify", "admin-link"])
    async def test_the_one_of_somebody_else_is_refused(self, first, how, link, bot_client):
        assert (await link(first, ANA)).status_code == 200
        before = (await bot_client.get(f"/bot/characters/{ANA}")).json()

        refused = await link(how, EVA, "zânkor", "Azjol Nerub")  # as somebody writes it by hand

        assert (refused.status_code, refused.json()["detail"]) == (409, OF_ANOTHER.format("zânkor-Azjol Nerub"))
        assert (await bot_client.get(f"/bot/characters/{EVA}")).status_code == 404
        assert (await bot_client.get(f"/bot/characters/{ANA}")).json() == before

    async def test_nor_does_it_take_the_place_of_the_one_that_they_have(self, link, bot_client):
        await link("verify", ANA)
        await link("link", EVA, "Boris")

        refused = await link("verify", EVA)

        assert (refused.status_code, refused.json()["detail"]) == (409, OF_ANOTHER.format("Zânkor-Azjol-Nerub"))
        assert (await bot_client.get(f"/bot/characters/{EVA}")).json()["character_name"] == "Boris"

    async def test_another_one_is_free(self, link):
        """The same name in another realm or in another region is another character."""
        await link("verify", ANA)

        for who, place in ((EVA, {"realm": "Draenor"}), (OWNER, {"region": "US"})):
            assert (await link("verify", who, **place)).status_code == 200

    async def test_an_admin_gives_it_to_another_person(self, link, bot_client, db_session):
        """Whoever had it has none, and the bot is told who that is, to say it to them."""
        await link("verify", ANA)
        await link("link", EVA, "Boris")

        given = await link("admin-link", EVA, "zânkor", "azjol nerub")

        assert (given.status_code, given.json()["character_name"], given.json()["taken_from"]) == (200, "zânkor", [ANA])
        assert (await bot_client.get(f"/bot/characters/{ANA}")).status_code == 404
        written = (await db_session.scalars(select(AuditLog).where(AuditLog.resource_id.in_([ANA, EVA])))).all()
        assert {(one.action, one.resource_id, one.resource_name) for one in written} == {
            (AuditAction.CHARACTER_UNLINKED, ANA, "Zânkor-Azjol-Nerub"), (AuditAction.CHARACTER_LINKED, EVA, "zânkor-azjol nerub")}
        assert (await link("link", ANA)).status_code == 409
        assert (await link("link", ANA, "Boris")).status_code == 200  # nobody has that one now

    async def test_an_admin_writes_the_one_that_somebody_has(self, link):
        await link("link", ANA)

        again = await link("admin-link", ANA)

        assert (again.status_code, again.json()["verified"], again.json()["taken_from"]) == (200, True, [])

    async def test_the_one_of_the_owner_is_only_theirs_to_change(self, link, bot_client, monkeypatch):
        await link("verify", OWNER)
        monkeypatch.setattr("app.owner._owner_id", lambda: OWNER)

        refused = await link("admin-link", EVA)

        assert (refused.status_code, refused.json()["detail"]) == (
            403, "This character is linked to the account of the owner of the website, and only they can change it")
        assert (await bot_client.get(f"/bot/characters/{EVA}")).status_code == 404
        assert (await bot_client.get(f"/bot/characters/{OWNER}")).json()["character_name"] == "Zânkor"

    async def test_two_people_who_had_the_same_one_keep_it(self, link, bot_client, db_session):
        """From before. Each of them can ask for their code again, and an admin says whose it is."""
        for who in (ANA, EVA):
            db_session.add(BoosterCharacter(
                discord_id=who, character_name="Zânkor", character_realm="Azjol-Nerub", region="eu", faction="horde", verified=True))
        await db_session.commit()

        assert [(await link("verify", who)).status_code for who in (ANA, EVA)] == [200, 200]
        assert (await link("admin-link", EVA)).json()["taken_from"] == [ANA]

    @pytest.mark.parametrize("does", [link_character, verify_character], ids=["link", "verify"])
    async def test_two_people_at_once(self, does, session_factory):
        """The second one waits for the first one to be saved."""
        said = {"character_name": "Zânkor", "character_realm": "Azjol-Nerub", "region": "EU", "faction": "Horde"}
        try:
            async with session_factory() as first, session_factory() as second:
                await does(first, discord_id=ANA, **said)
                waiting = asyncio.create_task(does(second, discord_id=EVA, **said))
                await asyncio.wait({waiting}, timeout=1)
                assert not waiting.done()
                await first.commit()

                with pytest.raises(HTTPException) as refused:
                    await asyncio.wait_for(waiting, timeout=10)
                assert refused.value.status_code == 409
        finally:
            async with session_factory() as session:
                await session.execute(delete(BoosterCharacter).where(BoosterCharacter.discord_id.in_([ANA, EVA])))
                await session.commit()

    @pytest.mark.parametrize("does, has_one", [(link_character, False), (verify_character, False), (verify_character, True)], ids=["link", "verify", "verify another"])
    async def test_what_an_admin_gives_them_meanwhile_stays(self, does, has_one, session_factory):
        """It is read after the wait: the one of an admin is changed only by an admin."""
        place = {"character_realm": "Draenor", "region": "EU", "faction": "Horde"}
        try:
            async with session_factory() as first, session_factory() as second:
                if has_one:
                    await link_character(first, discord_id=ANA, character_name="Ana", **place)
                    await first.commit()
                await others_who_have(first, ANA, "Boris", "Draenor", "EU")
                await admin_link_character(first, discord_id=ANA, character_name="Boris", **place)
                waiting = asyncio.create_task(does(second, discord_id=ANA, character_name="Zânkor", **place))
                await asyncio.wait({waiting}, timeout=1)
                assert not waiting.done()
                await first.commit()

                with pytest.raises(HTTPException) as refused:
                    await asyncio.wait_for(waiting, timeout=10)
                assert refused.value.status_code == 409 and refused.value.detail.startswith("You already have Boris-Draenor ")
        finally:
            async with session_factory() as session:
                await session.execute(delete(BoosterCharacter).where(BoosterCharacter.discord_id == ANA))
                await session.commit()


NAME, REALM = "The name of a character has 2 to 12 letters and nothing else. Its realm goes apart", "The realm must have 2 to 50 letters"


class TestTheNamesOfTheGame:
    @pytest.mark.parametrize("how", ["link", "verify", "admin-link", "payment-alt"])
    @pytest.mark.parametrize("name, realm, why", [
        ("-Bruno", "Ragnaros", NAME), ("Bruno-Ragnaros", "Ragnaros", NAME), ("Bru no", "Ragnaros", NAME), ("Bruno2", "Ragnaros", NAME), ("B", "Ragnaros", NAME),
        ("Brunobrunobru", "Ragnaros", NAME), ("|cffBruno", "Ragnaros", NAME), ("Bruno", "R", REALM), ("Bruno", "Ragnaros\nEva", None), ("Bruno", "<Ragnaros>", REALM),
    ])
    async def test_a_name_that_the_game_cannot_have(self, how, name, realm, why, bot_client):
        place = {} if how == "payment-alt" else {"region": "EU", "faction": "Horde"}
        if how == "payment-alt":
            await bot_client.post("/bot/characters/link", json={"discord_id": ANA, **_token("Boris", "Draenor")})

        answer = await bot_client.post(f"/bot/characters/{how}", json={"discord_id": ANA, "character_name": name, "character_realm": realm, **place})

        if why is None:  # what goes round a name is not of it
            assert answer.status_code == 200 and "Ragnaros Eva" in answer.text
        else:
            assert answer.status_code == 422 and answer.json()["detail"][0]["msg"].startswith(f"Value error, {why}"), answer.text

    @pytest.mark.parametrize("name, realm", [
        (" Zânkor ", " Azjol-Nerub "), ("Áccéntúatíon", "Aggra (Português)"), ("Бориска", "Ревущий фьорд"), ("살로메", "아즈샤라"), ("Li", "Kel'Thuzad"),
    ])
    async def test_the_ones_that_it_has(self, name, realm, bot_client):
        answer = await bot_client.post("/bot/characters/verify", json={"discord_id": ANA, **_token(name, realm)})

        assert (answer.status_code, answer.json().get("character_name"), answer.json().get("character_realm")) == (200, name.strip(), realm.strip())
        assert answer.json()["in_the_game"] is True

    @pytest.mark.parametrize("how", ["link", "verify", "admin-link"])
    async def test_the_region_is_one_that_there_is(self, how, link):
        refused = await link(how, ANA, region="MOON")

        assert (refused.status_code, refused.json()["detail"]) == (400, "Invalid region: moon")

    async def test_one_that_was_saved_before_says_it(self, bot_client, db_session):
        db_session.add(BoosterCharacter(discord_id=ANA, character_name="-Bruno", character_realm="Ragnaros", region="eu", faction="horde"))
        await db_session.commit()

        assert (await bot_client.get(f"/bot/characters/{ANA}")).json()["in_the_game"] is False
