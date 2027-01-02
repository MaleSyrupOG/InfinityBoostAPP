"""Tests for bundle CRUD operations, disabled-service hiding, price validation, and audit logging.

Covers:
- Bundle create, read, update, delete lifecycle
- GET /marketing/bundles excludes bundles with disabled component services
- GET /marketing/bundles includes bundles where all services are active
- Re-enabling a disabled service makes affected bundle visible again
- Price validation warning when bundle price >= sum of services
- Authorization: non-admin users get 403 on all write endpoints
- Audit log entries for create, update, delete
- The regular price of a bundle is what its services cost one by one, or nothing is said
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from app.models.audit import AuditLog, AuditAction
from app.models.game import Game
from app.models.marketing import Bundle
from app.models.service import Service, ServiceCategory


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_created_service_ids: list[str] = []


async def _create_test_service(
    admin_client, *, name: str | None = None, price_eu: int = 50000, price_us: int = 45000
) -> dict:
    """Create a service via API and return its data."""
    payload = {
        "name": name or f"Bundle Test Service {uuid.uuid4().hex[:8]}",
        "category": "MYTHIC_PLUS",
        "description": "Test service for bundle tests.",
        "price_eu": price_eu,
        "price_us": price_us,
        "price_kr": 0,
        "price_tw": 0,
        "is_active": True,
        "sort_order": 0,
    }
    resp = await admin_client.post("/services", json=payload)
    assert resp.status_code == 200, resp.text
    data = resp.json()
    _created_service_ids.append(data["id"])
    return data


def _bundle_payload(service_ids: list[str], **overrides) -> dict:
    """Return a valid bundle creation payload."""
    base = {
        "name": f"Test Bundle {uuid.uuid4().hex[:8]}",
        "description": "A test bundle for automated testing.",
        "discount_type": "percentage",
        "discount_value": 15,
        "service_items": [{"service_id": sid, "quantity": 1} for sid in service_ids],
        "price_eu": 80000,
        "price_us": 72000,
        "price_kr": 0,
        "price_tw": 0,
    }
    base.update(overrides)
    return base


# ---------------------------------------------------------------------------
# Create bundle
# ---------------------------------------------------------------------------


class TestCreateBundle:
    """POST /marketing/bundles — admin-only bundle creation."""

    async def test_create_bundle_success(self, admin_client):
        """Admin can create a bundle; returns 200 with bundle ID."""
        svc1 = await _create_test_service(admin_client, name="Bundle Svc A", price_eu=50000)
        svc2 = await _create_test_service(admin_client, name="Bundle Svc B", price_eu=60000)

        payload = _bundle_payload(
            [svc1["id"], svc2["id"]],
            name="My Bundle",
            price_eu=80000,
            price_us=72000,
        )
        resp = await admin_client.post("/marketing/bundles", json=payload)
        assert resp.status_code == 200
        body = resp.json()
        assert "id" in body
        assert body["message"] == "Bundle created successfully"

    async def test_a_bundle_has_something_inside(self, admin_client):
        """An empty one would be on sale. Changing a bundle refuses it too (test_admin_services.py)."""
        refused = await admin_client.post("/marketing/bundles", json=_bundle_payload([], name="Nothing"))

        assert refused.status_code == 422 and "A bundle needs at least one service" in refused.text
        assert "Nothing" not in (await admin_client.get("/marketing/bundles/all")).text

    async def test_create_bundle_price_warning(self, admin_client):
        """Bundle price >= sum of services returns price_warning in response."""
        svc = await _create_test_service(admin_client, name="Cheap Svc", price_eu=30000)

        payload = _bundle_payload(
            [svc["id"]],
            name="Expensive Bundle",
            price_eu=50000,  # More than the 30000 service
            price_us=0,
        )
        resp = await admin_client.post("/marketing/bundles", json=payload)
        assert resp.status_code == 200
        body = resp.json()
        assert "price_warning" in body
        assert "not less than" in body["price_warning"]["message"]

    async def test_create_bundle_no_warning_when_discounted(self, admin_client):
        """No price_warning when bundle price < sum of services."""
        svc = await _create_test_service(admin_client, name="Standard Svc", price_eu=100000)

        payload = _bundle_payload(
            [svc["id"]],
            name="Discounted Bundle",
            price_eu=80000,  # Less than the 100000 service
        )
        resp = await admin_client.post("/marketing/bundles", json=payload)
        assert resp.status_code == 200
        body = resp.json()
        assert "price_warning" not in body


# ---------------------------------------------------------------------------
# Read bundles
# ---------------------------------------------------------------------------


class TestGetBundles:
    """GET /marketing/bundles — public active bundles."""

    async def test_get_active_bundles(self, admin_client, client):
        """Public endpoint returns active bundles with items."""
        svc = await _create_test_service(admin_client, name="Active Bundle Svc")
        payload = _bundle_payload([svc["id"]], name="Active Bundle")
        create_resp = await admin_client.post("/marketing/bundles", json=payload)
        assert create_resp.status_code == 200
        bundle_id = create_resp.json()["id"]

        resp = await client.get("/marketing/bundles")
        assert resp.status_code == 200
        bundles = resp.json()["bundles"]
        ids = [b["id"] for b in bundles]
        assert bundle_id in ids

    async def test_get_bundle_by_id(self, admin_client, client):
        """Public single-bundle endpoint returns bundle data."""
        svc = await _create_test_service(admin_client, name="Detail Svc")
        payload = _bundle_payload([svc["id"]], name="Detail Bundle")
        create_resp = await admin_client.post("/marketing/bundles", json=payload)
        bundle_id = create_resp.json()["id"]

        resp = await client.get(f"/marketing/bundles/{bundle_id}")
        assert resp.status_code == 200
        body = resp.json()
        assert body["name"] == "Detail Bundle"
        assert len(body["items"]) == 1

    async def test_the_page_says_the_limit_the_purchases_and_the_dates(self, admin_client, client, db_session):
        """As the catalogue does: the page has a place for each of them."""
        svc = await _create_test_service(admin_client)
        dates = {"starts_at": "2026-01-01T10:00:00", "ends_at": "2099-01-01T10:00:00"}
        payload = _bundle_payload([svc["id"]], max_purchases=9, **dates)
        bundle_id = (await admin_client.post("/marketing/bundles", json=payload)).json()["id"]
        (await db_session.get(Bundle, uuid.UUID(bundle_id))).times_purchased = 6
        await db_session.commit()

        page = (await client.get(f"/marketing/bundles/{bundle_id}")).json()
        card = next(row for row in (await client.get("/marketing/bundles")).json()["bundles"] if row["id"] == bundle_id)

        said = {"max_purchases": 9, "times_purchased": 6, **dates}
        assert said.items() <= page.items() and said.items() <= card.items()

    async def test_a_bundle_without_a_game_is_in_the_list_of_every_game(self, admin_client, client, db_session):
        """The website lists the bundles of one game, and Discord all of them. One can have none, or its game was deleted."""
        svc = await _create_test_service(admin_client)
        games = [Game(name=name, slug=f"{name}-{uuid.uuid4().hex[:6]}") for name in ("this", "other")]
        db_session.add_all(games)
        await db_session.commit()
        this, other, none = [
            (await admin_client.post("/marketing/bundles", json=_bundle_payload([svc["id"]], game_id=game))).json()["id"]
            for game in (*(str(game.id) for game in games), None)
        ]

        listed = (await client.get("/marketing/bundles", params={"game_id": str(games[0].id)})).json()["bundles"]

        assert {this, other, none} & {row["id"] for row in listed} == {this, none}

    async def test_admin_get_all_bundles(self, admin_client):
        """Admin endpoint returns all bundles including inactive."""
        svc = await _create_test_service(admin_client, name="All Bundles Svc")
        payload = _bundle_payload([svc["id"]], name="Admin View Bundle")
        await admin_client.post("/marketing/bundles", json=payload)

        resp = await admin_client.get("/marketing/bundles/all")
        assert resp.status_code == 200
        bundles = resp.json()["bundles"]
        assert len(bundles) > 0


# ---------------------------------------------------------------------------
# Disabled-service auto-hide
# ---------------------------------------------------------------------------


class TestDisabledServiceHiding:
    """Bundles with disabled component services are hidden from public API."""

    async def test_bundle_hidden_when_service_disabled(self, admin_client, client):
        """Disabling a service hides bundles containing it from GET /marketing/bundles."""
        svc = await _create_test_service(admin_client, name="Disable Test Svc")
        payload = _bundle_payload([svc["id"]], name="Disable Test Bundle")
        create_resp = await admin_client.post("/marketing/bundles", json=payload)
        bundle_id = create_resp.json()["id"]

        # Verify bundle is visible
        resp = await client.get("/marketing/bundles")
        ids_before = [b["id"] for b in resp.json()["bundles"]]
        assert bundle_id in ids_before

        # Disable the service
        await admin_client.put(f"/services/{svc['id']}", json={"is_active": False})

        # Verify bundle is now hidden
        resp = await client.get("/marketing/bundles")
        ids_after = [b["id"] for b in resp.json()["bundles"]]
        assert bundle_id not in ids_after

    async def test_bundle_hidden_from_single_get(self, admin_client, client):
        """Public GET /marketing/bundles/{id} returns 404 when service is disabled."""
        svc = await _create_test_service(admin_client, name="Single Get Disable Svc")
        payload = _bundle_payload([svc["id"]], name="Single Get Disable Bundle")
        create_resp = await admin_client.post("/marketing/bundles", json=payload)
        bundle_id = create_resp.json()["id"]

        # Disable the service
        await admin_client.put(f"/services/{svc['id']}", json={"is_active": False})

        # Public single endpoint should return 404
        resp = await client.get(f"/marketing/bundles/{bundle_id}")
        assert resp.status_code == 404

    async def test_bundle_visible_again_when_service_reenabled(self, admin_client, client):
        """Re-enabling a service makes affected bundle visible again."""
        svc = await _create_test_service(admin_client, name="Reenable Svc")
        payload = _bundle_payload([svc["id"]], name="Reenable Bundle")
        create_resp = await admin_client.post("/marketing/bundles", json=payload)
        bundle_id = create_resp.json()["id"]

        # Disable then re-enable
        await admin_client.put(f"/services/{svc['id']}", json={"is_active": False})
        await admin_client.put(f"/services/{svc['id']}", json={"is_active": True})

        # Bundle should be visible again
        resp = await client.get("/marketing/bundles")
        ids = [b["id"] for b in resp.json()["bundles"]]
        assert bundle_id in ids

    async def test_admin_sees_bundle_with_disabled_service(self, admin_client):
        """Admin GET /marketing/bundles/all still shows bundles with disabled services."""
        svc = await _create_test_service(admin_client, name="Admin Still Sees Svc")
        payload = _bundle_payload([svc["id"]], name="Admin Still Sees Bundle")
        create_resp = await admin_client.post("/marketing/bundles", json=payload)
        bundle_id = create_resp.json()["id"]

        # Disable the service
        await admin_client.put(f"/services/{svc['id']}", json={"is_active": False})

        # Admin endpoint should still include it
        resp = await admin_client.get("/marketing/bundles/all")
        ids = [b["id"] for b in resp.json()["bundles"]]
        assert bundle_id in ids

    async def test_affected_bundles_in_service_disable_response(self, admin_client):
        """Disabling a service returns affected_bundles in the response."""
        svc = await _create_test_service(admin_client, name="Affected Info Svc")
        payload = _bundle_payload([svc["id"]], name="Affected Info Bundle")
        await admin_client.post("/marketing/bundles", json=payload)

        # Disable the service
        resp = await admin_client.put(f"/services/{svc['id']}", json={"is_active": False})
        assert resp.status_code == 200
        body = resp.json()
        assert "affected_bundles" in body
        assert len(body["affected_bundles"]) >= 1
        assert body["affected_bundles"][0]["name"] == "Affected Info Bundle"


# ---------------------------------------------------------------------------
# Update bundle
# ---------------------------------------------------------------------------


class TestUpdateBundle:
    """PUT /marketing/bundles/{id} — admin-only bundle update."""

    async def test_update_bundle_name(self, admin_client):
        """Admin can update a bundle's name."""
        svc = await _create_test_service(admin_client, name="Update Name Svc")
        payload = _bundle_payload([svc["id"]], name="Original Name")
        create_resp = await admin_client.post("/marketing/bundles", json=payload)
        bundle_id = create_resp.json()["id"]

        resp = await admin_client.put(
            f"/marketing/bundles/{bundle_id}",
            json={"name": "Updated Name"}
        )
        assert resp.status_code == 200

        # Verify update persisted
        detail = await admin_client.get("/marketing/bundles/all")
        found = [b for b in detail.json()["bundles"] if b["id"] == bundle_id]
        assert found[0]["name"] == "Updated Name"

    async def test_a_limit_a_date_and_a_game_can_be_taken_off(self, admin_client, client, db_session):
        """The form sends 0 and nothing: 0 purchases is without a limit, as it says."""
        game = Game(name="Bundled game", slug=f"bundled-{uuid.uuid4().hex[:6]}")
        db_session.add(game)
        await db_session.commit()
        svc = await _create_test_service(admin_client)
        dates = {"starts_at": "2026-01-01T10:00:00", "ends_at": "2099-01-01T10:00:00"}
        payload = _bundle_payload([svc["id"]], max_purchases=3, game_id=str(game.id), **dates)
        bundle_id = (await admin_client.post("/marketing/bundles", json=payload)).json()["id"]

        async def stored() -> dict:
            rows = (await admin_client.get("/marketing/bundles/all")).json()["bundles"]
            row = next(row for row in rows if row["id"] == bundle_id)
            return {key: row[key] for key in ("starts_at", "ends_at", "max_purchases", "game_id")}

        limits = {**dates, "max_purchases": 3, "game_id": str(game.id)}
        assert await stored() == limits

        # Whatever is not sent stays: the button of the list only sends whether it is active.
        assert (await admin_client.put(f"/marketing/bundles/{bundle_id}", json={"is_active": True})).status_code == 200
        assert await stored() == limits

        none = {"starts_at": None, "ends_at": None, "max_purchases": 0, "game_id": None}
        assert (await admin_client.put(f"/marketing/bundles/{bundle_id}", json=none)).status_code == 200

        assert await stored() == dict.fromkeys(limits)
        assert (await client.get(f"/marketing/bundles/{bundle_id}")).json()["is_available"] is True

        # Saving it again changes nothing, and the audit log says nothing.
        await admin_client.put(f"/marketing/bundles/{bundle_id}", json={**none, "name": "Renamed"})
        logs = await db_session.scalars(
            select(AuditLog).where(AuditLog.resource_id == bundle_id, AuditLog.action == AuditAction.BUNDLE_UPDATED)
        )
        assert [set(log.details["changes"]) for log in logs][-1] == {"name"}

    async def test_a_new_bundle_with_a_limit_of_zero_has_none(self, admin_client, client):
        svc = await _create_test_service(admin_client)
        payload = _bundle_payload([svc["id"]], max_purchases=0, starts_at=None, ends_at=None)

        bundle_id = (await admin_client.post("/marketing/bundles", json=payload)).json()["id"]

        page = (await client.get(f"/marketing/bundles/{bundle_id}")).json()
        assert (page["max_purchases"], page["is_available"]) == (None, True)

    async def test_a_bundle_does_not_lose_all_its_services(self, admin_client, client):
        """It answered that the bundle was updated, and the services were still there."""
        service = await _create_test_service(admin_client)
        bundle_id = (await admin_client.post("/marketing/bundles", json=_bundle_payload([service["id"]]))).json()["id"]

        refused = await admin_client.put(f"/marketing/bundles/{bundle_id}", json={"service_items": [], "name": "Empty"})

        assert refused.status_code == 422, refused.text
        assert refused.json()["detail"][0]["msg"] == "Value error, A bundle needs at least one service"
        page = (await client.get(f"/marketing/bundles/{bundle_id}")).json()
        assert [item["service_id"] for item in page["items"]] == [service["id"]] and page["name"] != "Empty"

    async def test_update_bundle_not_found(self, admin_client):
        """Updating a non-existent bundle returns 404."""
        fake_id = str(uuid.uuid4())
        resp = await admin_client.put(
            f"/marketing/bundles/{fake_id}",
            json={"name": "Ghost"}
        )
        assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Delete bundle
