"""Tests for flash sale CRUD, overlap prevention, expiration, and audit logging.

Covers:
- Flash sale create, read, update, delete lifecycle
- Overlap prevention: same-scope overlapping time windows → 409
- Overlap prevention: non-overlapping time windows → both succeed
- Overlap prevention: different services → both succeed
- applies_to="all" overlaps with any service-specific sale
- Automatic expiration: past end_at excluded from active list
- GET /marketing/flash-sales/for-service/{id} returns correct sale
- Authorization: non-admin users get 403 on write endpoints
- Audit log entries for create, update, delete
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.models.audit import AuditLog, AuditAction


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _utc_now_naive() -> datetime:
    """Return current UTC time as a naive datetime."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


async def _create_test_service(
    admin_client, *, name: str | None = None, price_eu: int = 50000, price_us: int = 45000,
    category: str = "MYTHIC_PLUS",
) -> dict:
    """Create a service via API and return its data."""
    payload = {
        "name": name or f"Flash Sale Svc {uuid.uuid4().hex[:8]}",
        "category": category,
        "description": "Test service for flash sale tests.",
        "price_eu": price_eu,
        "price_us": price_us,
        "price_kr": 0,
        "price_tw": 0,
        "is_active": True,
        "sort_order": 0,
    }
    resp = await admin_client.post("/services", json=payload)
    assert resp.status_code == 200, resp.text
    return resp.json()


def _flash_sale_payload(**overrides) -> dict:
    """Return a valid flash sale creation payload."""
    now = _utc_now_naive()
    base = {
        "name": f"Test Sale {uuid.uuid4().hex[:8]}",
        "description": "Automated test flash sale.",
        "discount_type": "percentage",
        "discount_value": 20,
        "applies_to": "all",
        "starts_at": now.isoformat(),
        "ends_at": (now + timedelta(hours=24)).isoformat(),
        "show_on_homepage": True,
        "homepage_priority": 0,
    }
    base.update(overrides)
    return base


# ---------------------------------------------------------------------------
# CRUD lifecycle
# ---------------------------------------------------------------------------


