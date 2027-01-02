"""An admin deletes somebody who has orders: what is of a person goes from every table, and what adds up stays.

Covers:
- Nothing of them is left in the database: their name, picture, email, Battle.net tag, characters, notes, texts, addresses and Discord ID, nor
  in what the app and the others wrote about them. Each text of the database has somebody who has said if it is of a person
- The orders, the gold, the payouts and the figures are the same, under "Deleted user", and so is everything of the others
- Not while something of theirs is open, and it says which. Not an admin, nor the owner, and only with the permission of the users
- Its line in the Audit Log does not write their name again, and what is lost with the account is in it
- All of it or nothing, also with an order that they make at that moment. If they come back, they start as somebody new
- An account without history goes whole, with its applications and its character
- Their files go from the disk, and the bot deletes the pictures and the application that it showed
- What they wrote goes from its copies too: the Audit Log, the notices of the others and the context of a dispute
- What they saved as theirs is looked for in what is of others only if it has the form of what it says, and is no word nor number of ours, nor
  the character of somebody else
- The public reviews do not put together the ones of a booster who is gone
"""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import timedelta

import pytest
from fastapi import BackgroundTasks, HTTPException
from sqlalchemy import JSON, String, Text, Enum, delete, func, select, text, update
from sqlalchemy.orm import selectinload

from app import main
from app.config import get_settings
from app.database import Base
from app.models import (
    AdminNotice, AdvertiserApplication, AdvertiserPayment, Affiliate, AffiliateEarning, AffiliatePayout, AffiliateReferral, AuditLog,
    BoosterApplication, BoosterCharacter, BoosterPayment, Dispute, DisputeEvidence, GoldReceiver,
    Notification, OrderFavorite, OrderScreenshot, PushSubscription, RaidRun, RaidRunPrice, RaidSeat, RaidSignup, SLABreach,
    TierHistory, Transaction, User, UserRole,
)
from app.models.booster_application import BoosterApplicationStatus
from app.models.booster_payment import PaymentStatus as PayoutStatus
from app.models.customer import OrderProgress, Referral, Review, SavedCharacter
from app.models.marketing import CustomerMilestoneAchievement, CustomerTierHistory
from app.models.notification import NotificationType
from app.models.operations import DisputeCategory, DisputeResolution, DisputeStatus
from app.models.order import (
    BoosterRole, Faction, Order, OrderBooster, OrderBoosterStatus, OrderRoll, OrderStatus, OrderTransitionHistory, PaymentStatus, Region,
)
from app.models.transaction import PaymentMethod, TransactionType
from app.permissions import ALL_PERMISSIONS, MANAGE_USERS
from app.redis import redis_client
from app.routers.admin import users
from app.services import accounts, auth
from app.services.accounts import DELETED_USER
from app.services.auth import create_refresh_token, validate_refresh_token
from app.services.collected_orders import KEPT
from app.services.order_notices import announce_no_dispute_ticket, announce_progress
from app.services.order_service import platform_earnings
from app.services.payment_confirmation import WITHOUT_CODE
from app.services.payment_deadline import UNPAID_REASON
from app.services.raid_notices import tell_objection
from app.services.referral_service import pay_reward
from app.services.review_reminder_service import get_orders_needing_reminder
from app.services.state_machine import FROM_DISCORD
from tests.test_friend_reward import _waits, account, bought, together, web  # noqa: F401  fixtures
from tests.test_payment_deadline import _now
from tests.test_roll_expiry import _new_order
from tests.test_who_hears import told  # noqa: F401  a fixture

pytestmark = pytest.mark.asyncio(loop_scope="session")

# Whatever is of them has one of these in it. The names have an accent, an apostrophe and quotes: a JSON and a text with the codes of HTML
# write them in another way
NAME, BEFORE, ID = "zug_zug.77", "zugzug_before", "912345678901234567"
MAIN, REALM, ALT, BOUGHT, PAYER, OTHERS = "Kargâth", "Kel'Thuzad", "Zuglock", "Zugmage", "Zugbank", "Zugseller"
WROTE, IP, IP6 = "their-own-words", "203.0.113.77", "2001:db8::77"
SECRETS = (
    NAME, BEFORE, ID, MAIN, ALT, BOUGHT, PAYER, OTHERS, WROTE, IP, IP6, "zug@example.com", "Zug#1234", "avatar-of-zug", "push-of-zug",
    "browser-of-zug", "ZUGCODE", "site-of-zug", "picture-of-zug",
)

# Texts of the database that are of nobody: what the app calls each thing, what is sold and what an admin decides
OF_NOBODY = {
    "api_partners.name", "api_partners.api_key_hash", "api_partners.permissions", "advertiser_payments.payment_code",
    "advertiser_payments.status", "advertiser_payments.order_ids", "affiliate_earnings.status", "affiliate_payouts.payout_method",
    "affiliate_payouts.status", "audit_logs.user_role", "audit_logs.action", "audit_logs.resource_type", "booster_payments.payment_code",
    "booster_payments.order_ids", "customer_milestone_achievements.reward_type", "dispute_evidence.file_type", "disputes.discord_channel_id",
    "order_boosters.game_role", "order_boosters.delivery", "order_rolls.role", "order_screenshots.discord_channel_id",
    "order_screenshots.discord_message_id", "order_screenshots.image_url", "dispute_evidence.file_url", "order_transition_history.from_value",
    "order_transition_history.to_value", "orders.order_number", "orders.verification_code", "orders.selected_options", "orders.discord_channel_id",
    "orders.loyalty_tier_at_creation", "orders.role_template_override", "raid_runs.status", "raid_runs.roles", "raid_runs.armor", "raid_runs.faction",
    "raid_runs.message_id", "raid_runs.channel_id", "raid_runs.pinned_id", "raid_runs.told", "raid_seats.item_result",
    "raid_signups.character_class", "raid_signups.spec", "raid_signups.status", "sla_breaches.breach_type", "admin_notices.url",
    "referrals.referral_code", "affiliates.referral_code",  # drawn by the app
}
OF_THE_CATALOGUE = {
    "games", "services", "service_options", "bundles", "bundle_items", "flash_sales",
    "raid_prices", "raid_run_prices", "tier_configs", "customer_loyalty_tier_configs", "customer_milestone_configs", "sla_configs",
}


# -------------------------------------------------------------------------------------------- a new one


def _texts() -> set[str]:
    """Every column that somebody can write a word in."""
    return {
        str(column) for table in Base.metadata.sorted_tables for column in table.c
        if isinstance(getattr(column.type, "impl", column.type), (String, Text, JSON)) and not isinstance(column.type, Enum)
        and table.name not in OF_THE_CATALOGUE
    }


async def test_somebody_has_said_what_each_text_of_the_database_has():
    """A new column with a text goes in accounts.py if a person can be in it, or in OF_NOBODY."""
    whole = {name.partition(".")[0] for name in accounts.ONLY_THEIRS}
    emptied = {f"{table.name}.{column}" for table, _, values in accounts._emptied(User(id=uuid.uuid4(), discord_id="1"), "2") for column in values}
    texts = {name for name in _texts() if name.partition(".")[0] not in whole | {"users"}}  # of an account only FIGURES stays

    assert texts - emptied - set(accounts.NAMED) - OF_NOBODY == set()
    assert (emptied | set(accounts.NAMED)) & OF_NOBODY == set()
    assert not [name for name in accounts.FIGURES if f"users.{name}" in _texts()]


async def test_no_table_with_a_discord_id_is_forgotten():
    """They have no key that points at an account, so nothing else would find them."""
    with_one = {
        str(column) for table in Base.metadata.sorted_tables for column in table.c
        if "discord_id" in column.name and table.name != "users"
    }
    emptied = {f"{table.name}.{column}" for table, _, values in accounts._emptied(User(id=uuid.uuid4(), discord_id="1"), "2") for column in values}

    assert with_one <= {*accounts.ONLY_THEIRS, *emptied}


# ------------------------------------------------------------------------------------- somebody with all of it