# ---------------------------------------------------------------------------


class TestDeleteBundle:
    """DELETE /marketing/bundles/{id} — admin-only bundle deletion."""

    async def test_delete_bundle_success(self, admin_client, client):
        """Admin can delete a bundle; it's removed from catalog."""
        svc = await _create_test_service(admin_client, name="Delete Test Svc")
        payload = _bundle_payload([svc["id"]], name="Delete Me Bundle")
        create_resp = await admin_client.post("/marketing/bundles", json=payload)
        bundle_id = create_resp.json()["id"]

        resp = await admin_client.delete(f"/marketing/bundles/{bundle_id}")
        assert resp.status_code == 200

        # Verify it's gone
        detail = await client.get(f"/marketing/bundles/{bundle_id}")
        assert detail.status_code == 404

    async def test_delete_bundle_not_found(self, admin_client):
        """Deleting a non-existent bundle returns 404."""
        fake_id = str(uuid.uuid4())
        resp = await admin_client.delete(f"/marketing/bundles/{fake_id}")
        assert resp.status_code == 404


@pytest.mark.parametrize("bundle_id", ["bundle-1", "11111111-2222-4333-8444-99999999999", "null"])
async def test_an_id_that_is_no_id_is_of_no_bundle(client, admin_client, bundle_id):
    """An address that somebody wrote badly is of a bundle that does not exist, and not a failure of the server."""
    path = f"/marketing/bundles/{bundle_id}"
    answers = [
        await client.get(path), await admin_client.put(path, json={"name": "Ghost"}), await admin_client.delete(path),
        await admin_client.post(f"{path}/image", files={"file": ("a.png", b"x", "image/png")}), await admin_client.delete(f"{path}/image"),
    ]

    assert [(answer.status_code, answer.json()["detail"]) for answer in answers] == [(404, "Bundle not found")] * 5