class TestFlashSaleCRUD:
    """Full CRUD lifecycle: create → read → update → delete."""

    async def test_create_flash_sale_success(self, admin_client):
        """Admin can create a flash sale; returns 200 with sale data."""
        payload = _flash_sale_payload(name="CRUD Create Sale")
        resp = await admin_client.post("/marketing/flash-sales", json=payload)
        assert resp.status_code == 200
        body = resp.json()
        assert body["flash_sale"]["name"] == "CRUD Create Sale"
        assert body["flash_sale"]["discount_value"] == 20

    async def test_get_all_flash_sales(self, admin_client):
        """GET /marketing/flash-sales/all returns all sales including inactive."""
        payload = _flash_sale_payload(name="Get All Sale")
        create_resp = await admin_client.post("/marketing/flash-sales", json=payload)
        assert create_resp.status_code == 200
        sale_id = create_resp.json()["flash_sale"]["id"]

        resp = await admin_client.get("/marketing/flash-sales/all")
        assert resp.status_code == 200
        ids = [s["id"] for s in resp.json()["flash_sales"]]
        assert sale_id in ids

    async def test_update_flash_sale(self, admin_client):
        """PUT /marketing/flash-sales/{id} updates sale fields."""
        payload = _flash_sale_payload(name="Before Update")
        create_resp = await admin_client.post("/marketing/flash-sales", json=payload)
        sale_id = create_resp.json()["flash_sale"]["id"]

        update_resp = await admin_client.put(
            f"/marketing/flash-sales/{sale_id}",
            json={"name": "After Update", "discount_value": 30},
        )
        assert update_resp.status_code == 200
        assert update_resp.json()["flash_sale"]["name"] == "After Update"
        assert update_resp.json()["flash_sale"]["discount_value"] == 30

    async def test_the_description_and_the_banner_can_be_taken_off(self, admin_client, db_session):
        """The form sends them empty. The button that disables a sale does not send them."""
        texts = {"description": "Two days only", "banner_image_url": "https://example.com/banner.jpg"}
        created = await admin_client.post("/marketing/flash-sales", json=_flash_sale_payload(**texts))
        path = f"/marketing/flash-sales/{created.json()['flash_sale']['id']}"

        async def saved(change: dict) -> dict:
            answer = await admin_client.put(path, json=change)
            assert answer.status_code == 200, answer.text
            return {name: answer.json()["flash_sale"][name] for name in texts}

        assert await saved({"is_active": True}) == texts
        assert await saved({"description": None}) == {**texts, "description": None}
        assert await saved(dict.fromkeys(texts)) == dict.fromkeys(texts)
        assert await saved(texts) == texts
        assert await saved(dict.fromkeys(texts, "")) == dict.fromkeys(texts)

        # Saving it again changes nothing, and the audit log says nothing.
        await saved({**dict.fromkeys(texts, ""), "name": "Renamed"})
        logs = (await db_session.scalars(select(AuditLog).where(
            AuditLog.resource_id == path.rsplit("/", 1)[1], AuditLog.action == AuditAction.FLASH_SALE_UPDATED,
        ).order_by(AuditLog.created_at))).all()
        assert set(logs[-1].details["changes"]) == {"name"}

    async def test_delete_flash_sale(self, admin_client):
        """DELETE /marketing/flash-sales/{id} removes the sale."""
        payload = _flash_sale_payload(name="To Delete")
        create_resp = await admin_client.post("/marketing/flash-sales", json=payload)
        sale_id = create_resp.json()["flash_sale"]["id"]

        del_resp = await admin_client.delete(f"/marketing/flash-sales/{sale_id}")
        assert del_resp.status_code == 200

        # Verify it's gone from the all list
        all_resp = await admin_client.get("/marketing/flash-sales/all")
        ids = [s["id"] for s in all_resp.json()["flash_sales"]]
        assert sale_id not in ids

    async def test_get_active_flash_sales(self, admin_client, client):
        """GET /marketing/flash-sales returns only active current sales."""
        now = _utc_now_naive()
        payload = _flash_sale_payload(
            name="Active Sale",
            starts_at=(now - timedelta(hours=1)).isoformat(),
            ends_at=(now + timedelta(hours=23)).isoformat(),
        )
        create_resp = await admin_client.post("/marketing/flash-sales", json=payload)
        sale_id = create_resp.json()["flash_sale"]["id"]

        resp = await client.get("/marketing/flash-sales")
        assert resp.status_code == 200
        ids = [s["id"] for s in resp.json()["flash_sales"]]
        assert sale_id in ids


# ---------------------------------------------------------------------------
# Overlap prevention
# ---------------------------------------------------------------------------


