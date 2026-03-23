"""Recruitment cog for multi-booster order group management.

Provides /invite, /start, /leave slash commands and DynamicItem-based
DM Accept/Decline buttons that survive bot restarts.
"""
import asyncio
import logging
import re
from datetime import datetime, timezone

import discord
from discord import app_commands
from discord.ext import commands, tasks

from config import Config

logger = logging.getLogger(__name__)

_MENTION_RE = re.compile(r"<@!?(\d+)>")


class APIClient:
    """Thin wrapper delegating HTTP to the shared bot session."""

    def __init__(self, bot):
        self._bot = bot

    @property
    def _session(self):
        return self._bot.api_client.session

    async def invite_boosters(
        self,
        order_number: str,
        discord_ids: list[str],
        roles: dict[str, str] | None = None,
    ) -> dict | None:
        """POST /bot/orders/{order_number}/invite"""
        try:
            payload: dict = {"booster_discord_ids": discord_ids}
            if roles is not None:
                payload["roles"] = roles
            async with self._session.post(
                f"/bot/orders/{order_number}/invite",
                json=payload,
            ) as resp:
                if resp.status == 200:
                    return await resp.json()
                body = await resp.text()
                logger.error(
                    "invite_boosters %s failed (%s): %s",
                    order_number, resp.status, body,
                )
                return None
        except Exception as e:
            logger.error("API connection error (invite_boosters): %s", e)
            return None

    async def accept_invitation(self, order_booster_id: str) -> dict | None:
        """POST /bot/assembly/accept/{order_booster_id}"""
        try:
            async with self._session.post(
                f"/bot/assembly/accept/{order_booster_id}",
            ) as resp:
                if resp.status == 200:
                    return await resp.json()
                body = await resp.text()
                logger.error(
                    "accept_invitation %s failed (%s): %s",
                    order_booster_id, resp.status, body,
                )
                return None
        except Exception as e:
            logger.error("API connection error (accept_invitation): %s", e)
            return None

    async def decline_invitation(self, order_booster_id: str) -> dict | None:
        """POST /bot/assembly/decline/{order_booster_id}"""
        try:
            async with self._session.post(
                f"/bot/assembly/decline/{order_booster_id}",
            ) as resp:
                if resp.status == 200:
                    return await resp.json()
                body = await resp.text()
                logger.error(
                    "decline_invitation %s failed (%s): %s",
                    order_booster_id, resp.status, body,
                )
                return None
        except Exception as e:
            logger.error("API connection error (decline_invitation): %s", e)
            return None

    async def leave_group(self, order_booster_id: str) -> dict | None:
        """POST /bot/assembly/leave/{order_booster_id}"""
        try:
            async with self._session.post(
                f"/bot/assembly/leave/{order_booster_id}",
            ) as resp:
                if resp.status == 200:
                    return await resp.json()
                body = await resp.text()
                logger.error(
                    "leave_group %s failed (%s): %s",
                    order_booster_id, resp.status, body,
                )
                return None
        except Exception as e:
            logger.error("API connection error (leave_group): %s", e)
            return None

    async def start_order(
        self, order_number: str, lead_discord_id: str
    ) -> dict | None:
        """POST /bot/orders/{order_number}/start"""
        try:
            async with self._session.post(
                f"/bot/orders/{order_number}/start",
                json={"lead_discord_id": lead_discord_id},
            ) as resp:
                if resp.status == 200:
                    return await resp.json()
                body = await resp.text()
                logger.error(
                    "start_order %s failed (%s): %s",
                    order_number, resp.status, body,
                )
                return None
        except Exception as e:
            logger.error("API connection error (start_order): %s", e)
            return None

    async def get_group(self, order_number: str) -> dict | None:
        """GET /bot/orders/{order_number}/group"""
        try:
            async with self._session.get(
                f"/bot/orders/{order_number}/group",
            ) as resp:
                if resp.status == 200:
                    return await resp.json()
                return None
        except Exception as e:
            logger.error("API connection error (get_group): %s", e)
            return None

    async def get_timed_out(self) -> dict | None:
        """GET /bot/assembly/timed-out"""
        try:
            async with self._session.get("/bot/assembly/timed-out") as resp:
                if resp.status == 200:
                    return await resp.json()
                return None
        except Exception as e:
            logger.error("API connection error (get_timed_out): %s", e)
            return None

    async def mark_timeout_notified(self, order_id: str) -> dict | None:
        """POST /bot/assembly/timeout-notify/{order_id}"""
        try:
            async with self._session.post(
                f"/bot/assembly/timeout-notify/{order_id}",
            ) as resp:
                if resp.status == 200:
                    return await resp.json()
                logger.warning(
                    "mark_timeout_notified returned %d for order %s",
                    resp.status, order_id,
                )
                return None
        except Exception as e:
            logger.error("API connection error (mark_timeout_notified): %s", e)
            return None

    async def get_expired(self) -> dict | None:
        """GET /bot/assembly/expired"""
        try:
            async with self._session.get("/bot/assembly/expired") as resp:
                if resp.status == 200:
                    return await resp.json()
                return None
        except Exception as e:
            logger.error("API connection error (get_expired): %s", e)
            return None

    async def expire_invitation(self, order_booster_id: str) -> dict | None:
        """POST /bot/assembly/expire/{order_booster_id}"""
        try:
            async with self._session.post(
                f"/bot/assembly/expire/{order_booster_id}",
            ) as resp:
                if resp.status == 200:
                    return await resp.json()
                return None
        except Exception as e:
            logger.error("API connection error (expire_invitation): %s", e)
            return None

    async def get_order(self, order_number: str) -> dict | None:
        """GET /bot/orders/{order_number}"""
        try:
            async with self._session.get(
                f"/bot/orders/{order_number}",
            ) as resp:
                if resp.status == 200:
                    return await resp.json()
                return None
        except Exception as e:
            logger.error("API connection error (get_order): %s", e)
            return None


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
        await interaction.response.defer()

        # Verify the interacting user is the intended recipient
        if str(interaction.user.id) != self.target_user_id:
            await interaction.followup.send(
                "This invitation is not for you.", ephemeral=True,
            )
            return

        cog: RecruitmentCog | None = interaction.client.get_cog("RecruitmentCog")
        if not cog:
            await interaction.followup.send(
                "Bot is not fully loaded. Please try again.", ephemeral=True,
            )
            return

        if self.action == "accept":
            await self._handle_accept(interaction, cog)
        else:
            await self._handle_decline(interaction, cog)

    # -- accept flow ----------------------------------------------------------

    async def _handle_accept(
        self, interaction: discord.Interaction, cog: "RecruitmentCog"
    ) -> None:
        result = await cog.api.accept_invitation(self.order_booster_id)
        if not result:
            # Stale/failed acceptance — try to provide helpful info
            order_number = _parse_order_from_embed(interaction.message)
            msg = "Failed to accept invitation. It may have expired or already been processed."

            if order_number:
                group = await cog.api.get_group(order_number)
                if group:
                    available = _get_available_roles(group)
                    if available:
                        roles_str = ", ".join(available)
                        msg = (
                            "This invitation is no longer valid. "
                            f"Available roles: {roles_str}. "
                            "Ask the lead to re-invite you for an available role."
                        )
                    else:
                        msg = "This invitation is no longer valid. All roles are now filled."

            await _disable_buttons(
                interaction, discord.Color.dark_grey(), "Invitation expired or filled",
            )
            await interaction.followup.send(msg, ephemeral=True)
            return

        # Build enhanced DM update with role and team status
        role = result.get("role", "unknown")
        role_display = role.upper() if role in ("mdps", "rdps") else role.title()
        emoji = _ROLE_EMOJI.get(role, "\u2694\ufe0f")
        filled = result.get("filled_slots", "?")
        required = result.get("required_boosters", "?")

        # Mutate existing embed — _disable_buttons reads the same object reference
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

        # Disable buttons, set green color + footer, edit message in-place
        await _disable_buttons(
            interaction, discord.Color.green(), "You accepted this invitation",
        )

        await interaction.followup.send(
            "You have accepted the invitation!", ephemeral=True,
        )

        # Grant ticket-channel access
        order_number = result.get("order_number")
        ticket_channel = await _grant_channel_access(
            interaction.client, interaction.user, order_number,
        )
        if ticket_channel:
            await ticket_channel.send(
                f"{interaction.user.mention} has accepted the invitation and joined the group!"
            )

        # If the group is now ready, announce in the ticket channel
        if result.get("group_ready") and ticket_channel:
            ready_embed = discord.Embed(
                title="Group Ready",
                description=(
                    "All slots are filled! The lead booster can now use "
                    "`/start` to begin the boost."
                ),
                color=discord.Color.green(),
            )
            await ticket_channel.send(embed=ready_embed)

        # Refresh the group embed after acceptance
        if order_number:
            await cog.update_group_embed(order_number)

    # -- decline flow ---------------------------------------------------------

    async def _handle_decline(
        self, interaction: discord.Interaction, cog: "RecruitmentCog"
    ) -> None:
        result = await cog.api.decline_invitation(self.order_booster_id)
        if not result:
            await _disable_buttons(
                interaction, discord.Color.dark_grey(), "Unable to process",
            )
            await interaction.followup.send(
                "Failed to decline invitation. It may have already been processed.",
                ephemeral=True,
            )
            return

        # Parse role from the embed title (format: "Group Invitation — {Role}")
        role_display = "Unknown"
        embed = (
            interaction.message.embeds[0]
            if interaction.message and interaction.message.embeds
            else None
        )
        if embed and embed.title:
            title_match = re.search(r"\u2014\s*(.+)$", embed.title)
            if title_match:
                role_display = title_match.group(1).strip()

        if embed:
            embed.title = f"Declined \u2014 {role_display}"

        await _disable_buttons(interaction, discord.Color.red(), "You declined this invitation")
        await interaction.followup.send(
            "You have declined the invitation.", ephemeral=True,
        )

        order_number = result.get("order_number")
        if not order_number:
            return

        guild = interaction.client.get_guild(Config.GUILD_ID)
        if not guild:
            return

        channel_name = f"order-{order_number.lower()}"
        ticket_channel = discord.utils.get(guild.text_channels, name=channel_name)

        if ticket_channel:
            await ticket_channel.send(
                f"{interaction.user.display_name} has declined the invitation."
            )

        # DM the lead booster so they can invite a replacement
        group = await cog.api.get_group(order_number)
        if not group:
            return
        for b in group.get("boosters", []):
            if b.get("role") == "LEAD":
                try:
                    lead_member = guild.get_member(int(b["discord_id"]))
                    if lead_member:
                        await lead_member.send(
                            f"{interaction.user.display_name} declined the invitation "
                            f"for order **{order_number}**. "
                            f"You can invite a replacement with `/invite`."
                        )
                except (discord.Forbidden, discord.HTTPException):
                    pass
                break

        # Refresh the group embed after decline
        await cog.update_group_embed(order_number)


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


