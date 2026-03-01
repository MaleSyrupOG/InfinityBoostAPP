"""Saved character PATCH endpoint tests: update, ownership, validation, partial update.

Tests the PATCH /customer/characters/{id} endpoint against the real PostgreSQL test database.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

import pytest

from app.models.customer import SavedCharacter

pytestmark = pytest.mark.asyncio(loop_scope="session")


def _utc_now_naive() -> datetime:
    """Return current UTC time as a naive datetime (matches conftest helper)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


async def _create_character_in_db(
    db_session,
    user_id: uuid.UUID,
    *,
    name: str = "Testchar",
    realm: str = "Silvermoon",
    region: str = "eu",
    faction: str = "horde",
    character_class: str | None = "warrior",
    is_default: bool = False,
) -> SavedCharacter:
    """Insert a saved character directly into the DB for test setup."""
    now = _utc_now_naive()
    char = SavedCharacter(
        id=uuid.uuid4(),
        user_id=user_id,
        name=name,
        realm=realm,
        region=region,
        faction=faction,
        character_class=character_class,
        is_default=is_default,
        created_at=now,
    )
    db_session.add(char)
    await db_session.flush()
    return char


class TestUpdateSavedCharacter:
    """Verify PATCH /customer/characters/{id} endpoint."""

    async def test_update_saved_character(
        self, customer_client, db_session, customer_user
    ):
        """PATCH with valid data returns 200 and updated fields."""
        char = await _create_character_in_db(
            db_session, customer_user.id, name="OldName", realm="OldRealm"
        )

        resp = await customer_client.patch(
            f"/customer/characters/{char.id}",
            json={"name": "NewName", "realm": "NewRealm"},
        )

        assert resp.status_code == 200
        body = resp.json()
        assert body["name"] == "NewName"
        assert body["realm"] == "NewRealm"
        assert body["region"] == "eu"
        assert body["faction"] == "horde"

    async def test_update_saved_character_not_found(self, customer_client):
        """PATCH with non-existent ID returns 404."""
        fake_id = str(uuid.uuid4())
        resp = await customer_client.patch(
            f"/customer/characters/{fake_id}",
            json={"name": "Whatever"},
        )
        assert resp.status_code == 404

    async def test_update_saved_character_wrong_user(
        self, booster_client, db_session, customer_user
    ):
        """PATCH on another user's character returns 404 (ownership check)."""
        char = await _create_character_in_db(
            db_session, customer_user.id, name="CustomerChar"
        )

        resp = await booster_client.patch(
            f"/customer/characters/{char.id}",
            json={"name": "Hijacked"},
        )
        assert resp.status_code == 404

    async def test_update_saved_character_set_default(
        self, customer_client, db_session, customer_user
    ):
        """Setting is_default=True unsets other defaults."""
        char_a = await _create_character_in_db(
            db_session, customer_user.id, name="CharA", is_default=True
        )
        char_b = await _create_character_in_db(
            db_session, customer_user.id, name="CharB", is_default=False
        )

        resp = await customer_client.patch(
            f"/customer/characters/{char_b.id}",
            json={"is_default": True},
        )

        assert resp.status_code == 200
        assert resp.json()["is_default"] is True

        # Verify char_a is no longer default
        resp_list = await customer_client.get("/customer/characters")
        chars = resp_list.json()
        char_a_data = next(c for c in chars if c["id"] == str(char_a.id))
        assert char_a_data["is_default"] is False

    async def test_update_saved_character_invalid_name(
        self, customer_client, db_session, customer_user
    ):
        """PATCH with invalid name returns 422 validation error."""
        char = await _create_character_in_db(
            db_session, customer_user.id, name="ValidChar"
        )

        resp = await customer_client.patch(
            f"/customer/characters/{char.id}",
            json={"name": "x"},  # Too short (< 2 chars)
        )
        assert resp.status_code == 422

    async def test_update_saved_character_partial(
        self, customer_client, db_session, customer_user
    ):
        """PATCH with only one field leaves other fields unchanged."""
        char = await _create_character_in_db(
            db_session,
            customer_user.id,
            name="PartialChar",
            realm="Draenor",
            faction="alliance",
            character_class="mage",
        )

        resp = await customer_client.patch(
            f"/customer/characters/{char.id}",
            json={"faction": "horde"},
        )

        assert resp.status_code == 200
        body = resp.json()
        assert body["faction"] == "horde"
        assert body["name"] == "PartialChar"
        assert body["realm"] == "Draenor"
        assert body["character_class"] == "mage"
