"""What the backend says has the names and the figures of the web, whoever asks for it: a page, the bot or an e-mail.

Covers:
- The stages of an order have one text, the one of the web, whoever moves them
- What the platform keeps is one figure, for the panel and for the commands of the admins
- Everybody names a category as the web does, and the state and what is wrong with a payout as its messages do, and the end of a dispute too
- Gold is no category: nothing of that kind is sold, and no list has it
- The board of the orders in Discord counts all of them, also the ones that it does not list
- A team is a team and has a leader, in every refusal and in every notice
- What the platform sends is a payout, and the example of its code looks like a real one
- The invitation to the Discord server is one setting
"""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path

import pytest

import app
from app.models.advertiser_payment import AdvertiserPaymentStatus
from app.models.booster_payment import BoosterPayment, PaymentStatus
from app.models.customer_experience import STEP_INFO
from app.models.operations import DisputeResolution
from app.models.order import BoostStep, OrderStatus
from app.models.service import ServiceCategory
from app.utils.code_generation import generate_payment_code
from app.wording import CATEGORY_NAMES, DISPUTE_ENDS, PAYOUT_STATES, category_name
from tests.test_advertiser_rates import _order
from tests.test_booster_payments import _create_completed_order_with_booster
from tests.test_sales_everywhere import catalogue, clients  # noqa: F401  fixtures

pytestmark = pytest.mark.asyncio(loop_scope="session")

APP = Path(app.__file__).resolve().parent
REPOSITORY = Path(__file__).resolve().parents[2]  # in the container it is `/`, with the files that checks.yaml puts there


def test_the_stages_have_the_words_of_the_web():
    """There were three lists, and the customer read another explanation when the booster moved the order from Discord."""
    web = re.findall(
        r"value: '(\w+)', label: '([^']+)', icon: '[^']+', description: '([^']+)'",
        (REPOSITORY / "frontend" / "src" / "utils" / "boostSteps.ts").read_text(encoding="utf-8"),
    )

    assert STEP_INFO == {
        step: {"name": name, "description": text, "order": order} for order, (step, name, text) in enumerate(web, 1)
    }
    assert STEP_INFO.keys() == {step.value for step in BoostStep}
    lists = [path.name for path in APP.rglob("*.py") if '"Waiting to Start"' in path.read_text(encoding="utf-8")]
    assert lists == ["customer_experience.py"]


