"""End-to-end check of the demo service. Leaves one cancelled synthetic order."""
import json
import os
import time

import httpx
from websockets.exceptions import ConnectionClosedError, InvalidStatus
from websockets.sync.client import connect

if os.environ.get("FRONTEND_URL") != "http://127.0.0.1:13000" or os.environ.get("DISCORD_BOT_TOKEN"):
    raise RuntimeError("Run inside the offline environment only")


def received():
    response = httpx.get(
        "http://bot:8080/local/events",
        headers={"X-Bot-Key": os.environ["BOT_API_KEY"]}, timeout=5,
    ).raise_for_status().json()
    assert len(response["extensions"]) >= 15, "Bot modules missing"
    return response["events"].get("/webhook/order-created", 0)


with httpx.Client(base_url="http://backend:8000", timeout=12) as api:
    assert api.post("/local/session/admin").status_code == 403
    browser = {"Origin": os.environ["FRONTEND_URL"], "X-Local-Demo": "1"}
    session = api.post("/local/session/customer", headers=browser).raise_for_status().json()
    token = api.post("/auth/refresh", json={
        "refresh_token": session["refresh_token"],
    }).raise_for_status().json()
    api.headers["Authorization"] = "Bearer " + token["access_token"]
    assert api.get("/auth/me").raise_for_status().json()["role"] == "customer"
    with connect("ws://backend:8000/ws/orders", open_timeout=5) as ws:
        ws.send(json.dumps({"type": "auth", "token": token["access_token"]}))
        assert json.loads(ws.recv(timeout=8)) == {"type": "connected"}
        service = next(item for item in api.get("/services").raise_for_status().json()
                       if item["id"] == "11111111-2222-4333-8444-000000000001")
        # A raid is only sold in its runs, and the catalogue says what its cheapest seat costs. A demo from before has none
        for raid in [item for item in api.get("/services").raise_for_status().json() if item["raid_max_players"]][:1]:
            prices = [row["price_eu"] for row in raid["raid_prices"] if row["kind"] == "seat" and row["is_active"]]
            assert raid["price_eu"] == min(filter(None, prices), default=0)
            refused = api.post("/orders/", json={
                "service_id": raid["id"], "character_name": "Localcheck", "character_realm": "Silvermoon", "region": "eu",
                "faction": "alliance",
            })
            assert refused.status_code == 400 and f"/raids?raid={raid['id']}" in refused.json()["detail"], refused.text
        assert len(api.get("/config/classes").raise_for_status().json()) == 13
        before = received()
        # The catalog price is not enough: a sale may cover this service.
        price = api.post("/services/" + service["id"] + "/price", json={"region": "eu"}).raise_for_status().json()
        order = api.post("/orders/", json={
            "service_id": service["id"], "character_name": "Localcheck",
            "character_realm": "Silvermoon", "region": "eu", "faction": "alliance",
        }).raise_for_status().json()
        path = "/orders/" + order["id"]
        try:
            assert order["total_gold"] == price["total_gold"]
            lookup = api.get("/orders/lookup/" + order["order_number"]).raise_for_status().json()
            assert lookup["verification_code"] and lookup["verification_code"] == order["verification_code"]
            for _ in range(20):
                if received() > before:
                    break
                time.sleep(0.25)
            else:
                raise RuntimeError("Bot did not receive order-created")
            payment = api.post(path + "/submit-payment").raise_for_status().json()
            assert payment["payment_submitted_at"]
        finally:
            api.post(path + "/cancel").raise_for_status()
        deadline = time.monotonic() + 8
        while True:
            event = json.loads(ws.recv(timeout=max(0, deadline - time.monotonic())))
            details = event.get("data") or {}
            if (event.get("type") == "order_update" and details.get("id") == order["id"]
                    and details.get("status") == "cancelled"):
                break
        print("OK · WebSocket de pedidos")
    # Every page of the demo has the address of the gateway, and five profiles with three tabs each fit. One too many never opens, whatever
    # address it says that it has. The first four are of one person, for three tabs and the companion. It is not Local Customer, whose companion
    # is already there
    person = api.post("/local/session/booster4", headers=browser).raise_for_status().json()["access_token"]
    pages = []
    try:
        while len(pages) < 100:
            forwarded = {"X-Forwarded-For": f"192.0.2.{len(pages)}, 198.51.100.250"}
            pages.append(connect("ws://backend:8000/ws/orders", open_timeout=5, additional_headers=forwarded))
            if len(pages) <= 4:
                pages[-1].send(json.dumps({"type": "auth", "token": person}))
                assert json.loads(pages[-1].recv(timeout=8)) == {"type": "connected"}
    except InvalidStatus as refused:
        assert refused.response.status_code == 403
    finally:
        for page in pages:
            page.close()
    assert 15 <= len(pages) < 100, len(pages)
    print("OK · Páginas abiertas a la vez")
    # What is too large is refused while it comes, by the server that runs the API: whole, in parts, and in a live connection
    for body in (b" " * 1_000_000, (b" " * 65_536 for _ in range(32))):
        assert api.post("/auth/refresh", content=body, headers={"Content-Type": "application/json"}).status_code == 413
    with connect("ws://backend:8000/ws/orders", open_timeout=5) as page:
        page.send("x" * 100_000)
        try:
            raise AssertionError(page.recv(timeout=8))
        except ConnectionClosedError as closed:
            assert closed.rcvd.code == 1009, closed
    print("OK · Tamaño de las peticiones")
    assert api.get(path).raise_for_status().json()["status"] == "cancelled"
    print("OK · Sesión, Redis, catálogo, pedido, verificación, bot, aviso de pago y cancelación")
