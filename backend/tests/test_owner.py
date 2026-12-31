"""The owner of the website is the account with the Discord id of OWNER_DISCORD_ID, and the only superadmin.

Covers:
- In an empty database the owner signs in, is an admin with every permission and gives some to another admin
- They are an admin without the role of Discord, with a wrong ADMIN_ROLE_ID, outside the server or with a ban of before, on the
  web and in the commands. Anybody else gets the role in the server only
- Signing in while Discord does not answer takes none of their other roles
- No other admin becomes one, makes one or touches the owner. The list of the routes that change who somebody is, is the one of
  the code
- The permissions of an admin go with the role, wherever they lose it, and do not come back with it. The owner can take away all of them
- Another id in the setting is another owner, at once
- Without the setting, or with something else in it, there is no owner, and the log says once what to write
- Whoever had "*" keeps every permission, and gives none
"""

from __future__ import annotations

import ast
import inspect
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastapi.routing import APIRoute
from sqlalchemy import delete, select, text

import app as package
from app import database, main
from app.config import get_settings
from app.middleware import rate_limit_auth
from app.models.advertiser_application import AdvertiserApplication
from app.models.audit import AuditAction, AuditLog
from app.models.booster_application import BoosterApplication
from app.models.booster_character import BoosterCharacter
from app.models.user import User, UserRole
from app.permissions import ALL_PERMISSIONS, MANAGE_ORDERS
from app.redis import redis_client
from app.services import auth
from app.services.admin_notices import admins_who_can
from app.websocket import manager
from tests.test_friend_reward import account, web  # noqa: F401  fixtures
from tests.test_live_connection_end import Page
from tests.test_payment_deadline import _migration_sql

pytestmark = pytest.mark.asyncio(loop_scope="session")

OWNER, HELPER, SOMEBODY = "900000000000000801", "900000000000000802", "900000000000000803"
ADMIN_ROLE, WRONG_ROLE = "40", "41"
ONLY_THE_OWNER = "Only the owner of the website can change the permissions of an admin"
NOT_YOURS = "This is the account of the owner of the website, and only they can change it"
MISSING = "Your admin account has no permission to manage orders. The owner of the website can give it to you in Users"
APP = Path(package.__file__).resolve().parent


@pytest.fixture(autouse=True)
async def name(monkeypatch):
    """Write another id in the setting. The server has a role for the admins."""
    monkeypatch.setattr(auth.settings, "admin_role_id", ADMIN_ROLE)

    def write(discord_id: str) -> None:
        monkeypatch.setattr(get_settings(), "owner_discord_id", discord_id)
    write(OWNER)
    await redis_client.delete(*(f"role_sync:{one}" for one in (OWNER, HELPER, SOMEBODY)))
    return write


@pytest.fixture
def server(monkeypatch):
    """The Discord server: the roles of each member. Whoever is not in it, is not a member."""
    members: dict[str, dict] = {}

    async def member(discord_id: str) -> dict | None:
        return members.get(discord_id)
    monkeypatch.setattr("app.routers.auth.get_discord_guild_member", member)
    return lambda discord_id, *roles: members.update({discord_id: {
        "user": {"id": discord_id, "username": f"user-{discord_id}"}, "roles": list(roles),
    }}) or members


@pytest.fixture
def sign_in(client, monkeypatch):
    """With Discord, which says who they are."""
    async def enter(discord_id: str):
        async def exchange(*args):
            return {"access_token": "of-discord"}

        async def profile(token):
            return {"id": discord_id, "username": f"user-{discord_id}"}
        monkeypatch.setattr("app.routers.auth.exchange_discord_code", exchange)
        monkeypatch.setattr("app.routers.auth.get_discord_user", profile)
        state = (await client.post("/auth/oauth-state")).json()["state"]
        return await client.post("/auth/discord", params={"code": "one", "state": state})
    return enter


