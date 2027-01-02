"""Every route can be reached: one that hides behind another is code that nobody runs."""

from fastapi.routing import APIRoute
from starlette.routing import Match

from app.main import app

ROUTES = [route for route in app.routes if isinstance(route, APIRoute)]


def test_no_route_hides_behind_another():
    """/orders/{id} takes /orders/queue too if it is registered first."""
    hidden = []
    for route in ROUTES:
        if "{" in route.path:
            continue
        for method in route.methods:
            asked = {"type": "http", "path": route.path, "root_path": "", "method": method}
            first = next(other for other in ROUTES if other.matches(asked)[0] == Match.FULL)
            if first.endpoint is not route.endpoint:
                hidden.append(f"{method} {route.path} is answered by {first.path}")
    assert hidden == []


def test_a_team_is_started_in_the_same_way_by_everybody():
    """The web and Discord share one function. An older route started it without the ticket and without telling anybody."""
    assert {route.path for route in ROUTES if route.path.endswith(("/start", "/assembly/approve"))} == {
        "/orders/{order_id}/team/start", "/bot/orders/{order_number}/start",
        "/booster/raids/{number}/start", "/bot/raids/{number}/start",  # and a run of a raid is one more (raid_night.start_run)
    }


def test_what_nobody_called_is_gone():
    """Only the web had a way to ask for these, and no page of it did."""
    gone = {
        "GET /games/{game_id}", "GET /analytics/summary", "POST /admin/me/walkthrough/reset", "DELETE /push/unsubscribe",
        "POST /orders/{order_id}/start-roll", "GET /orders/{order_id}/boosters", "POST /operations/disputes/{dispute_id}/messages",
        "GET /operations/sla/check/{order_id}", "POST /admin/orders/{order_id}/pay-all", "GET /admin/orders/{order_id}/boosters",
        "PATCH /admin/order-boosters/{order_booster_id}/payment-status", "POST /admin/tiers/evaluate/{user_id}", "GET /admin/tiers/history",
        "POST /admin/loyalty-tiers/evaluate/{user_id}", "GET /transactions/{transaction_id}", "POST /services/{service_id}/options",
    }
    there = {f"{method} {route.path}" for route in ROUTES for method in route.methods}

    assert there & gone == set()
    assert [path for path in there if "/capacity/" in path or "/marketing/events" in path] == []