class TestFlashSaleOverlap:
    """Overlap prevention for flash sales with same scope and time window."""

    async def test_overlap_same_scope_rejected(self, admin_client):
        """Two 'all' sales with overlapping time windows → 409."""
        now = _utc_now_naive()
        start = (now + timedelta(hours=100)).isoformat()
        end = (now + timedelta(hours=124)).isoformat()

        payload1 = _flash_sale_payload(
            name="Overlap Sale A",
            applies_to="all",
            starts_at=start,
            ends_at=end,
        )
        resp1 = await admin_client.post("/marketing/flash-sales", json=payload1)
        assert resp1.status_code == 200

        payload2 = _flash_sale_payload(
            name="Overlap Sale B",
            applies_to="all",
            starts_at=start,
            ends_at=end,
        )
        resp2 = await admin_client.post("/marketing/flash-sales", json=payload2)
        assert resp2.status_code == 409

    async def test_non_overlapping_time_windows_succeed(self, admin_client):
        """Two sales with non-overlapping times both succeed."""
        now = _utc_now_naive()
        payload1 = _flash_sale_payload(
            name="NonOverlap A",
            applies_to="all",
            starts_at=(now + timedelta(hours=200)).isoformat(),
            ends_at=(now + timedelta(hours=210)).isoformat(),
        )
        resp1 = await admin_client.post("/marketing/flash-sales", json=payload1)
        assert resp1.status_code == 200

        payload2 = _flash_sale_payload(
            name="NonOverlap B",
            applies_to="all",
            starts_at=(now + timedelta(hours=211)).isoformat(),
            ends_at=(now + timedelta(hours=220)).isoformat(),
        )
        resp2 = await admin_client.post("/marketing/flash-sales", json=payload2)
        assert resp2.status_code == 200

    async def test_different_services_no_overlap(self, admin_client):
        """Sales targeting different specific services don't conflict."""
        now = _utc_now_naive()
        svc1 = await _create_test_service(admin_client, name="Overlap Svc 1")
        svc2 = await _create_test_service(admin_client, name="Overlap Svc 2")

        start = (now + timedelta(hours=300)).isoformat()
        end = (now + timedelta(hours=324)).isoformat()

        payload1 = _flash_sale_payload(
            name="Svc Sale A",
            applies_to="services",
            service_ids=[svc1["id"]],
            starts_at=start,
            ends_at=end,
        )
        resp1 = await admin_client.post("/marketing/flash-sales", json=payload1)
        assert resp1.status_code == 200

        payload2 = _flash_sale_payload(
            name="Svc Sale B",
            applies_to="services",
            service_ids=[svc2["id"]],
            starts_at=start,
            ends_at=end,
        )
        resp2 = await admin_client.post("/marketing/flash-sales", json=payload2)
        assert resp2.status_code == 200

    async def test_all_scope_overlaps_with_service_scope(self, admin_client):
        """An 'all' sale overlaps with a service-specific sale in the same time window."""
        now = _utc_now_naive()
        svc = await _create_test_service(admin_client, name="AllOverlap Svc")

        start = (now + timedelta(hours=400)).isoformat()
        end = (now + timedelta(hours=424)).isoformat()

        # Create 'all' sale first
        payload1 = _flash_sale_payload(
            name="All Scope Sale",
            applies_to="all",
            starts_at=start,
            ends_at=end,
        )
        resp1 = await admin_client.post("/marketing/flash-sales", json=payload1)
        assert resp1.status_code == 200

        # Try to create service-specific sale in same window → 409
        payload2 = _flash_sale_payload(
            name="Service Sale Conflict",
            applies_to="services",
            service_ids=[svc["id"]],
            starts_at=start,
            ends_at=end,
        )
        resp2 = await admin_client.post("/marketing/flash-sales", json=payload2)
        assert resp2.status_code == 409

    async def test_category_overlap_same_category(self, admin_client):
        """Two category sales for the same category in overlapping window → 409."""
        now = _utc_now_naive()
        start = (now + timedelta(hours=500)).isoformat()
        end = (now + timedelta(hours=524)).isoformat()

        payload1 = _flash_sale_payload(
            name="Cat Sale A",
            applies_to="category",
            category="MYTHIC_PLUS",
            starts_at=start,
            ends_at=end,
        )
        resp1 = await admin_client.post("/marketing/flash-sales", json=payload1)
        assert resp1.status_code == 200

        payload2 = _flash_sale_payload(
            name="Cat Sale B",
            applies_to="category",
            category="MYTHIC_PLUS",
            starts_at=start,
            ends_at=end,
        )
        resp2 = await admin_client.post("/marketing/flash-sales", json=payload2)
        assert resp2.status_code == 409

    async def test_different_categories_no_overlap(self, admin_client):
        """Sales for different categories in same window don't conflict."""
        now = _utc_now_naive()
        start = (now + timedelta(hours=600)).isoformat()
        end = (now + timedelta(hours=624)).isoformat()

        payload1 = _flash_sale_payload(
            name="Cat Sale RAID",
            applies_to="category",
            category="RAID",
            starts_at=start,
            ends_at=end,
        )
        resp1 = await admin_client.post("/marketing/flash-sales", json=payload1)
        assert resp1.status_code == 200

        payload2 = _flash_sale_payload(
            name="Cat Sale PVP",
            applies_to="category",
            category="PVP",
            starts_at=start,
            ends_at=end,
        )
        resp2 = await admin_client.post("/marketing/flash-sales", json=payload2)
        assert resp2.status_code == 200

    async def test_update_overlap_excludes_self(self, admin_client):
        """Updating a sale doesn't conflict with itself."""
        now = _utc_now_naive()
        payload = _flash_sale_payload(
            name="Self Update",
            applies_to="all",
            starts_at=(now + timedelta(hours=700)).isoformat(),
            ends_at=(now + timedelta(hours=724)).isoformat(),
        )
        create_resp = await admin_client.post("/marketing/flash-sales", json=payload)
        sale_id = create_resp.json()["flash_sale"]["id"]

        # Updating same sale should not trigger overlap
        update_resp = await admin_client.put(
            f"/marketing/flash-sales/{sale_id}",
            json={"name": "Self Update Renamed"},
        )
        assert update_resp.status_code == 200


