"""Small stand-ins for the Discord objects and the API client the cogs touch.

They record what the bot did (messages sent, embeds edited, channels created,
API calls) so a test can assert on it. Nothing here opens a connection.
"""
from __future__ import annotations

import itertools
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import aiohttp
import discord

_message_ids = itertools.count(5001)
_channel_ids = itertools.count(9001)


def fill(form: discord.ui.Modal, **values) -> None:
    """Write in a form, and choose in its lists, as Discord gives it back."""
    for name, value in values.items():
        field = getattr(form, name)
        if isinstance(field, discord.ui.Label):
            field = field.component
        if isinstance(field, discord.ui.Select):
            field._values = value if isinstance(value, list) else [value]
        else:
            field._value = value


def embed_fields(embed: discord.Embed) -> dict[str, str]:
    """Field name -> value, in the order the embed shows them."""
    return {field.name: field.value for field in embed.fields}


def iso_in(seconds: float) -> str:
    """Naive UTC ISO string that many seconds from now, as the API sends roll_ends_at."""
    moment = datetime.now(timezone.utc) + timedelta(seconds=seconds)
    return moment.replace(tzinfo=None).isoformat()


# GET /services/categories, as the web reads it too
CATEGORIES = [
    {"name": name, "slug": slug, "icon": icon, "service_count": count} for name, slug, icon, count in (
        ("Mythic+", "MYTHIC_PLUS", "🔑", 3), ("Raids", "RAID", "⚔️", 1), ("Achievements", "ACHIEVEMENT", "🎖️", 0),
    )
]


def listed_service(**changes) -> dict:
    """A service as GET /bot/services lists it (backend/tests/test_sales_everywhere.py), without a sale.

    A customer without a loyalty discount pays its price.
    """
    service = {
        "id": "s-1", "name": "Mythic+ 10", "category": "MYTHIC_PLUS", "category_name": "Mythic+", "description": "A key in time",
        "price_eu": 100000, "price_us": 90000, "price_kr": 0, "price_tw": 0,
        "full_price_eu": 100000, "full_price_us": 90000, "full_price_kr": 0, "full_price_tw": 0,
        "sale": None, "loyalty": None, "required_options": [], "required_boosters": 1, "is_raid": False, **changes,
    }
    return {**{f"customer_price_{region}": service[f"price_{region}"] for region in ("eu", "us", "kr", "tw")}, **service}


def wallet(affiliate=0, milestones=0, *, price=100000, discount=0):
    """GET /bot/quote for a customer with these balances (backend/tests/test_discord_balance.py), as the API answers it."""
    def answer(asked: dict) -> tuple[int, dict]:
        left = price - discount
        from_affiliate = min(affiliate, left) if asked["use_affiliate_balance"] == "true" else 0
        from_milestones = min(milestones, left - from_affiliate) if asked["use_loyalty_balance"] == "true" else 0
        return 200, {
            "price": price, "loyalty_discount_gold": discount,
            "loyalty_discount_display": "Gold discount (5%)" if discount else None,
            "affiliate_balance": affiliate, "loyalty_balance": milestones,
            "affiliate_balance_used": from_affiliate, "loyalty_balance_used": from_milestones,
            "to_pay": left - from_affiliate - from_milestones,
        }
    return answer


def forbidden() -> discord.Forbidden:
    """What discord.py raises when a member has DMs closed."""
    return discord.Forbidden(SimpleNamespace(status=403, reason="Forbidden"), "Cannot send messages to this user")


def not_found() -> discord.NotFound:
    """What discord.py raises when a member or user does not exist."""
    return discord.NotFound(SimpleNamespace(status=404, reason="Not Found"), "Unknown Member")


class FakeAPI:
    """Stands in for shared_api.SharedAPIClient.

    Every method is async, records its call and returns the canned answer
    stored under its name in ``responses`` (a value, or a callable that
    receives the same arguments).
    """

    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple, dict]] = []
        self.responses: dict[str, object] = {
            "list_orders": [], "update_order": True, "assign_booster": {"success": True},
            "ticket_closed": {"success": True},
        }

    def called(self, name: str) -> list[tuple[tuple, dict]]:
        return [(args, kwargs) for called_name, args, kwargs in self.calls if called_name == name]

    def __getattr__(self, name: str):
        if name.startswith("_"):
            raise AttributeError(name)

        async def method(*args, **kwargs):
            self.calls.append((name, args, kwargs))
            # A command reads the same order as the loops, and only it hears why there is none
            answer = self.responses.get("get_order" if name == "read_order" and name not in self.responses else name)
            return answer(*args, **kwargs) if callable(answer) else answer

        method.__name__ = name
        return method


