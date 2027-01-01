"""The settings of the loyalty tiers and of the milestones, which the page Rates & Rewards changes.

Covers:
- Who comes second does not save over what they did not read, and the audit log says who changed what
- Each tier, or milestone, asks for more orders than the one before, and the refusal says which one does not
- What a change does to who already has it: nobody loses a tier or a milestone, nor gets the same one twice
- What a customer reads about a milestone is what its settings say
- Only the owner changes them. Who manages the tiers reads them, and gives a tier to somebody else, never to themselves
- A milestone gives as much as its orders leave to the platform at most, and the refusal says how much that is
"""

from __future__ import annotations

import asyncio
import uuid
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from fastapi import BackgroundTasks
from fastapi.routing import APIRoute
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError

from app import permissions
from app.config import get_settings
from app.database import get_db
from app.main import app
from app.models.audit import AuditAction, AuditLog
from app.models.marketing import (
    AdvertiserTier, CustomerLoyaltyTier, CustomerLoyaltyTierConfig, CustomerMilestone, CustomerMilestoneAchievement,
    CustomerMilestoneConfig, TierConfig,
)
from app.models.notification import Notification
from app.models.order import Faction, Order, OrderStatus, Region, _utc_now_naive
from app.models.user import User, UserRole
from app.permissions import MANAGE_TIERS
from app.routers.admin import milestones, tiers
from app.routers.orders import _helpers
from app.routers.orders._helpers import (
    Earned, _process_customer_loyalty_tier, _process_customer_milestones, announce_earned,
)
from app.services import customer_milestone_service
from app.services import commission_service
from app.services.auth import create_access_token
from app.services.customer_milestone_service import check_and_award_milestones
from app.utils.code_generation import generate_payment_code
from app.validation import refuse_out_of_order

pytestmark = pytest.mark.usefixtures("the_owner")

TIERS = dict(zip(CustomerLoyaltyTier, ((0, 0), (5, 3), (15, 5), (30, 8), (50, 12))))
MILESTONES = dict(zip(CustomerMilestone, ((1, 0), (5, 500), (10, 1000), (25, 2500), (50, 5000), (100, 10000))))
LOYALTY, MILESTONE = "/admin/loyalty-tiers", "/admin/milestone-configs"


def _rows() -> list:
    """The ones that the migrations save."""
    return [
        *(CustomerLoyaltyTierConfig(
            tier_level=tier, display_name=tier.value.capitalize(), min_completed_orders=orders, discount_percentage=off,
            color="#CD7F32", sort_order=number,
        ) for number, (tier, (orders, off)) in enumerate(TIERS.items(), 1)),
        *(CustomerMilestoneConfig(
            milestone=milestone, label=milestone.value.replace("_", " ").capitalize(), order_threshold=orders,
            reward_type="bonus_gold" if gold else "recognition", reward_value=gold, description=f"{gold} gold", icon="*",
        ) for milestone, (orders, gold) in MILESTONES.items()),
    ]


@pytest.fixture
async def saved(db_session):
    db_session.add_all(_rows())
    await db_session.commit()


@pytest.fixture
async def buyer(db_session, saved) -> User:
    """A customer with six completed orders."""
    user = User(
        id=uuid.uuid4(), discord_id=f"9{uuid.uuid4().int % 10**17:017d}", discord_username="Regular", role=UserRole.CUSTOMER,
        roles=["customer"], is_guild_member=True, loyalty_balance=0,
    )
    db_session.add(user)
    await db_session.flush()
    db_session.add_all(Order(
        id=uuid.uuid4(), order_number=f"WOW-M{uuid.uuid4().hex[:8].upper()}", customer_id=user.id, status=OrderStatus.COMPLETED,
        total_gold=10_000, gold_paid=10_000, character_name="Thrall", character_realm="Draenor", faction=Faction.HORDE,
        region=Region.EU, verification_code=generate_payment_code(), created_at=_utc_now_naive(),
    ) for _ in range(6))
    await db_session.commit()
    return user


@pytest.fixture
def mine(client, buyer):
    """What the customer reads on their page."""
    async def read(what: str) -> dict:
        token = create_access_token({"sub": buyer.discord_id})
        return (await client.get(f"/customer/{what}", headers={"Authorization": f"Bearer {token}"})).json()
    return read