@pytest.fixture
async def zug(account, bought, booster_user, booster2_user, admin_user, customer_user, test_service, db_session):  # noqa: F811
    """A customer who is also a booster, an advertiser and an affiliate, and was an admin: a row in every table that has people."""
    now, day = _now(), timedelta(days=1)
    who = await account(
        NAME, discord_id=ID, battle_tag="Zug#1234", email="zug@example.com", discord_avatar="https://cdn.test/avatar-of-zug.png",
        roles=["customer", "booster", "advertiser"], role=UserRole.ADVERTISER, booster_bio=WROTE, booster_specialties="raid,pvp", referral_code="ZUGFRND", total_completed=2,
        average_rating=4.5, total_advertised_gold=90_000, created_at=now - 30 * day,
    )
    friend = await account("Friend")
    paid = {"status": OrderStatus.COMPLETED, "completed_at": now - day, "created_at": now - 2 * day, "updated_at": now - day}

    # What they bought, one of them without a service, what they did and what they booked
    order = await bought(who, 100_000, **paid, character_name=BOUGHT, character_realm=REALM, character_class="mage", notes=f"{WROTE} {BOUGHT}")
    custom = await bought(who, 50_000, **paid, character_name=BOUGHT, character_realm=REALM, service_id=None, notes=f"Custom Request: {WROTE}")
    refused = await bought(who, 10_000, **{**paid, "status": OrderStatus.CANCELLED}, gold_paid=0, character_name=ALT, payment_rejection_reason=f"{ALT} sent nothing")
    done = await bought(customer_user, 80_000, **{**paid, "booster_id": who.id}, required_boosters=2)
    by_hand = await bought(customer_user, 40_000, **{**paid, "booster_id": who.id})
    booked = await bought(
        customer_user, 90_000, **paid, advertiser_id=who.id, advertiser_commission_rate_bp=1500, advertiser_collects=True, handed_over_at=now - day,
        pay_to_character=OTHERS, pay_to_realm=REALM, notes=f"[Booked by advertiser: {NAME}]\nBe quick",
    )
    of_others = await bought(friend, 70_000, **paid, notes=f"My friend {NAME} told me")

    run = RaidRun(
        service_id=test_service.id, region=Region.EU, status="completed", start_at=now - day, cancel_until=now - 2 * day, sales_close_at=now - day,
        seats=5, boosters=2, leader_id=who.id, leader_extra_bp=0, boosters_rate_bp=6500, report_note=WROTE, created_by_id=who.id, told=["over"],
        ended_at=now - day,
    )
    db_session.add(run)
    await db_session.flush()
    price = RaidRunPrice(run_id=run.id, kind="seat", name="VIP", description="All of it", price=10_000)
    db_session.add(price)
    seat = await bought(who, 10_000, **{**paid, "booster_id": None}, character_name=BOUGHT, character_realm=REALM, raid_run_id=run.id)
    affiliate = Affiliate(
        user_id=who.id, referral_code="RANDOM123", custom_code="ZUGCODE", website_url="https://site-of-zug.test", social_media={"x": "site-of-zug"},
        total_earnings=5_000, available_balance=1_500, total_referrals=1,
    )
    theirs = Affiliate(user_id=friend.id, referral_code="FRIENDS12", total_referrals=1)
    dispute, about_them = (Dispute(
        order_id=one.id, customer_id=one.customer_id, booster_id=one.booster_id, category=DisputeCategory.OTHER, subject=subject, description=what,
        status=DisputeStatus.RESOLVED, resolution_type=DisputeResolution.NO_ACTION, resolution_notes=f"{NAME} is right, with {MAIN}",
        resolved_at=now - day, context_snapshot={"timeline": [
            {"actor_name": NAME, "reason": f'"{MAIN}" left', "type": "status"}, *([{"actor_name": None, "reason": WROTE}] if one is order else []),
        ], "is": 1},
    ) for one, subject, what in ((order, WROTE, WROTE), (done, f"About {NAME}", f"{MAIN} did not come")))
    db_session.add_all([affiliate, theirs, dispute, about_them])
    await db_session.flush()
    came, brought = (
        AffiliateReferral(affiliate_id=affiliate.id, referred_user_id=friend.id, referral_code_used="ZUGCODE"),
        AffiliateReferral(affiliate_id=theirs.id, referred_user_id=who.id, referral_code_used="FRIENDS12", referral_source="https://site-of-zug.test"),
    )
    db_session.add_all([came, brought])
    await db_session.flush()

    def note(user_id, order_id, message, title="Something"):
        return Notification(user_id=user_id, order_id=order_id, type=NotificationType.ORDER_CREATED, title=title, message=message)

    def ledger(one, kind, gold, **values):
        return Transaction(**{
            "order_id": one.id, "type": kind, "gold_amount": gold, "character_received": "Bank", "realm_received": "Draenor",
            "payment_method": PaymentMethod.MAIL, "confirmed_by": admin_user.id, "confirmed_by_discord_id": admin_user.discord_id, **values,
        })

    db_session.add_all([
        AffiliateEarning(affiliate_id=affiliate.id, referral_id=came.id, order_id=of_others.id, order_gold=70_000, commission_rate=5, commission_gold=3_500),
        AffiliatePayout(affiliate_id=affiliate.id, amount=500, payout_method="gold", payout_details={"to": MAIN}, notes=f"To {NAME}"),
        Referral(referrer_id=who.id, referred_id=friend.id, referral_code="ZUGFRND", reward_rate_bp=1000, reward_limit=50_000),
        # Of each order: who did it, its history, its ledger and what was said
        *(OrderBooster(order_id=one.id, booster_id=booster_user.id, role=BoosterRole.LEAD, status=OrderBoosterStatus.COMPLETED, payout_amount=1_000,
                       payment_status=PaymentStatus.PAID, invited_by_id=who.id) for one in (order, custom, booked, of_others)),
        OrderBooster(order_id=done.id, booster_id=who.id, role=BoosterRole.LEAD, status=OrderBoosterStatus.COMPLETED, payout_amount=26_000,
                     payment_status=PaymentStatus.PAID, completed_at=now - day),
        OrderBooster(order_id=done.id, booster_id=booster2_user.id, role=BoosterRole.HEALER, status=OrderBoosterStatus.COMPLETED, payout_amount=26_000,
                     payment_status=PaymentStatus.PAID, completed_at=now - day),
        OrderRoll(order_id=done.id, booster_id=who.id, roll_value=99, role="tank"),
        *(OrderTransitionHistory(order_id=one.id, transition_type="status", to_value="completed", actor_type="admin", actor_id=actor, reason=reason)
          for one, actor, reason in ((order, who.id, WROTE), (done, admin_user.id, f"{MAIN} said so, and {NAME.upper()} too"))),
        OrderProgress(order_id=done.id, booster_id=who.id, message=WROTE, progress_percent=50), OrderProgress(order_id=order.id, booster_id=booster_user.id, message=f"with {BOUGHT.lower()}"),
        ledger(order, TransactionType.PAYMENT, 100_000, paid_by_discord_id=ID, paid_by_character=PAYER, paid_by_realm=REALM, mail_sender=f"{PAYER}-{REALM}",
               mail_arrived_at=now - day, screenshot_url="https://picture-of-zug.test", notes=f"From {PAYER}"),
        ledger(custom, TransactionType.PAYMENT, 60_000, paid_by_character=PAYER, paid_by_realm=REALM),
        ledger(custom, TransactionType.REFUND, 10_000, character_received=BOUGHT, realm_received=REALM, confirmed_by=who.id, confirmed_by_discord_id=ID),
        ledger(by_hand, TransactionType.PAYOUT, 40_000, character_received=MAIN, realm_received=REALM),
        ledger(of_others, TransactionType.PAYOUT, 1_000, character_received=ALT, realm_received=REALM, booster_id=who.id),
        ledger(booked, TransactionType.PAYMENT, 76_500, paid_by_discord_id=ID, paid_by_character=OTHERS, paid_by_realm=REALM),
        ledger(booked, TransactionType.PAYMENT, 13_500, character_received=NAME, realm_received="N/A", payment_method=PaymentMethod.OTHER, notes=KEPT),
        BoosterPayment(booster_id=who.id, admin_id=admin_user.id, amount=26_000, status=PayoutStatus.CONFIRMED, notes=f"To {MAIN}", confirmed_at=now, order_ids=json.dumps([str(done.id)])),
        BoosterPayment(booster_id=booster_user.id, admin_id=who.id, amount=1_000, status=PayoutStatus.CONFIRMED, confirmed_at=now),
        AdvertiserPayment(advertiser_id=who.id, admin_id=admin_user.id, amount=13_500, status="confirmed", confirmed_at=now, notes=f"To {MAIN}",
                          kept_order_id=booked.id, order_ids=json.dumps([str(booked.id)])),
        SLABreach(order_id=done.id, breach_type="start", expected_by=now, resolution_notes=f"{MAIN} was late"),
        Review(order_id=order.id, customer_id=who.id, booster_id=booster_user.id, rating=5, comment=WROTE),
        Review(order_id=done.id, customer_id=customer_user.id, booster_id=who.id, rating=4, comment=f"{MAIN} was great & quick"),
        DisputeEvidence(dispute_id=dispute.id, uploaded_by=booster_user.id, file_url="/uploads/disputes/picture-of-zug.png", file_type="image", description=BOUGHT),
        DisputeEvidence(dispute_id=about_them.id, uploaded_by=who.id, file_url="/uploads/disputes/picture-of-zug.png", file_type="image", description=WROTE),
        DisputeEvidence(dispute_id=about_them.id, uploaded_by=customer_user.id, file_url="/uploads/disputes/of-another.png", file_type="image", description=f"{MAIN} says no"),
        *(OrderScreenshot(order_id=one.id, booster_id=by, image_url=f"/uploads/screenshots/{name}.png", caption=caption, discord_message_id=message, discord_channel_id=message)
          for one, by, name, caption, message in (
              (order, booster_user.id, "picture-of-zug", BOUGHT, None), (done, who.id, "picture-of-zug", WROTE, "777"), (done, booster2_user.id, "of-another", f"{MAIN} leads", None),
        )),
        # What they saved, and how they are found
        SavedCharacter(user_id=who.id, name=ALT, realm=REALM, region="EU", faction="horde"),
        OrderFavorite(user_id=who.id, service_id=test_service.id, name=WROTE, character_name=ALT, character_realm=REALM, faction="horde", region="EU"),
        BoosterCharacter(discord_id=ID, character_name=MAIN, character_realm=REALM, region="EU", faction="horde", payment_character_name=ALT, payment_character_realm=REALM),
        GoldReceiver(region=Region.EU, faction=Faction.HORDE, character_name=OTHERS, character_realm=REALM, advertiser_id=who.id),
        PushSubscription(user_id=who.id, endpoint="https://push-of-zug.test", p256dh_key="k", auth_key="a", user_agent="browser-of-zug"),
        *(BoosterApplication(
            discord_id=one, discord_username=name, character_name=character, character_realm=REALM, region="EU", experience_description=what, hours_per_week=5,
            admin_notes=notes, reviewed_by=who.id,
        ) for one, name, character, what, notes in ((ID, BEFORE, MAIN, WROTE, WROTE), ("912345678901234000", "Another", "Another", "Ten years", f"A friend of {NAME}"))),
        *(AdvertiserApplication(
            discord_id=one, discord_username=name, character_name=character, character_realm=REALM, region="EU", experience_description=what, hours_per_week=5, why_join=what,
            admin_notes=notes,
        ) for one, name, character, what, notes in ((ID, NAME, MAIN, WROTE, None), ("912345678901234000", "Another", "Another", "Gold", f"{MAIN}-{REALM} knows them"))),
        TierHistory(user_id=who.id, old_tier="bronze", new_tier="gold", trigger="admin_override", triggered_by_id=admin_user.id, reason=f"{NAME} sells a lot"),
        CustomerTierHistory(user_id=who.id, old_tier="bronze", new_tier="gold", trigger="admin_override", triggered_by_id=who.id, reason=f"{NAME} buys a lot"),
        CustomerMilestoneAchievement(user_id=who.id, milestone="first_order", order_id=order.id, reward_type="bonus_gold", reward_value=500),
        RaidSeat(order_id=seat.id, run_price_id=price.id, objection=WROTE, returned=0, return_why=f"{BOUGHT} came late"),
        RaidSignup(run_id=run.id, booster_id=who.id, character_name=MAIN, character_realm=REALM, character_class="mage", spec="frost", note=WROTE, status="finished", objection=WROTE),
        RaidSignup(run_id=run.id, booster_id=booster_user.id, character_class="mage", spec="fire", note=f"As {MAIN} says", status="finished", objection=f"{NAME} was not there"),
        # What the app said of them
        note(who.id, order.id, "Yours"), note(admin_user.id, order.id, f"{BOUGHT} waits for {NAME}"), note(friend.id, None, f"{NAME} (their friend) got 5g", title=f"{NAME} waits"),
        # And what it copied of what they wrote
        Notification(user_id=admin_user.id, type=NotificationType.PROGRESS_UPDATE, title=f"A Customer Does Not Agree in {run.name}", url=f"/admin/raids/{run.number}",
                     message=f"{BOUGHT} says that the report of {run.name} (Raid) is not right: “{WROTE}”. Look at it before you close the run."),
        AdminNotice(title="A Customer Does Not Agree", message=f"{BOUGHT} says that it is not right: “{WROTE}”. Look at it", url=f"/admin/raids/{run.number}", call_admins=True),
        note(admin_user.id, order.id, f"{NAME} opened a dispute about order {order.order_number}: {WROTE}. Discord did not open its ticket", title="No Dispute Ticket"),
        note(customer_user.id, done.id, f"Order {done.order_number}: {WROTE} (50%)", title="Progress Update"),
        AdminNotice(title=f"{NAME} applied", message=f"{NAME} · 5,000g · {MAIN}-{REALM}", url="/admin", call_admins=False),
        AuditLog(user_id=who.id, user_name=NAME, user_role="customer", action="user_login", resource_type="user", resource_id=str(who.id), resource_name=NAME, ip_address=IP, user_agent="browser-of-zug"),
        AuditLog(user_id=who.id, user_name=BEFORE, action="order_created", resource_type="order", resource_id=order.order_number, resource_name=f"{order.order_number} - Key",
                 details={"character_name": BOUGHT, "gold": 5}, ip_address=IP6),
        AuditLog(user_id=admin_user.id, user_name="TestAdmin", action="payout_sent", resource_type="booster_payment", resource_id="x", details={"booster_name": NAME, "lines": [f"{MAIN}-{REALM}"]}),
        *(AuditLog(user_id=by.id, user_name=by.discord_username, action=action, resource_type="raid_run", resource_id=run.name, resource_name=f"{run.name} - Raid", details=details)
          for by, action, details in (
              (admin_user, "raid_run_closed", {"given_back": 0, "stays": 40_000, "boosters": {NAME: 26_000, "TestBooster": 13_000}, "seats": {}}),
              (admin_user, "raid_run_reported", {"bosses": "8/8", "note": f"{ALT} left at the second boss"}),
              (who, "raid_run_reported", {"bosses": "8/8", "note": WROTE}), (who, "raid_report_wrong", {"says": WROTE}),
          )),
        AuditLog(user_id=who.id, user_name=NAME, action="payout_amount_flagged", resource_type="booster_payment", resource_id="x", details={"amount": 5, "reason": WROTE}),
        AuditLog(user_id=admin_user.id, user_name="TestAdmin", action="character_linked", resource_type="character", resource_id=ID, resource_name=f"{MAIN}-{REALM}"),
    ])
    await db_session.execute(update(User).where(User.id == friend.id).values(ban_reason=f"As {NAME}", referred_by_code="ZUGFRND"))
    await db_session.commit()
    for one in (who, friend):
        await db_session.refresh(one)
    who.orders = {name: one.id for name, one in (
        ("bought", order), ("custom", custom), ("refused", refused), ("done", done), ("by hand", by_hand), ("booked", booked), ("of others", of_others), ("seat", seat),
    )}
    who.friend = friend
    return who