def _is_admin(member: discord.Member) -> bool:
    """Check whether *member* is a server administrator or has the admin role."""
    if member.guild_permissions.administrator:
        return True
    if Config.ADMIN_ROLE_ID:
        return any(role.id == Config.ADMIN_ROLE_ID for role in member.roles)
    return False


def _find_caller_in_group(group: dict, discord_id: str) -> dict | None:
    """Return the booster dict for *discord_id* inside *group*, or None."""
    for b in group.get("boosters", []):
        if b.get("discord_id") == discord_id:
            return b
    return None


def _find_lead_in_group(group: dict) -> dict | None:
    """Return the lead booster dict inside *group*, or None."""
    for b in group.get("boosters", []):
        if b.get("role") == "LEAD":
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


def _get_available_roles(group: dict) -> list[str]:
    """Determine which roles still have open slots from group data."""
    role_template = group.get("role_template_override")
    if not role_template:
        filled = group.get("filled_slots", 0)
        required = group.get("required_boosters", 0)
        if filled < required:
            return ["Any role"]
        return []

    filled_per_role: dict[str, int] = {}
    for b in group.get("boosters", []):
        status = b.get("status", "")
        if status.lower() in ("accepted", "active"):
            role = b.get("role", "").lower()
            filled_per_role[role] = filled_per_role.get(role, 0) + 1

    available: list[str] = []
    for role, required in role_template.items():
        filled = filled_per_role.get(role, 0)
        if filled < required:
            display = role.upper() if role in ("mdps", "rdps") else role.title()
            available.append(f"{display} ({filled}/{required})")

    return available


