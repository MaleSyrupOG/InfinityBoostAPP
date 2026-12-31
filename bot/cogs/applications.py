import asyncio
import logging
import re
from datetime import datetime, timezone

import discord
import looks
from discord.ext import tasks
from addon_text import FIELD
from apply_form import SPECIALTIES, WORDS, open_form
from cogs.base import BaseCog, has_admin_role, is_admin, refused, server
from cogs.services import MAX_LISTED
from discord import app_commands, ui
from config import Config
from gold import ask_if_sure
from shared_api import ApplicationsAPIClient
from validation import as_text

logger = logging.getLogger(__name__)

FOOTER = "Application ID: "  # and the id, in the message that the staff answers


async def tell_rejected(client: discord.Client, discord_id: str, notes: str | None, *, advertiser: bool) -> bool:
    """The private message of a rejection, the same from the web and from the buttons of the staff.

    The answer is already saved, so a message that cannot be sent stops nothing: their private messages can be closed. False
    if it did not arrive.
    """
    kind = "advertiser" if advertiser else "booster"
    embed = discord.Embed(
        title="Advertiser Application Update" if advertiser else "Application Update",
        description=f"Thank you for your interest in joining our {'advertiser' if advertiser else 'boosting'} team.",
        color=discord.Color.orange(),
    )
    embed.add_field(name="Status", value="Unfortunately, your application was not approved at this time.", inline=False)
    if notes:
        embed.add_field(name="Feedback", value=as_text(notes, FIELD), inline=False)
    embed.add_field(
        name="Next Steps",
        value=f"You can apply again now: `/apply-{kind}` in the server, or [Join Team]({Config.FRONTEND_URL}/join-team?as={kind}) on the website.",
        inline=False,
    )
    embed.set_footer(text="Thank you for your interest in Infinity Boost")
    try:
        user = await client.fetch_user(int(discord_id))
        await user.send(embed=embed)
        logger.info("[Applications] Told %s that they were rejected", discord_id)
        return True
    except Exception as e:
        logger.warning("[Applications] Could not tell %s that they were rejected: %s", discord_id, e)
        return False


async def _booster_guide(api) -> discord.Embed:
    """What a new booster does, with what they earn as the API says it."""
    rate = await api.get_booster_rate()
    embed = discord.Embed(
        title="Welcome to the Infinity Boost Team!", description="Congratulations! Your booster application has been approved.",
        color=discord.Color.gold(),
    )
    embed.add_field(name="Getting Started", inline=False, value=(
        "1. **Toggle availability**: `/booster available`\n"
        "2. **Watch for orders**: Check the orders channel\n"
        "3. **Roll for orders**: Click your role on orders you want\n"
        "4. **Complete orders**: A ticket is created for you and the customer\n"
        "5. **Get paid**: You earn " + (f"{rate} of the price" if rate else "a part of the price")
        + " of every order you complete. A team shares it"
    ))
    embed.add_field(name="Useful Commands", inline=False, value=(
        "`/booster my-orders` - View the orders that you boost\n"
        "`/booster track` - Say which stage your order is at\n"
        "`/booster progress` - Tell the customer how it goes\n"
        "`/booster earnings` - Check your earnings\n"
        "`/my-payouts` - The payouts that wait for you to confirm them\n"
        "`/ticket` - Ask us anything"
    ))
    embed.add_field(
        name="Web Dashboard", value=f"[Open Booster Dashboard]({Config.FRONTEND_URL}/booster/queue)", inline=False,
    )
    embed.set_footer(text="Happy boosting!")
    return embed