async def _with(db_session, secrets=SECRETS) -> dict[str, set[str]]:
    """The columns of the database where one of these is written, and which ones."""
    found: dict[str, set[str]] = {}
    for table in Base.metadata.sorted_tables:
        for (row,) in await db_session.execute(text(f'SELECT to_jsonb(one) FROM "{table.name}" AS one')):
            for column, value in row.items():
                shown = str(value).replace("&#x27;", "'").casefold()
                if here := {one for one in secrets if one.casefold() in shown}:
                    found.setdefault(f"{table.name}.{column}", set()).update(here)
    return found


async def _delete(admin_client, who: User):
    return await admin_client.delete(f"/admin/users/{who.id}")


async def _heir(db_session) -> User:
    return await db_session.scalar(select(User).where(User.deleted_at.is_not(None)))


# --------------------------------------------------------------------------------------- nothing of them is left


async def test_nothing_of_them_is_left_in_the_database(zug, admin_client, db_session):
    before = await _with(db_session)
    emptied = {f"{table.name}.{column}" for table, _, values in accounts._emptied(User(id=uuid.uuid4(), discord_id="1"), "2") for column in values}
    # The person of this test has something of theirs in each text that has to be looked at, or it would prove nothing of it
    looked_at = (set(accounts.NAMED) | emptied) & _texts() - {"orders.character_class", "orders.refund_code_digest", "raid_signups.character_realm"}
    unproved = {name for name in looked_at if name not in before and "realm" not in name}
    assert unproved == set()

    answer = await _delete(admin_client, zug)

    assert answer.status_code == 200, answer.text
    assert await _with(db_session) == {}


async def test_what_the_others_wrote_only_loses_the_name(zug, admin_client, admin_user, customer_user, db_session):
    assert (await _delete(admin_client, zug)).status_code == 200

    async def texts(column, *where):
        return sorted(one for one in await db_session.scalars(select(column).where(*where)) if one)

    assert await texts(Notification.message, Notification.user_id.in_([admin_user.id, zug.friend.id]), Notification.title.contains("S")) == [
        f"{DELETED_USER} waits for {DELETED_USER}"]
    assert await texts(Notification.message, Notification.user_id == zug.friend.id) == [f"{DELETED_USER} (their friend) got 5g"]
    assert await texts(Review.comment) == [f"{DELETED_USER} was great & quick"]
    assert await texts(Order.notes, Order.advertiser_id.is_not(None)) == [f"[Booked by advertiser: {DELETED_USER}]\nBe quick"]
    assert await texts(AdminNotice.message) == [
        f"{DELETED_USER} says that it is not right: “Deleted”. Look at it", f"{DELETED_USER} · 5,000g · {DELETED_USER}"]
    details = [one for one in await db_session.scalars(select(AuditLog.details)) if one and "booster_name" in one]
    assert details == [{"booster_name": DELETED_USER, "lines": [DELETED_USER]}]
    snapshots = {one.order_id: one.context_snapshot for one in await db_session.scalars(select(Dispute))}
    left = {"actor_name": DELETED_USER, "reason": f'"{DELETED_USER}" left', "type": "status"}
    assert snapshots == {
        zug.orders["bought"]: {"timeline": [left, {"actor_name": None, "reason": "Deleted"}], "is": 1}, zug.orders["done"]: {"timeline": [left], "is": 1},
    }


async def test_what_they_wrote_goes_from_its_copies_and_the_rest_of_each_one_stays(zug, admin_client, admin_user, customer_user, db_session):
    assert (await _delete(admin_client, zug)).status_code == 200

    lines = await db_session.scalars(select(AuditLog).where(AuditLog.details.is_not(None)).order_by(AuditLog.action))
    assert {(one.action, one.user_name): one.details for one in lines if one.action.startswith(("raid", "payout_amount"))} == {
        ("payout_amount_flagged", DELETED_USER): {"amount": 5, "reason": "Deleted"},
        ("raid_report_wrong", DELETED_USER): {"says": "Deleted"},
        ("raid_run_closed", "TestAdmin"): {"given_back": 0, "stays": 40_000, "boosters": {DELETED_USER: 26_000, "TestBooster": 13_000}, "seats": {}},
        ("raid_run_reported", "TestAdmin"): {"bosses": "8/8", "note": f"{DELETED_USER} left at the second boss"},
        ("raid_run_reported", DELETED_USER): {"bosses": "8/8", "note": "Deleted"},
    }
    done = await db_session.get(Order, zug.orders["done"])
    assert await db_session.scalar(select(Notification.message).where(Notification.title == "Progress Update")) == f"Order {done.order_number}: Deleted (50%)"
    objection, ticket = [await db_session.scalar(select(Notification.message).where(Notification.user_id == admin_user.id, Notification.title.contains(title)))
                         for title in ("Does Not Agree", "No Dispute Ticket")]
    assert objection.startswith(f"{DELETED_USER} says that") and objection.endswith("is not right: “Deleted”. Look at it before you close the run.")
    assert ticket.endswith(": Deleted. Discord did not open its ticket")


@pytest.mark.parametrize("wrote", ["Late", "It's <not> 3 of 8. 50% (or “more”)", "Two\nlines."])
async def test_the_copies_are_found_as_the_app_writes_them(wrote, account, bought, booster_user, admin_user, customer_user, test_service, admin_client, db_session):  # noqa: F811
    """With the functions that write them: another way of saying one is found here."""
    guest, now, tasks = await account("Guest", roles=["customer", "booster"]), _now(), BackgroundTasks()
    run = RaidRun(
        service_id=test_service.id, region=Region.EU, status="completed", start_at=now, cancel_until=now, sales_close_at=now, seats=5, boosters=2,
        leader_id=booster_user.id, leader_extra_bp=0, boosters_rate_bp=6500, created_by_id=admin_user.id,
    )
    db_session.add(run)
    await db_session.flush()
    order, done = [await bought(one, status=OrderStatus.COMPLETED, booster_id=None) for one in (guest, customer_user)]
    dispute = Dispute(order_id=order.id, customer_id=guest.id, category=DisputeCategory.OTHER, subject=wrote, description=wrote, status=DisputeStatus.CLOSED)
    db_session.add_all([
        dispute, RaidSignup(run_id=run.id, booster_id=guest.id, character_class="mage", spec="frost", status="finished", objection=wrote),
        OrderProgress(order_id=done.id, booster_id=guest.id, message=wrote), OrderProgress(order_id=done.id, booster_id=booster_user.id, message="Late, but on our way"),
    ])
    await db_session.commit()
    run = await db_session.scalar(select(RaidRun).options(selectinload(RaidRun.service)).where(RaidRun.id == run.id))
    await tell_objection(db_session, run, guest, wrote, tasks)
    await announce_no_dispute_ticket(db_session, order, guest, dispute, tasks)
    await announce_progress(db_session, done, wrote, None, tasks)
    await announce_progress(db_session, done, "Late, but on our way", 20, tasks)
    assert len([one for one in await db_session.scalars(select(Notification.message)) if wrote in one]) == (5 if wrote == "Late" else 4)

    assert (gone := await _delete(admin_client, guest)).status_code == 200, gone.text

    left = [*await db_session.scalars(select(Notification.message)), *await db_session.scalars(select(AdminNotice.message))]
    assert [one for one in left if wrote in one] == ([f"Order {done.order_number}: Late, but on our way (20%)"] if wrote == "Late" else [])