@pytest.fixture
def told(monkeypatch) -> list:
    """What the backend asks of Discord."""
    asked = []

    async def tell(what, body):
        asked.append((what, body))
        return {"success": True}
    for module in ("admin.users", "booster_applications", "advertiser_applications"):
        monkeypatch.setattr(f"app.routers.{module}.tell_bot", tell)
    monkeypatch.setattr("app.routers.admin.users.has_bot", lambda: True)
    return asked


@pytest.fixture
async def owner(account) -> User:  # noqa: F811
    """As their account was before the setting: nothing in it says that they are an admin."""
    return await account("Owner", discord_id=OWNER)


@pytest.fixture
async def helper(account) -> User:  # noqa: F811
    """The other admin, with every permission that can be given."""
    return await account(
        "Helper", discord_id=HELPER, role=UserRole.ADMIN, roles=["customer", "admin"], admin_permissions=ALL_PERMISSIONS,
    )


def _person(discord_id: str) -> SimpleNamespace:
    return SimpleNamespace(discord_id=discord_id)


async def _saved(db_session, discord_id: str) -> User | None:
    return await db_session.scalar(
        select(User).where(User.discord_id == discord_id).execution_options(populate_existing=True)
    )


# ------------------------------------------------------------------------------------------------- the first sign in


async def test_in_an_empty_database_the_owner_signs_in_and_gives_permissions(sign_in, server, web, client, db_session):  # noqa: F811
    await db_session.execute(delete(User))
    server(OWNER)
    server(HELPER, ADMIN_ROLE)

    boss, other = [await sign_in(one) for one in (OWNER, HELPER)]

    assert (boss.status_code, other.status_code) == (200, 200), boss.text
    boss, other = boss.json()["user"], other.json()["user"]
    assert (boss["is_owner"], boss["role"], "admin" in boss["roles"]) == (True, "admin", True)
    assert (other["is_owner"], other["role"], other["admin_permissions"]) == (False, "admin", None)
    refused = await web(_person(HELPER), "GET", "/admin/stats")
    assert (refused.status_code, refused.json()["detail"]) == (403, MISSING)

    given = await web(_person(OWNER), "PATCH", f"/admin/users/{other['id']}/permissions", json={"permissions": [MANAGE_ORDERS]})

    assert given.status_code == 200, given.text
    assert (await web(_person(HELPER), "GET", "/admin/stats")).status_code == 200
    assert (await _saved(db_session, OWNER)).admin_permissions is None  # it is the setting that says it


@pytest.mark.parametrize("why", ["no role", "a wrong ADMIN_ROLE_ID", "outside the server", "a ban of before"])
async def test_nothing_locks_the_owner_out(why, sign_in, server, web, client, db_session, account, monkeypatch):  # noqa: F811
    members = server(SOMEBODY)
    if why == "a wrong ADMIN_ROLE_ID":
        monkeypatch.setattr(auth.settings, "admin_role_id", WRONG_ROLE)
    if why != "outside the server":
        server(OWNER, *([ADMIN_ROLE] if why == "a wrong ADMIN_ROLE_ID" else []))
    if why == "a ban of before":
        await account("Owner", discord_id=OWNER, is_banned=True, ban_reason="Before they were the owner")

    async def still_an_admin(answer) -> None:
        assert answer.status_code == 200, answer.text
        who = answer.json().get("user") or answer.json()
        assert (who["is_owner"], who["role"], "admin" in who["roles"], who["is_banned"]) == (True, "admin", True, False)
        assert (await web(_person(OWNER), "GET", "/admin/users")).status_code == 200
        in_discord = await client.get(
            "/bot/orders", headers={"X-Bot-Key": get_settings().bot_api_key}, params={"admin_discord_id": OWNER},
        )
        assert in_discord.status_code == 200, in_discord.text
        # Who is looked for in the database, like whoever hears of what needs an admin, is what the server and the setting say
        assert OWNER in {one.discord_id for one in await admins_who_can(db_session, MANAGE_ORDERS)}

    await still_an_admin(await sign_in(OWNER))
    # A ban that ends is in the Audit Log, whoever ends it
    lifted = (await db_session.scalars(select(AuditLog).where(AuditLog.action == AuditAction.USER_UNBANNED))).all()
    boss = await _saved(db_session, OWNER)
    assert [(one.resource_id, one.user_id, one.user_role, one.details) for one in lifted] == (
        [(str(boss.id), boss.id, "admin", {"reason": "They are the owner of the website"})] if why == "a ban of before" else []
    )
    await still_an_admin(await web(_person(OWNER), "GET", "/auth/me"))  # it reads the roles of the server again
    await main.sync_guild_roles(db_session, members)
    await still_an_admin(await web(_person(OWNER), "GET", "/auth/me"))