class FakeReply:
    """What aiohttp gives for a request, to run the real API client without a server."""

    def __init__(self, status, payload) -> None:
        self.status, self.payload = status, payload

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    def __await__(self):
        """aiohttp lets a request be awaited too, not only entered."""
        return self.__aenter__().__await__()

    def raise_for_status(self) -> None:
        if self.status >= 400:
            raise aiohttp.ClientResponseError(None, (), status=self.status)

    async def json(self):
        return self.payload

    async def text(self):
        return json.dumps(self.payload)


class FakeMessage:
    def __init__(self, embed=None, view=None, content=None, author=None, channel=None, created_at=None) -> None:
        self.id = next(_message_ids)
        self.channel = channel
        self.created_at = created_at or datetime.now(timezone.utc)
        self.attachments: list = []
        self.system = False  # what Discord writes by itself, like that somebody pinned a message
        self.content = content
        self.embeds = [embed] if embed is not None else []
        self.view = view
        self.author = author
        self.edits: list[dict] = []
        self.pinned = False
        self.sent_with: dict = {}  # every keyword FakeChannel.send got, e.g. allowed_mentions
        self.deleted = False

    @property
    def embed(self):
        return self.embeds[0] if self.embeds else None

    @property
    def jump_url(self) -> str:
        return f"https://discord.com/channels/{self.channel.guild.id}/{self.channel.id}/{self.id}"

    @property
    def components(self) -> list:
        """The rows of buttons, as Discord sends them back with a message."""
        return [SimpleNamespace(children=list(self.view.children))] if self.view is not None else []

    def is_system(self) -> bool:
        return self.system

    async def edit(self, **kwargs) -> "FakeMessage":
        self.edits.append(kwargs)
        if "embed" in kwargs:
            self.embeds = [kwargs["embed"]] if kwargs["embed"] is not None else []
        if "view" in kwargs:
            self.view = kwargs["view"]
        if "content" in kwargs:
            self.content = kwargs["content"]
        return self

    async def pin(self, **kwargs) -> None:
        self.pinned = True

    async def delete(self, **kwargs) -> None:
        if self.deleted:
            raise not_found()
        self.deleted = True


class FakeChannel:
    """A text channel; with ``text_channels`` it also passes for a category."""

    def __init__(self, id: int = 1, name: str = "channel", category_id: int | None = None) -> None:
        self.id = id
        self.name = name
        self.category_id = category_id
        self.category = None
        self.mention = f"<#{id}>"
        self.guild = self.me = None  # set by FakeGuild.add_channel. `me` is the author of what the bot sends here
        self.sent: list[FakeMessage] = []
        self.deleted = False
        self.created_at = datetime.now(timezone.utc)
        self.permissions: list[tuple[object, dict]] = []
        self.text_channels: list[FakeChannel] = []
        self.overwrites: dict = {}  # member or role -> discord.PermissionOverwrite

    async def send(self, content=None, **kwargs) -> FakeMessage:
        message = FakeMessage(
            embed=kwargs.get("embed"), view=kwargs.get("view"), content=content, author=self.me, channel=self,
        )
        if "file" in kwargs:
            message.attachments = [SimpleNamespace(filename=kwargs["file"].filename)]
        message.sent_with = kwargs
        self.sent.append(message)
        return message

    async def history(self, limit: int | None = 100, oldest_first: bool = False):
        visible = [message for message in self.sent if not message.deleted]
        if not oldest_first:
            visible.reverse()
        for message in visible[:limit]:
            yield message

    async def fetch_message(self, message_id: int) -> FakeMessage:
        message = next((m for m in self.sent if m.id == message_id and not m.deleted), None)
        if message is None:
            raise not_found()
        return message

    async def delete(self, reason=None) -> None:
        self.deleted = True

    async def set_permissions(self, target, *, overwrite=..., reason=None, **permissions) -> None:
        """As in discord.py 2.7 (test_ticket_access.py uses the real one): a bare id is refused, and somebody who
        is not in the server is not."""
        if not isinstance(target, (FakeMember, FakeRole)):
            raise ValueError("target parameter must be either Member or Role")
        self.permissions.append((target, permissions))
        known = next((who for who in self.overwrites if who.id == target.id), target)
        if overwrite is None:
            self.overwrites.pop(known, None)
        else:
            self.overwrites[known] = discord.PermissionOverwrite(**permissions) if overwrite is ... else overwrite

    def permissions_for(self, member) -> discord.Permissions:
        """What a member can do here with their own permission and the ones of their roles. An administrator, all."""
        if member.guild_permissions.administrator:
            return discord.Permissions.all()
        granted = discord.Permissions.none()
        for who, perms in self.overwrites.items():
            if who.id in (member.id, *(role.id for role in member.roles)):
                granted |= perms.pair()[0]
        return granted

    def overwrites_for(self, target) -> discord.PermissionOverwrite:
        return next((perms for who, perms in self.overwrites.items() if who.id == target.id), discord.PermissionOverwrite())


class FakeRole:
    def __init__(self, id: int, name: str = "role") -> None:
        self.id = id
        self.name = name
        self.mention = f"<@&{id}>"


