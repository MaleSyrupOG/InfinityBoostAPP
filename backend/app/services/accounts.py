"""An admin deletes an account: what is of a person goes, and what adds up stays.

The orders, the gold, the payouts and everything that points at the account go to a new one without anything of anybody ("Deleted user"),
and the old one goes. So whatever somebody was saving about them at that moment finds nobody, and if they sign in again they start as
somebody new. An account that nothing points at goes whole. It is one transaction: all of it, or nothing.

Each column of the database with text is in one of these lists, or in the one of tests/test_deleted_people.py with what is of nobody: a
new one fails there until somebody says what it has.
"""
import html
import json
import logging
import re
import secrets
from datetime import datetime
from pathlib import Path
from uuid import UUID

from sqlalchemy import JSON, Table, Text, and_, case, cast, delete, exists, func, insert, literal, or_, select, update
from sqlalchemy.dialects.postgresql import JSONB, array
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import Base
from app.models.audit import AuditAction
from app.models.notification import PushSubscription
from app.models.order import CUSTOM_REQUEST, _utc_now_naive
from app.models.transaction import TransactionType
from app.models.user import User, UserRole
from app.redis import redis_client
from app.services.audit_service import log_user_event
from app.services.auth import revoke_sessions
from app.services.collected_orders import KEPT, NOT_HANDED_OVER
from app.services.payment_confirmation import WITHOUT_CODE
from app.services.payment_deadline import UNPAID_REASON
from app.services.private_files import UPLOADS
from app.services.refunds_to_give import refund_page
from app.services.state_machine import FROM_DISCORD
from app.validation import BATTLE_TAG, EMAIL, as_written
from app.websocket import manager

logger = logging.getLogger("app")

DELETED_USER = "Deleted user"
GONE = "Deleted"  # in a column that cannot be empty

# What is only of them, by the column that says whose it is: the whole row goes
ONLY_THEIRS = (
    "notifications.user_id", "push_subscriptions.user_id", "saved_characters.user_id", "order_favorites.user_id",
    "booster_capacities.booster_id", "gold_receivers.advertiser_id",
    "booster_characters.discord_id", "booster_applications.discord_id", "advertiser_applications.discord_id",
)
# What the account that stays keeps of theirs, because something is worked out with it. A new column of users stays out by itself
FIGURES = (
    "created_at", "total_completed", "average_rating", "advertiser_tier", "total_advertised_gold", "customer_loyalty_tier",
)
# Where the app, or somebody else, can write who they are: their names go out of the text, and the rest stays
NAMED = (
    "admin_notices.title", "admin_notices.message", "advertiser_applications.admin_notes", "advertiser_payments.notes",
    "affiliate_payouts.notes", "audit_logs.resource_name", "audit_logs.details", "booster_applications.admin_notes", "booster_payments.notes",
    "customer_tier_histories.reason", "dispute_evidence.description", "dispute_messages.message", "disputes.subject",
    "disputes.description", "disputes.resolution_notes", "disputes.context_snapshot", "notifications.title", "notifications.message",
    "order_progress.message", "order_screenshots.caption", "order_transition_history.reason", "orders.notes", "orders.payment_rejection_reason",
    "raid_runs.report_note", "raid_seats.objection", "raid_seats.return_why", "raid_signups.note", "raid_signups.objection", "reviews.comment",
    "sla_breaches.resolution_notes", "tier_histories.reason", "transactions.character_received", "transactions.notes", "users.ban_reason",
)
# Texts of the app that it looks for later, in the same columns: they stay whole, also if somebody is called like a word of them ("payment")
MARKS = (KEPT, NOT_HANDED_OVER, WITHOUT_CODE, FROM_DISCORD, UNPAID_REASON)
# What somebody wrote, in the details of the line of the Audit Log that says that they did it. What an admin answered to somebody else is not
# here: as in its own column, only the names go
WRITTEN = ("says", "note", "reason")
TABLES = Base.metadata.tables


def _column(name: str):
    table, _, column = name.partition(".")
    return TABLES[table].c[column]