async def _advertiser_guide(api, discord_id: str) -> discord.Embed:
    """What a new advertiser does. The API says what they earn now and what comes next, as in /ad-earnings."""
    earns = await api.get_advertiser_earnings(discord_id)
    embed = discord.Embed(
        title="Welcome to Infinity Boost Advertisers!", description="Congratulations! Your advertiser application has been approved.",
        color=discord.Color.purple(),
    )
    embed.add_field(name="Getting Started", inline=False, value=(
        "1. **Find customers in the game**: They have to join this server\n"
        "2. **Book orders**: Use `/book-order` to create orders\n"
        "3. **Track earnings**: Use `/ad-earnings` to check commissions\n"
        "4. **Get paid**: Gold commission on completed orders"
    ))
    share = f"**{earns['current_rate_display']}** ({as_text(earns['current_tier'])} tier)" if earns else "A part"
    lines = [f"{share} of the gold paid for each order that you book, once it is completed. The ones that a customer makes do not count"]
    if above := (earns or {}).get("next_tier"):
        lines.append(f"Next tier: {as_text(above['name'])} ({above['rate_display']}): {above['how_to_reach']}. {above['what_counts']} {WORDS['for_your_tier']}")
    embed.add_field(name="Your Commission", value="\n".join(lines), inline=False)
    embed.add_field(name="Useful Commands", inline=False, value=(
        "`/book-order` - Book an order for a customer\n"
        "`/my-ad-orders` - View orders you've booked\n"
        "`/ad-earnings` - Check your earnings\n"
        "`/ticket` - Ask us anything"
    ))
    embed.add_field(
        name="Web Dashboard", value=f"[Open Advertiser Dashboard]({Config.FRONTEND_URL}/advertiser/orders)", inline=False,
    )
    embed.set_footer(text="Happy advertising!")
    return embed


async def welcome(client: discord.Client, guild: discord.Guild, discord_id: str, *, advertiser: bool) -> bool:
    """The role of whoever was approved, and what they do now: the same from the web and from the buttons of the staff.

    The answer is already saved, so what fails stops nothing else. False if the message did not arrive.
    """
    name, role_id = ("Advertiser", Config.ADVERTISER_ROLE_ID) if advertiser else ("Booster", Config.BOOSTER_ROLE_ID)
    try:
        member = guild.get_member(int(discord_id)) or await guild.fetch_member(int(discord_id))
    except Exception as e:  # a lost connection is not an error of Discord's own
        logger.warning("[Applications] Could not find %s, who was approved: %s", discord_id, e)
        return False
    role = guild.get_role(role_id) if role_id else None
    if role:
        try:
            await member.add_roles(role, reason=f"{name} application approved")
            logger.info("[Applications] Added the role %s to %s", name, member.id)
        except Exception as e:
            logger.error("[Applications] Could not add the role %s to %s: %s", name, member.id, e)
    try:
        api = client.shared_api
        await member.send(embed=await (_advertiser_guide(api, discord_id) if advertiser else _booster_guide(api)))
        logger.info("[Applications] Welcomed %s", member.id)
        return True
    except Exception as e:
        logger.warning("[Applications] Could not welcome %s: %s", member.id, e)
        return False


def specialties_text(chosen: list[str] | None) -> str:
    return ", ".join(SPECIALTIES.get(one, (one,))[0] for one in chosen or []) or "None"


def _application(kind: str, application: dict, face: str | None, color: discord.Color, more: str = "") -> discord.Embed:
    """What both have. The texts are in the description, where the longest ones that the API takes fit whole: a field takes less. The
    answer of the staff reads the name and the second line of Discord: it says who gets the role and the welcome."""
    sent_at = application.get("created_at")  # in UTC. It can be shown much later, and one of a command, which is of now, does not say it
    embed = discord.Embed(
        title=f"New {kind} Application", color=color,
        timestamp=datetime.fromisoformat(sent_at).replace(tzinfo=timezone.utc) if sent_at else discord.utils.utcnow(),
        description=f"**{as_text(application['discord_username'])}** has applied to become {'an' if kind[0] in 'AEIOU' else 'a'} {kind.lower()}."
                    f"\n\n**Experience**\n{as_text(application['experience_description'])}{more}"[:4096],
    )
    if face:
        embed.set_thumbnail(url=face)
    embed.add_field(name="Discord", value=f"<@{application['discord_id']}>\n`{application['discord_id']}`", inline=True)
    embed.add_field(name="Character", value=as_text(f"{application['character_name']}-{application['character_realm']}"), inline=True)
    embed.add_field(name="Region", value=application["region"].upper(), inline=True)
    embed.add_field(name="Hours/Week", value=str(application["hours_per_week"]), inline=True)
    embed.set_footer(text=f"{FOOTER}{application['application_id']}")
    return embed