# ---------------------------------------------------------------------------
# Authorization
# ---------------------------------------------------------------------------


class TestBundleAuth:
    """Non-admin users get 403 on bundle write endpoints."""

    async def test_customer_cannot_create_bundle(self, customer_client):
        """Customer gets 403 on POST /marketing/bundles."""
        resp = await customer_client.post("/marketing/bundles", json={
            "name": "Hack Bundle",
            "description": "Should fail",
            "discount_type": "percentage",
            "discount_value": 10,
            "service_items": [],
            "price_eu": 1000,
            "price_us": 1000,
        })
        assert resp.status_code == 403

    async def test_customer_cannot_update_bundle(self, customer_client):
        """Customer gets 403 on PUT /marketing/bundles/{id}."""
        resp = await customer_client.put(
            f"/marketing/bundles/{uuid.uuid4()}",
            json={"name": "Hacked"}
        )
        assert resp.status_code == 403

    async def test_customer_cannot_delete_bundle(self, customer_client):
        """Customer gets 403 on DELETE /marketing/bundles/{id}."""
        resp = await customer_client.delete(f"/marketing/bundles/{uuid.uuid4()}")
        assert resp.status_code == 403

    async def test_booster_cannot_create_bundle(self, booster_client):
        """Booster gets 403 on POST /marketing/bundles."""
        resp = await booster_client.post("/marketing/bundles", json={
            "name": "Booster Bundle",
            "description": "Should fail",
            "discount_type": "percentage",
            "discount_value": 10,
            "service_items": [],
            "price_eu": 1000,
            "price_us": 1000,
        })
        assert resp.status_code == 403