async def test_two_boosters_of_a_run_who_are_deleted_are_still_two(account, admin_user, admin_client, db_session):  # noqa: F811
    """The line of a run that was closed has what each one earned by their name."""
    leo, eva = await account("Leo"), await account("Eva")
    line = AuditLog(user_id=admin_user.id, action="raid_run_closed", resource_type="raid_run", resource_id="RUN-1", details={
        "boosters": {"Leo": 3, "Ana": 2, "Eva": 1}, "stays": 6,
    })
    db_session.add(line)
    await db_session.commit()

    for one in (leo, eva):
        assert (await _delete(admin_client, one)).status_code == 200

    await db_session.refresh(line)
    assert line.details == {"boosters": {DELETED_USER: 3, "Ana": 2, f"{DELETED_USER} 2": 1}, "stays": 6}


async def test_a_custom_order_is_still_one(zug, admin_client, db_session):
    await _delete(admin_client, zug)

    custom = await db_session.get(Order, zug.orders["custom"], populate_existing=True)
    refused = await db_session.get(Order, zug.orders["refused"], populate_existing=True)

    assert (custom.custom_name, custom.character_name) == ("[Custom] (deleted)", "Deleted")
    assert (refused.notes, refused.payment_rejection_reason) == (None, "Deleted")


# ------------------------------------------------------------------------------------------- what adds up stays


async def _figures(admin_client, web, booster_user, friend) -> dict:  # noqa: F811
    """What the admins and the others read of the gold, with nobody's name. Not /analytics/booster-performance: it lists the boosters of now, and
    whoever stops being one is not in it either."""
    pages = {}
    for path in (
        "/transactions/stats/summary", "/transactions", "/admin/stats", "/admin/booster-earnings", "/admin/advertiser-earnings", "/operations/disputes/stats",
        "/admin/reviews", "/customer/reviews", *(f"/analytics/{one}" for one in (
            "orders", "revenue", "services", "peak-hours", "customers", "advertiser-performance",
        )),
    ):
        answer = await admin_client.get(path)
        pages[path] = answer.json() if answer.status_code == 200 else answer.status_code
    for one in pages["/customer/reviews"]:  # it is no figure: test_the_public_reviews_do_not_say_which_ones_are_of_the_same_booster
        del one["booster_id"]
    pages["affiliate"] = (await web(friend, "GET", "/marketing/affiliate/dashboard")).json()
    return pages


def _without_people(value, ids: dict[str, str]):
    if isinstance(value, dict):
        return {key: _without_people(one, ids) for key, one in value.items() if key not in (
            "comment", "booster_avatar", "customer_avatar", "avatar", "discord_avatar", "notes", "screenshot_url", "is_advertiser", "received_with",
        ) and "discord_id" not in key and "character" not in key and "realm" not in key and not key.startswith("paid_by")}
    if isinstance(value, list):
        return sorted((_without_people(one, ids) for one in value), key=str)
    if isinstance(value, str):
        for old, new in ids.items():
            value = value.replace(old, new)
    return value


async def test_their_gold_names_no_character_once_they_are_deleted(zug, admin_client, db_session):
    """It said "Deleted-Deleted" under "Deleted user", as if it were one, also of a payout with a code, which never had any."""
    db_session.add(Transaction(order_id=zug.orders["done"], type=TransactionType.PAYOUT, gold_amount=26_000, booster_id=zug.id,
                               character_received="Booster Payout", realm_received="N/A"))
    await db_session.commit()

    async def theirs(name: str) -> list[tuple]:
        listed = (await admin_client.get("/transactions", params={"page_size": 100})).json()["transactions"]
        return sorted((one["type"], one["gold_amount"], one["received_with"]) for one in listed if one["received_by"] == name and one["type"] in ("payout", "refund"))

    assert await theirs(NAME) == [
        ("payout", 1_000, f"{ALT}-{REALM}"), ("payout", 26_000, None), ("payout", 40_000, f"{MAIN}-{REALM}"), ("refund", 10_000, f"{BOUGHT}-{REALM}")]
    assert (await _delete(admin_client, zug)).status_code == 200
    assert await theirs(DELETED_USER) == [("payout", 1_000, None), ("payout", 26_000, None), ("payout", 40_000, None), ("refund", 10_000, None)]


async def test_the_figures_are_the_same_under_deleted_user(zug, admin_client, web, booster_user, db_session):  # noqa: F811
    friend = zug.friend
    before = await _figures(admin_client, web, booster_user, friend)
    assert not [path for path, page in before.items() if isinstance(page, int)], before
    rows = {name: await db_session.scalar(text(f'SELECT count(*) FROM "{name}"')) for name in Base.metadata.tables}
    whole = {name.partition(".")[0] for name in accounts.ONLY_THEIRS} | {"order_screenshots", "dispute_evidence", "audit_logs"}

    assert (await _delete(admin_client, zug)).status_code == 200

    heir = await _heir(db_session)
    ids = {str(zug.id): str(heir.id), NAME: DELETED_USER, f"{NAME[:4]}***": f"{DELETED_USER[:4]}***", f"{NAME[:2]}***": f"{DELETED_USER[:2]}***",
           WROTE: "(deleted)"}
    after = await _figures(admin_client, web, booster_user, friend)
    changed = {
        path: (was, now) for path in before
        if (was := json.dumps(_without_people(before[path], ids), sort_keys=True)) != (now := json.dumps(_without_people(after[path], {}), sort_keys=True))
    }
    assert changed == {}
    left = {name: await db_session.scalar(text(f'SELECT count(*) FROM "{name}"')) for name in Base.metadata.tables}
    assert {name: (rows[name], left[name]) for name in rows if name not in whole and rows[name] != left[name]} == {}
    assert (heir.discord_username, heir.roles, heir.total_completed, heir.average_rating, heir.total_advertised_gold, heir.created_at) == (
        DELETED_USER, ["customer"], 2, 4.5, 90_000, zug.created_at)
    assert not heir.discord_id.isdigit() or len(heir.discord_id) < 17  # nobody in Discord has it


async def test_only_the_figures_of_their_account_stay(zug, account, admin_client, db_session):  # noqa: F811
    """What it has besides them is what a new account has: their picture, what they said that they boost, their reasons and their roles go with it,
    and so does a new column."""
    columns = [column.name for column in User.__table__.c if column.name not in {*accounts.FIGURES, "id", "discord_id", "discord_username", "updated_at"}]
    new = await account("New", created_at=zug.created_at, email_order_updates=False, is_guild_member=False)  # the app writes to nobody there
    theirs = {name for name in columns if getattr(zug, name) != getattr(new, name)}
    assert {"discord_avatar", "email", "battle_tag", "booster_bio", "booster_specialties", "roles"} <= theirs

    assert (await _delete(admin_client, zug)).status_code == 200

    heir = await _heir(db_session)
    assert {name for name in columns if getattr(heir, name) != getattr(new, name)} == {"deleted_at", "referral_code"} and heir.referral_code is None


async def test_the_orders_do_not_look_as_if_somebody_had_changed_them(zug, admin_client, db_session):
    def when():
        return select(Order.id, Order.updated_at).order_by(Order.id)

    before = (await db_session.execute(when())).all()
    await _delete(admin_client, zug)
    assert (await db_session.execute(when())).all() == before


async def test_nobody_finds_them_and_nobody_changes_what_stays(zug, admin_client, db_session):
    await _delete(admin_client, zug)
    heir = await _heir(db_session)

    assert not [one for one in (await admin_client.get("/admin/users", params={"page_size": 100})).json() if one["discord_username"] == DELETED_USER]
    for method, path, body in (
        ("PATCH", "", {"battle_tag": "Zug#1234"}), ("POST", "/ban", None), ("DELETE", "", None), ("GET", "/deletion", None), ("DELETE", "", None),
    ):
        for one in (heir.id, zug.id):
            answer = await admin_client.request(method, f"/admin/users/{one}{path}", json=body)
            assert (answer.status_code, answer.json()["detail"]) == (404, "User not found"), (method, path)


# --------------------------------------------------------------------------------------------- the Audit Log


async def test_its_line_does_not_write_their_name_again(zug, admin_client, admin_user, db_session):
    await db_session.execute(update(User).where(User.id == zug.id).values(loyalty_balance=700))
    await db_session.commit()

    await _delete(admin_client, zug)

    line = await db_session.scalar(select(AuditLog).where(AuditLog.action == "user_deleted"))
    assert (line.user_id, line.resource_id, line.resource_name, line.details) == (
        admin_user.id, str(zug.id), DELETED_USER, {"history_kept": True, "balance_lost": 2_200})


async def test_an_affiliate_who_owed_is_deleted_once_an_admin_forgave_it(zug, admin_client, db_session):
    """Nothing is forgotten with the account."""
    await db_session.execute(update(Affiliate).where(Affiliate.user_id == zug.id).values(available_balance=0, owes=2_000))
    await db_session.commit()

    refused = await _delete(admin_client, zug)
    forgiven = await admin_client.post(f"/admin/users/{zug.id}/forgive-debt", json={"owes": 2_000, "reason": "They leave"})
    asked = (await admin_client.get(f"/admin/users/{zug.id}/deletion")).json()
    deleted = await _delete(admin_client, zug)

    assert (refused.status_code, refused.json()["detail"]) == (
        409, f"This account cannot be deleted yet. {NAME} owes 2,000g as an affiliate. Their next commissions pay it, or an admin who has Manage Payments too forgives it in their panel.")
    assert forgiven.status_code == 200 and (asked["open"], asked["balance"]) == ([], 0) and "owes" not in asked
    assert deleted.status_code == 200, deleted.text
    line = await db_session.scalar(select(AuditLog).where(AuditLog.action == "user_deleted"))
    assert line.details == {"history_kept": True}
    # Its line stays, without their name
    line = await db_session.scalar(select(AuditLog).where(AuditLog.action == "debt_forgiven"))
    assert (line.resource_name, line.details) == (DELETED_USER, {"amount": 2_000, "reason": "They leave"})


async def test_the_bot_does_not_hear_it_either(zug, admin_client, told):  # noqa: F811
    """It takes them out of the server, and it needs only their ID."""
    answer = await _delete(admin_client, zug)

    kick, = told.of("user-kick")
    assert kick["discord_id"] == ID and NAME not in str(kick)
    assert NAME in answer.json()["message"]  # the admin who did it reads it once


