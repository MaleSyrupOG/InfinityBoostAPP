"""Recruitment cog for the teams of the orders that need several boosters.

Provides /invite, /remove, /leader, /start, /leave slash commands and DynamicItem-based
DM Accept/Decline buttons that survive bot restarts. The teams live in the backend:
sync_team makes Discord show one as it is and says what changed, after a notice or a
command, and follow_teams_task does it for what a notice did not bring.
"""
import asyncio
import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Iterable, Iterator

import discord
import looks
from discord import app_commands
from discord.ext import commands, tasks
from cogs.base import BaseCog, has_admin_role, refused, server
from cogs.tickets import call_in_orders_channel, invite_without_ticket, my_orders, started_lately

from config import Config
from gold import ask_if_sure
from roll_embed import ROLE_LABELS, countdown, order_price, seconds_left
from ticket_access import is_of, named_channels, take_out
from validation import as_text
from wording import counted

logger = logging.getLogger(__name__)

_MENTION_RE = re.compile(r"<@!?(\d+)>")
_INVITATION_RE = re.compile(r"invite:(?:accept|decline):([a-f0-9\-]+):\d+")

UNREACHABLE = "Could not reach the server. Try again or use the website."
NOT_YOURS = "Only the team leader or an admin can do this."
ONLY_ADMINS = "Only an admin can choose another leader."

# What the message of an invitation says once nobody can answer it, by what ended it
ENDED_BY = {
    "accept": "✅ You accepted this invitation on the website. The order is in My Orders.",
    "decline": "↩️ You declined this invitation on the website.",
    "remove": "🚫 This invitation was withdrawn.",
    "expire": "⌛ Your time to answer this invitation ran out.",
    "lead": "👑 You lead this team now. The order is in My Orders.",
    "cancel": "🚫 This order was cancelled.",
}
# The same when no notice said it, by the state of the place
ENDED_AS = {
    "declined": "This invitation is over: it was declined or its time ran out.",
    "reassigned": ENDED_BY["remove"],
}
# How a message can end that nobody has to send again
SETTLED = ("sent", "dm_closed", "not_mentioned")

# What the ticket reads of each change of a team, wherever it was made. The customer reads it too.
# With " ready" at the end, what is read if every place is taken: then there is nobody to wait for.
TICKET_READS = {
    "accept": "{mention} has accepted the invitation and joined the team!",
    "decline": "{name} has declined the invitation.",
    "leave": "{name} has left the team.",
    "remove": "{name} was removed from the team.",
    "gone": "{name} is not in the team any more.",
    "withdraw": "The invitation of {name} was withdrawn.",
    "lead": "{mention} leads this team now.",
    "back": "This order is back to building its team. It starts again when every place is taken.",
    "back ready": "This order is back to its team, and every place is taken. The leader can now use `/start` "
                  "to begin the boost.",
    "waits": "This order waits for its payment. Its team goes on when it is paid.",
    "fewer": "The team can start with {required} boosters. The leader can now use `/start` to begin the boost.",
    "time": "The team has more time to be complete. It ends {until}.",
}
REPLACE = "You can invite a replacement {invite}."  # with the command, or on the web if the ticket is not open
# What the leader reads in private of what somebody else did. {start}: with the command, or on the web, as {invite}
LEADER_READS = {
    "accept": "{name} accepted the invitation for order **{number}**.",
    "decline": f"{{name}} declined the invitation for order **{{number}}**. {REPLACE}",
    "leave": f"{{name}} has left the team for order **{{number}}**. {REPLACE}",
    "remove": f"An admin took {{name}} out of the team for order **{{number}}**. {REPLACE}",
    "gone": f"{{name}} is not in the team for order **{{number}}** any more. {REPLACE}",
    "back": "Order **{number}** is back to building its team. When every place is taken, start it again {start}.",
    "back ready": "Order **{number}** is back to its team, and every place is taken: start it {start}.",
    "waits": "Order **{number}** waits for its payment. Its team goes on when it is paid.",
    "fewer": "The team for order **{number}** can start with {required} boosters, and the gold is split among them. "
             "Start it {start}.",
    "time": "The team for order **{number}** has more time to be complete. It ends {until}.",
}
# What somebody reads in private of what was done with them
THEY_READ = {
    "lead": "You lead the team for order **{number}** now. Use `/invite` in its ticket to complete it, and `/start` "
            "when every place is taken.",
    "lead ready": "You lead the team for order **{number}** now, and every place is taken: start it {start}.",
    "lead without a ticket": "You lead the team for order **{number}** now. {on_the_web}",
    **dict.fromkeys(
        ("remove", "gone", "replaced"), "You are out of the team for order **{number}**, so you are not paid for it.",
    ),
}


# ---------------------------------------------------------------------------
# DynamicItem button for invitation DMs -- survives bot restarts
# ---------------------------------------------------------------------------

class InvitationButton(
    discord.ui.DynamicItem[discord.ui.Button],
    template=r"invite:(?P<action>accept|decline):(?P<ob_id>[a-f0-9\-]+):(?P<uid>\d+)",
):
    """Accept / Decline button for booster invitation DMs.

    Uses the DynamicItem pattern so button callbacks survive bot restarts.
    The custom_id encodes the action, OrderBooster UUID, and the target
    booster's Discord user ID for identity verification.
    """

    def __init__(self, action: str, order_booster_id: str, target_user_id: str) -> None:
        self.action = action
        self.order_booster_id = order_booster_id
        self.target_user_id = target_user_id
        if action == "accept":
            style = discord.ButtonStyle.success
            label = "Accept"
        else:
            style = discord.ButtonStyle.danger
            label = "Decline"
        super().__init__(
            discord.ui.Button(
                label=label,
                style=style,
                custom_id=f"invite:{action}:{order_booster_id}:{target_user_id}",
            )
        )

    @classmethod
    async def from_custom_id(
        cls,
        interaction: discord.Interaction,
        item: discord.ui.Button,
        match: re.Match,
    ):
        return cls(match.group("action"), match.group("ob_id"), match.group("uid"))

    async def callback(self, interaction: discord.Interaction) -> None:
        cog, message = interaction.client.get_cog("RecruitmentCog"), interaction.message
        if self.action == "decline" and cog and str(interaction.user.id) == self.target_user_id:
            await ask_if_sure(
                interaction, cog.api, looks.QUESTIONS["declineInvitation"], lambda answered: self._handle_decline(answered, message, cog))
            return
        await interaction.response.defer()

        # Verify the interacting user is the intended recipient
        if str(interaction.user.id) != self.target_user_id:
            await interaction.followup.send(
                "This invitation is not for you.", ephemeral=True,
            )
            return

        if not cog:
            await interaction.followup.send(
                "Bot is not fully loaded. Please try again.", ephemeral=True,
            )
            return

        await self._handle_accept(interaction, cog)

    async def _was_answered(self, interaction: discord.Interaction, message: discord.Message, result: dict | None) -> bool:
        """False if the API did not take the answer. Only a refusal ends the message: a failure can pass."""
        if not result:
            await interaction.followup.send(UNREACHABLE, ephemeral=True)
            return False
        if "error" in result:
            await interaction.followup.send(result["error"], ephemeral=True)
            await message.edit(content=result["error"], view=None)
            return False
        return True

    # -- accept flow ----------------------------------------------------------

    async def _handle_accept(
        self, interaction: discord.Interaction, cog: "RecruitmentCog"
    ) -> None:
        result = await cog.api.accept_invitation(self.order_booster_id)
        if not await self._was_answered(interaction, interaction.message, result):
            return

        # Build enhanced DM update with role and team status
        role = result.get("role", "unknown")
        role_display = _role_label(role)
        emoji = _ROLE_EMOJI.get(role, "\u2694\ufe0f")
        filled = result.get("filled_slots", "?")
        required = result.get("required_boosters", "?")

        # Mutate existing embed — _end_message reads the same object reference
        embed = (
            interaction.message.embeds[0]
            if interaction.message and interaction.message.embeds
            else None
        )
        if embed:
            embed.title = f"Accepted \u2014 {emoji} {role_display}"

            if result.get("group_ready"):
                embed.add_field(
                    name="Team Status",
                    value=f"\U0001f389 All {required} slots filled! Team ready.",
                    inline=False,
                )
            else:
                remaining = (
                    required - filled
                    if isinstance(required, int) and isinstance(filled, int)
                    else "?"
                )
                embed.add_field(
                    name="Team Status",
                    value=f"{filled}/{required} slots filled. Waiting for {remaining} more...",
                    inline=False,
                )

        await _end_message(interaction.message, discord.Color.green(), "You accepted this invitation")

        await interaction.followup.send(
            "You have accepted the invitation!", ephemeral=True,
        )

        # The ticket opens for them, and the message of the team counts them
        await cog.sync_team(result["order_number"], {self.order_booster_id: "accept"})

    # -- decline flow ---------------------------------------------------------

    async def _handle_decline(
        self, interaction: discord.Interaction, message: discord.Message, cog: "RecruitmentCog"
    ) -> bool:
        """`message` is the invitation. False if nobody knows the answer, and it can be pressed again."""
        result = await cog.api.decline_invitation(self.order_booster_id)
        if not await self._was_answered(interaction, message, result):
            return bool(result)

        # Parse role from the embed title (format: "Team Invitation — {Role}")
        role_display = "Unknown"
        embed = message.embeds[0] if message.embeds else None
        if embed and embed.title:
            title_match = re.search(r"\u2014\s*(.+)$", embed.title)
            if title_match:
                role_display = title_match.group(1).strip()

        if embed:
            embed.title = f"Declined \u2014 {role_display}"

        await _end_message(message, discord.Color.red(), "You declined this invitation")
        await interaction.followup.send(
            "You have declined the invitation.", ephemeral=True,
        )

        # The leader hears it, to invite a replacement
        await cog.sync_team(result["order_number"], {self.order_booster_id: "decline"})
        return True


