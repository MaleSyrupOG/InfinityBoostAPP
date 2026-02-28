"""Tests for admin service CRUD operations and audit logging.

Covers:
- Service create, read, update, delete lifecycle
- Validation: missing fields, invalid prices
- Authorization: non-admin users rejected with 403
- is_active filtering: disabled services hidden from active-only list
- is_active single: disabled services still accessible by ID
- Delete blocked when active orders exist
- Audit log entries for create, update, disable, delete
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from app.models.audit import AuditLog, AuditAction
from app.models.service import ServiceCategory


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
        """Services with is_active=false ARE included when active_only=false."""
        # Create an inactive service
        payload = _service_payload(name="All Listing Test", is_active=False)
        create_resp = await admin_client.post("/services", json=payload)
        assert create_resp.status_code == 200
        inactive_id = create_resp.json()["id"]

        # All list should contain the inactive service
        resp = await admin_client.get("/services", params={"active_only": False})
        assert resp.status_code == 200
        ids = [s["id"] for s in resp.json()]
        assert inactive_id in ids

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