def _pointing() -> list:
    """The columns of the database that are an account, but for the ones of ONLY_THEIRS."""
    return [
        key.parent for table in Base.metadata.sorted_tables for key in table.foreign_keys
        if key.column.table.name == "users" and str(key.parent) not in ONLY_THEIRS
    ]


async def _write(db: AsyncSession, table: Table, where, **values) -> None:
    """Without the hour of the last change: nobody changed the order, and a list can be in that order."""
    untouched = {column.name: column for column in table.c if column.onupdate is not None}
    await db.execute(update(table).where(where).values({**untouched, **values}))


# ---------------------------------------------------------------------------------------- what is of them


def _of_them(me: User) -> dict[str, object]:
    """The rows that are theirs, or about something of theirs, by the table that the others point at."""
    orders, places, runs, signups, disputes, affiliates = (
        TABLES[name].c for name in ("orders", "order_boosters", "raid_runs", "raid_signups", "disputes", "affiliates")
    )
    ordered = select(orders.id).where(or_(
        orders.customer_id == me.id, orders.booster_id == me.id, orders.advertiser_id == me.id,
        orders.id.in_(select(places.order_id).where(places.booster_id == me.id)),
    ))
    return {
        "users": [me.id], "orders": ordered, "affiliates": select(affiliates.id).where(affiliates.user_id == me.id),
        "disputes": select(disputes.id).where(or_(disputes.order_id.in_(ordered), disputes.customer_id == me.id)),
        "raid_runs": select(runs.id).where(or_(
            runs.leader_id == me.id, runs.id.in_(select(signups.run_id).where(signups.booster_id == me.id)),
            runs.id.in_(select(orders.raid_run_id).where(orders.customer_id == me.id)),
        )),
    }


def _about_them(me: User, table: Table):
    """Condition: a row of this table is of them, or of an order, a dispute or a run that they were in."""
    theirs = _of_them(me)
    conditions = [
        key.parent.in_(theirs[key.column.table.name]) for key in table.foreign_keys if key.column.table.name in theirs
    ]
    if table.name in theirs:
        conditions.append(table.c.id.in_(theirs[table.name]))
    runs, payouts = TABLES["raid_runs"].c, (TABLES["booster_payments"].c, TABLES["advertiser_payments"].c)
    number = select(cast(runs.number, Text)).where(runs.id.in_(theirs["raid_runs"]))
    numbers = select(TABLES["orders"].c.order_number).where(TABLES["orders"].c.id.in_(theirs["orders"]))
    if table.name == "audit_logs":  # it says what each line is about as text: the id or the number, or the number and the gold
        conditions += [
            table.c.resource_id.in_([str(me.id), me.discord_id]), table.c.resource_id.in_(numbers),
            func.split_part(table.c.resource_name, " - ", 1).in_(numbers),
            *(table.c.resource_id.in_(select(cast(TABLES[name].c.id, Text)).where(TABLES[name].c.id.in_(theirs[name])))
              for name in ("orders", "disputes")),
            and_(table.c.resource_type == "raid_run", func.replace(table.c.resource_id, "RUN-", "").in_(number)),
            *(table.c.resource_id.in_(select(cast(one.id, Text)).where(whose == me.id))
              for one, whose in zip(payouts, (payouts[0].booster_id, payouts[1].advertiser_id))),
        ]
    if table.name in ("notifications", "admin_notices"):  # one of a run, or for the admins, only has the page that it opens
        conditions += [
            and_(table.c.url.like("%/raids/%"), func.split_part(table.c.url, "/raids/", 2).in_(number)),
            and_(table.c.url.like("/admin/orders/%"), func.split_part(table.c.url, "/admin/orders/", 2).in_(
                select(cast(TABLES["orders"].c.id, Text)).where(TABLES["orders"].c.id.in_(theirs["orders"])))),
            func.split_part(table.c.url, refund_page(""), 2).in_(numbers), func.split_part(table.c.url, refund_page("RUN-"), 2).in_(number),
        ]
    return or_(*conditions) if conditions else None