class InvitationView(discord.ui.View):
    """View wrapping Accept + Decline DynamicItem buttons for DM delivery."""

    def __init__(self, order_booster_id: str, target_user_id: str) -> None:
        super().__init__(timeout=None)
        self.add_item(InvitationButton("accept", order_booster_id, target_user_id))
        self.add_item(InvitationButton("decline", order_booster_id, target_user_id))


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def resolve_order_number(channel: discord.TextChannel) -> str | None:
    """Extract order number from a ticket channel name.

    Channel names follow the pattern ``order-wow-NNNN`` (lowercase).
    Returns ``WOW-NNNN`` (uppercase) or *None* if the channel name does
    not match the expected pattern.
    """
    name = channel.name
    if name.startswith("order-"):
        return name.replace("order-", "", 1).upper()
    return None


def _find_caller_in_group(group: dict, discord_id: str) -> dict | None:
    """Return the booster dict for *discord_id* inside *group*, or None."""
    for b in group.get("boosters", []):
        if b.get("discord_id") == discord_id and _holds_place(b):
            return b
    return None


def _holds_place(place: dict) -> bool:
    """In the team, or still in time to answer: the same as holds_place in the backend."""
    if place["status"] == "invited":
        expires_at = place.get("invitation_expires_at")
        return not expires_at or seconds_left(expires_at) > 0
    return place["status"] not in ("declined", "reassigned")


def _is_recent(place: dict) -> bool:
    """Did the invitation end today, or is it still open? To look for its message opens a private channel, and
    Discord limits how many: after a restart, the older ones stay as they are."""
    return seconds_left(place["invitation_expires_at"], datetime.now(timezone.utc) - timedelta(days=1)) > 0


def _how_it_ended(team: dict, place: dict, told: str | None) -> str:
    """What the message of an invitation says once nobody can answer it."""
    if team["status"] == "cancelled":
        return ENDED_BY["cancel"]
    if place["role"] == "lead" and _holds_place(place):
        return ENDED_BY["lead"]
    return ENDED_BY.get(told) or ENDED_AS.get(place["status"], ENDED_BY["accept"])


def _what_happened(old: dict | None, place: dict, told: str | None) -> str | None:
    """What a change of one place is for the people who read about it. None: nothing, or it is said in another way."""
    status, led = place["status"], bool(old) and old["role"] == "lead" and _holds_place(old)
    if place["role"] == "lead":
        return "lead" if _holds_place(place) and not led else "replaced" if led and not _holds_place(place) else None
    if status == "invited":
        return "invite"
    if status == "accepted":
        return None if old and old["status"] == "active" else "accept"  # the order only went back to its team
    if status == "declined":
        return None if told == "expire" or place["expiry_untold"] else "decline"  # _tell_expiry says the first
    if status == "reassigned":
        return "withdraw" if not place["joined"] else told if told in ("leave", "remove") else "gone"
    return None


def _news(was: dict | None, team: dict, why: dict[str, str], action: str | None) -> list[tuple[str, dict | None]]:
    """What happened to a team since the bot read it, each thing with its place if it has one.

    It compares: so it is said once, whoever did it and wherever, even if no notice said it. The first time
    there is nothing to compare with, and only the notice knows.
    """
    if team["status"] == "pending":  # nobody builds it until its payment comes
        return [("waits", None)] if (was["status"] != "pending" if was else action == "back") else []
    if team["status"] not in ("confirmed", "in_progress"):
        return []  # what ends with the order is not news of its team
    before = {place["id"]: place for place in was["boosters"]} if was else {}
    news = []
    for place in team["boosters"]:
        old, told = before.get(place["id"]), why.get(place["id"])
        if (told or was) and not (old and (old["status"], old["role"]) == (place["status"], place["role"])):
            happened = _what_happened(old, place, told)
            if happened:
                news.append((happened, place))

    if not was:
        return news + ([(action, None)] if action in ("start", "back", "fewer", "time") else []) \
            + ([("ready", None)] if team["assembly_status"] == "ready" and "accept" in why.values() else [])
    now, then = team["assembly_status"], was["assembly_status"]
    if now == "in_progress" and then != "in_progress":
        news.append(("start", None))
    elif then == "in_progress" and now != "in_progress" or was["status"] == "pending":
        news.append(("back", None))  # it had started, or it waited for its payment
    elif team["required_boosters"] < was["required_boosters"]:
        news.append(("fewer", None))
    elif now == "ready" and then == "assembling":
        news.append(("ready", None))
    elif not news and now == then == "assembling" \
            and (team["assembly_timeout_at"] or "") > (was["assembly_timeout_at"] or ""):
        news.append(("time", None))
    return news


def _pages(lines: Iterable[str]) -> Iterator[str]:
    """Whole lines in as many messages as they need: Discord refuses one over 2,000 characters."""
    page = ""
    for line in lines:
        if page and len(page) + 1 + len(line) > 2000:
            yield page
            page = ""
        page += f"\n{line}" if page else line
    if page:
        yield page


def _role_label(role: str | None) -> str:
    return ROLE_LABELS.get(role) or (role or "unknown").title()