def booster_application(application: dict, face: str | None = None) -> discord.Embed:
    """What the staff reads of somebody who wants to be a booster, wherever they sent it from. `application` is what the API
    got, with its id."""
    embed = _application("Booster", application, face, discord.Color.blue())
    embed.add_field(name="Specialties", value=specialties_text(application["specialties"]), inline=True)
    for name, link in (("Raider.io", "raiderio_url"), ("Warcraftlogs", "warcraftlogs_url")):
        if application[link]:
            embed.add_field(name=name, value=as_text(application[link]), inline=False)
    return embed


def advertiser_application(application: dict, face: str | None = None) -> discord.Embed:
    """The same of somebody who wants to be an advertiser."""
    embed = _application(
        "Advertiser", application, face, discord.Color.purple(), f"\n\n**Why They Want to Join**\n{as_text(application['why_join'])}",
    )
    embed.add_field(name="Languages", value=as_text(", ".join(application["languages"])) or "Not specified", inline=True)
    if application["previous_communities"]:
        embed.add_field(name="Previous Communities", value=as_text(application["previous_communities"]), inline=False)
    return embed


class AppReviewButton(discord.ui.DynamicItem[discord.ui.Button],
                      template=r"app:review:(?P<action>approve|deny):(?P<app_id>[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})"):
    """Persistent approve/deny button for booster applications. Survives bot restarts."""

    def __init__(self, action: str, application_id: str):
        style = discord.ButtonStyle.success if action == "approve" else discord.ButtonStyle.danger
        label = "Approve" if action == "approve" else "Reject"
        super().__init__(discord.ui.Button(
            label=label,
            style=style,
            custom_id=f"app:review:{action}:{application_id}",
        ))
        self.action = action
        self.application_id = application_id

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match: re.Match):
        return cls(action=match.group("action"), application_id=match.group("app_id"))

    async def callback(self, interaction: discord.Interaction):
        # Check admin permission — deny by default if neither condition met
        if not (interaction.user.guild_permissions.administrator or has_admin_role(interaction.user)):
            await interaction.response.send_message("You don't have permission to review applications.", ephemeral=True)
            return

        cog = interaction.client.get_cog("ApplicationsCog")
        if not cog:
            await interaction.response.send_message("Application system unavailable. Try again later.", ephemeral=True)
            return

        approved = self.action == "approve"
        modal = ReviewNotesModal(self.application_id, cog.api, approved=approved)
        await interaction.response.send_modal(modal)


class ApplicationReviewView(ui.View):
    """Wrapper view for booster application review DynamicItem buttons."""

    def __init__(self, application_id: str, **_kwargs):
        super().__init__(timeout=None)
        self.add_item(AppReviewButton("approve", application_id))
        self.add_item(AppReviewButton("deny", application_id))


async def ask_to_reject(interaction: discord.Interaction, api: ApplicationsAPIClient, message: discord.Message, notes: str, work) -> None:
    """The question of the panel, once the notes are written: whoever applied reads them."""
    name = message.embeds[0].description.split("**")[1] if message.embeds else "The applicant"
    await ask_if_sure(interaction, api, looks.QUESTIONS["reject"], work, name=as_text(name), notes=looks.WITH_NOTES if notes else "")