async def test_a_server_that_does_not_answer_takes_no_role_from_the_owner(sign_in, server, web, account, db_session):  # noqa: F811
    """It looks the same as a server where they are not. Nobody else signs in then."""
    await account("Owner", discord_id=OWNER, role=UserRole.BOOSTER, roles=["customer", "booster"], discord_roles='["60"]')

    entered = await sign_in(OWNER)

    assert entered.json()["user"]["roles"] == ["customer", "booster", "admin"]
    saved = await _saved(db_session, OWNER)
    assert (saved.role, saved.roles, saved.discord_roles) == (UserRole.ADMIN, ["customer", "booster", "admin"], '["60"]')
    await main.sync_guild_roles(db_session, server(SOMEBODY))  # it has the whole list, so it knows that they are not there
    assert (await _saved(db_session, OWNER)).roles == ["customer", "admin"]


async def test_an_account_from_before_the_setting_is_the_one_of_the_owner(owner, web, client, monkeypatch):  # noqa: F811
    """Before it signs in again: the page that is open and the commands of Discord ask the account that is there."""
    me = (await web(owner, "PATCH", "/auth/me", json={"battle_tag": "Owner#1234"})).json()
    assert (me["is_owner"], me["role"], me["roles"]) == (True, "admin", ["customer", "admin"])
    assert (await web(owner, "GET", "/admin/users")).status_code == 200


async def test_the_page_of_the_owner_hears_what_the_admins_hear(owner, db_session, monkeypatch):
    @asynccontextmanager
    async def session():
        yield db_session
    monkeypatch.setattr(database, "async_session", session)
    heard = []

    async def connect(socket, user_id, roles=(), **_):
        heard.append((user_id, set(roles)))
        raise main.WebSocketDisconnect
    monkeypatch.setattr(manager, "connect", connect)

    with pytest.raises(main.WebSocketDisconnect):
        await main.websocket_orders(Page(OWNER).socket)

    assert heard == [(OWNER, {"customer", "admin"})]


async def test_the_rest_are_admins_only_with_the_role_of_the_server(sign_in, server, web):  # noqa: F811
    server(SOMEBODY)
    entered = await sign_in(SOMEBODY)

    assert (entered.json()["user"]["roles"], entered.json()["user"]["is_owner"]) == (["customer"], False)
    assert (await web(_person(SOMEBODY), "GET", "/admin/users")).status_code == 403
    outside = await sign_in(HELPER)
    assert (outside.status_code, outside.json()["detail"]) == (403, "DISCORD_MEMBERSHIP_REQUIRED")


async def test_the_owner_changes_their_own_other_roles(owner, web, db_session, told):  # noqa: F811
    changed = await web(owner, "PATCH", f"/admin/users/{owner.id}", json={"roles": ["customer", "admin", "booster"]})

    assert changed.status_code == 200, changed.text
    assert set((await _saved(db_session, OWNER)).roles) == {"customer", "admin", "booster"}
    (what, sent), = told
    assert (what, set(sent["new_roles"]) - set(sent["old_roles"])) == ("role-change", {"booster"})
    for method, path in (("POST", "/ban"), ("DELETE", ""), ("PATCH", "/permissions")):
        refused = await web(owner, method, f"/admin/users/{owner.id}{path}", **(
            {"json": {"permissions": [MANAGE_ORDERS]}} if path == "/permissions" else {}
        ))
        assert refused.status_code == 400 and "your" in refused.json()["detail"], refused.text


