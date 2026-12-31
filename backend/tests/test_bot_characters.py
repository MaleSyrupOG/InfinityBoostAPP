"""Tests for bot character linking and verification endpoints."""

import pytest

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
        return resp.json()

    @pytest.mark.parametrize("by, name, realm, token", [
        ("verify", "Zânkor", "Azjol-Nerub", _token("Zânkor", "Azjol-Nerub")),
        ("admin-link", "Zânkor", "Azjol-Nerub", _token("Zânkor", "Azjol-Nerub", "US", "Alliance")),
        ("admin-link", "zânkor", "azjol nerub", _token("Zânkor", "Azjol-Nerub")),
        ("admin-link", "Бориска", "ревущий фьорд", _token("Бориска", "Ревущий фьорд")),
    ], ids=["they did it", "an admin did it", "written by hand", "in another alphabet"])
    async def test_the_same_character_is_taken_and_nothing_changes(self, by, name, realm, token, bot_client, db_session):
        from sqlalchemy import select

        from app.models.booster_character import BoosterCharacter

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

        assert resp.status_code == 409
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

    async def test_unlink_existing(self, bot_client):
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
        resp = await bot_client.delete(f"/bot/characters/{discord_id}")
        assert resp.status_code == 200
        assert resp.json()["detail"] == "Character unlinked"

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
