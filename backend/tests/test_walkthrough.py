"""Tests for admin walkthrough self-service endpoints (Story 9.7)."""

import pytest


@pytest.mark.asyncio(loop_scope="session")
async def test_mark_walkthrough_seen(admin_client):
    """PATCH /admin/me/walkthrough sets has_seen_walkthrough to True."""
    resp = await admin_client.patch("/admin/me/walkthrough")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["has_seen_walkthrough"] is True


@pytest.mark.asyncio(loop_scope="session")
async def test_reset_walkthrough(admin_client):
    """POST /admin/me/walkthrough/reset resets flag to False."""
    # Ensure it's marked first
    await admin_client.patch("/admin/me/walkthrough")

    resp = await admin_client.post("/admin/me/walkthrough/reset")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["has_seen_walkthrough"] is False


@pytest.mark.asyncio(loop_scope="session")
async def test_auth_me_includes_walkthrough_field(admin_client):
    """/auth/me response includes has_seen_walkthrough field."""
    resp = await admin_client.get("/auth/me")
    assert resp.status_code == 200
    data = resp.json()
    assert "has_seen_walkthrough" in data
    assert isinstance(data["has_seen_walkthrough"], bool)


@pytest.mark.asyncio(loop_scope="session")
async def test_non_admin_cannot_access_walkthrough(customer_client):
    """Non-admin users get 403 on walkthrough endpoints."""
    resp = await customer_client.patch("/admin/me/walkthrough")
    assert resp.status_code == 403

    resp = await customer_client.post("/admin/me/walkthrough/reset")
    assert resp.status_code == 403


@pytest.mark.asyncio(loop_scope="session")
async def test_booster_cannot_access_walkthrough(booster_client):
    """Boosters get 403 on walkthrough endpoints."""
    resp = await booster_client.patch("/admin/me/walkthrough")
    assert resp.status_code == 403