async def _row(admin_client, path: str, key: str) -> dict:
    return next(row for row in (await admin_client.get(path)).json() if key in (row.get("tier_level"), row.get("milestone")))


async def _save(admin_client, path: str, key: str, **changes):
    read = await _row(admin_client, path, key)
    fields = ["updated_at", *(("min_completed_orders", "discount_percentage") if path == LOYALTY else ())]
    return await admin_client.put(f"{path}/{key}", json={**{name: read[name] for name in fields}, **changes})


every_setting = pytest.mark.parametrize("path, key, name, field, before, after", [
    (LOYALTY, "silver", "Silver", "discount_percentage", 3, 4), (MILESTONE, "fifth_order", "Fifth order", "reward_value", 500, 700),
], ids=["loyalty", "milestone"])


@every_setting
async def test_who_comes_second_does_not_save_over_what_they_did_not_read(
    admin_client, saved, path, key, name, field, before, after,
):
    first = await _row(admin_client, path, key)
    assert (await _save(admin_client, path, key, **{field: after})).status_code == 200

    late = await admin_client.put(f"{path}/{key}", json={**first, field: 1})

    assert late.status_code == 409
    assert late.json()["detail"] == f"Somebody changed {name} after you opened it. Load what is saved now, and then change it"
    assert (await _row(admin_client, path, key))[field] == after
    blind = await admin_client.put(f"{path}/{key}", json={k: v for k, v in first.items() if k != "updated_at"})
    assert (blind.status_code, blind.json()["detail"][0]["loc"][-1]) == (422, "updated_at")


@pytest.fixture
async def admins(session_factory, admin_token):
    """Requests with a transaction each, as in the real API. What they save is there for the other tests too: it is put back."""
    async def own_session():
        async with session_factory() as session:
            yield session

    async with session_factory() as session:
        session.add_all(_rows())
        await session.commit()
    app.dependency_overrides[get_db] = own_session
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://localhost", headers={"Authorization": f"Bearer {admin_token}"},
        ) as client:
            yield client
    finally:
        app.dependency_overrides.clear()
        async with session_factory() as session:
            for change in (
                delete(CustomerLoyaltyTierConfig), delete(CustomerMilestoneConfig),
                update(TierConfig).where(TierConfig.tier_level == AdvertiserTier.SILVER).values(commission_rate_bp=2000),
                delete(AuditLog).where(AuditLog.action == AuditAction.ADMIN_SETTING_CHANGED),
            ):
                await session.execute(change)
            await session.commit()


@pytest.mark.parametrize("path, key, field", [
    ("/admin/tiers", "silver", "commission_rate_bp"), (LOYALTY, "silver", "discount_percentage"), (MILESTONE, "fifth_order", "reward_value"),
], ids=["advertisers", "loyalty", "milestone"])
async def test_of_two_admins_at_the_same_time_only_one_saves(admins, path, key, field):
    """The second waits for the first, and then it is late."""
    read = await _row(admins, path, key)

    answers = await asyncio.gather(*(
        admins.put(f"{path}/{key}", json={**read, field: read[field] + more}) for more in (1, 2)
    ))

    assert sorted(answer.status_code for answer in answers) == [200, 409], [answer.text for answer in answers]
    [first] = [answer.json() for answer in answers if answer.status_code == 200]
    assert (await _row(admins, path, key))[field] == first[field]


@every_setting
async def test_the_audit_log_says_who_changed_what(
    admin_client, admin_user, db_session, saved, path, key, name, field, before, after,
):
    row = (await _save(admin_client, path, key, **{field: after})).json()

    [entry] = (await db_session.scalars(select(AuditLog).where(
        AuditLog.action == AuditAction.ADMIN_SETTING_CHANGED, AuditLog.resource_id == row["id"],
    ))).all()
    assert (entry.user_name, entry.resource_name) == (admin_user.discord_username, name)
    assert entry.details["changes"] == {field: {"before": before, "after": after}}


def test_each_step_asks_for_more_orders_than_the_one_before():
    refuse_out_of_order([("Bronze", 0), ("Silver", 5), ("Gold", 6)])
    for orders in (5, 4):
        with pytest.raises(ValueError, match=f"^Gold has to ask for more completed orders than Silver: {orders} is not more than 5$"):
            refuse_out_of_order([("Bronze", 0), ("Silver", 5), ("Gold", orders)])