# ---------------------------------------------------------------------------
# Expiration
# ---------------------------------------------------------------------------


class TestFlashSaleExpiration:
    """Expired sales excluded from active list."""

    async def test_expired_sale_not_in_active_list(self, admin_client, client):
        """Sale with past end_at is excluded from GET /marketing/flash-sales."""
        now = _utc_now_naive()
        payload = _flash_sale_payload(
            name="Expired Sale",
            starts_at=(now - timedelta(hours=48)).isoformat(),
            ends_at=(now - timedelta(hours=1)).isoformat(),
        )
        create_resp = await admin_client.post("/marketing/flash-sales", json=payload)
        sale_id = create_resp.json()["flash_sale"]["id"]

        # Should not appear in active list
        resp = await client.get("/marketing/flash-sales")
        assert resp.status_code == 200
        ids = [s["id"] for s in resp.json()["flash_sales"]]
        assert sale_id not in ids

        # But should appear in admin all list
        all_resp = await admin_client.get("/marketing/flash-sales/all")
        ids_all = [s["id"] for s in all_resp.json()["flash_sales"]]
        assert sale_id in ids_all


# ---------------------------------------------------------------------------
# For-service endpoint
# ---------------------------------------------------------------------------


class TestFlashSaleForService:
    """GET /marketing/flash-sales/for-service/{service_id}."""

    async def test_returns_active_sale_for_service(self, admin_client, client):
        """Returns has_sale=true with correct sale data for a matching service."""
        now = _utc_now_naive()
        svc = await _create_test_service(admin_client, name="ForService Svc")

        payload = _flash_sale_payload(
            name="ForService Sale",
            applies_to="services",
            service_ids=[svc["id"]],
            starts_at=(now - timedelta(hours=1)).isoformat(),
            ends_at=(now + timedelta(hours=23)).isoformat(),
        )
        create_resp = await admin_client.post("/marketing/flash-sales", json=payload)
        assert create_resp.status_code == 200

        resp = await client.get(f"/marketing/flash-sales/for-service/{svc['id']}")
        assert resp.status_code == 200
        body = resp.json()
        assert body["has_sale"] is True
        assert body["sale"]["name"] == "ForService Sale"

    async def test_returns_no_sale_for_unrelated_service(self, admin_client, client):
        """Returns has_sale=false for a service with no active sale."""
        svc = await _create_test_service(admin_client, name="NoSale Svc")

        resp = await client.get(f"/marketing/flash-sales/for-service/{svc['id']}")
        assert resp.status_code == 200
        body = resp.json()
        assert body["has_sale"] is False


# ---------------------------------------------------------------------------
# Authorization
# ---------------------------------------------------------------------------