@pytest.mark.parametrize("answers", [200, None], ids=["the bot is there", "the bot is off"])
async def test_the_application_that_the_staff_sees_in_discord_goes_too(answers, account, admin_client, told, db_session):  # noqa: F811
    """Its message has all that they wrote, and its buttons would answer an application that is not there."""
    guest = await account("Guest", discord_id=ID)
    said = {"discord_id": ID, "discord_username": "Guest", "character_name": MAIN, "character_realm": REALM, "region": "EU"}
    db_session.add_all([
        *(BoosterApplication(**said, experience_description=WROTE, hours_per_week=5, status=status, discord_message_id=message)
          for status, message in ((BoosterApplicationStatus.REJECTED, "551"), (BoosterApplicationStatus.REVIEWING, "552"))),
        AdvertiserApplication(**said, experience_description=WROTE, hours_per_week=5, why_join=WROTE, discord_message_id="553"),
        BoosterApplication(**{**said, "discord_id": "912345678901234000"}, experience_description="Ten years", hours_per_week=5, discord_message_id="554"),
    ])
    await db_session.commit()
    told.refuses.update({"application-result": answers, "advertiser-application-result": answers} if answers is None else {})

    message = (await _delete(admin_client, guest)).json()["message"]

    nobody = {"discord_id": None, "approved": False, "admin_notes": None}
    assert told.of("application-result") == [{**nobody, "discord_message_id": "552"}]
    assert told.of("advertiser-application-result") == [{**nobody, "discord_message_id": "553"}]
    assert message == "Guest has been removed, here and in Discord" + (
        "" if answers else ". Their application is still in its channel of Discord: delete that message by hand")


async def test_the_boosters_still_hear_that_their_order_was_cancelled(account, bought, admin_client, bot_client, db_session):  # noqa: F811
    """An admin cancels it to delete them, and the bot reads it some seconds later. It tells the two sides at once, by this mark."""
    guest = await account("Guest")
    order = await bought(guest, 0, status=OrderStatus.CANCELLED, updated_at=_now())
    db_session.add(OrderTransitionHistory(order_id=order.id, transition_type="status", to_value="cancelled", actor_type="admin"))
    await db_session.commit()

    number = order.order_number
    assert (gone := await _delete(admin_client, guest)).status_code == 200, gone.text
    db_session.expire_all()  # the bot asks later, with another session

    waiting = {one["order_number"]: one["cancellation_dm_sent"] for one in (await bot_client.get("/bot/orders", params={"status": "cancelled"})).json()["orders"]}
    assert waiting == {number: False}


# ----------------------------------------------------------------------------------------------- what is open


@pytest.mark.parametrize("what", [
    "an order", "a seat", "a team", "a roll", "as its advertiser", "a run", "a run to close", "a run without them", "a run that they left", "a dispute", "a dispute of another", "a refund", "a refund with its advertiser",
    "a dispute that gave gold", "a payout", "a payout to confirm", "a payout by hand", "a commission", "a debt", "a debt as an affiliate", "gold of a customer", "a payout that they opened",
])
async def test_not_while_something_is_open(
    what, account, bought, booster_user, customer_user, admin_user, test_service, admin_client, web, db_session,  # noqa: F811
):
    guest, now = await account("Guest", role=UserRole.ADVERTISER, roles=["customer", "booster", "advertiser"]), _now()
    over = {"status": OrderStatus.COMPLETED, "completed_at": now, "booster_id": None}
    says, more = None, []
    if what in ("an order", "as its advertiser"):
        mine = what == "an order"
        order = await bought(guest if mine else customer_user, **{} if mine else {"advertiser_id": guest.id, "advertiser_commission_rate_bp": 1500})
        says = f"An order is not over: {order.order_number}"
    elif what in ("a team", "a roll"):
        order = await bought(customer_user, status=OrderStatus.ROLLING if what == "a roll" else OrderStatus.CONFIRMED, required_boosters=2)
        more = [OrderRoll(order_id=order.id, booster_id=guest.id, roll_value=5)] if what == "a roll" else [
            OrderBooster(order_id=order.id, booster_id=guest.id, role=BoosterRole.HEALER, status=OrderBoosterStatus.INVITED)]
        says = f"An order is not over: {order.order_number}"
    elif what in ("a seat", "a run", "a run to close", "a run without them", "a run that they left"):
        # The report can still say that they finished it, also if they did not come or left
        run_is, they = {
            "a run": ("scheduled", "applied"), "a run to close": ("completed", "finished"), "a run without them": ("in_progress", "absent"),
            "a run that they left": ("reported", "left"),
        }.get(what, ("scheduled", None))
        run = RaidRun(
            service_id=test_service.id, region=Region.EU, status=run_is, start_at=now, cancel_until=now, sales_close_at=now,
            seats=5, boosters=2, leader_extra_bp=0, boosters_rate_bp=6500, created_by_id=admin_user.id,
        )
        db_session.add(run)
        await db_session.flush()
        if what != "a run":
            seat = await bought(guest if what == "a seat" else customer_user, raid_run_id=run.id, booster_id=None)
        says = f"A raid run that they go to as a booster is not over: RUN-{run.number}"
        if what == "a seat":
            says = f"Their seat in a raid run is not over: RUN-{run.number} ({seat.order_number})"
        else:
            more = [RaidSignup(run_id=run.id, booster_id=guest.id, character_class="mage", spec="frost", status=they)]
    elif what in ("a dispute", "a dispute of another"):
        order = await bought(guest if what == "a dispute" else customer_user, **over)
        more = [
            Dispute(order_id=order.id, customer_id=order.customer_id, category=DisputeCategory.OTHER, subject="Late", description="Nobody came", assigned_to=None if what == "a dispute" else guest.id),
        ]
        says = f"A dispute is not solved: {order.order_number}"
    elif what in ("a refund", "a refund with its advertiser"):
        with_them = {"advertiser_id": booster_user.id, "advertiser_commission_rate_bp": 1500, "advertiser_collects": True, "payment_submitted_at": now, "gold_paid": 0}
        order = await bought(guest, status=OrderStatus.CANCELLED, **with_them if what != "a refund" else {})
        says = f"A refund is not over: {order.order_number}"
    elif what == "a dispute that gave gold":
        order = await bought(guest, **over)
        more = [Dispute(order_id=order.id, customer_id=guest.id, category=DisputeCategory.OTHER, subject="Late", description="Nobody came", status=DisputeStatus.RESOLVED,
                        resolution_type=DisputeResolution.PARTIAL_REFUND, refund_amount=5_000, refund_balance=0, resolved_at=now)]
        says = f"A dispute gave gold back, and nobody has written it down as a refund: {order.order_number}"
    elif what in ("a payout", "a payout to confirm"):
        order = await bought(customer_user, **over)
        more = [OrderBooster(order_id=order.id, booster_id=guest.id, role=BoosterRole.LEAD, status=OrderBoosterStatus.COMPLETED, payout_amount=6_500, completed_at=now)]
        says = "6,500g that they earned as a booster is not paid"
        if what != "a payout":
            more.append(BoosterPayment(booster_id=guest.id, admin_id=admin_user.id, amount=6_500, status=PayoutStatus.AWAITING_CONFIRMATION, sent_at=now, order_ids=json.dumps([str(order.id)])))
            says = "A payout of 6,500g waits for them to confirm it, or to be sent"
    elif what == "a payout by hand":
        order = await bought(customer_user, **{**over, "booster_id": guest.id})
        says = f"Nobody has written down their payout: {order.order_number}"
    elif what == "a commission":
        await bought(customer_user, 100_000, **over, advertiser_id=guest.id, advertiser_commission_rate_bp=1500)
        says = "15,000g of their commissions is not paid"
    elif what == "a debt":
        order = await bought(customer_user, 100_000, status=OrderStatus.CANCELLED, gold_paid=0, booster_id=None, advertiser_id=guest.id, advertiser_commission_rate_bp=1500)
        more = [AdvertiserPayment(advertiser_id=guest.id, admin_id=admin_user.id, amount=15_000, status="confirmed", confirmed_at=now, kept_order_id=order.id, order_ids=json.dumps([str(order.id)]))]
        says = "Guest owes 15,000g. See Advertiser Payouts"
    elif what == "a debt as an affiliate":
        more = [Affiliate(user_id=guest.id, referral_code="GUESTCODE", owes=1_250_000)]
        says = "Guest owes 1,250,000g as an affiliate. Their next commissions pay it, or an admin who has Manage Payments too forgives it in their panel"
    elif what == "gold of a customer":
        await bought(customer_user, 100_000, status=OrderStatus.CANCELLED, gold_paid=0, booster_id=None, advertiser_id=guest.id, advertiser_commission_rate_bp=1500,
                     advertiser_collects=True, payment_submitted_at=now)
        says = "Guest has 100,000g of 1 customer. See Advertiser Payouts"
    else:
        more = [BoosterPayment(booster_id=booster_user.id, admin_id=guest.id, amount=1_000, status=PayoutStatus.PENDING)]
        says = "A payout that they opened for somebody is not over"
    db_session.add_all(more)
    await db_session.commit()

    asked = (await admin_client.get(f"/admin/users/{guest.id}/deletion")).json()
    refused = await _delete(admin_client, guest)

    assert asked["open"] == [says]
    assert (refused.status_code, refused.json()["detail"]) == (409, f"This account cannot be deleted yet. {says}.")
    kept = await db_session.get(User, guest.id, populate_existing=True)
    assert (kept.discord_username, kept.deleted_at) == ("Guest", None)


async def test_everything_that_is_open_is_said_at_once(account, bought, admin_client, db_session):  # noqa: F811
    guest = await account("Guest", loyalty_balance=300)
    orders = [await bought(guest) for _ in range(7)]
    cancelled = await bought(guest, status=OrderStatus.CANCELLED)

    asked = (await admin_client.get(f"/admin/users/{guest.id}/deletion")).json()

    first = ", ".join(sorted(one.order_number for one in orders)[:5])
    assert asked == {
        "open": [f"Orders are not over: {first} and 2 more", f"A refund is not over: {cancelled.order_number}"], "has_history": True, "balance": 300,
        # What opens each number that it says, and only those
        "orders": {one.order_number: str(one.id) for one in (*sorted(orders, key=lambda one: one.order_number)[:5], cancelled)},
    }


async def test_the_order_of_a_seat_can_be_opened_too(account, bought, admin_user, admin_client, test_service, db_session):  # noqa: F811
    """The line names its raid run and its order. The run is opened by its number, so nothing else is needed for it."""
    guest, now = await account("Guest"), _now()
    run = RaidRun(
        service_id=test_service.id, region=Region.EU, status="scheduled", start_at=now, cancel_until=now, sales_close_at=now, seats=5, boosters=2,
        leader_extra_bp=0, boosters_rate_bp=6500, created_by_id=admin_user.id,
    )
    db_session.add(run)
    await db_session.flush()
    seat = await bought(guest, raid_run_id=run.id, booster_id=None)

    asked = (await admin_client.get(f"/admin/users/{guest.id}/deletion")).json()

    assert asked["open"] == [f"Their seat in a raid run is not over: RUN-{run.number} ({seat.order_number})"]
    assert asked["orders"] == {seat.order_number: str(seat.id)}