def _emptied(me: User, new_id: str) -> list[tuple[Table, object, dict]]:
    """What they wrote, their characters and their addresses, in the rows that stay: the table, which rows and what they have after it."""
    orders, transactions, disputes, affiliates, seats, runs = (
        TABLES[name] for name in ("orders", "transactions", "disputes", "affiliates", "raid_seats", "raid_runs")
    )
    signups, referrals, payouts, history, logs = (
        TABLES[name] for name in ("raid_signups", "affiliate_referrals", "affiliate_payouts", "order_transition_history", "audit_logs")
    )
    bought, theirs = select(orders.c.id).where(orders.c.customer_id == me.id), _of_them(me)
    of_theirs = transactions.c.order_id.in_(bought)
    # A payout by hand is of who it says, or of the booster of its order
    paid_to_them = and_(transactions.c.type == TransactionType.PAYOUT, or_(transactions.c.booster_id == me.id, and_(
        transactions.c.booster_id.is_(None), transactions.c.order_id.in_(select(orders.c.id).where(orders.c.booster_id == me.id)),
    )))
    codes = affiliates.c.referral_code
    return [
        (orders, orders.c.customer_id == me.id, {
            "character_name": GONE, "character_realm": GONE, "character_class": None,
            # An order without a service is still told apart as one that somebody asked for
            "notes": case((and_(orders.c.service_id.is_(None), orders.c.notes.startswith(CUSTOM_REQUEST)), f"{CUSTOM_REQUEST}({GONE.lower()})")),
            # An order that says why its payment was refused is not paid again (collected_orders.can_say_it_was_paid)
            "payment_rejection_reason": case((orders.c.payment_rejection_reason.is_not(None), GONE)),
            "refund_code_digest": None,
        }),
        (orders, and_(orders.c.advertiser_id == me.id, or_(orders.c.advertiser_collects, orders.c.stopped_collecting_at.is_not(None))), {
            "pay_to_character": None, "pay_to_realm": None,
        }),
        (transactions, or_(transactions.c.paid_by_discord_id == me.discord_id, and_(of_theirs, transactions.c.paid_by_discord_id.is_(None))), {
            "paid_by_character": None, "paid_by_realm": None, "mail_sender": None,
        }),
        (transactions, of_theirs, {"screenshot_url": None}),
        (transactions, or_(paid_to_them, and_(of_theirs, transactions.c.type == TransactionType.REFUND)), {
            "character_received": GONE, "realm_received": GONE,
        }),
        (transactions, transactions.c.paid_by_discord_id == me.discord_id, {"paid_by_discord_id": new_id}),
        (transactions, transactions.c.confirmed_by_discord_id == me.discord_id, {"confirmed_by_discord_id": new_id}),
        # The stars of a review stay: the rating of its booster is worked out with them. What it says goes
        (TABLES["reviews"], TABLES["reviews"].c.customer_id == me.id, {"comment": None}),
        (disputes, disputes.c.customer_id == me.id, {"subject": GONE, "description": GONE}),
        (TABLES["dispute_messages"], TABLES["dispute_messages"].c.author_id == me.id, {"message": GONE}),
        (TABLES["order_progress"], TABLES["order_progress"].c.booster_id == me.id, {"message": GONE}),
        (history, history.c.actor_id == me.id, {"reason": case((history.c.reason.not_in(MARKS), GONE), else_=history.c.reason)}),
        (seats, seats.c.order_id.in_(bought), {"objection": case((seats.c.objection.is_not(None), GONE))}),
        (signups, signups.c.booster_id == me.id, {
            "character_name": None, "character_realm": None, "note": "", "objection": case((signups.c.objection.is_not(None), GONE)),
        }),
        (runs, runs.c.leader_id == me.id, {"report_note": ""}),
        (affiliates, affiliates.c.user_id == me.id, {
            "custom_code": None, "website_url": None, "social_media": None, "is_active": False, "available_balance": 0, "owes": 0,
        }),
        # They can have chosen a code with their name
        (referrals, referrals.c.affiliate_id.in_(theirs["affiliates"]), {
            "referral_code_used": select(codes).where(affiliates.c.id == referrals.c.affiliate_id).scalar_subquery(),
        }),
        (referrals, referrals.c.referred_user_id == me.id, {"referral_source": None}),
        (payouts, payouts.c.affiliate_id.in_(theirs["affiliates"]), {"payout_details": None}),
        (logs, logs.c.user_id == me.id, {"user_name": DELETED_USER, "ip_address": None, "user_agent": None}),
        (logs, and_(logs.c.resource_type == "character", logs.c.resource_id == me.discord_id), {
            "resource_name": DELETED_USER, "resource_id": new_id,
        }),
    ]


