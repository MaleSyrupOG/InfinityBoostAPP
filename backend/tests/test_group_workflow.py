"""A group starts with a shared Discord/web roll, never an admin-picked winner."""
import pytest
from sqlalchemy import select
from app.models.service import Service
from app.models.transaction import Transaction, TransactionType
from app.models.user import User, UserRole
from tests.conftest import channel_id, make_token

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def test_roll_invites_start_and_four_receipts(
    customer_client, admin_client, bot_client, client, db_session, booster_user, booster2_user, test_service,
):
    players = [booster_user, booster2_user]
    for i in [3, 4]:
        player = User(discord_id=f"team_{i}", discord_username=f"TestGroup{i}", role=UserRole.BOOSTER,
                      roles=["customer", "booster"], is_available=True, is_guild_member=True)
        players.append(player)
        db_session.add(player)
    service = await db_session.get(Service, test_service.id)
    service.default_boosters_required = 4
    await db_session.commit()

    def auth(player):
        return {"Authorization": "Bearer " + make_token(player.discord_id)}

    async def post(c, path, body=None, expected=200, **kwargs):
        response = await c.post(path, json=body, **kwargs)
        assert response.status_code == expected, (path, response.status_code, response.json().get("detail"))
        return response.json()

    order = await post(customer_client, "/orders/", {
        "service_id": str(service.id), "character_name": "Groupdemo", "character_realm": "Silvermoon",
        "region": "eu", "faction": "alliance",
    })
    oid, num = order["id"], order["order_number"]
    path, botpath = "/orders/" + oid, "/bot/orders/" + num
    assert order["required_boosters"] == 4 and order["total_gold"] == 50000
    await post(admin_client, "/transactions", {
        "type": "payment", "order_id": oid, "gold_amount": 50000, "arrived_before": 0,
        "character_received": "Tester", "realm_received": "Silvermoon", "without_code": True,
    })
    opened = await post(bot_client, botpath + "/start-roll", {"roll_duration_minutes": 5})
    assert opened["booster_earnings"] == 8125
    await post(admin_client, path + "/roll", {"role": "tank"}, 403)
    rolls = []
    for i, player in enumerate(players):
        if i % 2:
            result = await post(client, path + "/roll", {"role": "tank"}, headers=auth(player))
            rolls.append(result["roll_value"])
        else:
            result = await post(bot_client, botpath + "/roll", {"discord_id": player.discord_id, "role": "healer"})
            rolls.append(result["your_roll"])
    await post(client, path + "/roll", {"role": "tank"}, 400, headers=auth(players[0]))
    result = await post(bot_client, botpath + "/end-roll")
    lead = players.pop(rolls.index(max(rolls)))
    assert result["winner"]["discord_id"] == lead.discord_id
    await post(bot_client, botpath + "/start-roll", {"roll_duration_minutes": 5}, 409)
    await post(admin_client, "/admin" + path + "/assembly/partial-approve", expected=409)
    team = path + "/team"
    await post(client, team + "/start", expected=409, headers=auth(lead))
    assert (await customer_client.get(team)).status_code == 403
    assert (await client.get(team, headers=auth(players[0]))).status_code == 403
    invite = {"booster_id": str(players[0].id), "role": "tank"}
    await post(client, team + "/invite", invite, 403, headers=auth(players[1]))
    first = await post(client, team + "/invite", invite, headers=auth(lead))
    lookup = "/orders/lookup/" + num
    view = (await customer_client.get(lookup)).json()
    assert view["filled_slots"] == 1 and "order_boosters" not in view and "my_payout" not in view
    await post(client, team + "/invite", invite, 409, headers=auth(lead))
    accept = team + "/" + first["id"] + "/accept"
    await post(client, accept, expected=403, headers=auth(players[1]))
    await post(client, team + "/" + first["id"] + "/decline", headers=auth(players[0]))
    retry = await post(client, team + "/invite", invite, headers=auth(lead))
    assert retry["id"] != first["id"]
    await post(bot_client, "/bot/assembly/accept/" + first["id"], expected=404)
    await post(bot_client, "/bot/assembly/accept/" + retry["id"])
    assert (await customer_client.get(lookup)).json()["filled_slots"] == 2
    accept = team + "/" + retry["id"] + "/accept"
    await post(client, accept, expected=409, headers=auth(players[0]))
    for player, role in zip(players[1:], ["healer", "rdps"]):
        result = await post(bot_client, botpath + "/invite", {
            "booster_discord_ids": [player.discord_id], "roles": {player.discord_id: role},
            "invited_by_discord_id": lead.discord_id,
        })
        invitation = result["invited"][0]["order_booster_id"]
        await post(client, team + "/" + invitation + "/accept", headers=auth(player))
    group = (await bot_client.get(botpath + "/group")).json()
    assert group["filled_slots"] == 4 and group["assembly_status"] == "ready"
    await post(client, team + "/" + retry["id"] + "/remove", headers=auth(lead))
    await post(client, team + "/start", expected=409, headers=auth(lead))
    last = await post(client, team + "/invite", invite, headers=auth(lead))
    await post(bot_client, "/bot/assembly/accept/" + last["id"])
    await post(client, team + "/start", expected=403, headers=auth(players[1]))
    for player in [lead, *players]:
        assert (await client.get("/orders/my-earnings", headers=auth(player))).json()["pending_earnings"] == 0
    await post(client, team + "/start", headers=auth(lead))
    assert (await admin_client.get(path)).json()["current_step"] == "waiting"
    await post(admin_client, path + "/complete")
    assert (await customer_client.get(lookup)).json()["filled_slots"] == 4
    overview = (await admin_client.get("/orders/")).json()["orders"]
    roster = next(o for o in overview if o["id"] == oid)["order_boosters"]
    assert len(roster) == 4 and all(b["status"] == "completed" for b in roster)
    players.insert(0, lead)
    for player in players:
        listing = (await client.get("/orders/", headers=auth(player), params={
            "booster_orders": "true", "status": "completed",
        })).json()
        assert any(o["id"] == oid and o["my_payout"] == 8125 for o in listing["orders"])
    for c, url in [(bot_client, botpath + "/group"), (admin_client, path + "/boosters")]:
        group = (await c.get(url)).json()
        assert group["filled_slots"] == 4 and group["assembly_status"] == "completed"

    for player in players:
        history = (await bot_client.get(f"/bot/boosters/{player.discord_id}/orders")).json()["orders"]
        assert any(o["order_number"] == num and o["booster_earnings"] == 8125 for o in history)
        info = (await bot_client.get(f"/bot/boosters/{player.discord_id}")).json()
        assert info["pending_earnings"] == 8125 and info["completed_orders"] == 1

    await post(bot_client, "/bot/transactions", {
        "order_number": num, "gold_amount": 32500, "type": "payout", "arrived_before": 0, "character_received": "Tester",
        "realm_received": "Silvermoon", "confirmed_by_discord_id": "900000000000100003",
    }, 409)
    bp = "/booster-payments"
    queue = (await admin_client.get(bp + "/queue")).json()["queue"]
    assert {q["booster_id"]: q["total_unpaid_gold"] for q in queue} == {str(m.id): 8125 for m in players}
    batch = await post(admin_client, bp + "/initiate-bulk", {"items": [
        {"booster_id": str(m.id), "amount": 8125, "order_ids": [oid]} for m in players
    ]})
    records = {r["booster_id"]: r for r in batch["results"]}
    codes = []
    for player in players:
        record = records[str(player.id)]
        await post(admin_client, bp + "/" + record["payment_id"] + "/mark-sent")
        codes.append({"payment_code": record["payment_code"]})
    await post(client, bp + "/confirm", codes[1], 403, headers=auth(lead))
    paid = set()
    for i in [1, 3, 0, 2]:
        if i in (0, 1):
            await post(client, bp + "/confirm", codes[i], headers=auth(players[i]))
            await post(client, bp + "/confirm", codes[i], 400, headers=auth(players[i]))
        else:
            params = {**codes[i], "discord_id": players[i].discord_id}
            receipt = await post(bot_client, bp + "/bot/confirm", params=params)
            assert receipt["success"] and receipt["all_confirmed"] == (len(paid) == 3)
            again = await post(bot_client, bp + "/bot/confirm", params=params)  # it is not paid twice: see txs below
            assert again["success"] and again["already_confirmed"]
        paid.add(i)
        for j, player in enumerate(players):
            earnings = (await client.get("/orders/my-earnings", headers=auth(player))).json()
            assert (earnings["confirmed_earnings"], earnings["pending_earnings"]) == (
                (8125, 0) if j in paid else (0, 8125)
            )
        ended = await post(bot_client, "/bot/tickets/ended", {"tickets": [{"channel_id": channel_id(), "order_number": num}]})
        assert len(ended["tickets"]) == (1 if len(paid) == 4 else 0)
    txs = (await db_session.scalars(select(Transaction).where(Transaction.type == TransactionType.PAYOUT))).all()
    assert len(txs) == 4 and sum(t.gold_amount for t in txs) == 32500