class FakeMember:
    """A guild member or a plain user: both only need an id, a name and DMs here."""

    def __init__(self, id: int, name: str = "Booster", role_ids=(), dm_error: Exception | None = None) -> None:
        self.id = id
        self.name = name
        self.display_name = name
        self.mention = f"<@{id}>"
        self.roles = [FakeRole(role_id) for role_id in role_ids]
        self.guild_permissions = SimpleNamespace(administrator=False)
        self.dms: list[dict] = []
        self.dm_channel: list[FakeMessage] = []  # the same messages, to see how they were edited
        self.dm_id = id + 10**6  # the channel where they are
        self.bot = False
        self.dm_error = dm_error

    def __str__(self) -> str:
        return self.name

    async def send(self, content=None, **kwargs) -> FakeMessage:
        if self.dm_error is not None:
            raise self.dm_error
        self.dms.append({"content": content, **kwargs})
        message = FakeMessage(
            embed=kwargs.get("embed"), view=kwargs.get("view"), content=content, channel=SimpleNamespace(id=self.dm_id),
        )
        self.dm_channel.append(message)
        return message

    async def history(self, limit: int | None = 100):
        """The DM channel, newest first. It can be read with DMs closed too."""
        for message in self.dm_channel[::-1][:limit]:
            yield message


class FakeGuild:
    def __init__(self, channels=(), members=(), roles=(), id: int = 1, name: str = "Test Guild") -> None:
        self.id = id
        self.name = name
        self.default_role = FakeRole(id, "@everyone")
        self.me = FakeMember(999, "InfinityBot")
        self.me.bot = True
        self.channels: dict[int, FakeChannel] = {}
        self.members: dict[int, FakeMember] = {}
        self.roles: dict[int, FakeRole] = {role.id: role for role in roles}
        self.created: list[dict] = []
        self.unavailable = False
        self.filesize_limit = 10 * 1024 * 1024
        for channel in channels:
            self.add_channel(channel)
        for member in members:
            self.add_member(member)

    def add_channel(self, channel: FakeChannel) -> FakeChannel:
        channel.guild, channel.me = self, self.me
        self.channels[channel.id] = channel
        return channel

    def add_member(self, member: FakeMember) -> FakeMember:
        self.members[member.id] = member
        return member

    def get_channel(self, channel_id: int):
        channel = self.channels.get(channel_id)
        return None if channel is None or channel.deleted else channel

    @property
    def text_channels(self) -> list[FakeChannel]:
        return [channel for channel in self.channels.values() if not channel.deleted]

    def get_member(self, member_id: int):
        return self.members.get(member_id)

    async def fetch_member(self, member_id: int) -> FakeMember:
        member = self.members.get(member_id)
        if member is None:
            raise not_found()
        return member

    def get_role(self, role_id: int):
        return self.roles.get(role_id)

    async def create_text_channel(self, **kwargs) -> FakeChannel:
        channel = FakeChannel(
            id=next(_channel_ids),
            name=kwargs.get("name", "channel"),
            category_id=getattr(kwargs.get("category"), "id", None),
        )
        channel.overwrites = dict(kwargs.get("overwrites") or {})
        # The bot writes in it as soon as it is open, and there are servers where @everyone cannot read what was written before
        assert all(can.read_message_history for can in channel.overwrites.values() if can.read_messages), "They would find it empty"
        self.add_channel(channel)
        self.created.append({**kwargs, "channel": channel})
        return channel


class FakeBot:
    def __init__(self, api: FakeAPI, guild: FakeGuild) -> None:
        self.shared_api = api
        self.guild = guild
        self.user = guild.me
        self.cogs: dict[str, object] = {}
        self.views: list = []
        self.users: dict[int, FakeMember] = {}

    def get_guild(self, guild_id: int):
        return self.guild if guild_id == self.guild.id else None

    def get_channel(self, channel_id: int):
        return self.guild.get_channel(channel_id)

    def get_cog(self, name: str):
        return self.cogs.get(name)

    async def fetch_user(self, user_id: int) -> FakeMember:
        user = self.users.get(user_id) or self.guild.members.get(user_id)
        if user is None:
            raise not_found()
        return user

    def get_partial_messageable(self, channel_id: int):
        """A channel or the private messages of somebody, by its id alone."""
        channel = self.guild.get_channel(channel_id)
        members = [*self.guild.members.values(), *self.users.values()]
        messages = channel.sent if channel else next((m.dm_channel for m in members if m.dm_id == channel_id), [])

        async def gone():
            raise not_found()

        return SimpleNamespace(get_partial_message=lambda message_id: next(
            (message for message in messages if message.id == message_id), SimpleNamespace(delete=gone),
        ))

    def add_view(self, view, **kwargs) -> None:
        self.views.append(view)

    async def wait_until_ready(self) -> None:
        return None