# ------------------------------------------------------------------------------- what they wrote, in its copies


def _unsaid(value, words: set[str]):
    """A value of a JSON without the reasons that they wrote."""
    if isinstance(value, list):
        return [_unsaid(one, words) for one in value]
    if isinstance(value, dict):
        return {
            key: GONE if key in WRITTEN and isinstance(one, str) and as_written(one) in words else _unsaid(one, words) for key, one in value.items()
        }
    return value


async def _take_copies_out(db: AsyncSession, me: User) -> None:
    """What they wrote is also in their lines of the Audit Log, in what the app told the others and in what it saved of a dispute. Before
    their names go: until then each copy is as they wrote it."""
    logs, orders, disputes, notices, progress, history, signups, seats = (TABLES[name] for name in (
        "audit_logs", "orders", "disputes", "notifications", "order_progress", "order_transition_history", "raid_signups", "raid_seats",
    ))
    bought = select(orders.c.id).where(orders.c.customer_id == me.id)

    async def texts(column, whose) -> set[str]:
        return set(await db.scalars(select(cast(column, Text)).where(whose, column.not_in(("", *MARKS))).distinct()))

    quoted = await texts(signups.c.objection, signups.c.booster_id == me.id) | await texts(seats.c.objection, seats.c.order_id.in_(bought)) \
        | await texts(disputes.c.subject, disputes.c.customer_id == me.id)
    reasons = await texts(history.c.reason, history.c.actor_id == me.id)
    for row_id, details in (await db.execute(select(logs.c.id, logs.c.details).where(
        logs.c.user_id == me.id, cast(logs.c.details, JSONB).has_any(array(WRITTEN)),
    ))).all():
        # A reason of the app itself is a code, without spaces ("admin_cancelled")
        said = {
            key: one for key, one in details.items()
            if key in WRITTEN and isinstance(one, str) and one and not re.fullmatch(r"[a-z]+(?:_[a-z]+)+", one)
        }
        quoted |= {one for key, one in said.items() if key == "says"}  # of a report that was corrected, it is only here
        reasons |= {one for key, one in said.items() if key == "reason"}
        await _write(db, logs, logs.c.id == row_id, details={**details, **dict.fromkeys(said, GONE)})

    # An objection is told between quotes, and the subject of a dispute that has no ticket after a colon (raid_notices, order_notices)
    for word in quoted:
        for table in (notices, TABLES["admin_notices"]):
            for before, after in (("“", "”"), (": ", ". ")):
                whole = f"{before}{word}{after}"
                await _write(db, table, table.c.message.contains(whole, autoescape=True), message=func.replace(
                    cast(table.c.message, Text), whole, f"{before}{GONE}{after}"))
    # There can be many updates of how their orders went, and what each one told is known whole (order_notices.announce_progress)
    told, percent = literal("Order ") + orders.c.order_number + ": ", func.coalesce(" (" + cast(progress.c.progress_percent, Text) + "%)", "")
    await _write(db, notices, and_(
        progress.c.booster_id == me.id, orders.c.id == progress.c.order_id, notices.c.order_id == progress.c.order_id,
        notices.c.message == told + progress.c.message + percent,
    ), message=told + GONE + percent)

    reasons = {as_written(one) for one in reasons}
    changed = select(history.c.order_id).where(history.c.actor_id == me.id)
    for row_id, saved in (await db.execute(select(disputes.c.id, disputes.c.context_snapshot).where(disputes.c.order_id.in_(changed)))).all():
        if (clean := _unsaid(saved, reasons)) != saved:
            await _write(db, disputes, disputes.c.id == row_id, context_snapshot=clean)


