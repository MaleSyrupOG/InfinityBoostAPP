"""Which booster the app recommends for an order: who wins, why, and with how many points of each thing.

Covers:
- The points of the four things add up to 100, and the ones of a booster add up to their score
- Examples of two boosters for one order, with who goes first and what decided it
- Whoever has no history is between the best and the worst of the ones who have it, in each thing
- What an order asks for: its service, the services of its pack, or nothing that anybody can say of a Custom Order
- Assign Booster and the page of Operations & SLA have the same list, from the same function
- Whoever is full or under the minimum rating is at the end, and is never the first choice
- What somebody says that they boost when they apply is in their profile once they are a booster, from the web and from Discord,
  and the migration writes it down for the ones who were approved before
"""

from __future__ import annotations

import ast
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import select, text

from app.models.booster_application import BoosterApplication, BoosterApplicationStatus
from app.models.marketing import Bundle, BundleItem
from app.models.order import BoosterRole, OrderBooster, OrderBoosterStatus, OrderStatus
from app.models.service import Service, ServiceCategory
from app.models.user import BOOSTER_SPECIALTIES, User, UserRole
from app.services.booster_ranking import FACTORS, MAX_ORDERS, MIN_RATING, UNKNOWN, points, what_is_known
from tests.test_friend_reward import account, bought, web  # noqa: F401  fixtures

pytestmark = pytest.mark.asyncio(loop_scope="session")

KEYS, RAIDS = {"mythic_plus"}, {"raid"}


def _score(wanted=KEYS, *, specialties=(), rating=None, orders=0, minutes=None) -> float:
    return sum(points(what_is_known(wanted, set(specialties), rating, orders, minutes)).values())


# ------------------------------------------------------------------------------------------ the numbers


async def test_the_points_add_up_to_100_and_the_best_has_them_all():
    assert sum(factor.points for factor in FACTORS.values()) == 100
    assert list(FACTORS) == ["specialty", "rating", "workload", "response"]
    assert _score(specialties=KEYS, rating=5.0, orders=0, minutes=1) == 100
    assert _score(specialties=RAIDS, rating=MIN_RATING, orders=MAX_ORDERS, minutes=600) == 0


# Two boosters for a Mythic+ order. The first one goes first, for the reason that the test is called.
WINS = {
    "who does this kind of order, over who has better reviews of another": (
        {"specialties": KEYS, "rating": 4.6, "minutes": 20}, {"specialties": RAIDS, "rating": 5.0, "minutes": 5}),
    "the better reviews, if both do it": (
        {"specialties": KEYS, "rating": 4.9}, {"specialties": KEYS, "rating": 4.3}),
    "the one who is free, if the rest is the same": (
        {"specialties": KEYS, "rating": 4.8, "orders": 0}, {"specialties": KEYS, "rating": 4.8, "orders": 1}),
    "the one who answers before, if the rest is the same": (
        {"specialties": KEYS, "rating": 4.8, "minutes": 6}, {"specialties": KEYS, "rating": 4.8, "minutes": 45}),
    "good reviews and no orders, over who does it and is nearly full with bad ones": (
        {"specialties": RAIDS, "rating": 5.0, "orders": 0, "minutes": 5}, {"specialties": KEYS, "rating": 4.1, "orders": 4, "minutes": 50}),
    "who starts, over who has shown that they are slow and just enough": (
        {"specialties": KEYS}, {"specialties": KEYS, "rating": 4.1, "minutes": 55}),
    "who has shown that they are good, over who starts": (
        {"specialties": KEYS, "rating": 4.8, "minutes": 10}, {"specialties": KEYS}),
    "who said that they do it, over who said nothing": ({"specialties": KEYS}, {}),
    "who said nothing, over who said that they do other things": ({}, {"specialties": RAIDS}),
}


@pytest.mark.parametrize("first, second", WINS.values(), ids=WINS)
async def test_who_goes_first(first, second):
    assert _score(**first) > _score(**second)


