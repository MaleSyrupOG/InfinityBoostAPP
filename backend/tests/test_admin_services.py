"""Tests for admin service CRUD operations and audit logging.

Covers:
- Service create, read, update, delete lifecycle
- Validation: missing fields, invalid prices
- Authorization: non-admin users rejected with 403
- is_active filtering: disabled services hidden from active-only list
- is_active single: disabled services still accessible by ID
- A service that was sold, or that a bundle includes, is disabled and not deleted, and the panel can say it before
- What a disabled service leaves as it was: its orders, its favourites, its SLA rule
- A game that does not exist is refused
- Audit log entries for create, update, disable, delete
"""

from __future__ import annotations

import asyncio
import uuid

import pytest
from sqlalchemy import delete, select

from app.database import get_db
from app.models.audit import AuditLog, AuditAction
from app.models.customer_experience import OrderFavorite
from app.models.marketing import Bundle, BundleItem
from app.models.operations import SLAConfig
from app.models.order import Order, OrderStatus
from app.models.service import Service, ServiceCategory
from tests.test_order_price import CHARACTER
from tests.test_roll_expiry import _new_order


# ---------------------------------------------------------------------------
# Helper
# ---------------------------------------------------------------------------

def _service_payload(**overrides) -> dict:
    """Return a valid service creation payload with optional overrides."""
    base = {
        "name": f"Test Service {uuid.uuid4().hex[:8]}",
        "category": "MYTHIC_PLUS",
        "description": "A test service for automated testing.",
        "price_eu": 50000,
        "price_us": 45000,
        "price_kr": 0,
        "price_tw": 0,
        "is_active": True,
        "sort_order": 0,
    }
    base.update(overrides)
    return base


# ---------------------------------------------------------------------------
# Create service
# ---------------------------------------------------------------------------


class TestCreateService:
    """POST /services — admin-only service creation."""

    async def test_create_service_success(self, admin_client, db_session):
        """Admin can create a service; returns 200 with service data."""
        payload = _service_payload(name="Admin Create Test")
        resp = await admin_client.post("/services", json=payload)

        assert resp.status_code == 200
        body = resp.json()
        assert body["name"] == "Admin Create Test"
        assert body["category"] == "MYTHIC_PLUS"
        assert body["price_eu"] == 50000
        assert body["is_active"] is True
        assert "id" in body

    async def test_create_service_with_estimated_minutes(self, admin_client):
        """Service creation accepts estimated_minutes field."""
        payload = _service_payload(
            name="Duration Test",
            estimated_minutes=90,
        )
        resp = await admin_client.post("/services", json=payload)

        assert resp.status_code == 200
        body = resp.json()
        assert body["estimated_minutes"] == 90

    async def test_create_service_missing_name_returns_422(self, admin_client):
        """Missing required field 'name' returns 422."""
        payload = _service_payload()
        del payload["name"]
        resp = await admin_client.post("/services", json=payload)

        assert resp.status_code == 422

    async def test_create_service_missing_description_returns_422(self, admin_client):
        """Missing required field 'description' returns 422."""
        payload = _service_payload()
        del payload["description"]
        resp = await admin_client.post("/services", json=payload)

        assert resp.status_code == 422

    async def test_create_service_negative_price_returns_422(self, admin_client):
        """Negative price returns 422 (schema enforces ge=0)."""
        payload = _service_payload(price_eu=-100)
        resp = await admin_client.post("/services", json=payload)

        assert resp.status_code == 422

    async def test_create_service_non_admin_returns_403(self, customer_client):
        """Non-admin user (customer) gets 403 on service creation."""
        payload = _service_payload()
        resp = await customer_client.post("/services", json=payload)

        assert resp.status_code == 403

    async def test_create_service_booster_returns_403(self, booster_client):
        """Non-admin user (booster) gets 403 on service creation."""
        payload = _service_payload()
        resp = await booster_client.post("/services", json=payload)

        assert resp.status_code == 403

    async def test_create_service_unauthenticated_returns_401(self, client):
        """Unauthenticated request gets 401."""
        payload = _service_payload()
        resp = await client.post("/services", json=payload)

        assert resp.status_code == 401


# ---------------------------------------------------------------------------
# Read / list services
# ---------------------------------------------------------------------------