@pytest.mark.parametrize("path, key, field, reason", [
    (LOYALTY, "gold", "min_completed_orders", "Gold has to ask for more completed orders than Silver: 5 is not more than 5"),
    (LOYALTY, "silver", "min_completed_orders", "Gold has to ask for more completed orders than Silver: 15 is not more than 15"),
    (LOYALTY, "bronze", "min_completed_orders", "Everybody starts in Bronze: it needs 0 orders"),
    (MILESTONE, "tenth_order", "order_threshold",
     "Tenth order has to ask for more completed orders than Fifth order: 5 is not more than 5"),
])
async def test_the_refusal_says_what_is_wrong(admin_client, saved, path, key, field, reason):
    asked = 15 if key == "silver" else 1 if key == "bronze" else 5
    before = await _row(admin_client, path, key)

    refused = await _save(admin_client, path, key, **{field: asked})

    assert (refused.status_code, refused.json()["detail"]) == (422, reason)
    assert await _row(admin_client, path, key) == before


async def test_a_customer_goes_up_when_they_open_their_page_and_never_down(admin_client, saved, mine):
    assert (await mine("tier"))["current_tier"] == "silver"

    assert (await _save(admin_client, LOYALTY, "gold", min_completed_orders=6)).status_code == 200
    assert (await mine("tier"))["current_tier"] == "gold"

    assert (await _save(admin_client, LOYALTY, "gold", min_completed_orders=20)).status_code == 200
    assert (await mine("tier"))["current_tier"] == "gold"
    # The discount is the one of now, for all who are in the tier.
    assert (await _save(admin_client, LOYALTY, "gold", discount_percentage=7)).status_code == 200
    assert (await mine("tier"))["current_discount"] == 7


@pytest.fixture
def awarded(db_session, monkeypatch):
    """Runs what is done after the answer over the session of the test. How many have this milestone, with what they got."""
    @asynccontextmanager
    async def session():
        yield db_session
    monkeypatch.setattr("app.database.async_session", session)

    async def rewards(milestone: CustomerMilestone) -> list[int]:
        return list(await db_session.scalars(select(CustomerMilestoneAchievement.reward_value).where(
            CustomerMilestoneAchievement.milestone == milestone,
        )))
    return rewards


async def test_a_milestone_is_got_once_with_the_reward_of_that_day(admin_client, buyer, mine, awarded):
    """Whoever has the orders gets it when they open their page, also without `retroactive`: that one does it at once."""
    assert await awarded(CustomerMilestone.FIFTH_ORDER) == []
    await mine("milestones")
    assert await awarded(CustomerMilestone.FIFTH_ORDER) == [500]

    changed = await _save(admin_client, MILESTONE, "fifth_order", reward_value=900, retroactive=True)
    assert changed.status_code == 200, changed.text
    await mine("milestones")

    assert await awarded(CustomerMilestone.FIFTH_ORDER) == [500]
    assert (await mine("loyalty-balance"))["balance"] == 500
    # And their page says what they got, not what it gives now.
    shown = {m["milestone"]: (m["is_achieved"], m["reward_value"]) for m in (await mine("milestones"))["available_milestones"]}
    assert (shown["fifth_order"], shown["tenth_order"]) == ((True, 500), (False, 1000))


@pytest.mark.parametrize("on, got", [(True, [1200]), (False, [])])
async def test_only_a_milestone_that_is_on_is_given_at_once(admin_client, buyer, awarded, on, got):
    """Turning off one that was `retroactive` gave it to everybody who had its orders."""
    changed = await _save(
        admin_client, MILESTONE, "tenth_order", order_threshold=6, reward_value=1200, retroactive=True, is_active=on,
    )
    assert changed.status_code == 200, changed.text

    assert await awarded(CustomerMilestone.TENTH_ORDER) == got