@pytest.mark.parametrize("missing, best, worst", [
    ("specialty", {"specialties": KEYS}, {"specialties": RAIDS}),
    ("rating", {"rating": 5.0}, {"rating": MIN_RATING}),
    ("response", {"minutes": 5}, {"minutes": 60}),
])
async def test_what_is_not_known_is_the_middle_of_what_can_be_known(missing, best, worst):
    """Not the worst: without orders nobody has reviews. Nor the best: it would be better to have none."""
    known = what_is_known(KEYS, set(), None, 0, None)

    assert known[missing] is None and points(known)[missing] == FACTORS[missing].points * UNKNOWN
    assert _score(**best) - _score() == _score() - _score(**worst) > 0


async def test_a_booster_who_is_recommended_is_never_under_who_has_no_reviews_for_a_good_one():
    """On a scale from one star, somebody with 4.0 would beat whoever starts, and 4.0 is the least that is recommended."""
    assert points(what_is_known(KEYS, set(), 4.0, 0, None))["rating"] == 0
    assert points(what_is_known(KEYS, set(), 2.0, 0, None))["rating"] == 0  # and not less than nothing
    assert points(what_is_known(KEYS, set(), 4.5, 0, None)) == points(what_is_known(KEYS, set(), None, 0, None))


async def test_an_order_that_nobody_can_say_that_they_do_gives_the_same_to_all():
    """A Custom Order has no kind. Who said nothing cannot win for it over who said what they do."""
    assert _score(set(), specialties=KEYS) == _score(set(), specialties=RAIDS) == _score(set())


async def test_a_pack_gives_the_part_of_it_that_they_do():
    both = KEYS | RAIDS
    assert [points(what_is_known(both, one, None, 0, None))["specialty"] for one in (both, KEYS, {"pvp"})] == [35, 17.5, 0]


# --------------------------------------------------------------------------------------------- the lists


@pytest.fixture
def booster(account):  # noqa: F811
    async def add(name: str, **values) -> User:
        return await account(name, **{
            "role": UserRole.BOOSTER, "roles": ["customer", "booster"], "is_available": True, **values,
        })
    return add


@pytest.fixture
def order(bought, customer_user):  # noqa: F811
    async def add(**values):
        return await bought(customer_user, **{"status": OrderStatus.CONFIRMED, "booster_id": None, "started_at": None, **values})
    return add


async def _answered(db_session, order, who: User, minutes: int) -> None:
    """An invitation that they accepted after some minutes, in an order that ended."""
    asked = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=3)
    order.status = OrderStatus.COMPLETED
    db_session.add(OrderBooster(
        order_id=order.id, booster_id=who.id, role=BoosterRole.LEAD, status=OrderBoosterStatus.COMPLETED,
        invited_at=asked, accepted_at=asked + timedelta(minutes=minutes),
    ))
    await db_session.commit()


def _of(answer, *names: str) -> list[dict]:
    assert answer.status_code == 200, answer.text
    return [one for one in answer.json()["recommendations"] if one["booster_name"] in names]


async def test_the_list_says_who_is_first_and_what_each_point_is_for(booster, order, admin_client, db_session):
    names = ("Ana", "Zoë", "Leo", "Nil")
    ana = await booster("Ana", booster_specialties="mythic_plus,pvp", average_rating=4.8)
    await booster("Zoë", booster_specialties="raid", average_rating=5.0)
    leo = await booster("Leo", booster_specialties="mythic_plus", average_rating=4.8)
    await booster("Nil")
    await _answered(db_session, await order(), ana, 16)
    await _answered(db_session, await order(), leo, 60)

    answer = await admin_client.get(f"/operations/booster-recommendations/{(await order()).id}?limit=20")

    listed = _of(answer, *names)
    assert [(one["booster_name"], one["points"], one["unknown"]) for one in listed] == [
        ("Ana", {"specialty": 35, "rating": 24, "workload": 20, "response": 12}, []),
        ("Leo", {"specialty": 35, "rating": 24, "workload": 20, "response": 0}, []),
        ("Nil", {"specialty": 17.5, "rating": 15, "workload": 20, "response": 7.5}, ["specialty", "rating", "response"]),
        ("Zoë", {"specialty": 0, "rating": 30, "workload": 20, "response": 7.5}, ["response"]),
    ]
    for one in listed:
        assert one["score"] == round(sum(one["points"].values()), 1)
    assert [one["has_specialty"] for one in listed] == [True, True, False, False]