# ------------------------------------------------------------------------------------------------- the others

# Every route that changes the account of somebody: their roles, their permissions, a ban or whether they are there at all, the
# tiers that an admin gives and the character that is theirs.
ROUTES = {
    ("PATCH", "/admin/users/{user_id}"): {"json": {"battle_tag": "Mine#1234", "roles": ["customer", "admin", "booster"]}},
    ("PATCH", "/admin/users/{user_id}/permissions"): {"json": {"permissions": [MANAGE_ORDERS]}},
    ("POST", "/admin/users/{user_id}/ban"): {"params": {"ban": True}},
    ("DELETE", "/admin/users/{user_id}"): {},
    ("PATCH", "/admin/booster-applications/{app_id}/review"): {"json": {"approved": True}},
    ("PATCH", "/bot/booster-applications/{app_id}/review"): {"json": {"approved": True}},
    ("PATCH", "/admin/advertiser-applications/{app_id}/review"): {"json": {"approved": True}},
    ("PATCH", "/bot/advertiser-applications/{app_id}/review"): {"json": {"approved": True}},
    ("POST", "/admin/tiers/override/{user_id}"): {"json": {"new_tier": "gold", "reason": "They sell a lot"}},
    ("POST", "/admin/loyalty-tiers/override/{user_id}"): {"json": {"new_tier": "gold", "reason": "They buy a lot"}},
    ("POST", "/bot/characters/admin-link"): {"json": {
        "discord_id": OWNER, "character_name": "Mine", "character_realm": "Illidan", "region": "us", "faction": "alliance",
    }},
    ("DELETE", "/bot/characters/{discord_id}"): {},
}
# The sign in and the Discord server change it too: test_nothing_locks_the_owner_out.
OF_DISCORD = {
    ("routers/auth.py", "discord_callback"), ("routers/auth.py", "get_me"), ("main.py", "sync_guild_roles"), ("services/auth.py", "follow_the_server"),
}
# Nobody asks for these: whoever has the orders of a higher tier gets it.
BY_THEIR_ORDERS = {
    ("routers/orders/_helpers.py", "_process_advertiser_tier"), ("routers/orders/_helpers.py", "_process_customer_loyalty_tier"),
    ("services/customer_tier_service.py", "tier_progress"),
}
GIVEN_BY = {
    "assign_tier": "tier", "assign_customer_tier": "tier", "admin_link_character": "character", "unlink_character": "character",
    "follow_the_server": "roles",
}
SAYS_WHO = {"roles", "admin_permissions", "is_banned", "discord_id"}