@pytest.mark.parametrize("why", [IntegrityError("INSERT", {}, Exception("uq_user_milestone")), RuntimeError("the database went away")], ids=["it is theirs already", "it fails"])
async def test_one_who_does_not_get_it_takes_it_from_nobody_else(why, admin_client, buyer, awarded, monkeypatch, db_session):
    """The others have theirs, whatever happens with the ones that come after them: each one is saved before the next."""
    people = [buyer]
    for name in ("Second", "Third"):
        db_session.add(user := User(
            id=uuid.uuid4(), discord_id=f"9{uuid.uuid4().int % 10**17:017d}", discord_username=name, role=UserRole.CUSTOMER,
            roles=["customer"], is_guild_member=True, loyalty_balance=0,
        ))
        await db_session.flush()
        for order in await db_session.scalars(select(Order).where(Order.customer_id == buyer.id)):
            db_session.add(Order(**{
                "id": uuid.uuid4(), "order_number": f"WOW-R{uuid.uuid4().hex[:7].upper()}", "customer_id": user.id, "status": OrderStatus.COMPLETED,
                "verification_code": generate_payment_code(),
                **{name: getattr(order, name) for name in ("service_id", "total_gold", "gold_paid", "character_name", "character_realm", "faction", "region")},
            }))
        people.append(user)
    await db_session.commit()
    everybody = {one.id for one in people}
    reward, given = customer_milestone_service.apply_milestone_reward, []

    async def not_to_the_second(db, achievement):
        given.append(achievement.user_id)
        if len(given) == 2:
            raise why
        await reward(db, achievement)

    monkeypatch.setattr(customer_milestone_service, "apply_milestone_reward", not_to_the_second)

    changed = await _save(admin_client, MILESTONE, "tenth_order", order_threshold=6, reward_value=1200, retroactive=True)
    assert changed.status_code == 200, changed.text

    assert len(given) == 3 and await awarded(CustomerMilestone.TENTH_ORDER) == [1200, 1200]
    got = {one: await db_session.scalar(select(User.loyalty_balance).where(User.id == one)) for one in given}
    assert list(got.values()) == [1200, 0, 1200] and set(got) == everybody


@pytest.mark.parametrize("path, model", [("/admin/tiers", "advertiser_tier"), (LOYALTY, "customer_loyalty_tier")], ids=["advertiser", "customer"])
async def test_nobody_changes_their_own_tier(path, model, client, saved, admin_client, monkeypatch, db_session):
    goldie = User(
        id=uuid.uuid4(), discord_id="912345678901234567", discord_username="Goldie", role=UserRole.ADMIN,
        roles=["customer", "advertiser", "admin"], admin_permissions=[MANAGE_TIERS], is_guild_member=True, advertiser_tier=AdvertiserTier.BRONZE,
    )
    other = User(
        id=uuid.uuid4(), discord_id="912345678901234568", discord_username="Bruno", role=UserRole.ADVERTISER, roles=["customer", "advertiser"],
        is_guild_member=True, advertiser_tier=AdvertiserTier.BRONZE,
    )
    db_session.add_all([goldie, other])
    await db_session.commit()
    before = getattr(goldie, model)

    def gives(who: User):
        return client.post(
            f"{path}/override/{who.id}", json={"new_tier": "diamond", "reason": "They work well"},
            headers={"Authorization": f"Bearer {create_access_token({'sub': goldie.discord_id})}"})

    refused = await gives(goldie)

    assert (refused.status_code, refused.json()["detail"]) == (403, "Nobody changes their own tier: another admin, or the owner, does it.")
    await db_session.refresh(goldie)
    assert getattr(goldie, model) == before
    for allowed in (await gives(other), await admin_client.post(f"{path}/override/{goldie.id}", json={"new_tier": "gold", "reason": "They work well"})):
        assert allowed.status_code == 200, allowed.text
    monkeypatch.setattr(get_settings(), "owner_discord_id", goldie.discord_id)
    assert (await gives(goldie)).json()["changed"] is True


# ------------------------------------------------------------------------------------------------- who changes them


FRIEND = "/admin/referral-reward"
ONLY_THE_OWNER = "Only the owner of the website changes Rates & Rewards. Manage Tiers is to read them, and to give a tier to somebody else"


@pytest.fixture
async def goldie(buyer, db_session) -> User:
    """She manages the tiers, brings customers, and has six completed orders of her own."""
    buyer.discord_username, buyer.role, buyer.roles = "Goldie", UserRole.ADMIN, ["customer", "advertiser", "admin"]
    buyer.admin_permissions, buyer.advertiser_tier, buyer.customer_loyalty_tier = [MANAGE_TIERS], AdvertiserTier.BRONZE, CustomerLoyaltyTier.SILVER
    await db_session.commit()
    return buyer