class TestListServices:
    """GET /services — service listing with active_only filtering."""

    async def test_list_active_only_excludes_inactive(
        self, admin_client, db_session
    ):
        """Services with is_active=false are excluded from active_only=true list."""
        # Create an inactive service
        payload = _service_payload(name="Inactive Listing Test", is_active=False)
        create_resp = await admin_client.post("/services", json=payload)
        assert create_resp.status_code == 200
        inactive_id = create_resp.json()["id"]

        # Active-only list should not contain the inactive service
        resp = await admin_client.get("/services", params={"active_only": True})
        assert resp.status_code == 200
        ids = [s["id"] for s in resp.json()]
        assert inactive_id not in ids

    async def test_list_all_includes_inactive(self, admin_client, db_session):
        """The panel reads the services with is_active=false too, in a list of its own."""
        # Create an inactive service
        payload = _service_payload(name="All Listing Test", is_active=False)
        create_resp = await admin_client.post("/services", json=payload)
        assert create_resp.status_code == 200
        inactive_id = create_resp.json()["id"]

        # All list should contain the inactive service
        resp = await admin_client.get("/services/all")
        assert resp.status_code == 200
        ids = [s["id"] for s in resp.json()]
        assert inactive_id in ids

    async def test_what_is_off_is_only_for_who_manages_the_catalogue(self, admin_client, client, customer_client, booster_client):
        """Whatever is asked for, and also after an admin has read all of them: a list is kept for some time."""
        off = (await admin_client.post("/services", json=_service_payload(name="Next season", is_active=False))).json()["id"]

        for _ in range(2):
            for who in (client, customer_client, booster_client, admin_client):
                for asked in ({}, {"active_only": False}, {"active_only": False, "category": "MYTHIC_PLUS"}, {"search": "Next season", "active_only": "false"}):
                    listed = await who.get("/services", params=asked)
                    assert listed.status_code == 200 and off not in {one["id"] for one in listed.json()}
            assert off in {one["id"] for one in (await admin_client.get("/services/all")).json()}
        assert [(await who.get("/services/all")).status_code for who in (client, customer_client, booster_client)] == [401, 403, 403]

    async def test_get_service_by_id_returns_inactive(self, admin_client):
        """GET /services/{id} returns a service even when is_active=false."""
        payload = _service_payload(name="Direct URL Test", is_active=False)
        create_resp = await admin_client.post("/services", json=payload)
        assert create_resp.status_code == 200
        service_id = create_resp.json()["id"]

        resp = await admin_client.get(f"/services/{service_id}")
        assert resp.status_code == 200
        assert resp.json()["is_active"] is False
        assert resp.json()["name"] == "Direct URL Test"


# ---------------------------------------------------------------------------
# Update service
# ---------------------------------------------------------------------------