def _find_lead_in_group(group: dict) -> dict | None:
    """Return who leads *group* now, or None. Whoever led it before keeps their role in a place that is over."""
    for b in group.get("boosters", []):
        if (b.get("role") or "").upper() == "LEAD" and _holds_place(b):
            return b
    return None


_VALID_ROLE_KEYWORDS = {"tank", "healer", "mdps", "rdps"}

_ROLE_EMOJI: dict[str, str] = {
    "tank": "\U0001f6e1\ufe0f",   # shield
    "healer": "\u2695\ufe0f",     # medical cross
    "mdps": "\u2694\ufe0f",       # crossed swords
    "rdps": "\U0001f3af",         # bullseye
    "lead": "\u2b50",             # star
}


def _parse_mentions_with_roles(
    text: str,
) -> tuple[list[str], dict[str, str] | None]:
    """Parse mention text to extract discord IDs and optional role assignments.

    Supports two formats:
      - Plain: ``@user1 @user2`` → (["123","456"], None)
      - With roles: ``@user1 tank @user2 healer`` → (["123","456"], {"123":"tank","456":"healer"})

    Returns (discord_ids, roles_dict_or_None).
    """
    tokens = re.split(r"(<@!?\d+>)", text)
    discord_ids: list[str] = []
    roles: dict[str, str] = {}
    current_id: str | None = None

    for token in tokens:
        token = token.strip()
        if not token:
            continue
        match = _MENTION_RE.match(token)
        if match:
            current_id = match.group(1)
            discord_ids.append(current_id)
        elif current_id is not None and token.lower() in _VALID_ROLE_KEYWORDS:
            roles[current_id] = token.lower()
            current_id = None
        else:
            current_id = None

    return discord_ids, roles if roles else None


def _parse_order_from_embed(message: discord.Message | None) -> str | None:
    """Extract order number from the invite embed description."""
    if not message or not message.embeds:
        return None
    desc = message.embeds[0].description or ""
    match = re.search(r"order \*\*(.+?)\*\*", desc)
    return match.group(1) if match else None


def _invitation_in(message: discord.Message) -> str | None:
    """The id of the invitation whose buttons a message still has. After a restart, only the message knows it."""
    for row in message.components:
        for button in getattr(row, "children", ()):
            match = _INVITATION_RE.fullmatch(getattr(button, "custom_id", None) or "")
            if match and not getattr(button, "disabled", False):
                return match.group(1)
    return None


def _build_member_line(number: int, place: dict) -> str:
    """Who has a place of the team, with what they play."""
    in_team = place["status"] in ("accepted", "active", "completed")
    name = f"<@{place['discord_id']}>" if in_team and place.get("discord_id") \
        else as_text(discord.utils.escape_markdown(place.get("discord_username") or "Unknown"))
    roles = ["Leader"] if place["role"] == "lead" else []
    if place.get("plays"):
        roles.append(_role_label(place["plays"]))
    status = place["status"].title()
    return " · ".join([f"**{number}.** {name}", *roles, status])


def team_title(order_number: str) -> str:
    """Of the message of a team in its ticket. The bot finds it by this."""
    return f"Team - {order_number}"


def _who_invites(place: dict) -> str | None:
    return as_text(discord.utils.escape_markdown(place["invited_by"])) if place.get("invited_by") else None


def _build_invite_embed(team: dict, place: dict) -> discord.Embed:
    """The private message of an invitation, wherever it was sent from: all of it comes from the team."""
    order_context = team["order"]
    role = place["plays"]
    role_display = _role_label(role)
    emoji = _ROLE_EMOJI.get(role, "\u2694\ufe0f")
    order_number, sender = team["order_number"], _who_invites(place)

    embed = discord.Embed(
        title=f"Team Invitation \u2014 {role_display}",
        description=(
            f"**{sender}** invites you to join order **{order_number}**." if sender
            else f"You have been invited to join order **{order_number}**."
        ),
        color=discord.Color.from_str("#FFD700"),
    )
    if place["invitation_expires_at"]:
        # The mark of the time left works in the description, not in a footer
        embed.description += f"\nExpires {countdown(place['invitation_expires_at'])}"

    # Service, Character, Region from order_context
    embed.add_field(
        name="Service",
        value=as_text(order_context.get("service_name") or looks.CUSTOM_ORDER),
        inline=True,
    )
    char_name = order_context.get("character_name", "?")
    char_realm = order_context.get("character_realm", "?")
    embed.add_field(name="Character", value=as_text(f"{char_name}-{char_realm}"), inline=True)
    region = order_context.get("region", "?")
    embed.add_field(name="Region", value=region.upper() if region else "?", inline=True)

    # Role and payout
    embed.add_field(name="Your Role", value=f"{emoji} {role_display}", inline=True)
    payout = order_context["payout_per_booster"]
    embed.add_field(
        name="Your Payout",
        value=f"{payout:,}g",
        inline=True,
    )
    # What the customer sends: with a balance it is less than what the team shares
    embed.add_field(
        name="Total",
        value=order_price(order_context),
        inline=True,
    )

    # Estimated duration from service config
    estimated_minutes = order_context.get("estimated_minutes")
    if estimated_minutes:
        if estimated_minutes >= 60:
            hours = estimated_minutes // 60
            mins = estimated_minutes % 60
            duration_str = f"{hours}h {mins}m" if mins else f"{hours}h"
        else:
            duration_str = f"{estimated_minutes}m"
        embed.add_field(name="Expected Duration", value=duration_str, inline=True)

    # The roles of the team (full-width field)
    role_breakdown = order_context.get("role_breakdown")
    if role_breakdown:
        comp_parts: list[str] = []
        for rname, rdata in role_breakdown.items():
            comp_parts.append(f"{_role_label(rname)}: {rdata['filled']}/{rdata['required']}")
        embed.add_field(
            name="Team",
            value=" | ".join(comp_parts),
            inline=False,
        )

    embed.add_field(
        name="On the website",
        value=f"[Accept or decline in My Orders]({Config.FRONTEND_URL}/booster/orders)",
        inline=False,
    )
    return embed


async def _end_message(
    message: discord.Message,
    color: discord.Color,
    footer_text: str,
) -> None:
    """Take the buttons off the DM message and recolour the embed."""
    embed = message.embeds[0] if message.embeds else None
    if embed:
        embed.color = color
        embed.set_footer(text=footer_text)

    # Without a text: the check of the teams can have written there that they answered on the website.
    await message.edit(content=None, embed=embed, view=None)


# ---------------------------------------------------------------------------
# Cog
# ---------------------------------------------------------------------------

class TeamMemory:
    """What this process did in Discord about a team. The API has the team: this only saves doing it twice."""

    def __init__(self) -> None:
        self.lock = asyncio.Lock()  # one change at a time
        self.shown: tuple | None = None  # the team as Discord shows it
        self.team: dict | None = None  # the team as it was read: what is different the next time is said
        self.pending: set[str] = set()  # invitations whose message may still have its buttons
        # How each message ended, in case the backend did not hear it: nobody is called twice
        self.delivered: dict[str, str] = {}
        self.put_out: set[str] = set()  # places whose owner already lost the ticket: an admin can let them in again
        self.outside: set[str] = set()  # places of whoever has to read the ticket and was not in the server
        self.unexplained: set[str] = set()  # places that are over, and no notice has said why yet
        self.attended: set[str] = set()  # leaders whose ticket was seen, or cannot open: an admin can have closed it
        self.told: set[str] = set()  # invitations whose end the leader knows, in case the backend did not hear it


