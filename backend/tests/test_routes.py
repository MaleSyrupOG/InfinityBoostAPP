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