# ---------------------------------------------------------------------------
# Audit logging
# ---------------------------------------------------------------------------


class TestBundleAuditLogs:
    """Audit log entries are created for bundle CRUD operations."""

    async def test_create_bundle_audit_log(self, admin_client, db_session):
        """Creating a bundle generates a BUNDLE_CREATED audit log."""
        svc = await _create_test_service(admin_client, name="Audit Create Svc")
        payload = _bundle_payload([svc["id"]], name="Audit Create Bundle")
        resp = await admin_client.post("/marketing/bundles", json=payload)
        assert resp.status_code == 200
        bundle_id = resp.json()["id"]

        result = await db_session.execute(
            select(AuditLog).where(
                AuditLog.resource_id == bundle_id,
                AuditLog.action == AuditAction.BUNDLE_CREATED,
            )
        )
        log = result.scalar_one_or_none()
        assert log is not None
        assert log.resource_type == "bundle"
        assert log.resource_name == "Audit Create Bundle"

    async def test_update_bundle_audit_log(self, admin_client, db_session):
        """Updating a bundle generates a BUNDLE_UPDATED audit log."""
        svc = await _create_test_service(admin_client, name="Audit Update Svc")
        payload = _bundle_payload([svc["id"]], name="Audit Update Bundle")
        create_resp = await admin_client.post("/marketing/bundles", json=payload)
        bundle_id = create_resp.json()["id"]

        await admin_client.put(
            f"/marketing/bundles/{bundle_id}",
            json={"name": "Audit Updated Bundle"}
        )

        result = await db_session.execute(
            select(AuditLog).where(
                AuditLog.resource_id == bundle_id,
                AuditLog.action == AuditAction.BUNDLE_UPDATED,
            )
        )
        log = result.scalar_one_or_none()
        assert log is not None
        assert log.details["changes"]["name"]["old"] == "Audit Update Bundle"
        assert log.details["changes"]["name"]["new"] == "Audit Updated Bundle"

    async def test_delete_bundle_audit_log(self, admin_client, db_session):
        """Deleting a bundle generates a BUNDLE_DELETED audit log."""
        svc = await _create_test_service(admin_client, name="Audit Delete Svc")
        payload = _bundle_payload([svc["id"]], name="Audit Delete Bundle")
        create_resp = await admin_client.post("/marketing/bundles", json=payload)
        bundle_id = create_resp.json()["id"]

        await admin_client.delete(f"/marketing/bundles/{bundle_id}")

        result = await db_session.execute(
            select(AuditLog).where(
                AuditLog.resource_id == bundle_id,
                AuditLog.action == AuditAction.BUNDLE_DELETED,
            )
        )
        log = result.scalar_one_or_none()
        assert log is not None
        assert log.resource_name == "Audit Delete Bundle"