# ------------------------------------------------------------------------------- their names, in other texts


def _with_characters(me: User) -> list[tuple]:
    """Each place with the character of a person: the column of its name, the one of its realm, and which rows are of theirs."""
    t = TABLES
    bought = select(t["orders"].c.id).where(t["orders"].c.customer_id == me.id)
    paid = t["transactions"].c
    where = (
        ("saved_characters", "name", "realm", t["saved_characters"].c.user_id == me.id),
        ("order_favorites", "character_name", "character_realm", t["order_favorites"].c.user_id == me.id),
        ("booster_characters", "character_name", "character_realm", t["booster_characters"].c.discord_id == me.discord_id),
        ("booster_characters", "payment_character_name", "payment_character_realm", t["booster_characters"].c.discord_id == me.discord_id),
        ("booster_applications", "character_name", "character_realm", t["booster_applications"].c.discord_id == me.discord_id),
        ("advertiser_applications", "character_name", "character_realm", t["advertiser_applications"].c.discord_id == me.discord_id),
        ("gold_receivers", "character_name", "character_realm", t["gold_receivers"].c.advertiser_id == me.id),
        ("raid_signups", "character_name", "character_realm", t["raid_signups"].c.booster_id == me.id),
        ("orders", "character_name", "character_realm", t["orders"].c.customer_id == me.id),
        ("transactions", "paid_by_character", "paid_by_realm", or_(
            paid.paid_by_discord_id == me.discord_id, and_(paid.order_id.in_(bought), paid.paid_by_discord_id.is_(None)),
        )),
    )
    return [(t[table].c[name], t[table].c[realm], whose) for table, name, realm, whose in where]


async def _characters(db: AsyncSession, me: User) -> set[tuple[str, str | None]]:
    """Each of their characters, with its realm."""
    found = set()
    for name, realm, whose in _with_characters(me):
        found |= {tuple(row) for row in await db.execute(select(name, realm).where(whose).distinct())}
    return {(name, realm) for name, realm in found if name and len(name) > 1}


async def _is_of_another(db: AsyncSession, me: User, name: str, realm: str) -> bool:
    """Did somebody else save this character too, or order for it, or is it one of the platform? Then what is said of it can be about them."""
    return bool(await db.scalar(select(or_(*(
        exists().where(func.lower(a_name) == name.lower(), func.lower(a_realm) == realm.lower(), whose.is_not(True))
        for a_name, a_realm, whose in _with_characters(me)
    )))))


async def _called(db: AsyncSession, me: User) -> set[str]:
    """How they are called in Discord, and how they were: a line of the Audit Log and an application keep the name of that day."""
    t = TABLES
    names = {me.discord_username}
    for column, whose in (
        (t["audit_logs"].c.user_name, t["audit_logs"].c.user_id == me.id),
        (t["booster_applications"].c.discord_username, t["booster_applications"].c.discord_id == me.discord_id),
        (t["advertiser_applications"].c.discord_username, t["advertiser_applications"].c.discord_id == me.discord_id),
    ):
        names |= set(await db.scalars(select(column).where(whose).distinct()))
    return {name for name in names if name and len(name) > 1}


def _pattern(names: set[str]) -> str | None:
    """A regular expression, for PostgreSQL and for Python: any of these names as a word of its own. A text can have it with the codes of HTML
    (models/written.py), and a JSON with its own."""
    written = {form for name in names for form in (name, html.escape(name), json.dumps(name, ensure_ascii=False)[1:-1])}
    return rf"(?<![\w.])(?:{'|'.join(re.escape(one) for one in sorted(written, key=len, reverse=True))})(?!\w|\.\w)" if written else None


def _left_behind(names: set[str]):
    """Condition on the Audit Log: a line of an account of theirs that was deleted when that only took the account off the line."""
    logs = TABLES["audit_logs"].c
    return and_(logs.user_id.is_(None), logs.user_role.is_not(None), logs.user_name.in_(sorted(names)))  # the app itself has no role