class ReviewNotesModal(ui.Modal, title="Review Application"):
    """Modal for admin notes when reviewing."""

    admin_notes = ui.TextInput(
        label="Admin Notes (optional)",
        style=discord.TextStyle.paragraph,
        placeholder="Add any notes about this review...",
        max_length=500,
        required=False
    )

    def __init__(self, application_id: str, api: ApplicationsAPIClient, approved: bool):
        super().__init__()
        self.application_id = application_id
        self.api = api
        self.approved = approved
        if not approved:
            self.admin_notes.placeholder = "The applicant reads these notes"

    async def on_submit(self, interaction: discord.Interaction):
        message = interaction.message
        if not self.approved:
            await ask_to_reject(interaction, self.api, message, self.admin_notes.value, lambda answered: self.answer(answered, message))
            return
        await interaction.response.defer()
        await self.answer(interaction, message)

    async def answer(self, interaction: discord.Interaction, message: discord.Message) -> bool:
        """`message` is the application. False if nobody knows whether it is saved, and it can be pressed again."""
        result = await self.api.review_booster_application(
            self.application_id,
            self.approved,
            str(interaction.user.id),
            self.admin_notes.value if self.admin_notes.value else None
        )

        if result and "error" not in result:
            status = "approved" if self.approved else "rejected"

            # Get applicant info from the original embed before deleting
            original_embed = message.embeds[0] if message.embeds else None
            applicant_name = original_embed.description.split("**")[1] if original_embed else "Unknown"

            # Extract Discord ID from the embed
            applicant_discord_id = None
            if original_embed:
                for field in original_embed.fields:
                    if field.name == "Discord" and field.value:
                        # Format is "<@id>\n`id`" - extract the ID from backticks
                        lines = field.value.split('\n')
                        if len(lines) > 1:
                            applicant_discord_id = lines[1].strip('`')
                        break

            if self.approved and applicant_discord_id and interaction.guild:
                await welcome(interaction.client, interaction.guild, applicant_discord_id, advertiser=False)
            elif not self.approved and applicant_discord_id:
                await tell_rejected(interaction.client, applicant_discord_id, self.admin_notes.value, advertiser=False)

            # Delete the application message
            try:
                await message.delete()
            except discord.NotFound:
                pass

            # Send confirmation
            await interaction.followup.send(
                f"Application from **{as_text(applicant_name)}** has been **{status}** by {interaction.user.mention}",
                ephemeral=False
            )
        else:
            await interaction.followup.send(result["error"] if result else "Failed to process review.", ephemeral=True)
        return bool(result)