async def test_what_is_over_does_not_stop_it(zug, admin_client):
    """Everything of theirs is done, paid and solved."""
    asked = await admin_client.get(f"/admin/users/{zug.id}/deletion")

    assert asked.json() == {"open": [], "orders": {}, "has_history": True, "balance": 1_500}


# ------------------------------------------------------------------------------------------ who, and by whom


async def test_only_with_the_permission_of_the_users(account, web, db_session):  # noqa: F811
    guest = await account("Guest")
    for permissions, allowed in (([one for one in ALL_PERMISSIONS if one != MANAGE_USERS], False), ([MANAGE_USERS], True)):
        admin = await account("Boss", role=UserRole.ADMIN, roles=["customer", "admin"], admin_permissions=permissions)
        for method, path in (("GET", "/deletion"), ("DELETE", "")):
            answer = await web(admin, method, f"/admin/users/{guest.id}{path}")
            assert (answer.status_code == 200) == allowed, answer.text


async def test_not_an_admin_nor_the_owner_nor_oneself(account, admin_client, admin_user, monkeypatch, db_session):  # noqa: F811
    boss = await account("Boss", role=UserRole.ADMIN, roles=["customer", "admin"], admin_permissions=[])
    owner = await account("Owner")
    monkeypatch.setattr(get_settings(), "owner_discord_id", owner.discord_id)
    for who, code, why in (
        (boss, 400, "Cannot delete an admin"), (admin_user, 400, "Cannot delete yourself"),
        (owner, 403, "This is the account of the owner of the website, and only they can change it"),
    ):
        for method, path in (("GET", "/deletion"), ("DELETE", "")):
            refused = await admin_client.request(method, f"/admin/users/{who.id}{path}")
            assert (refused.status_code, refused.json()["detail"]) == (code, why)


# ------------------------------------------------------------------------------------------ all of it or nothing


async def test_a_failure_leaves_the_account_whole(zug, admin_client, db_session, monkeypatch):
    before = await _with(db_session)
    ended = accounts._pointing

    def fails():
        if before:
            raise RuntimeError("The database went away")
        return ended()

    monkeypatch.setattr(accounts, "_pointing", fails)
    monkeypatch.setattr(users, "has_history", lambda db, user: asyncio.sleep(0, True))
    await db_session.commit()
    nested = await db_session.begin_nested()
    with pytest.raises(RuntimeError):
        await users.delete_user(zug.id, await db_session.scalar(select(User).where(User.discord_username == "TestAdmin")), db_session)
    await nested.rollback()

    assert await _with(db_session) == before


async def test_an_order_that_they_make_at_that_moment_is_of_nobody(session_factory, admin_user, test_service):
    """The deletion came first: the order waits, and then there is no such account. It used to be the other way round only."""
    guest = uuid.uuid4()
    order = _new_order(guest, test_service.id, ends_in_seconds=None)
    async with session_factory() as db:
        db.add(User(id=guest, discord_id=f"9{uuid.uuid4().int % 10**17:017d}", discord_username="Guest", role=UserRole.CUSTOMER, roles=["customer"]))
        await db.flush()
        db.add(SavedCharacter(user_id=guest, name=ALT, realm=REALM, region="EU", faction="horde"))
        done = _new_order(guest, test_service.id, ends_in_seconds=None)
        done.status = OrderStatus.COMPLETED
        done.total_gold = done.gold_paid = 0
        db.add(done)
        await db.commit()
    try:
        async with session_factory() as deleting, session_factory() as ordering:
            who = await accounts.lock_account(deleting, guest)
            await accounts.delete_account(deleting, who)
            ordering.add(order)
            late = asyncio.create_task(ordering.flush())
            waited, _ = await asyncio.wait({late}, timeout=1)
            assert not waited
            await deleting.commit()
            with pytest.raises(Exception, match="is not present in table \"users\"|users"):
                await asyncio.wait_for(late, timeout=10)
            await ordering.rollback()
        async with session_factory() as db:
            assert await db.scalar(select(func.count()).select_from(Order).where(Order.id == order.id)) == 0
            assert (await db.scalar(select(User.discord_username).join(Order, Order.customer_id == User.id).where(Order.id == done.id))) == DELETED_USER
    finally:
        async with session_factory() as db:
            heirs = select(Order.customer_id).where(Order.id == done.id).scalar_subquery()
            ids = [one for one in (await db.scalars(select(User.id).where(User.id.in_(heirs) | (User.id == guest)))).all()]
            await db.execute(delete(Order).where(Order.id.in_([order.id, done.id])))
            await db.execute(delete(SavedCharacter).where(SavedCharacter.user_id.in_(ids)))
            await db.execute(delete(User).where(User.id.in_(ids)))
            await db.commit()


async def test_a_friend_whose_order_ends_at_that_moment_does_not_block_it(session_factory, together):  # noqa: F811
    """The end of the order keeps what the two were promised and then their accounts. The deletion waits there too, without the account: each
    one would wait for the other."""
    ana, leo = await together.person("Ana"), await together.person("Leo")
    await together.brings(ana, leo)
    order = await together.order(leo)
    async with session_factory() as ending, session_factory() as deleting:
        await ending.execute(select(Referral.id).where(Referral.referred_id == leo.id).with_for_update())
        late = asyncio.create_task(accounts.lock_account(deleting, ana.id))
        assert await _waits(late)
        assert await asyncio.wait_for(pay_reward(ending, await ending.get(Order, order.id)), timeout=10) == 10_000
        await ending.commit()
        assert (await asyncio.wait_for(late, timeout=10)).loyalty_balance == 10_000
        await deleting.rollback()


async def test_two_admins_at_once_delete_them_once(session_factory, admin_user):
    guest = uuid.uuid4()
    async with session_factory() as db:
        db.add(User(id=guest, discord_id=f"9{uuid.uuid4().int % 10**17:017d}", discord_username="Guest", role=UserRole.CUSTOMER, roles=["customer"]))
        await db.commit()
    try:
        async with session_factory() as one, session_factory() as other:
            answers = await asyncio.gather(*(users.delete_user(guest, admin_user, db) for db in (one, other)), return_exceptions=True)
            await one.rollback()
            await other.rollback()
        assert sorted(getattr(one, "status_code", 200) for one in answers) == [200, 404]
        async with session_factory() as db:
            assert await db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.resource_id == str(guest))) == 1
    finally:
        async with session_factory() as db:
            await db.execute(delete(AuditLog).where(AuditLog.resource_id == str(guest)))
            await db.execute(delete(User).where(User.id == guest))
            await db.commit()


# ---------------------------------------------------------------------------------------------- if they come back


async def test_if_they_come_back_they_are_somebody_new(zug, admin_client, bot_client, web, db_session):  # noqa: F811
    token = zug  # their page is still open
    await _delete(admin_client, zug)

    assert (await web(token, "GET", "/auth/me")).status_code == 404
    made = await bot_client.post(f"/bot/users/{ID}/referral", json={"discord_username": NAME, "discord_avatar": None})
    assert made.status_code == 200, made.text

    new = await db_session.scalar(select(User).where(User.discord_id == ID))
    heir = await _heir(db_session)
    assert new.id not in (zug.id, heir.id) and new.loyalty_balance == 0 and new.referral_code != "ZUGFRND"
    assert (await web(new, "GET", "/orders/")).json()["orders"] == []
    assert await db_session.scalar(select(func.count()).select_from(Order).where(Order.customer_id == new.id)) == 0


async def test_somebody_called_like_a_word_of_ours_goes_from_the_notice_of_their_refund(  # noqa: F811
    account, bought, admin_user, admin_client, test_service, db_session,
):
    """"Gold" stays in what is not about them. That notice opens the list of the refunds, and the page says whose it is: an order, or a run
    with the seats of several."""
    before, now = _now() - timedelta(days=9), _now()
    db_session.add(AdminNotice(title="Hi", message="5,000g of Gold", url="/admin", call_admins=False, created_at=before))
    guest = await account("Gold")
    run = RaidRun(
        service_id=test_service.id, region=Region.EU, status="completed", start_at=now, cancel_until=now, sales_close_at=now, seats=5, boosters=2,
        leader_extra_bp=0, boosters_rate_bp=6500, created_by_id=admin_user.id, told=["over"], ended_at=now,
    )
    db_session.add(run)
    await db_session.flush()
    order = await bought(guest, 5_000, status=OrderStatus.CANCELLED, booster_id=None, gold_paid=0)
    await bought(guest, 5_000, status=OrderStatus.CANCELLED, booster_id=None, gold_paid=0, raid_run_id=run.id)
    page = "/admin/payments/transactions?refund="
    db_session.add_all([one for which in (order.order_number, run.name, "WOW-OTHER", "RUN-99999") for one in (
        Notification(user_id=admin_user.id, type=NotificationType.PROGRESS_UPDATE, title="Gold to Give Back", message=f"{which} (Gold) 5,000g", url=page + which),
        AdminNotice(title="Gold to Give Back", message=f"{which} (Gold) 5,000g", url=page + which, call_admins=True),
    )])
    await db_session.commit()

    assert (gone := await _delete(admin_client, guest)).status_code == 200, gone.text

    for table in (Notification, AdminNotice):
        assert set(await db_session.scalars(select(table.message).where(table.url.startswith(page)))) == {
            *(f"{which} ({DELETED_USER}) 5,000g" for which in (order.order_number, run.name)), *(f"{which} (Gold) 5,000g" for which in ("WOW-OTHER", "RUN-99999"))}


async def test_a_name_that_an_older_deletion_left_behind_goes_too(account, admin_user, admin_client, db_session):  # noqa: F811
    """Deleting an account used to leave its name in the Audit Log, with the address of each sign-in. It is not a word of before they came."""
    now, day = _now(), timedelta(days=1)
    db_session.add_all([
        AuditLog(user_name=NAME, user_role="customer", action="user_login", resource_type="user", resource_id="x", resource_name=NAME, ip_address=IP, user_agent="browser-of-zug", created_at=now - 9 * day),
        AuditLog(user_id=admin_user.id, user_name="TestAdmin", action="user_deleted", resource_type="user", resource_id="x", resource_name=NAME, created_at=now - 8 * day),
        AuditLog(user_name="System", action="referral_reward_paid", resource_type="user", ip_address="198.51.100.1", created_at=now - 9 * day),
        AdminNotice(title="Hi", message=f"{NAME} applied", url="/admin", call_admins=False, created_at=now - 8 * day),
    ])
    guest = await account(NAME, discord_id=ID, created_at=now - day)
    db_session.add(Notification(user_id=admin_user.id, type=NotificationType.ORDER_CREATED, title="Hi", message=f"{NAME} is here"))
    await db_session.commit()

    assert (gone := await _delete(admin_client, guest)).status_code == 200, gone.text

    assert await _with(db_session) == {}
    assert await db_session.scalar(select(AuditLog.ip_address).where(AuditLog.user_name == "System")) == "198.51.100.1"