async def _first_heard_of(db: AsyncSession, me: User, names: set[str]) -> datetime:
    """Somebody can apply before they have an account, or have had another one before."""
    logs = TABLES["audit_logs"].c
    found = [me.created_at, await db.scalar(select(func.min(logs.created_at)).where(_left_behind(names)))]
    for name in ("booster_applications", "advertiser_applications"):
        found.append(await db.scalar(select(func.min(TABLES[name].c.created_at)).where(TABLES[name].c.discord_id == me.discord_id)))
    return min(filter(None, found))


# Texts of the app, which have its words
OURS = ("notifications.message", "admin_notices.message", "audit_logs.resource_name", "order_transition_history.reason")


def _as_text(column):
    return cast(cast(column, JSONB), Text) if isinstance(column.type, JSON) else column


async def _is_an_old_word(db: AsyncSession, name: str, since: datetime, columns: tuple[str, ...] = OURS) -> bool:
    """Was it in a text from before anybody heard of them? Then it is a word of ours, or of somebody else: a customer can be called "gold"."""
    written = ((_column(column), _column(column).table.c) for column in columns)
    return bool(await db.scalar(select(or_(*(
        exists().where(when < since, _as_text(column).regexp_match(_pattern({name})))
        for column, of in written if (when := of.get("created_at", of.get("uploaded_at"))) is not None  # the seat of a raid does not say it
    )))))


def _without(value, names: re.Pattern, *, by_name: bool = False):
    """A value of a JSON without them. The names of its fields are of the app, but for what each booster earns in a raid run that was closed
    (raid_night.close_run), which is by their name: two of them can be deleted."""
    if isinstance(value, str):
        return names.sub(DELETED_USER, value)
    if isinstance(value, list):
        return [_without(one, names) for one in value]
    if isinstance(value, dict):
        clean = {}
        for key, one in value.items():
            name = key
            if by_name and (whose := names.sub(DELETED_USER, key)) != key:
                name = next(free for free in (whose, *(f"{whose} {number}" for number in range(2, len(value) + 2))) if free not in {*value, *clean})
            clean[name] = _without(one, names, by_name=key == "boosters")
        return clean
    return value


def _as_the_game_writes_it(name: str, realm: str) -> bool:
    """A character and its realm: letters with a capital first, and a realm that is no number. An order takes any text for them, and with a
    hyphen between they can be the number of another order, a code or two words."""
    return name.isalpha() and len(name) <= 12 and name == name.capitalize() and realm[0].isalpha() and realm[0] == realm[0].upper()


async def _take_names_out(db: AsyncSession, me: User) -> None:
    """Out of the texts of the app and of the others. What is of nobody else, as their Discord ID or a character with its realm, goes from
    everywhere. The name of a character alone can be a word, or of somebody else's, so it goes only from what is about them. So does what they
    saved as theirs without the form of it, which can be a word or the number of an order, and a character that somebody else has too or that
    somebody wrote before: "Follow-Up" has the form of one."""
    characters, called = await _characters(db, me), await _called(db, me)
    whole = {f"{name}-{realm}": (name, realm) for name, realm in characters if realm}
    addresses = {one: form for one, form in ((me.battle_tag, BATTLE_TAG), (me.email, EMAIL)) if one}
    since = await _first_heard_of(db, me, called)
    everywhere = {me.discord_id} | {
        one for one in called | {one for one, form in addresses.items() if form.fullmatch(one)} if not await _is_an_old_word(db, one, since)
    } | {
        one for one, character in whole.items()
        if _as_the_game_writes_it(*character) and not await _is_of_another(db, me, *character) and not await _is_an_old_word(db, one, since, NAMED)
    }
    anywhere, about = _pattern(everywhere), _pattern(everywhere | called | addresses.keys() | whole.keys() | {name for name, _ in characters})
    await _write(db, TABLES["audit_logs"], _left_behind(called), user_name=DELETED_USER, ip_address=None, user_agent=None)
    for name in NAMED:
        column = _column(name)
        table = column.table
        # An order without a service is told apart by how its notes begin (Order.custom_name)
        mark = case((column.startswith(CUSTOM_REQUEST), CUSTOM_REQUEST), else_="") if name == "orders.notes" else literal("")
        # Whoever writes by hand does not look at the capitals
        for where, pattern, flags in ((_about_them(me, table), about, "i"), (literal(True), anywhere, "")):
            if where is None:
                continue
            if isinstance(column.type, JSON):
                has_them, names = _as_text(column).regexp_match(pattern, flags=flags or None), re.compile(pattern, re.I if flags else 0)
                for row_id, value in (await db.execute(select(table.c.id, column).where(where, has_them))).all():
                    await _write(db, table, table.c.id == row_id, **{column.name: _without(value, names)})
                continue
            clean = mark + func.regexp_replace(func.substr(cast(column, Text), func.length(mark) + 1), pattern, DELETED_USER, f"g{flags}")
            if column.type.length:
                clean = func.left(clean, column.type.length)
            has_them = and_(where, column.not_in(MARKS), column.regexp_match(pattern, flags=flags or None))
            await _write(db, table, has_them, **{column.name: clean})