def _what_changes(function: ast.AST) -> set[str]:
    """By name: `user.roles = ...`, `setattr(user, "roles", ...)`, `update(User).values(roles=...)` and what gives a tier or a character."""
    found = set()
    for node in ast.walk(function):
        if isinstance(node, (ast.Assign, ast.AugAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            found |= {
                one.attr for target in targets for one in ast.walk(target)
                # An answer, or the run of a raid with the roles that it needs, and not an account
                if isinstance(one, ast.Attribute) and getattr(one.value, "id", "") not in ("self", "run")
            } & SAYS_WHO
        if not isinstance(node, ast.Call):
            continue
        called = getattr(node.func, "attr", getattr(node.func, "id", ""))
        if called == "delete_account":
            found.add("deleted")
        elif called in GIVEN_BY:
            found.add(GIVEN_BY[called])
        elif called == "setattr" and isinstance(node.args[1], ast.Constant):
            found |= {node.args[1].value} & SAYS_WHO
        elif called == "values" and "insert(" not in ast.unparse(node.func):  # an account that is made changes nobody
            keys = [key for one in node.args if isinstance(one, ast.Dict) for key in one.keys]
            found |= ({one.arg for one in node.keywords} | {getattr(key, "attr", getattr(key, "value", "")) for key in keys}) & SAYS_WHO
    return found


@pytest.mark.parametrize("code, what", [
    ("user.roles = []", {"roles"}),
    ("user.is_banned, user.ban_reason = True, None", {"is_banned"}),
    ("user.roles += ['admin']", {"roles"}),
    ("setattr(user, 'admin_permissions', [])", {"admin_permissions"}),
    ("db.execute(update(User).where(User.id == one).values(discord_id=other))", {"discord_id"}),
    ("db.execute(update(User).values({'roles': [], User.is_banned: False}))", {"roles", "is_banned"}),
    ("delete_account(db, user)", {"deleted"}),
    ("await tier_service.assign_tier(db=db, user_id=one)", {"tier"}), ("char = await admin_link_character(db)", {"character"}),
    ("db.execute(insert(User).values(discord_id=one, roles=[]))", set()),
    ("self.roles = []; setattr(user, field, value); list(totals.values()); update(User).values(warning_count=1)", set()),
])
async def test_the_search_sees_each_way_of_writing_it(code, what):
    assert _what_changes(ast.parse(code)) == what


async def test_the_list_has_every_route_that_changes_who_somebody_is():
    changes = {
        (path.relative_to(APP).as_posix(), function.name): what
        for path in APP.rglob("*.py") for function in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
        if isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)) and (what := _what_changes(function))
    }
    listed = {
        (Path(inspect.getsourcefile(route.endpoint)).relative_to(APP).as_posix(), route.endpoint.__name__)
        for route in main.app.routes if isinstance(route, APIRoute) and any((method, route.path) in ROUTES for method in route.methods)
    }

    assert changes.keys() == listed | OF_DISCORD | BY_THEIR_ORDERS
    # The id of an account is the one that it was made with: nobody can give the one of the owner to an account that they use
    assert not any("discord_id" in what for what in changes.values())


@pytest.fixture
async def applied(owner, db_session) -> dict[str, str]:
    """An application of the owner to each of the two: approving it gives a role. And their character."""
    booster = BoosterApplication(
        discord_id=OWNER, discord_username="Owner", character_name="Thrall", character_realm="Draenor", region="EU",
        experience_description="Ten years of keys", specialties=["raid"], hours_per_week=5,
    )
    advertiser = AdvertiserApplication(
        discord_id=OWNER, discord_username="Owner", character_name="Thrall", character_realm="Draenor", region="EU",
        experience_description="Ten years of keys", languages=["English"], hours_per_week=5, why_join="I know many people",
    )
    db_session.add_all([booster, advertiser, BoosterCharacter(
        discord_id=OWNER, character_name="Thrall", character_realm="Draenor", region="eu", faction="horde", linked_by="self",
    )])
    await db_session.commit()
    return {"booster": str(booster.id), "advertiser": str(advertiser.id)}