async def test_the_sync_of_the_roles_does_not_make_them_again(account, admin_client, db_session, monkeypatch):  # noqa: F811
    """It read who is in the server before the bot took them out of there."""
    monkeypatch.setattr(auth.settings, "booster_role_id", "50")
    guest = await account("Guest", roles=["customer", "booster"], role=UserRole.BOOSTER)
    everybody = {one: {"user": {"id": one, "username": f"user-{one}", "avatar": None}, "roles": ["50"]} for one in (guest.discord_id, "912345678901234002")}
    await _delete(admin_client, guest)
    try:
        await main.sync_guild_roles(db_session, everybody)

        made = await db_session.scalars(select(User.discord_id).where(User.discord_id.in_(everybody)))
        assert made.all() == ["912345678901234002"]
    finally:
        await redis_client.delete(accounts._just_deleted(guest.discord_id))


async def test_the_friend_still_gets_what_they_were_promised(zug, bought, admin_client, db_session):  # noqa: F811
    """And nobody is given balance in an account that is of nobody."""
    await _delete(admin_client, zug)
    order = await bought(zug.friend, 100_000)

    assert (await admin_client.post(f"/orders/{order.id}/complete")).status_code == 200

    heir = await _heir(db_session)
    await db_session.refresh(heir)
    assert await db_session.scalar(select(User.loyalty_balance).where(User.id == zug.friend.id)) == 10_000
    assert heir.loyalty_balance == 0


async def test_a_reward_that_only_one_of_the_two_got_counts_once(zug, bought, admin_client, told, db_session):  # noqa: F811
    """One that was given before counts for the two. The friend does not read that the other one got it too, and nobody is told in the name of
    who is gone."""
    eva = User(id=uuid.uuid4(), discord_id="912345678901234001", discord_username="Eva", role=UserRole.CUSTOMER, roles=["customer"])
    db_session.add(eva)
    await db_session.flush()
    db_session.add(Referral(referrer_id=zug.id, referred_id=eva.id, referral_code="ZUGFRND", reward_rate_bp=1000, reward_limit=50_000, reward_claimed=True, reward_amount=7_000))
    await db_session.commit()
    before = await platform_earnings(db_session)
    await _delete(admin_client, zug)
    assert await platform_earnings(db_session) == before
    order = await bought(zug.friend, 100_000)
    told.clear()

    assert (await admin_client.post(f"/orders/{order.id}/complete")).status_code == 200

    share = await db_session.scalar(select(func.sum(OrderBooster.payout_amount)).where(OrderBooster.order_id == order.id))
    assert await platform_earnings(db_session) == before + 100_000 - share - 10_000
    heir = await _heir(db_session)
    said = (await db_session.execute(select(Notification.user_id, Notification.message).where(Notification.type == NotificationType.REFERRAL_REWARD))).all()
    assert said == [(zug.friend.id, "You got 10,000g for your order. It is in your milestone balance, which pays your next orders.")]
    assert heir.discord_id not in json.dumps(list(told))


async def test_nobody_is_asked_for_the_opinion_of_who_is_gone(zug, admin_client, db_session):
    """Each day for a week, about the last order that they did not review."""
    asked = {one.id for one in await get_orders_needing_reminder(db_session)}
    assert zug.orders["custom"] in asked

    await _delete(admin_client, zug)

    left = {one.id for one in await get_orders_needing_reminder(db_session)}
    assert zug.orders["custom"] not in left and zug.orders["of others"] in left


async def test_an_account_without_history_goes_whole(account, admin_client, db_session):  # noqa: F811
    """Its applications and its character stayed."""
    guest = await account(NAME, discord_id=ID, loyalty_balance=5)
    db_session.add_all([
        SavedCharacter(user_id=guest.id, name=ALT, realm=REALM, region="EU", faction="horde"),
        BoosterCharacter(discord_id=ID, character_name=MAIN, character_realm=REALM, region="EU", faction="horde"),
        BoosterApplication(discord_id=ID, discord_username=NAME, character_name=MAIN, character_realm=REALM, region="EU", experience_description=WROTE, hours_per_week=5),
        AuditLog(user_id=guest.id, user_name=NAME, action="user_login", resource_type="user", resource_id=str(guest.id), resource_name=NAME, ip_address=IP),
    ])
    await db_session.commit()
    asked = (await admin_client.get(f"/admin/users/{guest.id}/deletion")).json()

    assert (gone := await _delete(admin_client, guest)).status_code == 200, gone.text

    assert asked == {"open": [], "orders": {}, "has_history": False, "balance": 5}
    assert (await _with(db_session), await _heir(db_session)) == ({}, None)
    lines = (await db_session.scalars(select(AuditLog).where(AuditLog.resource_id == str(guest.id)).order_by(AuditLog.created_at))).all()
    assert [(one.action, one.user_name, one.resource_name) for one in lines] == [
        ("user_login", DELETED_USER, DELETED_USER), ("user_deleted", "TestAdmin", DELETED_USER)]


# --------------------------------------------------------------------------------------------------- their words


@pytest.mark.parametrize("name", ["gold", "order", "is"])
async def test_a_name_that_is_a_word_does_not_spoil_what_is_of_others(name, account, bought, admin_user, admin_client, db_session):  # noqa: F811
    """The texts of before they came say so. What is about them loses it all the same."""
    now = _now()
    guest = await account(name, created_at=now - timedelta(days=1))
    order = await bought(guest, status=OrderStatus.COMPLETED, booster_id=None)
    about, of_others, details = f"{name} waits", "Your gold is on its way, and the order is over", {"gold": 5, "source": "order", "who": name}
    db_session.add_all([
        Notification(user_id=admin_user.id, type=NotificationType.ORDER_CREATED, title="Hi", message=of_others, created_at=now - timedelta(days=9)),
        Notification(user_id=admin_user.id, type=NotificationType.ORDER_CREATED, title="Hi", message=of_others),
        Notification(user_id=admin_user.id, order_id=order.id, type=NotificationType.ORDER_CREATED, title="Hi", message=about),
        AuditLog(user_id=admin_user.id, action="payout_made", resource_type="order", resource_id=str(order.id), details=details),
    ])
    await db_session.commit()

    assert (gone := await _delete(admin_client, guest)).status_code == 200, gone.text

    assert (await db_session.scalars(select(Notification.message).where(Notification.user_id == admin_user.id, Notification.title == "Hi", Notification.order_id.is_(None)))).all() == [of_others] * 2
    assert await db_session.scalar(select(Notification.message).where(Notification.order_id == order.id, Notification.title == "Hi")) == f"{DELETED_USER} waits"
    line = await db_session.scalar(select(AuditLog).where(AuditLog.resource_id == str(order.id), AuditLog.action == "payout_made"))
    assert set(line.details) == {"gold", "source", "who"} and line.details["who"] == DELETED_USER


async def _records_of_others(db_session, admin_user, customer_user, bought) -> dict[str, str]:  # noqa: F811
    """The number of an order, what an admin did with its gold and a character that other people talk of. None is about whoever goes."""
    order = await bought(customer_user, status=OrderStatus.COMPLETED, order_number="WOW-000123", notes="gold first, refund later")
    db_session.add_all([
        AuditLog(user_id=admin_user.id, user_name="TestAdmin", action="refund_sent", resource_type="other", resource_id="x", resource_name="WOW-000123 - gold", details={
            "note": "TestAdmin gave the gold of the refund of WOW-000123", "says": "Follow-up: one-click, PAY-ABC234XY. Follow-Up",
        }),
        AdminNotice(title="A refund", message="WOW-000123: a refund of the gold, says TestAdmin", url="/admin", call_admins=False),
    ])
    await db_session.commit()

    async def read() -> dict[str, str]:
        line = await db_session.scalar(select(AuditLog).where(AuditLog.action == "refund_sent").execution_options(populate_existing=True))
        notice = await db_session.scalar(select(AdminNotice).where(AdminNotice.title == "A refund").execution_options(populate_existing=True))
        notes = await db_session.scalar(select(Order.notes).where(Order.id == order.id))
        return {"notes": notes, "line": f"{line.user_name} {line.resource_name} {line.details}", "notice": f"{notice.title} {notice.message}"}
    return read


@pytest.mark.parametrize("theirs", [
    {"battle_tag": "gold"}, {"battle_tag": "TestAdmin"}, {"battle_tag": "refund"}, {"battle_tag": "WOW-000123"}, {"email": "gold"}, {"email": "TestAdmin"},
    {"character": ("WOW", "000123")}, {"character": ("wow", "000123")}, {"character": ("one", "click")}, {"character": ("PAY", "ABC234XY")},
    {"character": ("Follow", "up")}, {"character": ("Follow", "Up")},
], ids=str)
async def test_what_somebody_calls_themselves_takes_nothing_out_of_the_records_of_others(  # noqa: F811
    theirs, account, bought, admin_user, customer_user, admin_client, db_session,
):
    """An account of before can have any text there, and an order takes any name for a character."""
    read = await _records_of_others(db_session, admin_user, customer_user, bought)
    before = await read()
    character = theirs.get("character")
    guest = await account("Guest", **{key: value for key, value in theirs.items() if key != "character"}, created_at=_now() + timedelta(seconds=1))
    if character:
        db_session.add(SavedCharacter(user_id=guest.id, name=character[0], realm=character[1], region="EU", faction="horde"))
        await db_session.commit()

    assert (gone := await _delete(admin_client, guest)).status_code == 200, gone.text

    assert await read() == before


async def _what_is_said_of(character: str, admin_user, db_session):
    """A line of the Audit Log that is about nobody, and what it says now."""
    line = AuditLog(user_id=admin_user.id, action="payout_sent", resource_type="other", resource_id="x", details={"lines": [f"5,000g to {character}"]})
    db_session.add(line)
    await db_session.commit()

    async def read() -> list[str]:
        await db_session.refresh(line)
        return line.details["lines"]
    return read