# ----------------------------------------------------------------------------------------------- their files


async def _take_files_out(db: AsyncSession, me: User) -> list[Path]:
    """The pictures and the files that they sent, and the ones of their orders and of the disputes about them, which show their character. An
    admin can have opened a dispute for somebody else, whose files stay. Returns where they are. The bot deletes the ones that it showed in
    Discord."""
    orders, screenshots, evidence, disputes = (TABLES[name] for name in ("orders", "order_screenshots", "dispute_evidence", "disputes"))
    bought = select(orders.c.id).where(orders.c.customer_id == me.id)
    pictures = or_(screenshots.c.booster_id == me.id, screenshots.c.order_id.in_(bought))
    files = or_(evidence.c.uploaded_by == me.id, evidence.c.dispute_id.in_(select(disputes.c.id).where(disputes.c.order_id.in_(bought))))
    paths = [
        UPLOADS / kind / Path(url).name for kind, column, which in (
            ("screenshots", screenshots.c.image_url, pictures), ("disputes", evidence.c.file_url, files),
        ) for url in await db.scalars(select(column).where(which))
    ]
    await db.execute(delete(evidence).where(files))
    await db.execute(delete(screenshots).where(pictures, screenshots.c.discord_message_id.is_(None)))
    await _write(db, screenshots, pictures, image_url="", caption=None, discord_due=False, deleted_at=func.coalesce(screenshots.c.deleted_at, _utc_now_naive()))
    return paths


def _just_deleted(discord_id: str) -> str:
    return f"just_deleted:{discord_id}"


async def hold_back_the_sync(discord_id: str) -> None:
    """Before the commit. The sync of the roles makes an account for a booster of the Discord server who has none, and the list that it read
    can be from before the bot took them out of there. It ends by itself, and does not stop them from signing in."""
    try:
        await redis_client.set(_just_deleted(discord_id), "1", ex=600)
    except Exception:
        logger.error("The sync of the roles could make an account again that is being deleted now", exc_info=True)


async def end_sessions(discord_id: str, code: int = 4001) -> None:
    """All of them, and their open pages, which hear `code`: 4001 to sign in again, 4003 if they cannot."""
    try:
        await revoke_sessions(discord_id)
    finally:
        manager.close_user(discord_id, code)


async def sign_out_everywhere(db: AsyncSession, user: User, by: User, ip_address: str | None = None) -> None:
    """Every session of somebody ends, and no browser gets their notices. They turn them on again where they sign in."""
    await db.execute(delete(PushSubscription).where(PushSubscription.user_id == user.id))
    await log_user_event(db, AuditAction.USER_LOGOUT, user, by, details={"everywhere": True}, ip_address=ip_address)
    await end_sessions(user.discord_id)  # before it is saved: if it fails, nobody reads that it is done
    await db.commit()


async def was_just_deleted(discord_id: str) -> bool:
    return bool(await redis_client.exists(_just_deleted(discord_id)))