async def test_the_time_to_answer_is_the_one_of_booster_performance(booster, order, admin_client, db_session):
    ana = await booster("Ana")
    await _answered(db_session, await order(), ana, 38)

    measured = (await admin_client.get("/analytics/booster-performance")).json()
    mine, = [one for one in measured if one["id"] == str(ana.id)]
    listed, = _of(await admin_client.get(f"/operations/booster-recommendations/{(await order()).id}?limit=20"), "Ana")

    assert mine["avg_response_minutes"] == 38
    assert listed["points"]["response"] == round(15 * (60 - 38) / 55, 1)


async def test_whoever_is_full_or_under_the_minimum_is_at_the_end(booster, order, admin_client):
    """They have more points than the ones who can be recommended, and are never the first choice."""
    full = await booster("Full", booster_specialties="mythic_plus", average_rating=5.0)
    await booster("Under", booster_specialties="mythic_plus", average_rating=3.9)
    await booster("Free", booster_specialties="raid", average_rating=4.0)
    for _ in range(MAX_ORDERS):
        await order(booster_id=full.id)

    answer = await admin_client.get(f"/operations/booster-recommendations/{(await order()).id}?limit=20")
    listed = _of(answer, "Full", "Under", "Free")

    assert [(one["booster_name"], one["is_eligible"]) for one in listed] == [("Free", True), ("Full", False), ("Under", False)]
    assert listed[1]["score"] > listed[0]["score"]
    assert (listed[1]["at_capacity"], listed[2]["below_min_rating"]) == (True, True)
    everybody = answer.json()
    assert [one["flags"]["top_choice"] for one in everybody["recommendations"]] == [True] + [False] * (len(everybody["recommendations"]) - 1)
    assert everybody["total_available"] == len([one for one in everybody["recommendations"] if one["is_eligible"]])


async def test_two_with_the_same_points_are_in_the_order_of_their_names(booster, order, admin_client):
    """Any order would be right, but it has to be always the same one."""
    for name in ("Zed", "Mia", "Ana"):
        await booster(name, booster_specialties="mythic_plus")

    listed = _of(await admin_client.get(f"/operations/booster-recommendations/{(await order()).id}?limit=20"), "Zed", "Mia", "Ana")

    assert [one["booster_name"] for one in listed] == ["Ana", "Mia", "Zed"]
    assert len({one["score"] for one in listed}) == 1


async def test_who_is_away_is_not_in_the_list(booster, order, admin_client):
    await booster("Here")
    await booster("Away", is_available=False)
    await booster("Suspended", is_banned=True)

    for path in (f"/operations/booster-recommendations/{(await order()).id}", "/operations/booster-recommendations"):
        listed = _of(await admin_client.get(path, params={"limit": 20}), "Here", "Away", "Suspended")
        assert [one["booster_name"] for one in listed] == ["Here"]