@pytest.fixture
def as_goldie(client, goldie):
    class Asks:
        headers = {"Authorization": f"Bearer {create_access_token({'sub': goldie.discord_id})}"}

        def get(self, path):
            return client.get(path, headers=self.headers)

        def put(self, path, json):
            return client.put(path, headers=self.headers, json=json)

        def post(self, path, json):
            return client.post(path, headers=self.headers, json=json)
    return Asks()


every_kind = pytest.mark.parametrize("path, key, field, less, more", [
    ("/admin/tiers", "silver", "commission_rate_bp", 1900, 2100), (LOYALTY, "gold", "discount_percentage", 4, 6),
    (MILESTONE, "fifth_order", "reward_value", 400, 600), (FRIEND, None, "max_gold", 40_000, 60_000),
], ids=["an advertiser", "a customer", "a milestone", "a friend"])


async def _setting(asks, path: str, key: str | None) -> dict:
    return (await asks.get(path)).json() if path == FRIEND else await _row(asks, path, key)


async def _change(asks, path: str, key: str | None, **changes):
    """As the page sends it: the whole of the row."""
    read = await _setting(asks, path, key)
    fields = {LOYALTY: ("min_completed_orders", "discount_percentage"), MILESTONE: ("order_threshold", "reward_value"), FRIEND: ("rate_bp", "max_gold", "is_active")}
    sends = ("updated_at", *fields.get(path, ("min_orders_30d", "min_completion_rate", "commission_rate_bp")))
    return await asks.put(f"{path}/{key}" if key else path, json={**{name: read[name] for name in sends}, **changes})


@every_kind
async def test_only_the_owner_changes_what_the_platform_gives(path, key, field, less, more, as_goldie, admin_client, db_session):
    """Who manages the tiers reads it, whatever they have themselves, and does not change it, neither to more nor to less."""
    before = await _setting(as_goldie, path, key)

    for value in (more, less, before[field]):
        refused = await _change(as_goldie, path, key, **{field: value})
        assert (refused.status_code, refused.json()["detail"]) == (403, ONLY_THE_OWNER)
    assert await _setting(admin_client, path, key) == before
    assert not (await db_session.scalars(select(AuditLog).where(AuditLog.action == AuditAction.ADMIN_SETTING_CHANGED))).all()

    for value in (less, more):
        allowed = await _change(admin_client, path, key, **{field: value})
        assert (allowed.status_code, allowed.json()[field]) == (200, value), allowed.text


def test_every_setting_of_that_page_is_for_the_owner():
    """Also the next one. To give a tier to somebody is all that is left to who manages them."""
    changes = {
        (route.path, *route.methods) for route in app.routes if isinstance(route, APIRoute) and route.endpoint.__module__ in (tiers.__name__, milestones.__name__)
        and not route.methods <= {"GET"} and permissions.who_changes_the_rates.dependency not in {one.call for one in route.dependant.dependencies}
    }
    assert changes == {("/admin/tiers/override/{user_id}", "POST"), ("/admin/loyalty-tiers/override/{user_id}", "POST")}


@every_kind
async def test_without_an_owner_it_says_how_to_name_one(path, key, field, less, more, as_goldie, admin_client, monkeypatch, db_session):
    """Nobody can change them then, and everything else goes on: whoever runs the server writes one line."""
    monkeypatch.setattr(get_settings(), "owner_discord_id", "")
    before = await _setting(as_goldie, path, key)

    for who in (as_goldie, admin_client):
        refused = await _change(who, path, key, **{field: more})
        assert (refused.status_code, refused.json()["detail"]) == (403, (
            "Only the owner of the website changes Rates & Rewards, and it has none. Whoever runs the server names one in OWNER_DISCORD_ID: the log "
            "of the backend says how"
        ))
        assert (await who.get("/auth/me")).json()["has_owner"] is False
    assert await _setting(as_goldie, path, key) == before
    other = User(
        id=uuid.uuid4(), discord_id="912345678901234568", discord_username="Bruno", role=UserRole.ADVERTISER, roles=["customer", "advertiser"],
        is_guild_member=True, advertiser_tier=AdvertiserTier.BRONZE,
    )
    db_session.add(other)
    await db_session.commit()
    given = await as_goldie.post(f"/admin/tiers/override/{other.id}", {"new_tier": "gold", "reason": "They work well"})
    assert given.status_code == 200, given.text