async def forget_copies(user_id: UUID, discord_id: str, files: list[Path]) -> None:
    """After the commit: their files, their sessions and open pages, and the public pages that are kept for some minutes with their name. The
    account is gone already, so what fails is only logged."""
    for path in files:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            logger.error("Could not delete a file of an account that was deleted: %s", path, exc_info=True)
    try:
        kept = [f"og:booster:{user_id}", f"role_sync:{discord_id}", *[key async for key in redis_client.scan_iter(match="booster:reviews:*")]]
        await redis_client.delete(*kept)
        await revoke_sessions(discord_id)
    except Exception:
        logger.error("Could not forget the pages and the sessions of somebody who was deleted", exc_info=True)
    manager.close_user(discord_id)


# ------------------------------------------------------------------------------------------------ the account


async def lock_account(db: AsyncSession, user_id: UUID) -> User | None:
    """The account, and what is theirs, for this transaction only. None: there is none, or it was deleted.

    Their orders, runs, balances and friends first, as whoever changes one of them does (state_machine._lock_accounts), or each would wait
    for the other. What is being saved about them at this moment, like an order, is waited for and seen, and what comes later finds nobody.
    """
    me = await db.scalar(select(User).where(User.id == user_id, User.deleted_at.is_(None)))
    if me is None:
        return None
    theirs = _of_them(me)
    friends = TABLES["referrals"]
    for table, which in (
        *((TABLES[name], TABLES[name].c.id.in_(theirs[name])) for name in ("orders", "raid_runs", "affiliates")),
        (friends, or_(friends.c.referrer_id == me.id, friends.c.referred_id == me.id)),
    ):
        await db.execute(select(table.c.id).where(which).order_by(table.c.id).with_for_update())
    return await db.scalar(
        select(User).where(User.id == user_id, User.deleted_at.is_(None)).with_for_update().execution_options(populate_existing=True)
    )


async def has_history(db: AsyncSession, user: User) -> bool:
    """Does anything that stays point at them? The Audit Log does not count: whoever has signed in is in it."""
    others = [column for column in _pointing() if column.table.name != "audit_logs"]
    return bool(await db.scalar(select(or_(*(exists().where(column == user.id) for column in others)))))


async def applications_shown(db: AsyncSession, user: User) -> list[tuple[str, str]]:
    """The messages of Discord with an application of theirs that waits for an answer, which only the bot can delete: which webhook does it,
    and the id of the message. The one of an application that was answered is gone."""
    return [
        (webhook, message) for name, webhook in (
            ("booster_applications", "application-result"), ("advertiser_applications", "advertiser-application-result"),
        ) for message in await db.scalars(select(TABLES[name].c.discord_message_id).where(
            TABLES[name].c.discord_id == user.discord_id, TABLES[name].c.discord_message_id.is_not(None),
            func.lower(cast(TABLES[name].c.status, Text)).in_(("pending", "reviewing")),
        ))
    ]


async def delete_account(db: AsyncSession, user: User) -> list[Path]:
    """The caller has the account from lock_account, has asked what_is_open, commits, and calls forget_copies with what this returns."""
    # As an account that was deleted in Discord: the bot asks for it, and hears that there is nobody. A real one has 17 digits or more
    new_id = str(secrets.randbelow(9 * 10 ** 14) + 10 ** 14)
    await _take_copies_out(db, user)  # while it is still written whose each thing is
    await _take_names_out(db, user)
    files = await _take_files_out(db, user)
    for table, where, values in _emptied(user, new_id):
        await _write(db, table, where, **values)
    for name in ONLY_THEIRS:
        column = _column(name)
        await db.execute(delete(column.table).where(column == (user.discord_id if column.name == "discord_id" else user.id)))

    account = TABLES["users"]
    heir = None
    if await has_history(db, user):
        heir = await db.scalar(insert(account).values({
            "discord_id": new_id, "discord_username": DELETED_USER, "role": UserRole.CUSTOMER, "roles": ["customer"], "referral_code": None,
            "email_order_updates": False, "deleted_at": _utc_now_naive(), **{name: getattr(user, name) for name in FIGURES},
        }).returning(account.c.id))
    for column in _pointing():
        await _write(db, column.table, column == user.id, **{column.name: heir})
    await db.execute(delete(account).where(account.c.id == user.id))
    db.expunge(user)
    return files