async def test_the_page_explains_it_with_the_same_numbers_and_the_same_list(booster, order, admin_client):
    names = ("Ana", "Zoë", "Nil")
    await booster("Ana", booster_specialties="mythic_plus", average_rating=4.7)
    await booster("Zoë", booster_specialties="pvp", average_rating=4.9)
    await booster("Nil")

    of_the_order = await admin_client.get(f"/operations/booster-recommendations/{(await order()).id}?limit=20")
    page = await admin_client.get("/operations/booster-recommendations", params={"category": "mythic_plus", "limit": 20})
    of_pvp = await admin_client.get("/operations/booster-recommendations", params={"category": "pvp", "limit": 20})

    assert _of(page, *names) == _of(of_the_order, *names)
    assert [one["booster_name"] for one in _of(of_pvp, *names)] == ["Zoë", "Nil", "Ana"]
    said = page.json()
    assert [(one["key"], one["name"], one["points"]) for one in said["factors"]] == [
        ("specialty", "Specialty", 35), ("rating", "Rating", 30), ("workload", "Workload", 20), ("response", "Response", 15),
    ]
    assert all(one["about"] for one in said["factors"]) and f"{UNKNOWN:.0%} of its points" in said["about_unknown"]
    assert (said["min_rating"], said["max_orders"]) == (MIN_RATING, MAX_ORDERS)
    assert (await admin_client.get("/operations/booster-recommendations", params={"category": "gold"})).status_code == 422


async def test_a_pack_asks_for_what_its_services_are(booster, order, admin_client, db_session, test_service):
    await booster("Both", booster_specialties="mythic_plus,raid")
    await booster("Keys", booster_specialties="mythic_plus")
    await booster("Raids", booster_specialties="raid")
    raid = Service(id=uuid.uuid4(), name="A raid", category=ServiceCategory.RAID, description="One", price_eu=1, price_us=1)
    pack = Bundle(
        id=uuid.uuid4(), name="Weekly", description="Two", discount_type="percentage", discount_value=10,
        items=[BundleItem(service_id=test_service.id, sort_order=0), BundleItem(service=raid, sort_order=1)],
    )
    db_session.add_all([raid, pack])
    await db_session.commit()

    answer = await admin_client.get(f"/operations/booster-recommendations/{(await order(bundle_id=pack.id)).id}?limit=20")

    listed = {one["booster_name"]: one["points"]["specialty"] for one in _of(answer, "Both", "Keys", "Raids")}
    assert listed == {"Both": 35, "Keys": 17.5, "Raids": 17.5}


async def test_a_custom_order_gives_everybody_the_same_for_what_they_do(booster, order, admin_client):
    await booster("Keys", booster_specialties="mythic_plus")
    await booster("Nil")

    answer = await admin_client.get(f"/operations/booster-recommendations/{(await order(service_id=None)).id}?limit=20")

    assert {(one["points"]["specialty"], one["has_specialty"]) for one in _of(answer, "Keys", "Nil")} == {(17.5, False)}


async def test_only_who_manages_the_orders_reads_it(booster_client, customer_client):
    for one in (booster_client, customer_client):
        assert (await one.get("/operations/booster-recommendations")).status_code == 403


# ---------------------------------------------------------------------- where the specialty comes from


@pytest.fixture
def applies(bot_client):
    async def send(discord_id: str, *specialties: str) -> str:
        sent = await bot_client.post("/bot/booster-applications", json={
            "discord_id": discord_id, "discord_username": "Applicant", "character_name": "Thrall", "character_realm": "Illidan",
            "region": "EU", "experience_description": "Ten years of keys and raids", "specialties": specialties, "hours_per_week": 10,
        })
        assert sent.status_code == 200, sent.text
        return sent.json()["id"]
    return send


@pytest.fixture
def review(admin_client, admin_user, bot_client):
    """An admin answers an application, in the panel or with the buttons of Discord."""
    async def answer(where: str, app_id: str, approved: bool) -> None:
        done = await (
            admin_client.patch(f"/admin/booster-applications/{app_id}/review", json={"approved": approved}) if where == "web"
            else bot_client.patch(f"/bot/booster-applications/{app_id}/review", params={"admin_discord_id": admin_user.discord_id},
                                  json={"approved": approved})
        )
        assert done.status_code == 200, done.text
    return answer