async def test_an_account_says_if_the_website_has_an_owner(as_goldie, admin_client):
    for who, is_owner in ((as_goldie, False), (admin_client, True)):
        me = (await who.get("/auth/me")).json()
        assert (me["has_owner"], me["is_owner"]) == (True, is_owner)


# -------------------------------------------------------------------------------------------- what a milestone costs


@pytest.mark.parametrize("key, changes, most, why", [
    ("fifth_order", {}, 10_000, "Its 5 orders leave the platform 10,000g at least, so it can give 10,000g at most"),
    ("fifth_order", {"order_threshold": 2}, 4_000, "Its 2 orders leave the platform 4,000g at least, so it can give 4,000g at most"),
    ("tenth_order", {}, 19_500, "Its 10 orders leave the platform 20,000g at least, and the other milestones give a part of it, so it can give 19,500g at most"),
    ("first_order", {"reward_type": "bonus_gold"}, 2_000, "Its 1 order leaves the platform 2,000g at least, so it can give 2,000g at most"),
])
async def test_a_milestone_gives_what_its_orders_leave_at_most(key, changes, most, why, admin_client, saved):
    before = await _row(admin_client, MILESTONE, key)

    refused = await _save(admin_client, MILESTONE, key, **changes, reward_value=most + 1)

    assert (refused.status_code, refused.json()["detail"]) == (422, f"{why}: with {most + 1:,}g it would lose gold")
    assert await _row(admin_client, MILESTONE, key) == before
    allowed = await _save(admin_client, MILESTONE, key, **changes, reward_value=most)
    assert (allowed.status_code, allowed.json().get("most_gold")) == (200, most), allowed.text


async def test_all_of_them_together_give_no_more_than_that_either(admin_client, saved):
    """The tenth order counts the same orders as the fifth one."""
    assert (await _save(admin_client, MILESTONE, "tenth_order", reward_value=19_500)).status_code == 200

    refused = await _save(admin_client, MILESTONE, "fifth_order", reward_value=501)

    assert (refused.status_code, refused.json()["detail"]) == (
        422, "Its 5 orders leave the platform 10,000g at least, and the other milestones give a part of it, so it can give 500g at most: with 501g "
             "it would lose gold")
    # One that is off gives nothing
    assert (await _save(admin_client, MILESTONE, "tenth_order", is_active=False)).status_code == 200
    assert (await _save(admin_client, MILESTONE, "fifth_order", reward_value=10_000)).status_code == 200


async def test_fewer_orders_or_another_kind_of_reward_are_looked_at_too(admin_client, saved):
    assert (await _save(admin_client, MILESTONE, "fifth_order", reward_value=10_000)).status_code == 200
    refused = await _save(admin_client, MILESTONE, "fifth_order", order_threshold=4)
    assert (refused.status_code, refused.json()["detail"]) == (
        422, "Its 4 orders leave the platform 8,000g at least, so it can give 8,000g at most: with 10,000g it would lose gold")
    # Without gold it can say any number: nobody gets it
    assert (await _save(admin_client, MILESTONE, "fifth_order", reward_type="recognition", reward_value=99_000)).status_code == 200
    assert (await _save(admin_client, MILESTONE, "fifth_order", reward_type="bonus_gold")).status_code == 422
    assert (await _save(admin_client, MILESTONE, "fifth_order", reward_type="bonus_gold", is_active=False)).status_code == 200
    assert (await _save(admin_client, MILESTONE, "fifth_order", is_active=True)).status_code == 422


async def test_a_reward_of_before_stays_until_somebody_changes_it(admin_client, saved, db_session):
    row = await db_session.scalar(select(CustomerMilestoneConfig).where(CustomerMilestoneConfig.milestone == CustomerMilestone.FIFTH_ORDER))
    row.reward_value = 50_000
    await db_session.commit()

    assert (await _save(admin_client, MILESTONE, "fifth_order", label="Five!", reward_value=50_000, order_threshold=5)).status_code == 200
    assert (await _save(admin_client, MILESTONE, "tenth_order", reward_value=0)).status_code == 200  # nor does it stop who gives less

    assert (await _save(admin_client, MILESTONE, "fifth_order", reward_value=49_000)).status_code == 422
    assert (await _save(admin_client, MILESTONE, "fifth_order", reward_value=9_000)).status_code == 200