def _texts(path: Path) -> list[str]:
    """What people can read of a file: neither its comments and docstrings, nor what goes to the log."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    hidden = set()
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if isinstance(body, list) and body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
            hidden.add(body[0].value)
        if isinstance(node, ast.Call) and getattr(getattr(node.func, "value", None), "id", None) in ("logger", "audit_logger"):
            hidden |= set(ast.walk(node))
    return [
        node.value for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and node not in hidden
    ]


@pytest.mark.parametrize("instead_of", [
    r"\b[Gg]roups?\b(?! Finder)|\blead booster\b|\bLEAD\b|\bassembly\b|\bnot assembling\b", r"discord\.gg/",
    r"(Booster|Advertiser) Pays\b|write it in Payments\b|\bflagged for\b",
    r"\b[Oo]rder #|\bthe administrator\b|\bby (an )?administrator\b|\b[Cc]ontact (?:an admin|support)\b|\bthe staff\b", r"\bSLA\b", r"Paste the Code of the Addon",
    r"\bhears? it\b", r"\b[Aa]dmins? of the payments\b",
], ids=["Team and Leader", "the invitation of the settings", "the pages of the payouts", "an order by its number, and an admin who helps",
        "late, and time limits", "the button of the addon", "who is told", "an admin with Manage Payments"])
def test_every_text_has_the_same_names(instead_of):
    found = [
        (path.name, text) for path in sorted(APP.rglob("*.py")) if path.name != "config.py" for text in _texts(path)
        if re.search(instead_of, text) and (re.search(r"\s", text) or text != text.lower())
    ]

    assert found == []


def test_a_payment_is_what_a_customer_sends_and_a_payout_what_the_platform_sends():
    """A booster read "Payment not found" of what everything else calls their payout."""
    of_payouts = [APP / "routers" / "booster_payments.py", APP / "routers" / "advertiser_payments.py", APP / "services" / "booster_payouts.py"]
    found = [
        (path.name, text) for path in of_payouts for text in _texts(path)
        if re.search(r"\bpayments?\b", text, re.I) and re.search(r"\s", text) and not text.endswith(" Payments")  # the title of their routes
    ]

    assert found == []


def test_nobody_gives_an_order_another_name():
    """Order.sold_as always has one. Each route put its own in place of a missing one: "[Custom]", "[Unknown]", "[Deleted Service]"."""
    found = [
        (path.name, line.strip()) for path in sorted(APP.rglob("*.py")) for line in path.read_text(encoding="utf-8").splitlines()
        if re.search(r"""(sold_as|_name_of)\(.*\)\)? or ["']|["']\[(Custom Order|Custom|Unknown|Unknown Service)\]["']""", line)
    ]

    assert found == []


def test_the_example_of_a_payout_code_is_a_real_one():
    """The ones of the forms had six characters, and the real ones have eight."""
    web = (REPOSITORY / "frontend" / "src" / "utils" / "payouts.ts").read_text(encoding="utf-8")
    code = generate_payment_code()

    example = re.search(r"PAY-\w+", web)[0]

    assert len(example) == len(code)
    assert set(example.removeprefix("PAY-")) <= set("ABCDEFGHJKMNPQRSTUVWXYZ23456789") >= set(code.removeprefix("PAY-"))


async def test_the_admins_read_the_same_earnings_in_discord_as_in_the_panel(bot_client, admin_client, db_session, customer_user):
    """Discord only had the whole price of the orders, and called it what was earned."""
    db_session.add(_order(customer_user, None, status=OrderStatus.COMPLETED, total_gold=100_000, gold_paid=100_000))
    await db_session.commit()

    in_discord = (await bot_client.get("/bot/stats/orders")).json()
    on_the_web = (await admin_client.get("/admin/stats")).json()

    assert in_discord["platform_earnings"] == on_the_web["total_gold_earned"] < in_discord["completed_gold"]


@pytest.mark.parametrize("asked", [{}, {"customer_discord_id": "222"}], ids=["everybody's", "one customer's"])
async def test_the_board_of_discord_counts_the_orders_that_it_does_not_list(asked, bot_client, db_session, customer_user, booster_user):
    """It counted the ones of the list, so the count ended where the list did."""
    if asked:
        asked = {"customer_discord_id": customer_user.discord_id}
    db_session.add_all([
        *(_order(customer_user, None, status=OrderStatus.PENDING) for _ in range(3)),
        _order(customer_user, None, status=OrderStatus.CONFIRMED), _order(booster_user, None, status=OrderStatus.PENDING),
    ])
    await db_session.commit()

    listed = (await bot_client.get("/bot/orders", params={"status": "pending", "limit": 2, "offset": 1, **asked})).json()

    assert (len(listed["orders"]), listed["total"]) == (2, 3 if asked else 4)


async def test_discord_calls_a_payout_that_changed_a_payout(
    bot_client, db_session, customer_user, booster_user, admin_user, test_service,
):
    """The booster reads in Discord what the API says, and "payment" there is what a customer sends."""
    order, _ = await _create_completed_order_with_booster(db_session, customer_user.id, booster_user.id, test_service.id)
    payout = BoosterPayment(
        booster_id=booster_user.id, admin_id=admin_user.id, amount=1, order_ids=json.dumps([str(order.id)]),
        payment_code="PAY-CHANGED", status=PaymentStatus.AWAITING_CONFIRMATION,
    )
    db_session.add(payout)
    await db_session.commit()

    refused = await bot_client.post("/booster-payments/bot/confirm", params={
        "discord_id": booster_user.discord_id, "payment_code": payout.payment_code,
    })

    assert (refused.status_code, refused.json()["detail"]) == (
        409, "This payout no longer matches what is owed for its orders. An admin has to check it",
    )


def test_a_category_has_the_name_of_the_web():
    web = (REPOSITORY / "frontend" / "src" / "services" / "api" / "services.ts").read_text(encoding="utf-8")
    table = re.search(r"^export const CATEGORY_DISPLAY.*?^\}", web, re.S | re.M)[0]

    assert CATEGORY_NAMES == dict(re.findall(r"^  (\w+): '([^']+)',$", table, re.M)) and len(CATEGORY_NAMES) == 5
    assert category_name(ServiceCategory.GIFT_CARD) == "Gift Card"  # it is not sold any more, and old orders have it


def test_the_state_of_a_payout_has_the_name_of_discord_and_of_the_web():
    """A refusal said "Payout is already awaiting_confirmation". bot/tests/test_looks.py compares the ones of Discord with the web."""
    of_the_bot = re.search(r"^PAYOUT = (\{.*?^\})", (REPOSITORY / "bot" / "looks.py").read_text(encoding="utf-8"), re.S | re.M)[1]

    assert PAYOUT_STATES == ast.literal_eval(of_the_bot)
    assert PAYOUT_STATES.keys() == {status.value for status in PaymentStatus} == {status.value for status in AdvertiserPaymentStatus}


def test_the_end_of_a_dispute_has_the_name_of_discord_and_of_the_web():
    """The bell said "No Action", and the page and Discord "No Action Needed". bot/tests/test_looks.py compares the ones of Discord with the web."""
    of_the_bot = re.search(r"^DISPUTE_END = \{$(.*?)^\}", (REPOSITORY / "bot" / "looks.py").read_text(encoding="utf-8"), re.S | re.M)[1]

    assert DISPUTE_ENDS == dict(re.findall(r'^    "(\w+)": \("([^"]+)", ', of_the_bot, re.M))
    assert DISPUTE_ENDS.keys() == {end.value for end in DisputeResolution}


async def test_discord_names_a_category_as_the_web(clients, catalogue):  # noqa: F811
    services = [await catalogue(category=category) for category in (ServiceCategory.MYTHIC_PLUS, ServiceCategory.PVP, ServiceCategory.RAID)]

    listed = {row["id"]: row for row in (await clients.bot.get("/bot/services")).json()}
    names = {row["slug"]: row["name"] for row in (await clients.customer.get("/services/categories")).json()}

    assert [listed[str(service.id)]["category_name"] for service in services] == [
        names[service.category.value] for service in services
    ] == ["Mythic+", "PvP", "Raids"]