@pytest.mark.parametrize("where", ["web", "Discord"])
@pytest.mark.parametrize("has_account", [True, False])
@pytest.mark.parametrize("approved", [True, False])
async def test_a_new_booster_has_in_their_profile_what_they_said_that_they_boost(
    where, has_account, approved, applies, review, account, client, db_session,  # noqa: F811
):
    """Somebody who was a booster before applies again: what they say now is what counts."""
    discord_id = (await account("Applicant", booster_specialties="pvp")).discord_id if has_account else "900000000000100078"
    app_id = await applies(discord_id, "mythic_plus", "raid", "mythic_plus")

    await review(where, app_id, approved)

    db_session.expire_all()
    person = await _person(db_session, discord_id)
    if approved:
        assert person.specialties == ["mythic_plus", "raid"]
        assert (await client.get(f"/customer/boosters/{person.id}")).json()["booster_specialties"] == ["mythic_plus", "raid"]
    else:
        assert (person.specialties if person else None) == (["pvp"] if has_account else None)


@pytest.mark.parametrize("where", ["web", "Discord"])
@pytest.mark.parametrize("said, stays", [("pvp", ["pvp"]), ("", []), (None, ["raid"])], ids=["said it", "does not say it", "never asked"])
async def test_an_application_that_waited_does_not_undo_what_a_booster_has_said_since(
    where, said, stays, applies, review, account, db_session,  # noqa: F811
):
    """An admin gave them the role by hand, and somebody answers their application later."""
    person = await account("Applicant")
    app_id = await applies(person.discord_id, "raid")
    person.role, person.roles, person.booster_specialties = UserRole.BOOSTER, ["customer", "booster"], said
    await db_session.commit()

    await review(where, app_id, True)

    await db_session.refresh(person)
    assert (person.said_specialties, person.roles) == (stays, ["customer", "booster"])


async def _person(db_session, discord_id: str) -> User | None:
    return await db_session.scalar(select(User).where(User.discord_id == discord_id))


async def test_what_can_be_said_is_a_kind_of_service():
    """A specialty that no service has would never give a point."""
    assert {one.upper() for one in BOOSTER_SPECIALTIES} < {one.value for one in ServiceCategory}


MIGRATION = Path(__file__).parent.parent / "alembic" / "versions" / "082_booster_ranking.py"


async def test_the_migration_writes_down_what_each_booster_said(booster, db_session):
    """The last answer that was a yes, and nothing over what the profile has already."""
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    before, has, never, refused = [await booster(name, booster_specialties=said) for name, said in {
        "Before": None, "Has": "pvp", "Never": None, "Refused": "",
    }.items()]
    for who, status, days, said in (
        (before, "APPROVED", 9, ["pvp"]), (before, "APPROVED", 2, ["raid", "leveling", "raid"]), (before, "REJECTED", 1, ["achievement"]),
        (has, "APPROVED", 2, ["raid"]), (refused, "REJECTED", 2, ["raid"]),
    ):
        db_session.add(BoosterApplication(
            id=uuid.uuid4(), discord_id=who.discord_id, discord_username=who.discord_username, character_name="A", character_realm="B",
            region="EU", experience_description="Years of it", specialties=said, hours_per_week=5,
            status=BoosterApplicationStatus[status], reviewed_at=now - timedelta(days=days), created_at=now - timedelta(days=days + 1),
        ))
    await db_session.commit()

    node, = [one for one in ast.parse(MIGRATION.read_text(encoding="utf-8")).body
             if isinstance(one, ast.Assign) and one.targets[0].id == "WHAT_THEY_SAID"]
    await db_session.execute(text(ast.literal_eval(node.value)))

    said = dict((await db_session.execute(
        select(User.discord_username, User.booster_specialties).where(User.id.in_([one.id for one in (before, has, never, refused)]))
    )).all())
    assert said == {"Before": "leveling,raid", "Has": "pvp", "Never": None, "Refused": ""}