class ApplicationsCog(BaseCog):
    def __init__(self, bot):
        self.bot = bot
        self.api = bot.applications_api
        self._lock = asyncio.Lock()  # a notice, a command and the round can come at once
        # The applications whose message was sent, by kind: is it of an advertiser. With it, while the API has not heard which one it is
        self._shown: dict[bool, dict[str, discord.Message | None]] = {False: {}, True: {}}
        self._looked_in: set[int] = set()  # the channels whose messages are all in _shown
        self._started = discord.utils.utcnow()

    async def cog_load(self) -> None:
        self.follow_applications_task.start()

    async def cog_unload(self) -> None:
        self.follow_applications_task.cancel()

    @tasks.loop(seconds=60)
    async def follow_applications_task(self) -> None:
        """Show the applications that came while Discord or the bot was out. The notice of each one is the fast way."""
        guild = server(self.bot)
        if not guild:
            return
        for advertiser in (False, True):
            try:
                await self._show_the_waiting(guild, advertiser)
            except Exception as e:
                logger.error("[Applications] Error with the ones that wait: %s", e, exc_info=True)

    @follow_applications_task.before_loop
    async def before_follow_applications(self) -> None:
        await self.bot.wait_until_ready()

    @staticmethod
    def _channel(guild: discord.Guild, advertiser: bool) -> discord.TextChannel | None:
        return guild.get_channel(
            Config.ADVERTISER_APPLICATIONS_CHANNEL_ID if advertiser else Config.BOOSTER_APPLICATIONS_CHANNEL_ID
        )

    async def _show_the_waiting(self, guild: discord.Guild, advertiser: bool) -> None:
        channel = self._channel(guild, advertiser)
        if not channel:
            return
        async with self._lock:  # around the question too: the message of one of them can be on its way
            found = await self.api.applications_without_message(advertiser)
            if found is None:
                return
            waiting = {application["application_id"]: application for application in found}
            if channel.id not in self._looked_in:
                await self._remember(channel)
            # Also the ones that the API has not heard of and that do not wait any more: somebody answered them on the web, which
            # did not know what message to take away
            untold = [app_id for app_id, message in self._shown[advertiser].items() if message and app_id not in waiting]
            for app_id in (*waiting, *untold):
                try:
                    if app_id in waiting:
                        await self._show(guild, channel, waiting[app_id], advertiser)
                    else:
                        await self._tell_api(app_id, advertiser)
                except Exception as e:  # the next round tries again, and the others do not wait for it
                    logger.warning("[Applications] Discord did not take %s: %s", app_id, e)

    async def _remember(self, channel: discord.TextChannel) -> None:
        """The messages that were sent before the bot started: the API may not have heard of the last ones."""
        async for message in channel.history(limit=500):
            embed = message.embeds[0] if message.author == self.bot.user and message.embeds else None
            if embed and (embed.footer.text or "").startswith(FOOTER):
                # Both can have the same channel, and the API only knows each one among its own
                self._shown["Advertiser" in (embed.title or "")].setdefault(embed.footer.text.removeprefix(FOOTER), message)
        self._looked_in.add(channel.id)

    async def show(self, guild: discord.Guild, application: dict, *, advertiser: bool, face: str | None = None) -> None:
        """Put an application in the channel of the staff, with its buttons. Once, whoever asks for it."""
        channel = self._channel(guild, advertiser)
        if not channel:
            logger.warning("[Applications] No channel for the applications of the %s", "advertisers" if advertiser else "boosters")
            return
        async with self._lock:
            await self._show(guild, channel, application, advertiser, face)

    async def _show(
        self, guild: discord.Guild, channel: discord.TextChannel, application: dict, advertiser: bool, face: str | None = None,
    ) -> None:
        app_id, discord_id = application["application_id"], str(application["discord_id"])
        if app_id not in self._shown[advertiser]:
            if not face and discord_id.isdigit() and (member := guild.get_member(int(discord_id))):
                face = member.display_avatar.url
            embed = (advertiser_application if advertiser else booster_application)(application, face)
            view = (AdvertiserApplicationReviewView if advertiser else ApplicationReviewView)(app_id)
            try:
                self._shown[advertiser][app_id] = await channel.send(embed=embed, view=view)
            except Exception:
                self._looked_in.discard(channel.id)  # it can be there, if only the answer of Discord was lost
                raise
            logger.info("[Applications] Showed %s in %s", app_id, channel.mention)
        await self._tell_api(app_id, advertiser)

    async def _tell_api(self, app_id: str, advertiser: bool) -> None:
        """The API needs to know which message it is, to delete it when somebody answers on the web. If they have, it goes now.

        One from before the bot started that the API does not know stays: it can be of the database of before, and then this message
        is all that is left of it."""
        message = self._shown[advertiser][app_id]
        if message is None:
            return
        answer = await self.api.application_shown(advertiser, app_id, str(message.id))
        if answer is None:
            return  # the next round says it again
        if answer == "answered" or answer == "unknown" and message.created_at >= self._started:
            try:
                await message.delete()
            except discord.NotFound:
                pass
        self._shown[advertiser][app_id] = None

    @app_commands.command(name="apply-booster", description="Apply to become a booster")
    @app_commands.checks.cooldown(1, 120.0)
    async def apply_booster(self, interaction: discord.Interaction):
        """The form of Join Team, for a booster."""
        await open_form(interaction, self.bot, "booster")

    @app_commands.command(name="applications", description="View the applications of the boosters and of the advertisers")
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    @is_admin()
    @app_commands.checks.cooldown(3, 30.0)
    @app_commands.describe(status="Filter by status")
    @app_commands.choices(status=[
        app_commands.Choice(name="Pending", value="pending"),
        app_commands.Choice(name="Approved", value="approved"),
        app_commands.Choice(name="Rejected", value="rejected"),
    ])
    async def view_applications(self, interaction: discord.Interaction, status: str = None):
        """View the applications of both kinds (admin only)."""
        await interaction.response.defer(ephemeral=True)

        found = await self.api.list_applications(interaction.user.id, status)
        if await refused(interaction, found, "The applications could not be read. Please try again later."):
            return

        total = found["boosters"]["total"] + found["advertisers"]["total"]
        if not total:
            await interaction.followup.send("No applications found.", ephemeral=True)
            return

        asked = [f"boosters={status}", f"advertisers={status}"] if status else []
        if not found["boosters"]["total"]:  # the page opens the ones of the boosters
            asked.append("tab=advertisers")
        page = f"{Config.FRONTEND_URL}/admin/people/applications" + (f"?{'&'.join(asked)}" if asked else "")
        embed = discord.Embed(
            title="Applications" + (f" ({status.title()})" if status else ""),
            description=(
                f"**Boosters:** {found['boosters']['total']}\n**Advertisers:** {found['advertisers']['total']}\n"
                f"[See them on the website]({page})"
            ),
            color=discord.Color.blue()
        )

        status_emoji = {
            "pending": "⏳",
            "reviewing": "🔍",
            "approved": "✅",
            "rejected": "❌"
        }

        newest = sorted(
            [("Booster", app) for app in found["boosters"]["applications"]] + [("Advertiser", app) for app in found["advertisers"]["applications"]],
            key=lambda one: one[1]["created_at"], reverse=True,
        )[:10]
        for kind, app in newest:
            emoji = status_emoji.get(app["status"], "❓")
            if kind == "Booster":
                more, other = f"Specialties: {specialties_text(app.get('specialties', [])[:2])}", "an advertiser"
            else:
                more, other = f"Languages: {as_text(', '.join(app['languages']), 100) or 'Not specified'}", "a booster"
            if app.get("other"):
                more += f"\nAlso as {other}"
            name = f"{emoji} {as_text(app['discord_username'])} · {kind}"
            value = (
                f"Character: {as_text(app['character_name'] + '-' + app['character_realm'])}\n"
                f"Region: {app['region']} | Hours: {app['hours_per_week']}h\n{more}"
            )[:FIELD]
            if len(embed) + len(name) + len(value) > MAX_LISTED:  # with one more, Discord would refuse all of them
                break
            embed.add_field(name=name, value=value, inline=True)

        embed.set_footer(text=f"Showing {len(embed.fields)} of {total} applications")
        await interaction.followup.send(embed=embed, ephemeral=True)