@pytest.mark.parametrize("route", ROUTES, ids=" ".join)
async def test_no_other_admin_touches_the_owner(route, owner, helper, applied, web, client, db_session, told):  # noqa: F811
    (method, path), body = route, ROUTES[route]
    path = path.format(user_id=owner.id, app_id=applied["advertiser" if "advertiser" in path else "booster"], discord_id=OWNER)
    before = {column.name: getattr(owner, column.name) for column in User.__table__.columns}

    async def ask(**sent):
        if path.startswith("/bot/"):
            sent |= {"headers": {"X-Bot-Key": get_settings().bot_api_key}, "params": {"admin_discord_id": HELPER}}
            return await client.request(method, path, **sent)
        return await web(helper, method, path, **sent)

    async def answered(kind) -> str:
        left = await db_session.scalar(select(kind).where(kind.discord_id == OWNER).execution_options(populate_existing=True))
        return getattr(left.status, "value", left.status)

    async def as_they_were() -> bool:
        after = await _saved(db_session, OWNER)
        character = await db_session.scalar(select(BoosterCharacter.character_name).where(BoosterCharacter.discord_id == OWNER))
        return bool(after) and character == "Thrall" and {name: getattr(after, name) for name in before} == before

    refused = await ask(**body)

    assert (refused.status_code, refused.json()["detail"]) == (403, ONLY_THE_OWNER if "permissions" in path else NOT_YOURS)
    assert await as_they_were() and told == []
    assert [await answered(kind) for kind in (BoosterApplication, AdvertiserApplication)] == ["pending", "pending"]

    if "review" in path:  # a no gives no role, so the others can still answer with it
        rejected = await ask(json={"approved": False})
        assert rejected.status_code == 200, rejected.text
        assert await answered(AdvertiserApplication if "advertiser" in path else BoosterApplication) == "rejected"
        assert await as_they_were()


async def test_the_owner_changes_their_own_tiers_and_character(owner, web, client, db_session):  # noqa: F811
    owner.roles = ["customer", "admin", "advertiser"]
    await db_session.commit()
    await db_session.refresh(owner)
    bot = {"headers": {"X-Bot-Key": get_settings().bot_api_key}, "params": {"admin_discord_id": OWNER}}

    for (method, path), body in ROUTES.items():
        if "tiers" not in path and "characters" not in path:
            continue
        path = path.format(user_id=owner.id, discord_id=OWNER)
        done = await client.request(method, path, **bot, **body) if path.startswith("/bot/") else await web(owner, method, path, **body)
        assert done.status_code == 200, (path, done.text)

    mine = await _saved(db_session, OWNER)
    assert (mine.advertiser_tier, mine.customer_loyalty_tier) == ("gold", "gold")  # nobody goes down when they are evaluated, however few orders they have


async def test_no_other_admin_becomes_one_nor_makes_one(owner, helper, account, web, db_session):  # noqa: F811
    third = await account("Third", role=UserRole.ADMIN, roles=["customer", "admin"], admin_permissions=[MANAGE_ORDERS])
    theirs = {"is_owner": True, "discord_id": OWNER, "admin_permissions": ["*"], "roles": ["customer", "admin"]}

    for who in (helper, third):
        for given in (["*"], ALL_PERMISSIONS, [MANAGE_ORDERS]):
            refused = await web(helper, "PATCH", f"/admin/users/{who.id}/permissions", json={"permissions": given})
            assert (refused.status_code, refused.json()["detail"]) == (403, ONLY_THE_OWNER)
        await web(helper, "PATCH", f"/admin/users/{who.id}", json=theirs)
    await web(helper, "PATCH", "/auth/me", json=theirs)
    # The owner cannot give it either: every permission is a list of them
    by_the_owner = await web(owner, "PATCH", f"/admin/users/{third.id}/permissions", json={"permissions": ["*"]})
    assert (by_the_owner.status_code, by_the_owner.json()["detail"]) == (400, "Unknown permission: *")

    me = (await web(helper, "PATCH", "/auth/me", json={})).json()
    assert (me["is_owner"], me["discord_id"], me["admin_permissions"]) == (False, HELPER, ALL_PERMISSIONS)
    assert (await _saved(db_session, third.discord_id)).admin_permissions == [MANAGE_ORDERS]