class TestFlashSaleAuth:
    """Non-admin users get 403 on write endpoints."""

    async def test_customer_cannot_create(self, customer_client):
        """Customer gets 403 on POST /marketing/flash-sales."""
        payload = _flash_sale_payload(name="Unauthorized Sale")
        resp = await customer_client.post("/marketing/flash-sales", json=payload)
        assert resp.status_code == 403

    async def test_booster_cannot_create(self, booster_client):
        """Booster gets 403 on POST /marketing/flash-sales."""
        payload = _flash_sale_payload(name="Unauthorized Booster Sale")
        resp = await booster_client.post("/marketing/flash-sales", json=payload)
        assert resp.status_code == 403

    async def test_customer_cannot_get_all(self, customer_client):
        """Customer gets 403 on GET /marketing/flash-sales/all."""
        resp = await customer_client.get("/marketing/flash-sales/all")
        assert resp.status_code == 403

    async def test_unauthenticated_cannot_create(self, client):
        """Unauthenticated user gets 401 on POST /marketing/flash-sales."""
        payload = _flash_sale_payload(name="Unauth Sale")
        resp = await client.post("/marketing/flash-sales", json=payload)
        assert resp.status_code == 401


# ---------------------------------------------------------------------------
# Audit logging
# ---------------------------------------------------------------------------


class TestFlashSaleAudit:
    """Audit log entries for create, update, and delete."""

    async def test_create_logs_audit(self, admin_client, db_session):
        """Creating a flash sale logs FLASH_SALE_CREATED audit entry."""
        payload = _flash_sale_payload(name="Audit Create Sale")
        resp = await admin_client.post("/marketing/flash-sales", json=payload)
        assert resp.status_code == 200
        sale_id = resp.json()["flash_sale"]["id"]

        result = await db_session.execute(
            select(AuditLog).where(
                AuditLog.action == AuditAction.FLASH_SALE_CREATED,
                AuditLog.resource_id == sale_id,
            )
        )
        log = result.scalar_one_or_none()
        assert log is not None

    async def test_update_logs_audit(self, admin_client, db_session):
        """Updating a flash sale logs FLASH_SALE_UPDATED audit entry."""
        payload = _flash_sale_payload(name="Audit Update Sale")
        create_resp = await admin_client.post("/marketing/flash-sales", json=payload)
        sale_id = create_resp.json()["flash_sale"]["id"]

        await admin_client.put(
            f"/marketing/flash-sales/{sale_id}",
            json={"name": "Audit Update Sale Renamed"},
        )

        result = await db_session.execute(
            select(AuditLog).where(
                AuditLog.action == AuditAction.FLASH_SALE_UPDATED,
                AuditLog.resource_id == sale_id,
            )
        )
        log = result.scalar_one_or_none()
        assert log is not None

    async def test_delete_logs_audit(self, admin_client, db_session):
        """Deleting a flash sale logs FLASH_SALE_DELETED audit entry."""
        payload = _flash_sale_payload(name="Audit Delete Sale")
        create_resp = await admin_client.post("/marketing/flash-sales", json=payload)
        sale_id = create_resp.json()["flash_sale"]["id"]

        await admin_client.delete(f"/marketing/flash-sales/{sale_id}")

        result = await db_session.execute(
            select(AuditLog).where(
                AuditLog.action == AuditAction.FLASH_SALE_DELETED,
                AuditLog.resource_id == sale_id,
            )
        )
        log = result.scalar_one_or_none()
        assert log is not None


@pytest.mark.parametrize("method, path, body, says", [
    ("PUT", "/marketing/flash-sales/no-id", {"name": "Another"}, "Flash sale not found"), ("DELETE", "/marketing/flash-sales/no-id", None, "Flash sale not found"),
    ("GET", "/marketing/flash-sales/for-service/no-id", None, "Service not found"),
])
async def test_what_is_no_id_is_of_no_sale(method, path, body, says, admin_client):
    """An address that was written badly is as one of a sale that is gone, and not a fault of ours."""
    answer = await admin_client.request(method, path, json=body)

    assert (answer.status_code, answer.json()["detail"]) == (404, says)