def _build_invite_embed(
    order_number: str,
    inv: dict,
    order_context: dict,
) -> discord.Embed:
    """Build an enriched DM embed for a booster invitation.

    Uses role, payout, and group composition data from the enriched
    invite response.
    """
    role = inv.get("role", "mdps")
    role_display = role.upper() if role in ("mdps", "rdps") else role.title()
    emoji = _ROLE_EMOJI.get(role, "\u2694\ufe0f")

    embed = discord.Embed(
        title=f"Group Invitation \u2014 {role_display}",
        description=f"You have been invited to join order **{order_number}**.",
        color=discord.Color.from_str("#FFD700"),
    )

    # Service, Character, Region from order_context
    embed.add_field(
        name="Service",
        value=order_context.get("service_name", "N/A"),
        inline=True,
    )
    char_name = order_context.get("character_name", "?")
    char_realm = order_context.get("character_realm", "?")
    embed.add_field(name="Character", value=f"{char_name}-{char_realm}", inline=True)
    region = order_context.get("region", "?")
    embed.add_field(name="Region", value=region.upper() if region else "?", inline=True)

    # Role and payout
    embed.add_field(name="Your Role", value=f"{emoji} {role_display}", inline=True)
    payout = inv.get("payout_per_booster", 0)
    embed.add_field(
        name="Estimated Payout",
        value=f"{payout:,} gold",
        inline=True,
    )
    total_gold = order_context.get("total_gold", 0)
    embed.add_field(
        name="Total Order Value",
        value=f"{total_gold:,} gold",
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

    # Group composition (full-width field)
    role_breakdown = order_context.get("role_breakdown")
    if role_breakdown:
        comp_parts: list[str] = []
        for rname, rdata in role_breakdown.items():
            rdisp = rname.upper() if rname in ("mdps", "rdps") else rname.title()
            comp_parts.append(f"{rdisp}: {rdata['filled']}/{rdata['required']}")
        embed.add_field(
            name="Group Composition",
            value=" | ".join(comp_parts),
            inline=False,
        )

    # Discord relative timestamp for expiry countdown
    # Timestamps render in description/fields but NOT in footer text,
    # so we append the countdown to the description.
    expires_at = inv.get("invitation_expires_at", "")
    if expires_at:
        try:
            dt = datetime.fromisoformat(expires_at)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            epoch = int(dt.timestamp())
            embed.description += f"\nExpires <t:{epoch}:R>"
        except (ValueError, OSError):
            embed.set_footer(text=f"This invitation expires at {expires_at}")
    else:
        embed.set_footer(text="This invitation will expire in 30 minutes")

    return embed


async def _disable_buttons(
    interaction: discord.Interaction,
    color: discord.Color,
    footer_text: str,
) -> None:
    """Disable all buttons on the DM message and recolour the embed."""
    view = discord.ui.View()
    if interaction.message and interaction.message.components:
        for row in interaction.message.components:
            for child in row.children:
                btn = discord.ui.Button(
                    label=child.label,
                    style=child.style,
                    custom_id=child.custom_id,
                    disabled=True,
                )
                view.add_item(btn)

    embed = (
        interaction.message.embeds[0]
        if interaction.message and interaction.message.embeds
        else None
    )
    if embed:
        embed.color = color
        embed.set_footer(text=footer_text)

    if interaction.message:
        await interaction.message.edit(embed=embed, view=view)


async def _grant_channel_access(
    client: discord.Client,
    user: discord.User,
    order_number: str | None,
) -> discord.TextChannel | None:
    """Grant *user* read/write access to the ticket channel for *order_number*.

    Returns the channel object if found, else None.
    """
    if not order_number:
        return None
    guild = client.get_guild(Config.GUILD_ID)
    if not guild:
        return None
    channel_name = f"order-{order_number.lower()}"
    ticket_channel = discord.utils.get(guild.text_channels, name=channel_name)
    if not ticket_channel:
        return None

    member = guild.get_member(user.id)
    if member:
        await ticket_channel.set_permissions(
            member,
            read_messages=True,
            send_messages=True,
            attach_files=True,
        )
    return ticket_channel


# ---------------------------------------------------------------------------
# Cog
# ---------------------------------------------------------------------------

class RecruitmentCog(commands.Cog):
    """Slash commands for multi-booster recruitment."""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot
        self.api = APIClient(bot)
        self.group_embed_messages: dict[str, int] = {}  # order_number -> message_id
        self.check_expired_task.start()
        self.check_assembly_timeout_task.start()

    def cog_unload(self) -> None:
        self.check_expired_task.cancel()
        self.check_assembly_timeout_task.cancel()

    async def cog_app_command_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError):
        if isinstance(error, app_commands.CommandOnCooldown):
            await interaction.response.send_message(
                f"Please wait {error.retry_after:.0f}s before using this command again.",
                ephemeral=True
            )
        else:
            raise error

    # -- group embed ----------------------------------------------------------

    async def build_group_embed(self, order_number: str) -> discord.Embed | None:
        """Build the group composition embed for a multi-booster order."""
        group = await self.api.get_group(order_number)
        if not group:
            return None

        required = group["required_boosters"]
        filled = group["filled_slots"]
        assembly_status = group.get("assembly_status", "ASSEMBLING")

        # Status color
        if assembly_status == "READY":
            color = discord.Color.green()
        elif assembly_status == "IN_PROGRESS":
            color = discord.Color.blue()
        else:
            color = discord.Color.gold()

        status_display = assembly_status.replace("_", " ").title()
        embed = discord.Embed(
            title=f"Group Assembly - {order_number}",
            description=f"Status: **{status_display}**",
            color=color,
        )

        # Add a field for each booster slot
        for i, booster in enumerate(group.get("boosters", []), 1):
            role_label = booster["role"].title()
            status = booster["status"]
            discord_username = booster.get("discord_username", "Unknown")
            discord_id = booster.get("discord_id")

            status_indicators = {
                "ACCEPTED": "Accepted",
                "ACTIVE": "Active",
                "INVITED": "Invited (pending)",
                "DECLINED": "Declined",
                "COMPLETED": "Completed",
            }
            status_text = status_indicators.get(status, status)

            if status in ("ACCEPTED", "ACTIVE") and discord_id:
                name_display = f"<@{discord_id}>"
            else:
                name_display = discord_username

            embed.add_field(
                name=f"Slot {i}: {role_label}",
                value=f"{name_display}\n{status_text}",
                inline=True,
            )

        # Add empty slots for remaining capacity
        current_count = len(group.get("boosters", []))
        for i in range(current_count + 1, required + 1):
            embed.add_field(
                name=f"Slot {i}: Empty",
                value="Waiting for invite...",
                inline=True,
            )

        if assembly_status == "READY":
            embed.set_footer(text=f"{filled}/{required} slots filled | Lead: use /start to begin")
        else:
            embed.set_footer(text=f"{filled}/{required} slots filled")

        return embed

    async def update_group_embed(
        self,
        order_number: str,
        channel: discord.TextChannel | None = None,
    ) -> None:
        """Update or post the group composition embed in the ticket channel."""
        embed = await self.build_group_embed(order_number)
        if not embed:
            return

        if channel is None:
            guild = self.bot.get_guild(Config.GUILD_ID)
            if not guild:
                return
            channel_name = f"order-{order_number.lower()}"
            channel = discord.utils.get(guild.text_channels, name=channel_name)
            if not channel:
                return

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
            title_prefix = f"Group Assembly - {order_number}"
            try:
                async for msg in channel.history(limit=50):
                    if msg.author == self.bot.user and msg.embeds:
                        if any(e.title and e.title.startswith(title_prefix) for e in msg.embeds):
                            await msg.edit(embed=embed)
                            self.group_embed_messages[order_number] = msg.id
                            return
            except discord.HTTPException:
                pass

        message = await channel.send(embed=embed)
        self.group_embed_messages[order_number] = message.id

    # -- expiry background task -----------------------------------------------

    @tasks.loop(seconds=30)
    async def check_expired_task(self) -> None:
        """Poll for expired invitations and auto-decline them."""
        try:
            result = await self.api.get_expired()
            if not result:
                return

            for item in result.get("expired", []):
                ob_id = item["order_booster_id"]
                order_number = item["order_number"]
                booster_discord_id = item.get("booster_discord_id")
                booster_username = item.get("booster_discord_username", "Unknown")

                expire_result = await self.api.expire_invitation(ob_id)
                if not expire_result:
                    continue

                logger.info(
                    "[Recruitment] Auto-declined expired invitation for %s on order %s",
                    booster_username, order_number,
                )

                guild = self.bot.get_guild(Config.GUILD_ID)
                if not guild:
                    continue

                channel_name = f"order-{order_number.lower()}"
                ticket_channel = discord.utils.get(
                    guild.text_channels, name=channel_name,
                )
                if ticket_channel:
                    await ticket_channel.send(
                        f"Invitation to **{booster_username}** has expired."
                    )
                    await self.update_group_embed(order_number, ticket_channel)

                # DM the lead booster so they can invite a replacement
                group = await self.api.get_group(order_number)
                if group:
                    for b in group.get("boosters", []):
                        if b.get("role") == "LEAD":
                            try:
                                lead_member = guild.get_member(int(b["discord_id"]))
                                if lead_member:
                                    await lead_member.send(
                                        f"Invitation to **{booster_username}** for order "
                                        f"**{order_number}** has expired. "
                                        f"Use `/invite` to invite a replacement."
                                    )
                            except discord.Forbidden:
                                logger.warning("[Recruitment] Cannot DM lead booster for expiry on %s - DMs disabled", order_number)
                            except discord.HTTPException as e:
                                logger.warning("[Recruitment] Failed to DM lead booster for expiry on %s: %s", order_number, e)
                            break

                # Notify the expired booster
                if booster_discord_id:
                    try:
                        booster_member = guild.get_member(int(booster_discord_id))
                        if booster_member:
                            await booster_member.send(
                                f"Your invitation to order **{order_number}** has expired."
                            )
                    except discord.Forbidden:
                        logger.warning("[Recruitment] Cannot DM booster %s for expiry - DMs disabled", booster_discord_id)
                    except discord.HTTPException as e:
                        logger.warning("[Recruitment] Failed to DM booster %s for expiry: %s", booster_discord_id, e)

        except Exception as e:
            logger.error("[Recruitment] Error checking expired invitations: %s", e, exc_info=True)

    @check_expired_task.before_loop
    async def before_check_expired(self) -> None:
        await self.bot.wait_until_ready()

    # -- assembly timeout background task -------------------------------------

    @tasks.loop(seconds=60)
    async def check_assembly_timeout_task(self) -> None:
        """Poll for timed-out assemblies and notify admins."""
        try:
            result = await self.api.get_timed_out()
            if not result:
                return

            for item in result.get("timed_out", []):
                order_id = item["order_id"]
                order_number = item["order_number"]
                filled = item["filled_slots"]
                required = item["required_boosters"]
                service_name = item.get("service_name", "Unknown Service")

                guild = self.bot.get_guild(Config.GUILD_ID)
                if not guild:
                    continue

                channel_name = f"order-{order_number.lower()}"
                ticket_channel = discord.utils.get(
                    guild.text_channels, name=channel_name,
                )

                embed = discord.Embed(
                    title="Assembly Timeout",
                    description=f"Order **{order_number}** ({service_name}) assembly has timed out.",
                    color=discord.Color.orange(),
                )
                embed.add_field(
                    name="Fill Status",
                    value=f"{filled}/{required} slots filled",
                    inline=True,
                )

                role_breakdown = item.get("role_breakdown", {})
                if role_breakdown:
                    role_lines = []
                    for role_name, info in role_breakdown.items():
                        role_lines.append(
                            f"**{role_name.capitalize()}**: {info['filled']}/{info['required']}"
                        )
                    embed.add_field(
                        name="Role Breakdown",
                        value="\n".join(role_lines),
                        inline=True,
                    )

                embed.add_field(
                    name="Admin Actions",
                    value=(
                        "Use the admin panel to:\n"
                        "- **Extend Timeout** (give more time)\n"
                        "- **Approve Partial** (proceed with current team)\n"
                        "- **Cancel Order** (via Override Status)"
                    ),
                    inline=False,
                )

                if ticket_channel:
                    await ticket_channel.send(embed=embed)

                # Mark notified AFTER sending embed so admins always get at least one notification.
                # If mark fails, the order re-appears on next tick (acceptable duplicate).
                mark_result = await self.api.mark_timeout_notified(order_id)
                if mark_result is None:
                    logger.warning(
                        "[Recruitment] Failed to mark timeout notified for order %s — may re-notify",
                        order_number,
                    )

                logger.info(
                    "[Recruitment] Assembly timeout notification sent for order %s (%d/%d filled)",
                    order_number, filled, required,
                )

        except Exception as e:
            logger.error("[Recruitment] Error checking assembly timeouts: %s", e, exc_info=True)

    @check_assembly_timeout_task.before_loop
    async def before_check_assembly_timeout(self) -> None:
        await self.bot.wait_until_ready()

    # -- booster recommendations ----------------------------------------------

    async def _show_available_boosters(
        self, interaction: discord.Interaction, order_number: str,
    ) -> None:
        """Show online/active guild members with the booster role as invite recommendations."""
        guild = interaction.guild

        # Get current group members to exclude them
        group = await self.api.get_group(order_number)
        existing_ids: set[str] = set()
        if group:
            for b in group.get("boosters", []):
                if b.get("discord_id"):
                    existing_ids.add(b["discord_id"])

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
                "No available boosters found outside the current group.\n"
                "You can still invite anyone: `/invite @user1 @user2`",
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
            title=f"Available Boosters for {order_number}",
            description=(
                "These guild members have the **Booster** role and are not in this group.\n"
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
            lines.append(f"{emoji} {m.mention} ({m.display_name})")

        embed.add_field(
            name=f"Boosters ({len(available)} total)",
            value="\n".join(lines) if lines else "None",
            inline=False,
        )

        if group:
            filled = group.get("filled_slots", 0)
            required = group.get("required_boosters", 0)
            remaining = required - filled
            if remaining > 0:
                embed.set_footer(text=f"{remaining} slot(s) remaining | Use /invite @user1 @user2 to invite")
            else:
                embed.set_footer(text="All slots filled! Use /start to begin")

        await interaction.followup.send(embed=embed, ephemeral=True)

    # -- /invite --------------------------------------------------------------

    @app_commands.command(
        name="invite",
        description="Invite boosters to this order's group (no args = show available boosters)",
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

        order_number = resolve_order_number(interaction.channel)
        if not order_number:
            await interaction.followup.send(
                "This command can only be used in an order ticket channel.",
                ephemeral=True,
            )
            return

        # If no mentions, show available boosters as recommendations
        if not mentions:
            await self._show_available_boosters(interaction, order_number)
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

        # Verify caller is the lead booster or an admin
        caller_id = str(interaction.user.id)
        member = interaction.guild.get_member(interaction.user.id)
        is_caller_admin = _is_admin(member) if member else False

        if not is_caller_admin:
            group = await self.api.get_group(order_number)
            if not group:
                await interaction.followup.send(
                    "Could not retrieve group information for this order.",
                    ephemeral=True,
                )
                return
            lead = _find_lead_in_group(group)
            if not lead or lead.get("discord_id") != caller_id:
                await interaction.followup.send(
                    "Only the lead booster or an admin can invite.",
                    ephemeral=True,
                )
                return

        # Call backend with optional roles
        result = await self.api.invite_boosters(
            order_number, discord_ids, roles=roles,
        )
        if not result:
            await interaction.followup.send(
                "Failed to process invitations. The order may not be in assembling state.",
                ephemeral=True,
            )
            return

        invited = result.get("invited", [])
        errors = result.get("errors", [])
        order_context = result.get("order_context", {})

        # Send DMs to successfully invited boosters with rate limiting
        dm_successes = 0
        dm_failures: list[str] = []
        guild = interaction.guild

        for i, inv in enumerate(invited):
            # Rate limit: 0.5s delay between DMs (stays under Discord ~5/5s limit)
            if i > 0:
                await asyncio.sleep(0.5)

            booster_discord_id = inv["discord_id"]
            order_booster_id = inv["order_booster_id"]
            try:
                booster_member = guild.get_member(int(booster_discord_id))
                if not booster_member:
                    booster_member = await guild.fetch_member(int(booster_discord_id))
            except discord.HTTPException:
                dm_failures.append(f"<@{booster_discord_id}> (not found in server)")
                continue

            embed = _build_invite_embed(order_number, inv, order_context)
            view = InvitationView(order_booster_id, booster_discord_id)

            try:
                await booster_member.send(embed=embed, view=view)
                dm_successes += 1
                # Update composition so next DM reflects this invite
                inv_role = inv.get("role")
                rb = order_context.get("role_breakdown")
                if rb and inv_role and inv_role in rb:
                    rb[inv_role]["filled"] += 1
            except discord.Forbidden:
                dm_failures.append(f"{booster_member.mention} (DMs closed)")
            except discord.HTTPException as exc:
                if exc.status == 429:
                    # Rate limited — wait and retry once
                    retry_after = getattr(exc, "retry_after", 5.0) or 5.0
                    logger.warning(
                        "Rate limited sending DM to %s, retrying after %.1fs",
                        booster_discord_id, retry_after,
                    )
                    await asyncio.sleep(retry_after)
                    try:
                        await booster_member.send(embed=embed, view=view)
                        dm_successes += 1
                        # Update composition after successful retry
                        inv_role = inv.get("role")
                        rb = order_context.get("role_breakdown")
                        if rb and inv_role and inv_role in rb:
                            rb[inv_role]["filled"] += 1
                    except (discord.Forbidden, discord.HTTPException) as retry_exc:
                        logger.error(
                            "DM retry failed for %s: %s", booster_discord_id, retry_exc,
                        )
                        dm_failures.append(f"{booster_member.mention} (DM error after retry)")
                else:
                    logger.error(
                        "Failed to DM booster %s for invite: %s",
                        booster_discord_id, exc,
                    )
                    dm_failures.append(f"{booster_member.mention} (DM error)")

        # Build summary message for the ticket channel
        parts: list[str] = []
        if invited:
            names = ", ".join(f"<@{inv['discord_id']}>" for inv in invited)
            parts.append(f"Invited: {names}")
            parts.append(f"DMs sent: {dm_successes}/{len(invited)}")
        if dm_failures:
            parts.append(f"DM failed for: {', '.join(dm_failures)}")
        if errors:
            error_lines = [
                f"<@{e['discord_id']}>: {e['error']}" for e in errors
            ]
            parts.append("Errors:\n" + "\n".join(error_lines))

        summary = "\n".join(parts) if parts else "No invitations were sent."
        await interaction.followup.send(summary, ephemeral=True)

        # Also post a non-ephemeral message so the whole channel sees the invite
        if invited:
            names = ", ".join(f"<@{inv['discord_id']}>" for inv in invited)
            await interaction.channel.send(
                f"Invitations sent to: {names}. Waiting for responses..."
            )
            await self.update_group_embed(order_number, interaction.channel)

    # -- /start ---------------------------------------------------------------

    @app_commands.command(
        name="start",
        description="Confirm group is ready and start the boost",
    )
    @app_commands.guild_only()
    @app_commands.checks.cooldown(1, 30.0)
    async def start(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)

        order_number = resolve_order_number(interaction.channel)
        if not order_number:
            await interaction.followup.send(
                "This command can only be used in an order ticket channel.",
                ephemeral=True,
            )
            return

        caller_id = str(interaction.user.id)
        member = interaction.guild.get_member(interaction.user.id)
        is_caller_admin = _is_admin(member) if member else False

        if not is_caller_admin:
            group = await self.api.get_group(order_number)
            if not group:
                await interaction.followup.send(
                    "Could not retrieve group information.", ephemeral=True,
                )
                return
            lead = _find_lead_in_group(group)
            if not lead or lead.get("discord_id") != caller_id:
                await interaction.followup.send(
                    "Only the lead booster or an admin can start the boost.",
                    ephemeral=True,
                )
                return

        result = await self.api.start_order(order_number, caller_id)
        if not result:
            await interaction.followup.send(
                "Failed to start. The group may not be ready or the order is not in the correct state.",
                ephemeral=True,
            )
            return

        await interaction.followup.send("Boost started!", ephemeral=True)

        start_embed = discord.Embed(
            title="Boost Started",
            description=f"Order **{order_number}** is now **in progress**!",
            color=discord.Color.green(),
        )
        await interaction.channel.send(embed=start_embed)
        await self.update_group_embed(order_number, interaction.channel)

    # -- /leave ---------------------------------------------------------------

    @app_commands.command(
        name="leave",
        description="Leave the current order group",
    )
    @app_commands.guild_only()
    @app_commands.checks.cooldown(1, 30.0)
    async def leave(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)

        order_number = resolve_order_number(interaction.channel)
        if not order_number:
            await interaction.followup.send(
                "This command can only be used in an order ticket channel.",
                ephemeral=True,
            )
            return

        caller_id = str(interaction.user.id)
        group = await self.api.get_group(order_number)
        if not group:
            await interaction.followup.send(
                "Could not retrieve group information.", ephemeral=True,
            )
            return

        caller_booster = _find_caller_in_group(group, caller_id)
        if not caller_booster:
            await interaction.followup.send(
                "You are not in this group.", ephemeral=True,
            )
            return

        order_booster_id = caller_booster["id"]
        result = await self.api.leave_group(order_booster_id)
        if not result:
            await interaction.followup.send(
                "Failed to leave group. You may not be allowed to leave at this time.",
                ephemeral=True,
            )
            return

        # Revoke channel permissions
        guild = interaction.guild
        member = guild.get_member(interaction.user.id)
        if member:
            await interaction.channel.set_permissions(member, overwrite=None)

        await interaction.followup.send(
            "You have left the group.", ephemeral=True,
        )

        # Notify the channel
        await interaction.channel.send(
            f"{interaction.user.display_name} has left the group."
        )

        # DM the lead booster
        lead = _find_lead_in_group(group)
        if lead and lead.get("discord_id") != caller_id:
            try:
                lead_member = guild.get_member(int(lead["discord_id"]))
                if lead_member:
                    await lead_member.send(
                        f"{interaction.user.display_name} has left the group for "
                        f"order **{order_number}**. You can invite a replacement "
                        f"with `/invite`."
                    )
            except (discord.Forbidden, discord.HTTPException):
                pass

        await self.update_group_embed(order_number)


async def setup(bot: commands.Bot) -> None:
    await bot.add_cog(RecruitmentCog(bot))