@pytest.mark.parametrize("where", ["in the sync", "on their page", "when they sign in", "in the demo"])
async def test_the_permissions_of_an_admin_go_with_the_role(where, helper, server, sign_in, web, db_session):  # noqa: F811
    """The role is given in the Discord server, and the permissions by the owner: whoever gets the role again has none until they give them."""
    async def follows(*roles) -> User:
        members = server(HELPER, *roles)
        await redis_client.delete(f"role_sync:{HELPER}")
        if where == "in the sync":
            await main.sync_guild_roles(db_session, members)
        elif where == "on their page":
            assert (await web(helper, "GET", "/auth/me")).status_code == 200
        elif where == "when they sign in":
            rate_limit_auth._hits.clear()
            assert (await sign_in(HELPER)).status_code == 200
        else:  # local/demo.py, which does what the server would
            auth.follow_the_server(await _saved(db_session, HELPER), ["customer", *(["admin"] if roles else [])])
            await db_session.commit()
        return await _saved(db_session, HELPER)

    assert (await follows(ADMIN_ROLE)).admin_permissions == ALL_PERMISSIONS  # they still have the role
    assert (await web(helper, "GET", "/admin/stats")).status_code == 200

    lost = await follows()
    assert ("admin" in lost.roles, lost.admin_permissions) == (False, None)
    again = await follows(ADMIN_ROLE)

    assert ("admin" in again.roles, again.admin_permissions) == (True, None)
    refused = await web(helper, "GET", "/admin/stats")
    assert (refused.status_code, refused.json()["detail"]) == (403, MISSING)


@pytest.mark.parametrize("answers", [True, False], ids=["it fails", "no answer"])
async def test_a_server_that_does_not_answer_takes_no_permission_away(answers, owner, helper, web, sign_in, db_session, monkeypatch):  # noqa: F811
    async def fails(discord_id):
        asked = httpx.Request("GET", "https://discord.test")
        if not answers:
            raise httpx.ConnectTimeout("out", request=asked)
        raise httpx.HTTPStatusError("It is out", request=asked, response=httpx.Response(503, request=asked))
    monkeypatch.setattr("app.routers.auth.get_discord_guild_member", fails)
    owner.roles = ["customer", "booster", "admin"]
    await db_session.commit()

    assert (await web(helper, "GET", "/auth/me")).json()["roles"] == ["customer", "admin"]
    refused = await sign_in(HELPER)
    assert (refused.status_code, refused.json()["detail"]) == (503, "Discord does not answer now. Try again in a minute.")
    assert (await sign_in(OWNER)).status_code == 200  # nobody else could let them in

    saved = await _saved(db_session, HELPER)
    assert (saved.roles, saved.admin_permissions) == (["customer", "admin"], ALL_PERMISSIONS)
    assert (await _saved(db_session, OWNER)).roles == ["customer", "booster", "admin"]


async def test_the_owner_takes_away_all_of_them(owner, helper, web, db_session):  # noqa: F811
    assert (await web(helper, "GET", "/admin/stats")).status_code == 200

    taken = await web(owner, "PATCH", f"/admin/users/{helper.id}/permissions", json={"permissions": []})

    assert (taken.status_code, taken.json()["permissions"]) == (200, [])
    assert (await web(helper, "GET", "/admin/stats")).json()["detail"] == MISSING
    line = await db_session.scalar(select(AuditLog).where(AuditLog.action == AuditAction.ADMIN_SETTING_CHANGED))
    assert (line.details["old_permissions"], line.details["new_permissions"]) == (ALL_PERMISSIONS, [])
    assert (await web(owner, "PATCH", f"/admin/users/{helper.id}/permissions", json={})).status_code == 422  # it has to be said


async def test_what_somebody_writes_by_hand_in_the_database_makes_no_owner(account, helper, web):  # noqa: F811
    by_hand = await account("By hand", role=UserRole.ADMIN, roles=["customer", "admin"], admin_permissions=["*"])

    assert (await web(by_hand, "GET", "/admin/stats")).json()["detail"] == MISSING
    refused = await web(by_hand, "PATCH", f"/admin/users/{helper.id}/permissions", json={"permissions": [MANAGE_ORDERS]})
    assert refused.status_code == 403