@pytest.mark.parametrize("whose", ["who saved it", "a booster", "who ordered for it", "the platform", "nobody else"])
async def test_the_character_of_somebody_else_stays_in_what_is_said_of_them(whose, account, bought, customer_user, admin_user, admin_client, db_session):  # noqa: F811
    """Two people can save the same one. It is written after they came, so it is no old word."""
    guest = await account("Guest", created_at=_now() - timedelta(days=1))
    db_session.add(SavedCharacter(user_id=guest.id, name="Goldbank", realm="Kazzak", region="EU", faction="horde"))
    if whose == "who ordered for it":
        await bought(customer_user, character_name="goldbank", character_realm="Kazzak")
    elif whose != "nobody else":
        db_session.add({
            "who saved it": lambda: SavedCharacter(user_id=customer_user.id, name="Goldbank", realm="kazzak", region="EU", faction="horde"),
            "a booster": lambda: BoosterCharacter(discord_id="900000000000000077", character_name="Goldbank", character_realm="Kazzak", region="EU", faction="horde"),
            "the platform": lambda: GoldReceiver(region=Region.EU, faction=Faction.HORDE, character_name="Goldbank", character_realm="Kazzak"),
        }[whose]())
    read = await _what_is_said_of("Goldbank-Kazzak", admin_user, db_session)

    assert (gone := await _delete(admin_client, guest)).status_code == 200, gone.text

    assert await read() == [f"5,000g to {DELETED_USER if whose == 'nobody else' else 'Goldbank-Kazzak'}"]


async def test_a_word_that_is_no_tag_still_goes_from_what_is_about_them(account, bought, admin_user, admin_client, db_session):  # noqa: F811
    guest = await account("Guest", battle_tag="Thrallson", email="not an email")
    order = await bought(guest, status=OrderStatus.COMPLETED, booster_id=None)
    db_session.add(Notification(user_id=admin_user.id, order_id=order.id, type=NotificationType.ORDER_CREATED, title="Hi", message="Thrallson waits, not an email"))
    await db_session.commit()

    assert (gone := await _delete(admin_client, guest)).status_code == 200, gone.text

    assert await db_session.scalar(select(Notification.message).where(Notification.order_id == order.id, Notification.title == "Hi")) == f"{DELETED_USER} waits, {DELETED_USER}"


async def test_the_public_reviews_do_not_say_which_ones_are_of_the_same_booster(zug, admin_client, client, booster_user):
    before = (await client.get("/customer/reviews")).json()
    assert {one["booster_id"] for one in before} == {str(zug.id), str(booster_user.id)}

    assert (await _delete(admin_client, zug)).status_code == 200

    after = {one["booster_name"]: one["booster_id"] for one in (await client.get("/customer/reviews")).json()}
    assert after == {DELETED_USER: None, "TestBooster": str(booster_user.id)}


@pytest.mark.parametrize("name", ["request", "commission", "payment", "bot"])
async def test_a_name_that_is_a_word_does_not_break_what_the_app_reads_back(name, account, bought, customer_user, admin_user, admin_client, db_session):  # noqa: F811
    """Some texts say what an order or its gold is. They are in what is about them, where a name goes also if it is a word."""
    guest = await account(name, roles=["customer", "advertiser"])
    over = {"status": OrderStatus.COMPLETED, "booster_id": None, "advertiser_id": guest.id, "advertiser_commission_rate_bp": 0}
    order = await bought(customer_user, 0, **over, service_id=None, notes=f"Custom Request: a {name}\n\n[Booked by advertiser: {name}]\n")
    cancelled = await bought(customer_user, 0, **{**over, "status": OrderStatus.CANCELLED})
    db_session.add_all([
        *(Transaction(order_id=order.id, type=TransactionType.PAYMENT, gold_amount=5, character_received=name, realm_received="N/A", payment_method=PaymentMethod.OTHER,
                      confirmed_by=admin_user.id, notes=notes) for notes in (KEPT, WITHOUT_CODE, f"From {name}")),
        *(OrderTransitionHistory(order_id=cancelled.id, transition_type="status", to_value="cancelled", actor_type="admin", actor_id=actor, reason=reason)
          for actor, reason in ((admin_user.id, UNPAID_REASON), (guest.id, FROM_DISCORD), (guest.id, f"The {name} did not come"))),
    ])
    await db_session.commit()

    assert (gone := await _delete(admin_client, guest)).status_code == 200, gone.text

    kept = await db_session.get(Order, order.id, populate_existing=True)
    assert (kept.custom_name, kept.notes) == (f"[Custom] a {DELETED_USER}", f"Custom Request: a {DELETED_USER}\n\n[Booked by advertiser: {DELETED_USER}]\n")
    assert set(await db_session.scalars(select(Transaction.notes).where(Transaction.order_id == order.id))) == {KEPT, WITHOUT_CODE, f"From {DELETED_USER}"}
    assert set(await db_session.scalars(select(OrderTransitionHistory.reason).where(OrderTransitionHistory.order_id == cancelled.id))) == {
        UNPAID_REASON, FROM_DISCORD, "Deleted"}


async def test_a_payout_is_about_who_it_pays(account, admin_user, admin_client, db_session):  # noqa: F811
    """Its line in the Audit Log has the id of the payout and their name, and a name that is a word goes only from what is about them."""
    now = _now()
    db_session.add(Notification(user_id=admin_user.id, type=NotificationType.ORDER_CREATED, title="Hi", message="Some gold came", created_at=now - timedelta(days=9)))
    guest = await account("gold", created_at=now - timedelta(days=1))
    payouts = [
        BoosterPayment(booster_id=guest.id, admin_id=admin_user.id, amount=5, status=PayoutStatus.CONFIRMED, confirmed_at=now),
        AdvertiserPayment(advertiser_id=guest.id, admin_id=admin_user.id, amount=5, status="cancelled"),
    ]
    db_session.add_all(payouts)
    await db_session.flush()
    db_session.add_all(AuditLog(
        user_id=admin_user.id, action="payout_sent", resource_type="payment", resource_id=str(one.id), resource_name="gold", details={"booster_name": "gold"},
    ) for one in payouts)
    await db_session.commit()

    assert (gone := await _delete(admin_client, guest)).status_code == 200, gone.text

    lines = await db_session.execute(select(AuditLog.resource_name, AuditLog.details).where(AuditLog.action == "payout_sent"))
    assert [tuple(line) for line in lines] == [(DELETED_USER, {"booster_name": DELETED_USER})] * 2


@pytest.mark.parametrize("text_, left", [
    ("leo leo.smith leonard aleo x.leo", "Deleted user leo.smith leonard aleo x.leo"), ("Ask leo. Or @leo, or (leo)!", "Ask Deleted user. Or @Deleted user, or (Deleted user)!"),
    ("leo&#x27;s", "Deleted user&#x27;s"),
])
async def test_only_a_whole_name_is_taken_out(text_, left, account, admin_user, admin_client, db_session):  # noqa: F811
    guest = await account("leo")
    row = AdminNotice(title="T" * 195 + " leo", message=text_, url="/admin", call_admins=False)
    db_session.add(row)
    await db_session.commit()

    assert (gone := await _delete(admin_client, guest)).status_code == 200, gone.text

    await db_session.refresh(row)
    assert row.message == left
    assert len(row.title) == 200 and "leo" not in row.title  # it fits in its column


# --------------------------------------------------------------------------------------------------- their files


async def test_their_files_go_and_the_bot_deletes_the_ones_that_it_showed(zug, admin_client, bot_client, db_session, tmp_path, monkeypatch):
    monkeypatch.setattr(accounts, "UPLOADS", tmp_path)
    for kind in ("screenshots", "disputes"):
        (tmp_path / kind).mkdir()
        for name in ("picture-of-zug.png", "of-another.png"):
            (tmp_path / kind / name).write_bytes(b"a picture")

    await _delete(admin_client, zug)

    assert sorted(str(one.relative_to(tmp_path).as_posix()) for one in tmp_path.rglob("*.png")) == ["disputes/of-another.png", "screenshots/of-another.png"]
    waiting = (await bot_client.get("/bot/screenshots")).json()
    assert [(one["channel_id"], one["message_id"]) for one in waiting["deleted"]] == [("777", "777")]
    assert sorted(await db_session.scalars(select(OrderScreenshot.caption).where(OrderScreenshot.deleted_at.is_(None)))) == [f"{DELETED_USER} leads"]


async def test_the_files_of_somebody_else_stay(account, bought, customer_user, booster_user, admin_client, db_session):  # noqa: F811
    """They were an admin, and opened a dispute for a customer: it has their name, and it is about the order of that customer."""
    guest = await account("Guest")
    order = await bought(customer_user, status=OrderStatus.COMPLETED)
    dispute = Dispute(order_id=order.id, customer_id=guest.id, category=DisputeCategory.OTHER, subject="Late", description="Nobody came", status=DisputeStatus.CLOSED)
    db_session.add(dispute)
    await db_session.flush()
    db_session.add_all(DisputeEvidence(dispute_id=dispute.id, uploaded_by=one.id, file_url=f"/uploads/disputes/{one.discord_username}.png", file_type="image")
                       for one in (guest, customer_user, booster_user))
    await db_session.commit()

    assert (gone := await _delete(admin_client, guest)).status_code == 200, gone.text

    left = set(await db_session.scalars(select(DisputeEvidence.uploaded_by).where(DisputeEvidence.dispute_id == dispute.id)))
    assert left == {customer_user.id, booster_user.id}


async def test_their_sessions_end(zug, admin_client, customer_user):
    """One of before would be of the new account, if they sign in again."""
    sessions = [await create_refresh_token(one) for one in (ID, ID, customer_user.discord_id)]

    await _delete(admin_client, zug)

    for one in sessions[:2]:
        with pytest.raises(HTTPException, match="Refresh token has been revoked"):
            await validate_refresh_token(one)
    assert (await validate_refresh_token(sessions[2], consume=True))["sub"] == customer_user.discord_id


async def test_the_pages_that_are_kept_forget_them(zug, admin_client, client, db_session):
    """The public page of a booster keeps their reviews for five minutes, with who wrote each one."""
    booster = await db_session.scalar(select(User).where(User.discord_username == "TestBooster"))
    keys = (f"booster:reviews:{booster.id}:1:10", f"og:booster:{zug.id}", f"role_sync:{ID}")
    for key in keys:
        await redis_client.set(key, NAME, ex=60)

    await _delete(admin_client, zug)

    assert [await redis_client.get(key) for key in keys] == [None] * 3


async def test_a_page_of_theirs_that_is_open_is_closed(zug, admin_client):
    from app.websocket import manager

    class Page:
        closed = None

        async def close(self, code):
            self.closed = code

    page = Page()
    manager.active_connections[ID] = {page}

    await _delete(admin_client, zug)

    assert page.closed == 4001 and ID not in manager.active_connections