def test_the_ones_that_the_app_starts_with_are_under_it():
    rows = list(MILESTONES.values())
    for orders, gold in rows:
        commission_service.refuse_milestone_at_a_loss(orders, gold, [one for one in rows if one != (orders, gold)])


async def _give(db_session, order: Order, what, **more) -> list[dict]:
    """What the end of an order gives, saved and told. Returns the messages of Discord."""
    earned, tasks = Earned(), BackgroundTasks()
    await what(db_session, order, earned, **more)
    await db_session.commit()
    await announce_earned(db_session, order, earned, tasks)
    return [task.kwargs for task in tasks.tasks]


async def test_a_customer_reads_what_the_settings_say(admin_client, db_session, buyer):
    """The notice had texts of its own, with other amounts than the ones that the customers got."""
    changed = await _save(
        admin_client, MILESTONE, "fifth_order", label="Five!", icon="5", reward_value=700, description="700g for you",
    )
    assert changed.status_code == 200, changed.text
    order = await db_session.scalar(select(Order).where(Order.customer_id == buyer.id).limit(1))

    with patch("app.routers.orders._helpers.manager.send_personal", AsyncMock()) as live:
        told = await _give(db_session, order, _process_customer_milestones, completed_count=5)

    notices = (await db_session.scalars(select(Notification).where(Notification.user_id == buyer.id))).all()
    assert ("Milestone Achieved: Five!", "700g for you") in [(n.title, n.message) for n in notices]
    [shown] = [c.args[0]["data"] for c in live.await_args_list if c.args[0]["data"]["milestone"] == "fifth_order"]
    assert (shown["label"], shown["icon"], shown["description"], shown["reward_value"]) == ("Five!", "5", "700g for you", 700)
    assert ("Milestone Achieved: Five!", "700g for you") in [(t["title"], t["message"]) for t in told]


async def test_a_milestone_turned_off_at_that_moment_is_still_given_whole(db_session, buyer, monkeypatch):
    """An admin turns them off while the order that reached them is completed: what was got has its gold and its notice."""
    order = await db_session.scalar(select(Order).where(Order.customer_id == buyer.id).limit(1))

    async def award(*args, **kwargs):
        got = await check_and_award_milestones(*args, **kwargs)
        await db_session.execute(update(CustomerMilestoneConfig).values(is_active=False))
        return got
    monkeypatch.setattr(_helpers, "check_and_award_milestones", award)

    await _give(db_session, order, _process_customer_milestones, completed_count=10)

    got = (await db_session.execute(select(
        CustomerMilestoneAchievement.reward_value, CustomerMilestoneAchievement.reward_applied,
    ).where(CustomerMilestoneAchievement.user_id == buyer.id))).all()
    assert sorted(got) == [(0, True), (500, True), (1000, True)]
    notices = await db_session.scalars(select(Notification.message).where(Notification.user_id == buyer.id))
    assert sorted(notices) == ["0 gold", "1000 gold", "500 gold"]
    assert await db_session.scalar(select(User.loyalty_balance).where(User.id == buyer.id)) == 1500


async def test_the_notice_of_a_new_tier_says_its_discount(admin_client, db_session, buyer):
    changed = await _save(admin_client, LOYALTY, "silver", discount_percentage=4, display_name="Regulars")
    assert changed.status_code == 200, changed.text
    order = await db_session.scalar(select(Order).where(Order.customer_id == buyer.id).limit(1))

    told = await _give(db_session, order, _process_customer_loyalty_tier)

    assert [t["message"] for t in told] == ["You are Regulars now, so your next orders cost 4% less."]


@pytest.mark.parametrize("name", ["", "   "])
async def test_a_loyalty_tier_always_has_a_name(admin_client, db_session, saved, name):
    refused = await _save(admin_client, LOYALTY, "silver", display_name=name)

    assert refused.status_code == 422, refused.text
    now = select(CustomerLoyaltyTierConfig.display_name).where(CustomerLoyaltyTierConfig.tier_level == CustomerLoyaltyTier.SILVER)
    assert await db_session.scalar(now) == "Silver"
    assert (await _save(admin_client, LOYALTY, "silver", display_name=" Regulars ")).json()["display_name"] == "Regulars"