class RecruitmentCog(BaseCog):
    """Slash commands for multi-booster recruitment."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.api = bot.shared_api
        self.group_embed_messages: dict[str, int] = {}  # order_number -> message_id
        self._teams: dict[str, TeamMemory] = {}  # order_number -> what was done about it
        self._without_one: set[str] = set()  # teams whose ticket nobody had opened in the last check
        self._late_told: set[tuple[str, str]] = set()  # the hours whose end was told, in case the backend did not hear it
        self.follow_teams_task.start()
        self.check_assembly_timeout_task.start()

    def cog_unload(self) -> None:
        self.follow_teams_task.cancel()
        self.check_assembly_timeout_task.cancel()

    # -- the team as the API has it --------------------------------------------

    def find_ticket(self, team: dict, kind: str = "order") -> discord.TextChannel | None:
        """The ticket of a team, or the channel of its dispute. `team` says its number and when its order was made."""
        guild = server(self.bot)
        return next(iter(named_channels(guild, team, kind)), None) if guild else None

    async def _team_here(self, interaction: discord.Interaction) -> dict | None:
        """The team of the ticket where a command is used. None, and it says why, if this is no ticket of an order or the API
        does not say whose it is. A channel from another copy of the app can have a number that no order has."""
        number = resolve_order_number(interaction.channel)
        team = await self.api.find_group(number) if number else None
        if team and "error" not in team and is_of(interaction.channel, team["created_at"]):
            return team
        await interaction.followup.send(
            UNREACHABLE if number and not team else "This command can only be used in an order ticket channel.", ephemeral=True,
        )
        return None

    async def apply_web_change(self, number, action, data):
        """The web changed a team. The notice only says why: what Discord does comes from the team as it is now."""
        member_id = data.get("member_id")
        why = {member_id: action} if member_id else None
        if await self.sync_team(number, why, action=action, by=data.get("by")) is None:
            raise RuntimeError("Team not available")

    async def sync_team(
        self, number: str, why: dict[str, str] | None = None, *, action: str | None = None, by: str | None = None,
        repost: bool = True,
    ) -> dict[str, str | None] | None:
        """Make Discord show a team: its invitations, who reads the ticket and the message of the team. Then say
        what changed since the last time.

        `why` is what happened to each place and `action` to the whole team, when somebody told, and `by` who
        did it. `repost` writes the message of the team again if it is not among the last ones of the ticket.
        Returns how the message of each open invitation ended, or None if the team could not be read.
        """
        why = why or {}
        memory = self._teams.setdefault(number, TeamMemory())
        async with memory.lock:
            # Read inside the lock, or an older answer could undo a newer one.
            team = await self.api.get_group(number)
            guild = server(self.bot)
            if not team or not guild:
                return None
            channel = self.find_ticket(team)
            first = memory.shown is None  # after a restart nobody remembers which messages were left with their buttons
            news = _news(memory.team, team, why, action)
            gone = {place["id"] for happened, place in news if happened == "gone"}
            too_soon = not why and not action and not gone <= memory.unexplained
            if too_soon:
                # The notice says who took them out, and comes after what the web says to everybody. It has until
                # the next pass, which says all of it: the team as it was read before is still there to compare.
                memory.unexplained |= gone
                news = []
            else:
                memory.team = team

            deliveries = {}
            for place in team["boosters"]:
                member_id = place["id"]
                if place["status"] == "invited":
                    memory.pending.add(member_id)
                    deliveries[member_id] = await self._deliver(guild, team, place, memory)
                elif member_id in memory.pending or place["invitation_expires_at"] and (
                    member_id in why or first and _is_recent(place)
                ):
                    await self._close_invitation(guild, number, place, _how_it_ended(team, place, why.get(member_id)))
                    memory.pending.discard(member_id)
            memory.shown = () if too_soon else self._signature(team)
            if channel:
                try:
                    await self._match_ticket(guild, channel, team, memory)
                    await self._paint_team(channel, team, repost)
                except discord.HTTPException as e:
                    logger.warning("[Recruitment] Could not bring the ticket of %s up to date: %s", number, e)
                    if not isinstance(e, discord.Forbidden):  # that one would fail on every pass
                        memory.shown = ()
            dispute = self.find_ticket(team, "dispute")
            if dispute and not await self._let_in(guild, dispute, team):
                memory.shown = ()
            await self._say(guild, channel, team, news, by)
            for place in team["boosters"]:
                if place["expiry_untold"]:
                    await self._tell_expiry(channel, team, place, memory)
        if not channel:
            await self._open_ticket(guild, team, memory)
        return deliveries

    async def _say(
        self, guild: discord.Guild, channel: discord.TextChannel | None, team: dict, news: list, by: str | None,
    ) -> None:
        """Write what changed in the ticket, and to the leader and whoever it was done to in private."""
        number, lead = team["order_number"], _find_lead_in_group(team)
        ready = team["assembly_status"] == "ready"

        def read(texts: dict[str, str], happened: str) -> str | None:
            return ready and texts.get(f"{happened} ready") or texts.get(happened)

        about = {
            "number": number, "required": team["required_boosters"], "on_the_web": invite_without_ticket(),
            "invite": "with `/invite`" if channel else f"in {my_orders()}",
            "start": "with `/start` in its ticket" if channel else f"in {my_orders()}",
            "until": countdown(team["assembly_timeout_at"]) if team["assembly_timeout_at"] else "soon",
        }
        guests = [place["discord_id"] for happened, place in news if happened == "invite"]
        if guests:
            await self._write(
                channel, f"Invitations sent to: {', '.join(f'<@{guest}>' for guest in guests)}. Waiting for responses...",
            )
        complete = ("ready", None) in news
        for happened, place in news:
            member = guild.get_member(int(place["discord_id"])) if place and (place["discord_id"] or "").isdigit() else None
            name = member.display_name if member else place["discord_username"] or "Somebody" if place else ""
            name = as_text(discord.utils.escape_markdown(name))
            words = {**about, "name": name, "mention": member.mention if member else name}
            if happened in TICKET_READS:
                await self._write(channel, read(TICKET_READS, happened).format(**words))
            elif happened == "start":
                await self._write(channel, embed=discord.Embed(
                    title="Boost Started",
                    description=f"Order **{number}** is now **in progress**!",
                    color=looks.ORDER["in_progress"].color,
                ))
            elif happened == "ready":
                await self._write(channel, embed=discord.Embed(
                    title="Team Ready",
                    description="All slots are filled! The leader can now use `/start` to begin the boost.",
                    color=looks.TEAM["ready"].color,
                ))
            if happened in THEY_READ:
                text = read(THEY_READ, happened)
                if not channel and not ready:
                    text = THEY_READ.get(f"{happened} without a ticket", text)
                await self._dm(guild, place["discord_id"], text.format(**words))
            # They know what they did themselves, and whoever is out is why the order went back.
            known = by == lead["discord_id"] if lead else True
            if happened in LEADER_READS and not known and not (happened == "back" and len(news) > 1):
                text = read(LEADER_READS, happened).format(**words)
                if happened == "accept" and complete:
                    text += f" The team is complete: start it {about['start']}."
                await self._dm(guild, lead["discord_id"], text)

    async def _write(self, channel: discord.TextChannel | None, text: str | None = None, **what) -> None:
        """One line in the ticket. The team is as it should be already: a line that fails is only logged."""
        if not channel:
            return
        only_people = discord.AllowedMentions(everyone=False, roles=False, users=True)  # a name can be anything
        try:
            await channel.send(text, allowed_mentions=only_people, **what)
        except discord.HTTPException as e:
            logger.warning("[Recruitment] Could not write in %s: %s", channel.mention, e)

    async def _dm(self, guild: discord.Guild, discord_id: str | None, text: str) -> None:
        try:
            member = await self._find_member(guild, discord_id)
            if member:
                await member.send(text)
        except discord.HTTPException as e:
            logger.warning("[Recruitment] Could not write to %s: %s", discord_id, e)

    def _without_ticket(self, team: dict, memory: TeamMemory) -> dict | None:
        """The leader of a team that has no ticket yet, if it opens here: the end of the roll did not do it.

        An admin chose them after somebody who was not in the server, or they were not in it themselves. Or Discord did not let
        the bot open it, and it is time to try again: at once, if that was before the bot started.
        """
        number, lead, booster_cog = team["order_number"], _find_lead_in_group(team), self.bot.get_cog("BoosterCog")
        if not lead or team["status"] not in ("confirmed", "in_progress"):
            return None
        if booster_cog and booster_cog.can_try_again(number):
            return lead
        if lead["id"] in memory.attended:
            return None
        if number in self._without_one and self._nobody_opened_it(team):
            return lead
        was_changed = any(place["role"] == "lead" and not _holds_place(place) for place in team["boosters"])
        return lead if was_changed or lead["id"] in memory.outside else None

    def _nobody_opened_it(self, team: dict) -> bool:
        """Has this team no ticket, as the API says it? Then the bot was started again after Discord refused it. The end of its
        roll opens it, and has until the next check. A team that plays since long ago goes on without one, as any other order."""
        number, booster_cog = team["order_number"], self.bot.get_cog("BoosterCog")
        return (
            team["discord_channel_id"] is None and not self.find_ticket(team)
            and (team["status"] == "confirmed" or started_lately(team))
            and booster_cog is not None and not booster_cog.was_refused(number) and not booster_cog.ends_its_roll(number)
        )

    async def _open_ticket(self, guild: discord.Guild, team: dict, memory: TeamMemory) -> None:
        """A leader needs the ticket to invite and start. What fails is tried again on the next pass."""
        number, booster_cog = team["order_number"], self.bot.get_cog("BoosterCog")
        lead = _find_lead_in_group(team)
        try:
            member = await self._find_member(guild, lead["discord_id"]) if lead else None
            if lead and not member:
                memory.outside.add(lead["id"])
            if not member or not booster_cog or not self._without_ticket(team, memory):
                return
            order = await self.api.get_order(number)
            if not order or booster_cog.is_opening(number) or self.find_ticket(team):
                return  # another pass, or the end of its roll, opens it
            async with booster_cog.opening_ticket(number):
                await booster_cog.open_ticket(guild, order, member, lead["plays"])
            memory.attended.add(lead["id"])
        except discord.HTTPException as e:
            logger.warning("[Recruitment] Could not open the ticket of %s: %s", number, e)

    def _signature(self, team: dict) -> tuple:
        """What Discord shows of a team. The ticket and the channel of its dispute count: they can open after
        somebody accepted."""
        channel, dispute = self.find_ticket(team), self.find_ticket(team, "dispute")
        return (
            team["status"], team["assembly_status"], team["assembly_timeout_at"], team["required_boosters"],
            channel.id if channel else None, dispute.id if dispute else None,
            tuple((place["id"], place["status"], place["role"]) for place in team["boosters"]),
        )

    async def _deliver(self, guild: discord.Guild, team: dict, place: dict, memory: TeamMemory) -> str | None:
        """Send an invitation that has not arrived yet, and tell the backend how it ended."""
        member_id = place["id"]
        if place["delivery"] in SETTLED or not _holds_place(place):
            return place["delivery"]
        result = memory.delivered.get(member_id)
        if result is None:
            result = await self._send_invitation(guild, team, place)
            if result in SETTLED:
                memory.delivered[member_id] = result
        if result != place["delivery"]:
            await self.api.report_delivery(member_id, result)
        return result

    async def _send_invitation(self, guild: discord.Guild, team: dict, place: dict) -> str:
        """The private message, unless it is there already. Returns a Delivery (backend/app/models/order.py)."""
        number, discord_id, member = team["order_number"], place["discord_id"], None
        try:
            member = await self._find_member(guild, discord_id)
            if member is None:
                return "not_in_server"
            messages = await self._invitations_of(member, number)
            for member_id, message in messages.items():
                if member_id != place["id"]:
                    await message.edit(content="There is a newer invitation to this order.", view=None)
            if place["id"] not in messages:
                await member.send(embed=_build_invite_embed(team, place), view=InvitationView(place["id"], discord_id))
                await asyncio.sleep(0.5)  # a whole team at once stays under the limits of Discord
            return "sent"
        except discord.Forbidden:
            logger.warning("[Recruitment] Cannot DM %s for %s - DMs disabled", discord_id, number)
        except Exception as e:
            logger.error("[Recruitment] Could not send the invitation of %s for %s: %s", discord_id, number, e)
            return "failed"
        sender = _who_invites(place)
        expires_at = place["invitation_expires_at"]
        mentioned = await call_in_orders_channel(
            guild, member,
            (f"**{sender}** invites you" if sender else "You are invited")
            + f" to order **{number}** as {_role_label(place['plays'])}. Accept or decline before it expires"
            + (f" {countdown(expires_at)}" if expires_at else ""),
            expires_at,
        )
        return {True: "dm_closed", False: "not_mentioned", None: "failed"}[mentioned]

    @staticmethod
    async def _find_member(guild: discord.Guild, discord_id: str | None) -> discord.Member | None:
        """A member of the server. None if they are not in it."""
        try:
            return guild.get_member(int(discord_id)) or await guild.fetch_member(int(discord_id))
        except (TypeError, ValueError, discord.NotFound):
            return None

    @staticmethod
    async def _invitations_of(member: discord.Member, number: str) -> dict[str, discord.Message]:
        """The messages of somebody that still ask about this order, by the id of the invitation."""
        found = {}
        async for message in member.history(limit=50):
            member_id = _invitation_in(message)
            if member_id and _parse_order_from_embed(message) == number:
                found[member_id] = message
        return found

    async def _close_invitation(self, guild: discord.Guild, number: str, place: dict, text: str) -> None:
        """Nobody has to answer any more: the message loses its buttons and says what happened."""
        try:
            member = await self._find_member(guild, place["discord_id"])
            message = (await self._invitations_of(member, number)).get(place["id"]) if member else None
            if message:
                await message.edit(content=text, view=None)
        except discord.HTTPException as e:
            logger.warning("[Recruitment] Could not close the invitation of %s to %s: %s", place["discord_id"], number, e)

    async def _match_ticket(
        self, guild: discord.Guild, channel: discord.TextChannel, team: dict, memory: TeamMemory
    ) -> None:
        """Whoever is in the team reads its ticket, and whoever has a place but has not accepted it does not.

        Not only whoever left: invited again, their new place does not say that they were removed. The
        customer, the admins and anybody without a place that an admin added by hand stay as they are.
        A place is done (put_out) only when its permission is gone: until then every change of the team tries again.
        """
        lead = _find_lead_in_group(team)
        if lead:
            memory.attended.add(lead["id"])
        for place in team["boosters"]:
            joined = place["status"] in ("accepted", "active")
            if joined:
                memory.put_out.discard(place["id"])
            if (
                place["discord_id"] == team["customer_discord_id"]
                or place["status"] == "completed" or place["id"] in memory.put_out
                or not (place["discord_id"] or "").isdigit()
            ):
                continue
            # By their id: Discord keeps the permission of whoever left the server.
            can_read = channel.overwrites_for(discord.Object(int(place["discord_id"]))).read_messages
            if not joined:
                if can_read:
                    await take_out(self.bot, channel, place["discord_id"])
                memory.put_out.add(place["id"])
            elif can_read is None:
                member = await self._find_member(guild, place["discord_id"])
                if member:
                    memory.outside.discard(place["id"])
                    await channel.set_permissions(member, read_messages=True, send_messages=True, attach_files=True)
                else:
                    memory.outside.add(place["id"])

    async def _let_in(self, guild: discord.Guild, dispute: discord.TextChannel, team: dict) -> bool:
        """Whoever joins the team while its order has a dispute open reads that channel too, as on the web.

        The channel opens with the team of that moment (webhook_handlers.py). Nobody is taken out of it here: an
        admin may still want to hear whoever left. False if somebody is still out, and the next pass can let them in.
        """
        done = True
        for place in team["boosters"]:
            if place["status"] not in ("accepted", "active") or not (place["discord_id"] or "").isdigit():
                continue
            try:
                if dispute.overwrites_for(discord.Object(int(place["discord_id"]))).read_messages is None:
                    member = await self._find_member(guild, place["discord_id"])
                    if member:
                        await dispute.set_permissions(member, read_messages=True, send_messages=True, attach_files=True)
            except discord.HTTPException as e:
                logger.warning("[Recruitment] Could not let %s in %s: %s", place["discord_id"], dispute.name, e)
                done = done and isinstance(e, discord.Forbidden)  # that one would fail on every pass
        return done

    async def tell_leader(self, team: dict | None, text: str) -> None:
        """DM the leader of a team."""
        lead = _find_lead_in_group(team or {})
        guild = server(self.bot)
        if lead and guild:
            await self._dm(guild, lead["discord_id"], text)

    async def _tell_expiry(
        self, channel: discord.TextChannel | None, team: dict, place: dict, memory: TeamMemory
    ) -> None:
        """Whoever has to look for somebody else finds out: in the ticket, and the leader in private.

        The backend keeps it until it hears that they know: it is said once, even if the bot was off.
        """
        number, name = team["order_number"], as_text(place["discord_username"] or "Somebody")
        if place["id"] not in memory.told:
            try:
                if channel:
                    await channel.send(f"Invitation to **{name}** has expired.")
            except discord.HTTPException as e:
                logger.warning("[Recruitment] Could not tell %s about an expired invitation: %s", number, e)
                if not isinstance(e, discord.Forbidden):
                    return  # the next pass tries again
            await self.tell_leader(
                team, f"Invitation to **{name}** for order **{number}** has expired. "
                + ("Use `/invite` to invite a replacement." if channel else f"You can invite a replacement in {my_orders()}."),
            )
            memory.told.add(place["id"])
        await self.api.expiry_told(place["id"])

    @tasks.loop(seconds=15)
    async def follow_teams_task(self) -> None:
        """Bring Discord up to date with the teams when a notice did not arrive, or the bot was off."""
        try:
            known = set(self._teams)
            teams = await self.api.get_teams()
            guild = server(self.bot)
            if teams is None or not guild:
                return
            without_one = set()
            for team in teams:
                number = team["order_number"]
                known.discard(number)
                try:
                    if self._nobody_opened_it(team):
                        without_one.add(number)
                    if self._is_behind(guild, team):
                        # In a long ticket, every restart would write again the message of a team that plays.
                        await self.sync_team(number, repost=team["assembly_status"] != "in_progress")
                except Exception as e:
                    logger.error("[Recruitment] Could not follow the team of %s: %s", number, e, exc_info=True)
            self._without_one = without_one
            for number in known:  # it ended, it was cancelled or it waits for its payment: its last state is shown
                try:
                    memory = self._teams[number]
                    if memory.team and memory.team["status"] == "pending":
                        continue  # shown already. With this memory, its payment is news even if no notice says it
                    if await self.sync_team(number, repost=False) is not None and memory.team["status"] != "pending":
                        self._teams.pop(number, None)
                except Exception as e:
                    logger.error("[Recruitment] Could not end the team of %s: %s", number, e, exc_info=True)
        except Exception as e:
            logger.error("[Recruitment] Error following the teams: %s", e, exc_info=True)

    @follow_teams_task.before_loop
    async def before_follow_teams(self) -> None:
        await self.bot.wait_until_ready()

    def _is_behind(self, guild: discord.Guild, team: dict) -> bool:
        """Does Discord show something else, or is there something left to deliver or to tell?"""
        memory = self._teams.get(team["order_number"])
        if not memory or memory.shown != self._signature(team):
            return True

        def is_here(place: dict) -> bool:
            """Whoever joins the server appears by themselves: there is no need to ask for them every time."""
            return (place["discord_id"] or "").isdigit() and guild.get_member(int(place["discord_id"])) is not None

        channel = self.find_ticket(team)
        lead = None if channel else self._without_ticket(team, memory)
        if lead and is_here(lead):
            return True
        for place in team["boosters"]:
            if place["expiry_untold"]:
                return True
            if channel and place["id"] in memory.outside and place["status"] in ("accepted", "active") and is_here(place):
                return True
            if place["status"] == "invited" and _holds_place(place) and place["delivery"] not in SETTLED:
                if place["delivery"] != "not_in_server" or is_here(place):
                    return True
        return False

    # -- group embed ----------------------------------------------------------

    def build_group_embed(self, team: dict) -> discord.Embed:
        """The composition of a team. In lines and not in fields: Discord takes 25 fields and a team can have 40 boosters."""
        required = team["required_boosters"]
        filled = team["filled_slots"]
        # Once the order takes nobody, its own state says more
        building = team["status"] in ("confirmed", "in_progress")
        assembly = (team["assembly_status"] or "assembling") if building else team["status"]
        look = looks.of(assembly)

        roster = sorted(filter(_holds_place, team["boosters"]), key=lambda place: place["role"] != "lead")
        lines = [_build_member_line(i, place) for i, place in enumerate(roster, 1)]
        missing = [role for role, places in (team.get("free_roles") or {}).items() for _ in range(places)]
        for i in range(len(roster) + 1, required + 1):
            role = missing.pop(0) if missing else None
            lines.append(f"**{i}.** Free" + (f" · {_role_label(role)}" if role else ""))

        limit = [f"Time limit: {countdown(team['assembly_timeout_at'])}"] if team["assembly_timeout_at"] else []
        embed = discord.Embed(
            title=team_title(team["order_number"]),
            description="\n".join([f"Status: **{look.name}**", *limit, "", *lines]),
            color=look.color,
        )

        if assembly == "ready":
            embed.set_footer(text=f"{filled}/{required} slots filled | Leader: use /start to begin")
        else:
            embed.set_footer(text=f"{filled}/{required} slots filled")

        return embed

    async def update_group_embed(self, order_number: str, channel: discord.TextChannel | None = None) -> None:
        """Update or post the group composition embed in the ticket channel."""
        # One at a time: two at once would post it twice.
        async with self._teams.setdefault(order_number, TeamMemory()).lock:
            team = await self.api.get_group(order_number)
            channel = channel or team and self.find_ticket(team)
            if team and channel:
                await self._paint_team(channel, team)

    async def _paint_team(self, channel: discord.TextChannel, team: dict, repost: bool = True) -> None:
        order_number = team["order_number"]
        embed = self.build_group_embed(team)

        message_id = self.group_embed_messages.get(order_number)
        if message_id:
            try:
                message = await channel.fetch_message(message_id)
                await message.edit(embed=embed)
                return
            except (discord.NotFound, discord.HTTPException):
                del self.group_embed_messages[order_number]

        # After restart the dict is empty — scan channel for existing group embed
        # to avoid posting duplicates
        if order_number not in self.group_embed_messages:
            # The second one is from before, and it goes on being the message of its team
            titles = (team_title(order_number), f"Group Assembly - {order_number}")
            try:
                async for msg in channel.history(limit=50):
                    if msg.author == self.bot.user and msg.embeds:
                        if any(e.title in titles for e in msg.embeds):
                            await msg.edit(embed=embed)
                            self.group_embed_messages[order_number] = msg.id
                            return
            except discord.HTTPException:
                pass

        if not repost:
            return
        message = await channel.send(embed=embed)
        self.group_embed_messages[order_number] = message.id

    # -- assembly timeout background task -------------------------------------

    @tasks.loop(seconds=60)
    async def check_assembly_timeout_task(self) -> None:
        """Call the leader and the admins when the time to build a team runs out, once each time."""
        try:
            guild = server(self.bot)
            result = await self.api.get_timed_out()
            for item in result["timed_out"] if result and guild else []:
                told = (item["order_number"], item["assembly_timeout_at"])
                if told not in self._late_told:
                    if not await self._tell_late(guild, item):
                        continue  # the next pass tries again
                    self._late_told.add(told)
                if await self.api.mark_timeout_notified(item["order_id"]) is None:
                    logger.warning("[Recruitment] The backend did not hear that the time of %s was told", told[0])
        except Exception as e:
            logger.error("[Recruitment] Error checking assembly timeouts: %s", e, exc_info=True)

    async def _tell_late(self, guild: discord.Guild, item: dict) -> bool:
        """In the ticket, or where the admins read their alerts, and the leader in private too. False if it can work later."""
        number, filled, required = item["order_number"], item["filled_slots"], item["required_boosters"]
        ticket = self.find_ticket(item)
        channel = ticket or guild.get_channel(Config.alerts_channel_id())
        embed = discord.Embed(
            title="The team is not complete",
            description=f"The time to build the team for order **{number}** ({as_text(item['service_name'] or looks.CUSTOM_ORDER)}) ran out.",
            color=discord.Color.orange(),
        )
        embed.add_field(name="Fill Status", value=f"{filled}/{required} slots filled", inline=True)
        if item["role_breakdown"]:
            embed.add_field(name="Role Breakdown", inline=True, value="\n".join(
                f"**{_role_label(role)}**: {places['filled']}/{places['required']}"
                for role, places in item["role_breakdown"].items()
            ))
        # Only what they will find there: one booster is not a team
        choices = "**Give More Time**, **Change Leader** or **Start With Fewer**" if filled > 1 \
            else "**Give More Time** or **Change Leader**"
        page = f"{Config.FRONTEND_URL}/admin/orders/{item['order_id']}"
        embed.add_field(
            name="What an admin can do",
            value=f"{choices}, in [the page of the order]({page})."
                  + (" `/leader` also changes the leader from here." if ticket else ""),
            inline=False,
        )
        people = [f"<@{item['leader_discord_id']}>"] if item["leader_discord_id"] else []
        if Config.ADMIN_ROLE_ID:
            people.append(f"<@&{Config.ADMIN_ROLE_ID}>")
        if not channel:
            logger.warning("[Recruitment] Nowhere to call the admins about the time of %s", number)
        else:
            try:
                await channel.send(
                    " ".join(people), embed=embed,
                    allowed_mentions=discord.AllowedMentions(everyone=False, roles=True, users=True),
                )
            except discord.HTTPException as e:
                logger.warning("[Recruitment] Could not call the admins about the time of %s: %s", number, e)
                if not isinstance(e, discord.Forbidden):
                    return False
        await self._dm(
            guild, item["leader_discord_id"],
            f"The time to complete the team for order **{number}** ran out with {filled} of {required} boosters. "
            "An admin decides how it goes on.",
        )
        return True

    @check_assembly_timeout_task.before_loop
    async def before_check_assembly_timeout(self) -> None:
        await self.bot.wait_until_ready()

    # -- booster recommendations ----------------------------------------------

    async def _show_available_boosters(self, interaction: discord.Interaction, team: dict) -> None:
        """Show online/active guild members with the booster role as invite recommendations."""
        guild = interaction.guild

        # Whoever is in the team already is left out
        existing_ids = {b["discord_id"] for b in team["boosters"] if b.get("discord_id") and _holds_place(b)}

        # Find booster role members who are online/idle/dnd (not offline)
        booster_role = guild.get_role(Config.BOOSTER_ROLE_ID) if Config.BOOSTER_ROLE_ID else None
        if not booster_role:
            await interaction.followup.send(
                "Booster role not configured. Please mention boosters directly: `/invite @user1 @user2`",
                ephemeral=True,
            )
            return

        available: list[discord.Member] = []
        for member in booster_role.members:
            if member.bot:
                continue
            if str(member.id) in existing_ids:
                continue
            available.append(member)

        if not available:
            await interaction.followup.send(
                "No available boosters found outside the current team.\n"
                "Only members with the Booster role can be invited.",
                ephemeral=True,
            )
            return

        # Sort: online first, then idle, then dnd, then offline
        status_order = {
            discord.Status.online: 0,
            discord.Status.idle: 1,
            discord.Status.dnd: 2,
            discord.Status.offline: 3,
        }
        available.sort(key=lambda m: status_order.get(m.status, 4))

        # Build embed with recommendations (max 20)
        embed = discord.Embed(
            title=f"Available Boosters for {team['order_number']}",
            description=(
                "These guild members have the **Booster** role and are not in this team.\n"
                "Copy-paste their mentions into `/invite` to invite them."
            ),
            color=discord.Color.blue(),
        )

        status_emoji = {
            discord.Status.online: "🟢",
            discord.Status.idle: "🟡",
            discord.Status.dnd: "🔴",
            discord.Status.offline: "⚫",
        }

        lines: list[str] = []
        for m in available[:20]:
            emoji = status_emoji.get(m.status, "⚫")
            lines.append(f"{emoji} {m.mention} ({as_text(m.display_name)})")

        embed.add_field(
            name=f"Boosters ({len(available)} total)",
            value="\n".join(lines) if lines else "None",
            inline=False,
        )

        remaining = team["required_boosters"] - team["filled_slots"]
        if remaining > 0:
            embed.set_footer(text=f"{counted(remaining, 'slot')} remaining | Use /invite @user1 @user2 to invite")
        else:
            embed.set_footer(text="All slots filled! Use /start to begin")

        await interaction.followup.send(embed=embed, ephemeral=True)

    # -- /invite --------------------------------------------------------------

    @app_commands.command(
        name="invite",
        description="Invite boosters to this order's team (no args = show available boosters)",
    )
    @app_commands.describe(
        mentions="Mention boosters with optional roles: @user1 tank @user2 healer @user3. Omit to see recommendations.",
    )
    @app_commands.guild_only()
    @app_commands.checks.cooldown(2, 15.0)
    async def invite(
        self, interaction: discord.Interaction, mentions: str | None = None,
    ) -> None:
        await interaction.response.defer(ephemeral=True)

        team = await self._team_here(interaction)
        if not team or not await self._builds(interaction, team):
            return
        order_number = team["order_number"]

        # If no mentions, show available boosters as recommendations
        if not mentions:
            await self._show_available_boosters(interaction, team)
            return

        # Parse mentions and optional role assignments
        # Supports: @user1 tank @user2 healer @user3 mdps
        # or plain: @user1 @user2 @user3
        discord_ids, roles = _parse_mentions_with_roles(mentions)

        if not discord_ids:
            await interaction.followup.send(
                "Please mention at least one booster (e.g. @user).\n"
                "Optional role syntax: `/invite @user1 tank @user2 healer @user3 mdps`",
                ephemeral=True,
            )
            return

        # The API decides, with the rules of the web
        result = await self.api.invite_boosters(
            order_number, discord_ids, str(interaction.user.id), roles=roles,
        )
        if not result or "error" in result:
            await interaction.followup.send(result["error"] if result else UNREACHABLE, ephemeral=True)
            return

        invited, errors = result["invited"], result["errors"]
        ended = (await self.sync_team(order_number, {inv["order_booster_id"]: "invite" for inv in invited}) or {}) \
            if invited else {}

        def mentions(items, extra=lambda inv: "") -> str:
            return ", ".join(f"<@{inv['discord_id']}>{extra(inv)}" for inv in items)

        by_result: dict[str | None, list[dict]] = {}
        for inv in invited:
            by_result.setdefault(ended.get(inv["order_booster_id"]), []).append(inv)
        on_the_web = "they can answer in My Orders on the website."
        parts: list[str] = []
        if invited:
            parts.append(f"Invited: {mentions(invited, lambda inv: ' as ' + _role_label(inv['role']))}")
        busy = [inv for inv in invited if inv["open_orders"]]
        if busy:
            parts.append(f"Also in another order now: {mentions(busy, lambda inv: ' (%d)' % inv['open_orders'])}")
        if by_result.get("dm_closed"):
            parts.append(
                f"Private messages closed: {mentions(by_result['dm_closed'])}. "
                f"I mentioned them in the orders channel, and {on_the_web}"
            )
        if by_result.get("not_mentioned"):
            parts.append(
                f"Private messages closed: {mentions(by_result['not_mentioned'])}. "
                "I could not mention them either: tell them to answer in My Orders on the website."
            )
        if by_result.get("not_in_server"):
            parts.append(
                f"Not in this server: {mentions(by_result['not_in_server'])}. They get the invitation when they join."
            )
        waiting = by_result.get("failed", []) + by_result.get(None, [])
        if waiting:
            parts.append(f"Not sent yet: {mentions(waiting)}. I will try again, and {on_the_web}")
        if errors:
            parts += ["Not invited:", *(f"<@{e['discord_id']}>: {e['error']}" for e in errors)]
        for page in _pages(parts or ["No invitations were sent."]):  # a whole team can be invited at once
            await interaction.followup.send(page, ephemeral=True)

    async def _builds(self, interaction: discord.Interaction, team: dict) -> bool:
        """Is it the leader of the team, or an admin of the orders? If not, they are told. The API checks it again when
        something changes."""
        lead = _find_lead_in_group(team)
        if lead and lead.get("discord_id") == str(interaction.user.id):
            return True
        if not self._is_admin(interaction.user):
            await interaction.followup.send(NOT_YOURS, ephemeral=True)
            return False
        allowed = await self.api.check_permission(interaction.user.id, "MANAGE_ORDERS")
        return not await refused(interaction, allowed, UNREACHABLE)

    @staticmethod
    def _is_admin(user: discord.Member) -> bool:
        return user.guild_permissions.administrator or has_admin_role(user)

    # -- /remove --------------------------------------------------------------

    @app_commands.command(
        name="remove",
        description="Take a booster out of this order's team, or withdraw their invitation",
    )
    @app_commands.describe(booster="Who leaves the team")
    @app_commands.guild_only()
    @app_commands.checks.cooldown(2, 15.0)
    async def remove(self, interaction: discord.Interaction, booster: discord.User) -> None:
        await interaction.response.defer(ephemeral=True)

        team = await self._team_here(interaction)
        if not team or not await self._builds(interaction, team):
            return
        order_number = team["order_number"]

        result = await self.api.remove_booster(order_number, str(booster.id), str(interaction.user.id))
        if not result or "error" in result:
            await interaction.followup.send(result["error"] if result else UNREACHABLE, ephemeral=True)
            return

        await self.sync_team(order_number, {result["order_booster_id"]: "remove"}, by=str(interaction.user.id))
        await interaction.followup.send(
            TICKET_READS["remove" if result["was_member"] else "withdraw"].format(name=as_text(booster.display_name)), ephemeral=True,
        )

    # -- /leader --------------------------------------------------------------

    @app_commands.command(
        name="leader",
        description="Choose another leader for this order's team (admins)",
    )
    @app_commands.describe(
        booster="Who leads the team from now on",
        role="What they play, if they are not in the team. Without it, the role of the old leader",
    )
    @app_commands.choices(role=[app_commands.Choice(name=label, value=role) for role, label in ROLE_LABELS.items()])
    @app_commands.guild_only()
    @app_commands.checks.cooldown(2, 15.0)
    async def leader(
        self, interaction: discord.Interaction, booster: discord.Member, role: app_commands.Choice[str] | None = None,
    ) -> None:
        await interaction.response.defer(ephemeral=True)

        if not self._is_admin(interaction.user):
            await interaction.followup.send(ONLY_ADMINS, ephemeral=True)
            return
        team = await self._team_here(interaction)
        if not team:
            return

        order_number, by = team["order_number"], str(interaction.user.id)
        result = await self.api.change_leader(order_number, str(booster.id), role.value if role else None, by)
        if not result or "error" in result:
            await interaction.followup.send(result["error"] if result else UNREACHABLE, ephemeral=True)
            return

        await self.sync_team(order_number, {result["order_booster_id"]: "lead"}, by=by)
        await interaction.followup.send(f"{as_text(booster.display_name)} leads the team now.", ephemeral=True)

    # -- /start ---------------------------------------------------------------

    @app_commands.command(
        name="start",
        description="Confirm that the team is ready and start the boost",
    )
    @app_commands.guild_only()
    @app_commands.checks.cooldown(1, 30.0)
    async def start(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)

        team = await self._team_here(interaction)
        if not team:
            return

        order_number, caller_id = team["order_number"], str(interaction.user.id)
        lead = _find_lead_in_group(team)
        if not lead or lead.get("discord_id") != caller_id:
            await interaction.followup.send("Only the team leader can start the boost.", ephemeral=True)
            return

        result = await self.api.start_order(order_number, caller_id)
        if not result or "error" in result:
            await interaction.followup.send(result["error"] if result else UNREACHABLE, ephemeral=True)
            return

        await interaction.followup.send("Boost started!", ephemeral=True)
        await self.sync_team(order_number, action="start", by=caller_id)

    # -- /leave ---------------------------------------------------------------

    @app_commands.command(
        name="leave",
        description="Leave the team of this order",
    )
    @app_commands.guild_only()
    @app_commands.checks.cooldown(1, 30.0)
    async def leave(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)

        team = await self._team_here(interaction)
        if not team:
            return

        order_number, caller_id = team["order_number"], str(interaction.user.id)
        caller_booster = _find_caller_in_group(team, caller_id)
        if not caller_booster:
            await interaction.followup.send(
                "You are not in this team.", ephemeral=True,
            )
            return

        order_booster_id = caller_booster["id"]
        result = await self.api.leave_group(order_booster_id)
        if not result or "error" in result:
            await interaction.followup.send(result["error"] if result else UNREACHABLE, ephemeral=True)
            return

        # As when they leave on the web: the ticket closes for them, and it is tried again if Discord fails.
        await self.sync_team(order_number, {order_booster_id: "leave"}, by=caller_id)

        await interaction.followup.send(
            "You have left the team.", ephemeral=True,
        )


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(RecruitmentCog(bot))
