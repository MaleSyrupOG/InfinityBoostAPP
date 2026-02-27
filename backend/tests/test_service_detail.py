"""Tests for GET /services/{id} endpoint (Story 1.2).

Covers:
- Full service response with options and game
- 404 for non-existent service ID
- Inactive services still returned (no active_only filter on detail)
- No auth required (public endpoint)
- Response includes estimated_minutes field
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from app.models.service import Service, ServiceCategory, ServiceOption, OptionType


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ---------------------------------------------------------------------------
# GET /services/{id} — success cases
# ---------------------------------------------------------------------------


async def test_get_service_returns_full_response(client, test_service):
    """GET /services/{id} should return the complete service with all fields."""
    resp = await client.get(f"/services/{test_service.id}")
    assert resp.status_code == 200

    data = resp.json()
    assert data["id"] == str(test_service.id)
    assert data["name"] == test_service.name
    assert data["category"] == "MYTHIC_PLUS"
    assert data["description"] == test_service.description
    assert data["price_eu"] == test_service.price_eu
    assert data["price_us"] == test_service.price_us
    assert data["is_active"] is True
    assert "options" in data
    assert isinstance(data["options"], list)
    assert "created_at" in data


async def test_get_service_includes_estimated_minutes(client, test_service):
    """GET /services/{id} should return estimated_minutes when set."""
    resp = await client.get(f"/services/{test_service.id}")
    assert resp.status_code == 200

    data = resp.json()
    assert "estimated_minutes" in data
    assert data["estimated_minutes"] == 30


async def test_get_service_no_auth_required(client, test_service):
    """GET /services/{id} is a public endpoint — no auth headers needed."""
    resp = await client.get(f"/services/{test_service.id}")
    assert resp.status_code == 200


# ---------------------------------------------------------------------------
# GET /services/{id} — not found
# ---------------------------------------------------------------------------


async def test_get_service_nonexistent_returns_404(client):
    """GET /services/{id} with a non-existent UUID should return 404."""
    fake_id = uuid.uuid4()
    resp = await client.get(f"/services/{fake_id}")
    assert resp.status_code == 404

    data = resp.json()
    assert data["detail"] == "Service not found"


async def test_get_service_invalid_uuid_returns_422(client):
    """GET /services/{id} with an invalid UUID format should return 422."""
    resp = await client.get("/services/not-a-uuid")
    assert resp.status_code == 422


# ---------------------------------------------------------------------------
# GET /services/{id} — inactive service
# ---------------------------------------------------------------------------


async def test_get_service_with_options_returns_options(client, db_session):
    """GET /services/{id} should return service options with correct fields."""
    now = _utc_now_naive()
    service_id = uuid.uuid4()
    service_with_opts = Service(
        id=service_id,
        name=f"Options Test {uuid.uuid4().hex[:8]}",
        category=ServiceCategory.MYTHIC_PLUS,
        description="Service with options for review test",
        price_eu=100000,
        price_us=90000,
        is_active=True,
        sort_order=600,
        created_at=now,
    )
    select_option = ServiceOption(
        id=uuid.uuid4(),
        service_id=service_id,
        name="Key Level",
        option_type=OptionType.SELECT,
        choices={"items": [
            {"value": "10", "label": "+10", "price_modifier": 0},
            {"value": "15", "label": "+15", "price_modifier": 5000},
        ]},
        is_required=True,
        sort_order=0,
    )
    number_option = ServiceOption(
        id=uuid.uuid4(),
        service_id=service_id,
        name="Number of Runs",
        option_type=OptionType.NUMBER,
        min_value=1,
        max_value=10,
        price_per_unit=20000,
        is_required=False,
        sort_order=1,
    )
    db_session.add_all([service_with_opts, select_option, number_option])
    await db_session.commit()

    resp = await client.get(f"/services/{service_id}")
    assert resp.status_code == 200

    data = resp.json()
    assert data["id"] == str(service_id)
    assert len(data["options"]) == 2

    options_by_name = {o["name"]: o for o in data["options"]}

    # Verify SELECT option
    key_opt = options_by_name["Key Level"]
    assert key_opt["option_type"] == "select"
    assert key_opt["is_required"] is True
    assert key_opt["choices"] is not None
    assert key_opt["choices"]["items"][0]["value"] == "10"
    assert key_opt["choices"]["items"][1]["price_modifier"] == 5000

    # Verify NUMBER option
    runs_opt = options_by_name["Number of Runs"]
    assert runs_opt["option_type"] == "number"
    assert runs_opt["min_value"] == 1
    assert runs_opt["max_value"] == 10
    assert runs_opt["price_per_unit"] == 20000
    assert runs_opt["is_required"] is False


async def test_get_inactive_service_returns_200(client, db_session):
    """GET /services/{id} should return inactive services (no active_only filter)."""
    now = _utc_now_naive()
    inactive_service = Service(
        id=uuid.uuid4(),
        name=f"Inactive Detail Test {uuid.uuid4().hex[:8]}",
        category=ServiceCategory.PVP,
        description="This service is disabled by admin",
        price_eu=25000,
        price_us=22000,
        is_active=False,
        sort_order=500,
        created_at=now,
    )
    db_session.add(inactive_service)
    await db_session.commit()

    resp = await client.get(f"/services/{inactive_service.id}")
    assert resp.status_code == 200

    data = resp.json()
    assert data["id"] == str(inactive_service.id)
    assert data["is_active"] is False
    assert data["name"] == inactive_service.name