# =============================================================================
# ADVERTISER APPLICATION SYSTEM
# =============================================================================

class AdvAppReviewButton(discord.ui.DynamicItem[discord.ui.Button],
                         template=r"advapp:review:(?P<action>approve|deny):(?P<app_id>[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})"):
    """Persistent approve/deny button for advertiser applications. Survives bot restarts."""

    def __init__(self, action: str, application_id: str):
        style = discord.ButtonStyle.success if action == "approve" else discord.ButtonStyle.danger
        label = "Approve" if action == "approve" else "Reject"
        super().__init__(discord.ui.Button(
            label=label,
            style=style,
            custom_id=f"advapp:review:{action}:{application_id}",
        ))
        self.action = action
        self.application_id = application_id

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match: re.Match):
        return cls(action=match.group("action"), application_id=match.group("app_id"))

    async def callback(self, interaction: discord.Interaction):
        if not (interaction.user.guild_permissions.administrator or has_admin_role(interaction.user)):
            await interaction.response.send_message("You don't have permission to review applications.", ephemeral=True)
            return

        cog = interaction.client.get_cog("AdvertiserApplicationsCog")
        if not cog:
            await interaction.response.send_message("Application system unavailable. Try again later.", ephemeral=True)
            return

        approved = self.action == "approve"
        modal = AdvertiserReviewNotesModal(self.application_id, cog.api, approved=approved)
        await interaction.response.send_modal(modal)