async def test_who_had_every_permission_keeps_them(account, helper, web, db_session):  # noqa: F811
    """Whoever had "*" worked with all of them. What they gave to others is not theirs to give any more."""
    had_all = await account("Had all", role=UserRole.ADMIN, roles=["customer", "admin"], admin_permissions=["*"])
    some = await account("Some", role=UserRole.ADMIN, roles=["customer", "admin"], admin_permissions=[MANAGE_ORDERS])
    none = await account("None", role=UserRole.ADMIN, roles=["customer", "admin"], admin_permissions=None)

    await db_session.execute(text(_migration_sql("068_only_one_owner", "EVERY_PERMISSION")))

    assert [(await _saved(db_session, one.discord_id)).admin_permissions for one in (had_all, some, none)] == [
        ALL_PERMISSIONS, [MANAGE_ORDERS], None,
    ]
    for path in ("/admin/stats", "/admin/users", "/admin/partners", "/admin/audit-logs"):
        assert (await web(had_all, "GET", path)).status_code == 200, path
    refused = await web(had_all, "PATCH", f"/admin/users/{helper.id}/permissions", json={"permissions": [MANAGE_ORDERS]})
    assert (refused.status_code, refused.json()["detail"]) == (403, ONLY_THE_OWNER)


# ------------------------------------------------------------------------------------------------- the setting


async def test_another_id_in_the_setting_is_another_owner(name, sign_in, server, web, helper, account, db_session, told):  # noqa: F811
    members = server(OWNER)
    old = (await sign_in(OWNER)).json()["user"]
    new = await account("New owner", discord_id=SOMEBODY)
    server(SOMEBODY)
    give = {"json": {"permissions": [MANAGE_ORDERS]}}
    assert (await web(_person(SOMEBODY), "GET", "/admin/users")).status_code == 403

    name(SOMEBODY)

    assert (await web(new, "PATCH", f"/admin/users/{helper.id}/permissions", **give)).status_code == 200
    assert (await web(_person(OWNER), "GET", "/admin/users")).status_code == 403
    assert (await web(_person(OWNER), "PATCH", f"/admin/users/{helper.id}/permissions", **give)).status_code == 403
    await main.sync_guild_roles(db_session, members)  # and what the server says of them is all that they are
    assert (await _saved(db_session, OWNER)).roles == ["customer"]
    assert (await web(new, "POST", f"/admin/users/{old['id']}/ban")).status_code == 200


NOT_AN_ID = ["", " ", "0", "null", "Owner", "12345", "<@900000000000000801>"]


@pytest.mark.parametrize("written", NOT_AN_ID)
async def test_without_a_discord_id_there_is_no_owner(written, name, owner, helper, web):  # noqa: F811
    name(written)

    refused = await web(helper, "PATCH", f"/admin/users/{helper.id}/permissions", json={"permissions": [MANAGE_ORDERS]})

    assert (refused.status_code, refused.json()["detail"]) == (403, ONLY_THE_OWNER)
    assert (await web(owner, "GET", "/admin/users")).status_code == 403
    assert (await web(helper, "GET", "/admin/stats")).status_code == 200  # nothing else changes


async def test_the_log_says_once_what_to_write(name, caplog):
    from app.owner import say_if_there_is_none

    for written in NOT_AN_ID:
        name(written)
        caplog.clear()
        with caplog.at_level(logging.WARNING):
            say_if_there_is_none()
        said, = caplog.messages
        assert "OWNER_DISCORD_ID=" in said and "Copy User ID" in said and "discord.owner_id in its tenant.yaml" in said
        assert said.startswith("[OWNER] OWNER_DISCORD_ID is " + ("not a Discord ID" if written.strip() else "not set"))
        assert not written.strip() or written not in said  # it can be something that was not meant for a log

    caplog.clear()
    for written in (OWNER, f" {OWNER} "):
        name(written)
        say_if_there_is_none()
    assert caplog.messages == []
    # The tests never run the lifespan: without this, nobody would miss it
    assert inspect.getsource(main.lifespan).count("say_if_there_is_none()") == 1