# ---------------------------------------------------------------------------
# What it costs without the bundle
# ---------------------------------------------------------------------------


async def _regular_prices(client, bundle_id: str, region: str) -> tuple[int | None, int | None]:
    """In its page and in the list."""
    page = (await client.get(f"/marketing/bundles/{bundle_id}", params={"region": region})).json()
    listed = (await client.get("/marketing/bundles", params={"region": region})).json()["bundles"]
    return page["regular_price"], next(one for one in listed if one["id"] == bundle_id)["regular_price"]


async def test_the_regular_price_is_the_sum_of_what_it_has(admin_client, client):
    """It was worked out from the discount that an admin wrote, which nobody compares with the prices of the services."""
    first = await _create_test_service(admin_client, price_eu=50_000, price_us=45_000)
    second = await _create_test_service(admin_client, price_eu=30_000, price_us=0)
    payload = _bundle_payload([first["id"], second["id"]], price_eu=80_000, price_us=72_000, discount_value=50)
    payload["service_items"][0]["quantity"] = 2
    bundle_id = (await admin_client.post("/marketing/bundles", json=payload)).json()["id"]

    assert await _regular_prices(client, bundle_id, "eu") == (130_000, 130_000)
    # One of them is not sold alone there, and the bundle is not sold at all in the other
    assert await _regular_prices(client, bundle_id, "us") == (None, None)
    assert await _regular_prices(client, bundle_id, "kr") == (None, None)


@pytest.mark.parametrize("changes", [
    {"price_eu": 100_000}, {"price_eu": 120_000}, {"service_items": {"preset_options": {"key_level": "15"}}},
], ids=["it costs the same", "it costs more", "one of them has options, which have their price"])
async def test_no_regular_price_is_said_if_it_is_not_known_or_saves_nothing(changes, admin_client, client):
    service = await _create_test_service(admin_client, price_eu=100_000)
    payload = _bundle_payload([service["id"]], price_eu=80_000)
    payload["service_items"][0].update(changes.pop("service_items", {}))
    bundle_id = (await admin_client.post("/marketing/bundles", json={**payload, **changes})).json()["id"]

    assert await _regular_prices(client, bundle_id, "eu") == (None, None)
