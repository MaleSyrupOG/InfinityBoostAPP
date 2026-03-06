"""Tests for bot character linking and verification endpoints."""

import pytest

pytestmark = pytest.mark.anyio


class TestLinkCharacter:
    """POST /bot/characters/link"""

    async def test_link_character_success(self, bot_client):
        discord_id = f"link_test_{pytest.importorskip('uuid').uuid4().hex[:8]}"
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
        discord_id = f"dup_test_{pytest.importorskip('uuid').uuid4().hex[:8]}"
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
        discord_id = f"bad_region_{pytest.importorskip('uuid').uuid4().hex[:8]}"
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
        discord_id = f"bad_faction_{pytest.importorskip('uuid').uuid4().hex[:8]}"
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
        discord_id = f"verify_new_{pytest.importorskip('uuid').uuid4().hex[:8]}"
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
        discord_id = f"upgrade_{pytest.importorskip('uuid').uuid4().hex[:8]}"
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
        discord_id = f"already_v_{pytest.importorskip('uuid').uuid4().hex[:8]}"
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


class TestGetCharacter:
    """GET /bot/characters/{discord_id}"""

    async def test_get_existing_character(self, bot_client):
        discord_id = f"get_test_{pytest.importorskip('uuid').uuid4().hex[:8]}"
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

    async def test_admin_link_new_character(self, bot_client):
        discord_id = f"admin_new_{pytest.importorskip('uuid').uuid4().hex[:8]}"
        resp = await bot_client.post(
            "/bot/characters/admin-link",
            json={
                "discord_id": discord_id,
                "character_name": "AdminChar",
                "character_realm": "Kazzak",
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["verified"] is True
        assert body["linked_by"] == "admin"
        assert body["region"] == "eu"
        assert body["faction"] == "horde"

    async def test_admin_link_overwrites_existing(self, bot_client):
        discord_id = f"admin_ow_{pytest.importorskip('uuid').uuid4().hex[:8]}"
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
        discord_id = f"unlink_{pytest.importorskip('uuid').uuid4().hex[:8]}"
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