class AdvertiserApplicationReviewView(ui.View):
    """Wrapper view for advertiser application review DynamicItem buttons."""

    def __init__(self, application_id: str, **_kwargs):
        super().__init__(timeout=None)
        self.add_item(AdvAppReviewButton("approve", application_id))
        self.add_item(AdvAppReviewButton("deny", application_id))


class AdvertiserReviewNotesModal(ui.Modal, title="Review Advertiser Application"):
    """Modal for admin notes when reviewing advertiser application."""

    admin_notes = ui.TextInput(
        label="Admin Notes (optional)",
        style=discord.TextStyle.paragraph,
        placeholder="Add any notes about this review...",
        max_length=500,
        required=False
    )

    def __init__(self, application_id: str, api: ApplicationsAPIClient, approved: bool):
        super().__init__()
        self.application_id = application_id
        self.api = api
        self.approved = approved
        if not approved:
            self.admin_notes.placeholder = "The applicant reads these notes"

    async def on_submit(self, interaction: discord.Interaction):
        message = interaction.message
        if not self.approved:
            await ask_to_reject(interaction, self.api, message, self.admin_notes.value, lambda answered: self.answer(answered, message))
            return
        await interaction.response.defer()
        await self.answer(interaction, message)

    async def answer(self, interaction: discord.Interaction, message: discord.Message) -> bool:
        """`message` is the application. False if nobody knows whether it is saved, and it can be pressed again."""
        result = await self.api.review_advertiser_application(
            self.application_id,
            self.approved,
            str(interaction.user.id),
            self.admin_notes.value if self.admin_notes.value else None
        )

        if result and "error" not in result:
            status = "approved" if self.approved else "rejected"

            original_embed = message.embeds[0] if message.embeds else None
            applicant_name = original_embed.description.split("**")[1] if original_embed else "Unknown"

            applicant_discord_id = None
            if original_embed:
                for field in original_embed.fields:
                    if field.name == "Discord" and field.value:
                        lines = field.value.split('\n')
                        if len(lines) > 1:
                            applicant_discord_id = lines[1].strip('`')
                        break

            if self.approved and applicant_discord_id and interaction.guild:
                await welcome(interaction.client, interaction.guild, applicant_discord_id, advertiser=True)
            elif not self.approved and applicant_discord_id:
                await tell_rejected(interaction.client, applicant_discord_id, self.admin_notes.value, advertiser=True)

            try:
                await message.delete()
            except discord.NotFound:
                pass

            await interaction.followup.send(
                f"Advertiser application from **{as_text(applicant_name)}** has been **{status}** by {interaction.user.mention}",
                ephemeral=False
            )
        else:
            await interaction.followup.send(result["error"] if result else "Failed to process review.", ephemeral=True)
        return bool(result)


class AdvertiserApplicationsCog(BaseCog):
    def __init__(self, bot):
        self.bot = bot
        self.api = bot.applications_api

    @app_commands.command(name="apply-advertiser", description="Apply to become an advertiser")
    @app_commands.checks.cooldown(1, 120.0)
    async def apply_advertiser(self, interaction: discord.Interaction):
        """The same form, for an advertiser."""
        await open_form(interaction, self.bot, "advertiser")


async def setup(bot):
    await bot.add_cog(ApplicationsCog(bot))
    await bot.add_cog(AdvertiserApplicationsCog(bot))