class TestUpdateService:
    """PUT /services/{id} — admin-only service updates."""

    async def test_update_service_success(self, admin_client):
        """Admin can update a service; changes are reflected in response."""
        # Create
        payload = _service_payload(name="Update Me")
        create_resp = await admin_client.post("/services", json=payload)
        assert create_resp.status_code == 200
        service_id = create_resp.json()["id"]

        # Update
        resp = await admin_client.put(
            f"/services/{service_id}",
            json={"name": "Updated Name", "price_eu": 75000},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["name"] == "Updated Name"
        assert body["price_eu"] == 75000

    async def test_disable_service(self, admin_client):
        """Setting is_active=false disables the service."""
        payload = _service_payload(name="Disable Me")
        create_resp = await admin_client.post("/services", json=payload)
        assert create_resp.status_code == 200
        service_id = create_resp.json()["id"]

        # Disable
        resp = await admin_client.put(
            f"/services/{service_id}", json={"is_active": False}
        )
        assert resp.status_code == 200
        assert resp.json()["is_active"] is False

        # Verify hidden from active-only list
        list_resp = await admin_client.get(
            "/services", params={"active_only": True}
        )
        ids = [s["id"] for s in list_resp.json()]
        assert service_id not in ids

    async def test_update_nonexistent_returns_404(self, admin_client):
        """Updating a nonexistent service returns 404."""
        fake_id = str(uuid.uuid4())
        resp = await admin_client.put(
            f"/services/{fake_id}", json={"name": "Ghost"}
        )
        assert resp.status_code == 404

    async def test_update_non_admin_returns_403(self, customer_client, test_service):
        """Non-admin user gets 403 on service update."""
        resp = await customer_client.put(
            f"/services/{test_service.id}", json={"name": "Hacked"}
        )
        assert resp.status_code == 403


# ---------------------------------------------------------------------------
# Delete service
# ---------------------------------------------------------------------------


class TestDeleteService:
    """DELETE /services/{id} — admin-only with active-order protection."""

    async def test_delete_service_success(self, admin_client):
        """Admin can delete a service with no active orders."""
        payload = _service_payload(name="Delete Me")
        create_resp = await admin_client.post("/services", json=payload)
        assert create_resp.status_code == 200
        service_id = create_resp.json()["id"]

        resp = await admin_client.delete(f"/services/{service_id}")
        assert resp.status_code == 200

        # Confirm gone
        get_resp = await admin_client.get(f"/services/{service_id}")
        assert get_resp.status_code == 404

    async def test_delete_nonexistent_returns_404(self, admin_client):
        """Deleting a nonexistent service returns 404."""
        fake_id = str(uuid.uuid4())
        resp = await admin_client.delete(f"/services/{fake_id}")
        assert resp.status_code == 404

    async def test_delete_non_admin_returns_403(self, customer_client, test_service):
        """Non-admin user gets 403 on service deletion."""
        resp = await customer_client.delete(f"/services/{test_service.id}")
        assert resp.status_code == 403


SOLD = "This service was sold, and its orders take their name from it. Disable the service instead"


@pytest.fixture
def new_service(db_session):
    async def make(**changes) -> Service:
        service = Service(**{
            "id": uuid.uuid4(), "name": f"Kept {uuid.uuid4().hex[:6]}", "category": ServiceCategory.RAID,
            "description": "A raid", "price_eu": 1000, "is_active": True, **changes,
        })
        db_session.add(service)
        await db_session.commit()
        return service
    return make


@pytest.fixture
def new_bundle(db_session):
    async def make(*services: Service, name="Two raids") -> Bundle:
        bundle = Bundle(
            id=uuid.uuid4(), name=name, description="Both", discount_type="percentage", discount_value=10,
            price_eu=1500, is_active=True, times_purchased=0,
            items=[BundleItem(service_id=service.id, quantity=1, sort_order=n) for n, service in enumerate(services)],
        )
        db_session.add(bundle)
        await db_session.commit()
        return bundle
    return make


async def _refusals(admin_client, service) -> tuple[str | None, int, str | None]:
    """What the panel reads before it asks, and what the API answers to who asks anyway."""
    before = await admin_client.get(f"/services/{service.id}/delete-check")
    assert before.status_code == 200, before.text
    answer = await admin_client.delete(f"/services/{service.id}")
    return before.json()["refusal"], answer.status_code, answer.json().get("detail")


class TestASoldServiceStays:
    """The orders of a service, and the bundles that include it, have nothing else that says what they are."""

    @pytest.mark.parametrize("status", OrderStatus)
    async def test_with_any_order(self, admin_client, db_session, customer_user, new_service, status):
        service = await new_service()
        order = _new_order(customer_user.id, service.id, ends_in_seconds=None)
        order.status = status
        db_session.add(order)
        await db_session.commit()

        assert await _refusals(admin_client, service) == (SOLD, 409, SOLD)

        await db_session.refresh(order)
        assert order.service_id == service.id

    async def test_sold_inside_a_bundle(self, admin_client, db_session, customer_user, new_service, new_bundle):
        """The order of a bundle only keeps the first of its services."""
        first, second = await new_service(), await new_service()
        bundle = await new_bundle(first, second)
        order = _new_order(customer_user.id, first.id, ends_in_seconds=None)
        order.bundle_id, order.status = bundle.id, OrderStatus.COMPLETED
        db_session.add(order)
        await db_session.commit()

        assert await _refusals(admin_client, second) == (SOLD, 409, SOLD)

    async def test_in_a_bundle_that_nobody_bought(self, admin_client, db_session, new_service, new_bundle):
        """The bundle would go on sale with less inside, at the same price."""
        kept, service = await new_service(), await new_service()
        bundle = await new_bundle(kept, service, name="Raid night")
        why = "These bundles include this service: Raid night. Take it out of them first, or disable the service instead"

        assert await _refusals(admin_client, service) == (why, 409, why)

        taken_out = await admin_client.put(f"/marketing/bundles/{bundle.id}", json={
            "service_items": [{"service_id": str(kept.id)}],
        })
        assert taken_out.status_code == 200, taken_out.text
        assert await _refusals(admin_client, service) == (None, 200, None)

    async def test_nobody_bought_it(self, admin_client, db_session, customer_user, new_service):
        """What a customer or an admin saved for it goes with it."""
        service = await new_service()
        db_session.add_all([
            OrderFavorite(user_id=customer_user.id, service_id=service.id, name="Mine", **CHARACTER),
            SLAConfig(service_id=service.id, max_assignment_time=5),
        ])
        await db_session.commit()

        assert await _refusals(admin_client, service) == (None, 200, None)

        for saved in (Service.id, OrderFavorite.service_id, SLAConfig.service_id):
            assert await db_session.scalar(select(saved).where(saved == service.id)) is None

    async def test_only_the_admins_ask(self, customer_client, admin_client, test_service):
        assert (await customer_client.get(f"/services/{test_service.id}/delete-check")).status_code == 403
        assert (await admin_client.get(f"/services/{uuid.uuid4()}/delete-check")).status_code == 404

    async def test_an_order_that_is_being_created_counts(self, admin_client, test_app, session_factory, customer_user):
        """Without waiting for it, the order would be left without its service."""
        async def own_session():
            async with session_factory() as session:
                yield session

        test_app.dependency_overrides[get_db] = own_session
        service = Service(id=uuid.uuid4(), name="Raced", category=ServiceCategory.RAID, description="A raid", price_eu=1000)
        order = _new_order(customer_user.id, service.id, ends_in_seconds=None)
        async with session_factory() as buying:
            buying.add(service)
            await buying.commit()
            buying.add(order)
            await buying.flush()
            deleting = asyncio.create_task(admin_client.delete(f"/services/{service.id}"))
            await asyncio.sleep(0.5)
            await buying.commit()
            refused = await asyncio.wait_for(deleting, timeout=10)
            left = await buying.scalar(select(Order.service_id).where(Order.id == order.id))
            await buying.execute(delete(Order).where(Order.id == order.id))
            await buying.execute(delete(Service).where(Service.id == service.id))
            await buying.commit()

        assert (refused.status_code, left) == (409, service.id)


async def test_a_disabled_service_leaves_the_rest_as_it_was(
    admin_client, customer_client, db_session, customer_user, new_service,
):
    """Its orders keep their name, its SLA rule still counts for them, and a favourite says why it cannot be ordered."""
    service = await new_service(name="Old raid")
    order = _new_order(customer_user.id, service.id, ends_in_seconds=None)
    favourite = OrderFavorite(user_id=customer_user.id, service_id=service.id, name="Mine", **CHARACTER)
    db_session.add_all([order, favourite, SLAConfig(service_id=service.id, max_assignment_time=5)])
    await db_session.commit()

    assert (await admin_client.put(f"/services/{service.id}", json={"is_active": False})).status_code == 200

    assert (await customer_client.get(f"/orders/{order.id}")).json()["service_name"] == "Old raid"
    mine = [row["service_name"] for row in (await customer_client.get("/customer/favorites")).json() if row["name"] == "Mine"]
    assert mine == ["Old raid"]
    again = await customer_client.post(f"/customer/favorites/{favourite.id}/reorder")
    assert (again.status_code, again.json()["detail"]) == (400, "Service is no longer available")
    rules = (await admin_client.get("/operations/sla/config")).json()["configs"]
    assert str(service.id) in {rule["service_id"] for rule in rules}


@pytest.mark.parametrize("how", ["new", "edited"])
async def test_a_game_that_does_not_exist_is_refused(admin_client, how):
    """Somebody can delete it while the form is open."""
    service = (await admin_client.post("/services", json=_service_payload())).json()
    gone = {"game_id": str(uuid.uuid4())}

    refused = await (
        admin_client.post("/services", json=_service_payload(**gone)) if how == "new"
        else admin_client.put(f"/services/{service['id']}", json=gone)
    )

    assert (refused.status_code, refused.json()["detail"]) == (
        400, "The game of this service no longer exists. Load the page again to see the ones that do",
    )


# ---------------------------------------------------------------------------
# Audit logging
# ---------------------------------------------------------------------------


class TestServiceAuditLogging:
    """Verify audit log entries are created for service CRUD operations."""

    async def test_create_service_creates_audit_entry(
        self, admin_client, db_session
    ):
        """Creating a service writes a SERVICE_CREATED audit log entry."""
        payload = _service_payload(name="Audit Create Test")
        resp = await admin_client.post("/services", json=payload)
        assert resp.status_code == 200
        service_id = resp.json()["id"]

        result = await db_session.execute(
            select(AuditLog).where(
                AuditLog.action == AuditAction.SERVICE_CREATED,
                AuditLog.resource_id == service_id,
            )
        )
        audit = result.scalar_one_or_none()
        assert audit is not None
        assert audit.resource_type == "service"
        assert audit.resource_name == "Audit Create Test"
        assert audit.user_name is not None

    async def test_update_service_creates_audit_entry(
        self, admin_client, db_session
    ):
        """Updating a service writes a SERVICE_UPDATED audit log entry."""
        payload = _service_payload(name="Audit Update Test")
        create_resp = await admin_client.post("/services", json=payload)
        assert create_resp.status_code == 200
        service_id = create_resp.json()["id"]

        await admin_client.put(
            f"/services/{service_id}", json={"name": "Audit Update Renamed"}
        )

        result = await db_session.execute(
            select(AuditLog).where(
                AuditLog.action == AuditAction.SERVICE_UPDATED,
                AuditLog.resource_id == service_id,
            )
        )
        audit = result.scalar_one_or_none()
        assert audit is not None
        assert audit.details["changes"]["name"]["old"] == "Audit Update Test"
        assert audit.details["changes"]["name"]["new"] == "Audit Update Renamed"

    async def test_disable_service_creates_disabled_audit_entry(
        self, admin_client, db_session
    ):
        """Disabling a service writes a SERVICE_DISABLED audit log entry."""
        payload = _service_payload(name="Audit Disable Test")
        create_resp = await admin_client.post("/services", json=payload)
        assert create_resp.status_code == 200
        service_id = create_resp.json()["id"]

        await admin_client.put(
            f"/services/{service_id}", json={"is_active": False}
        )

        result = await db_session.execute(
            select(AuditLog).where(
                AuditLog.action == AuditAction.SERVICE_DISABLED,
                AuditLog.resource_id == service_id,
            )
        )
        audit = result.scalar_one_or_none()
        assert audit is not None
        assert audit.details["changes"]["is_active"]["old"] is True
        assert audit.details["changes"]["is_active"]["new"] is False

    async def test_enable_service_creates_enabled_audit_entry(
        self, admin_client, db_session
    ):
        """Re-enabling a service writes a SERVICE_ENABLED audit log entry."""
        payload = _service_payload(name="Audit Enable Test", is_active=False)
        create_resp = await admin_client.post("/services", json=payload)
        assert create_resp.status_code == 200
        service_id = create_resp.json()["id"]

        await admin_client.put(
            f"/services/{service_id}", json={"is_active": True}
        )

        result = await db_session.execute(
            select(AuditLog).where(
                AuditLog.action == AuditAction.SERVICE_ENABLED,
                AuditLog.resource_id == service_id,
            )
        )
        audit = result.scalar_one_or_none()
        assert audit is not None

    async def test_delete_service_creates_audit_entry(
        self, admin_client, db_session
    ):
        """Deleting a service writes a SERVICE_DELETED audit log entry."""
        payload = _service_payload(name="Audit Delete Test")
        create_resp = await admin_client.post("/services", json=payload)
        assert create_resp.status_code == 200
        service_id = create_resp.json()["id"]

        await admin_client.delete(f"/services/{service_id}")

        result = await db_session.execute(
            select(AuditLog).where(
                AuditLog.action == AuditAction.SERVICE_DELETED,
                AuditLog.resource_id == service_id,
            )
        )
        audit = result.scalar_one_or_none()
        assert audit is not None
        assert audit.resource_name == "Audit Delete Test"
