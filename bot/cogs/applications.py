import asyncio
import logging
from datetime import datetime, timezone
from urllib.parse import urlparse

import discord
from discord.ext import commands, tasks
from addon_text import FIELD
from cogs.base import BaseCog, has_admin_role, is_admin, refused, server
from cogs.services import MAX_LISTED
from discord import app_commands, ui
from config import Config
from roll_embed import local_time
from shared_api import ApplicationsAPIClient
from validation import as_text

logger = logging.getLogger(__name__)

FOOTER = "Application ID: "  # and the id, in the message that the staff answers


async def tell_rejected(client: discord.Client, discord_id: str, notes: str | None, *, advertiser: bool) -> bool:
    """The private message of a rejection, the same from the web and from the buttons of the staff.

    The answer is already saved, so a message that cannot be sent stops nothing: their private messages can be closed. False
    if it did not arrive.
    """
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
        value="You may reapply in the future. Feel free to "
              + ("try again!" if advertiser else "gain more experience and try again!"),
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
        "1. **Find customers**: Advertise in Trade chat, Discord, forums. They have to join this server\n"
        "2. **Book orders**: Use `/book-order` to create orders\n"
        "3. **Track earnings**: Use `/ad-earnings` to check commissions\n"
        "4. **Get paid**: Gold commission on completed orders"
    ))
    share = f"**{earns['current_rate_display']}** ({as_text(earns['current_tier'])} tier)" if earns else "A part"
    lines = [f"{share} of the gold paid for each order that you book, once it is completed. The ones that a customer makes do not count"]
    if above := (earns or {}).get("next_tier"):
        lines.append(f"Next tier: {as_text(above['name'])} ({above['rate_display']}): {above['how_to_reach']}")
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
            logger.info("[Applications] Added the role %s to %s", name, member)
        except Exception as e:
            logger.error("[Applications] Could not add the role %s to %s: %s", name, member, e)
    try:
        api = client.shared_api
        await member.send(embed=await (_advertiser_guide(api, discord_id) if advertiser else _booster_guide(api)))
        logger.info("[Applications] Welcomed %s", member)
        return True
    except Exception as e:
        logger.warning("[Applications] Could not welcome %s: %s", member, e)
        return False


# What somebody can say that they boost, with the names of the services (CATEGORY_DISPLAY on the web)
SPECIALTIES = {
    "mythic_plus": ("Mythic+", "M+ key boosting"),
    "raid": ("Raids", "Normal/Heroic/Mythic raids"),
    "pvp": ("PvP", "Arena, RBG, Honor"),
    "leveling": ("Leveling", "Character leveling"),
    "achievement": ("Achievements", "Achievement hunting"),
}


def specialties_text(chosen: list[str] | None) -> str:
    return ", ".join(SPECIALTIES.get(one, (one,))[0] for one in chosen or []) or "None"


def split_links(written: str) -> tuple[str | None, str | None, list[str]]:
    """What somebody wrote in the box of the links, one in each line: the one of Raider.io, the one of Warcraftlogs, and the
    rest as it was written. https:// can be missing."""
    found, rest = {"raider.io": None, "warcraftlogs.com": None}, []
    for line in filter(None, map(str.strip, written.splitlines())):
        link = line if "://" in line else f"https://{line}"
        try:
            parsed = urlparse(link)
            host = (parsed.hostname or "").lower() if parsed.scheme in ("http", "https") and len(link.split()) == 1 else ""
        except ValueError:
            host = ""
        site = next((site for site in found if host == site or host.endswith(f".{site}")), None)
        if site and not found[site]:
            found[site] = link
        else:
            rest.append(line)
    return *found.values(), rest


def _application(kind: str, application: dict, text: str, face: str | None, color: discord.Color) -> discord.Embed:
    """What both have. The text is in the description, where the longest one that the API takes fits whole: a field takes half of
    it. The answer of the staff reads the name and the second line of Discord: it says who gets the role and the welcome."""
    sent_at = application.get("created_at")  # in UTC. It can be shown much later, and one of a command, which is of now, does not say it
    embed = discord.Embed(
        title=f"New {kind} Application", color=color,
        timestamp=datetime.fromisoformat(sent_at).replace(tzinfo=timezone.utc) if sent_at else discord.utils.utcnow(),
        description=f"**{as_text(application['discord_username'])}** has applied to become {'an' if kind[0] in 'AEIOU' else 'a'} {kind.lower()}."
                    f"\n\n{text}"[:4096],
    )
    if face:
        embed.set_thumbnail(url=face)
    embed.add_field(name="Discord", value=f"<@{application['discord_id']}>\n`{application['discord_id']}`", inline=True)
    embed.add_field(name="Character", value=as_text(f"{application['character_name']}-{application['character_realm']}"), inline=True)
    embed.add_field(name="Region", value=application["region"].upper(), inline=True)
    embed.set_footer(text=f"{FOOTER}{application['application_id']}")
    return embed


def booster_application(application: dict, face: str | None = None) -> discord.Embed:
    """What the staff reads of somebody who wants to be a booster, wherever they sent it from. `application` is what the API
    got, with its id."""
    embed = _application(
        "Booster", application, f"**Experience**\n{as_text(application['experience_description'])}", face, discord.Color.blue(),
    )
    embed.add_field(name="Hours/Week", value=str(application["hours_per_week"]), inline=True)
    embed.add_field(name="Payout Preference", value=application["payment_preference"].title(), inline=True)
    embed.add_field(name="Specialties", value=specialties_text(application["specialties"]), inline=True)
    for name, link in (("Raider.io", "raiderio_url"), ("Warcraftlogs", "warcraftlogs_url")):
        if application[link]:
            embed.add_field(name=name, value=as_text(application[link]), inline=False)
    return embed


def advertiser_application(application: dict, face: str | None = None) -> discord.Embed:
    """The same of somebody who wants to be an advertiser."""
    embed = _application(
        "Advertiser", application, f"**Why They Want to Join**\n{as_text(application['why_join'])}", face, discord.Color.purple(),
    )
    embed.add_field(name="Experience", value=application["experience_level"].title(), inline=True)
    embed.add_field(name="Availability", value=f"{application['availability']} hrs/week", inline=True)
    embed.add_field(name="Languages", value=as_text(", ".join(application["languages"])) or "Not specified", inline=True)
    if application["previous_communities"]:
        embed.add_field(name="Previous Communities", value=as_text(application["previous_communities"]), inline=False)
    return embed


async def _tell_staff(interaction: discord.Interaction, application: dict, *, advertiser: bool) -> None:
    """After an application that was sent with its command. It is saved by then: if this fails, the next round shows it."""
    cog, guild = interaction.client.get_cog("ApplicationsCog"), server(interaction.client)
    if not cog or not guild:
        return
    try:
        await cog.show(guild, application, advertiser=advertiser, face=interaction.user.display_avatar.url)
    except Exception as e:
        logger.error("[Applications] Could not show %s to the staff: %s", application["application_id"], e)


class BoosterApplicationModal(ui.Modal, title="Booster Application"):
    """Modal for booster application form."""

    character_name = ui.TextInput(
        label="Main Character Name",
        placeholder="e.g., Arthas",
        max_length=50,
        required=True
    )

    character_realm = ui.TextInput(
        label="Realm",
        placeholder="e.g., Illidan",
        max_length=50,
        required=True
    )

    experience = ui.TextInput(
        label="Boosting Experience (min 20 characters)",
        style=discord.TextStyle.paragraph,
        placeholder="Describe your WoW boosting experience, achievements, highest keys, raid progress, PvP ratings...",
        min_length=20,
        max_length=1000,
        required=True
    )

    hours_per_week = ui.TextInput(
        label="Hours Available Per Week",
        placeholder="e.g., 20",
        max_length=3,
        required=True
    )

    profile_links = ui.TextInput(
        label="Raider.io / Warcraftlogs URLs (optional)",
        style=discord.TextStyle.paragraph,
        placeholder="Paste your profile links here (one per line)",
        max_length=500,
        required=False
    )

    def __init__(self, api: ApplicationsAPIClient, region: str, specialties: list[str], payment_pref: str):
        super().__init__()
        self.api = api
        self.region = region
        self.specialties = specialties
        self.payment_pref = payment_pref

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)

        # Parse hours
        try:
            hours = int(self.hours_per_week.value)
        except ValueError:
            await interaction.followup.send("Invalid hours value. Please enter a number.", ephemeral=True)
            return

        raiderio_url, warcraftlogs_url, rest = split_links(self.profile_links.value)
        experience = self.experience.value
        if rest:  # the application has no other place for it, and the staff reads this one on the web too
            experience += "\n\nOther links:\n" + "\n".join(rest)

        # Submit application
        data = {
            "discord_id": str(interaction.user.id),
            "discord_username": str(interaction.user),
            "character_name": self.character_name.value,
            "character_realm": self.character_realm.value,
            "region": self.region,
            "experience_description": experience,
            "specialties": self.specialties,
            "hours_per_week": hours,
            "raiderio_url": raiderio_url,
            "warcraftlogs_url": warcraftlogs_url,
            "payment_preference": self.payment_pref
        }

        result, error = await self.api.submit_booster_application(data)

        if result:
            embed = discord.Embed(
                title="Application Submitted!",
                description="Thank you for applying to join our boosting team!",
                color=discord.Color.green()
            )
            embed.add_field(name="What happens next?", value=(
                "1. Our team will review your application\n"
                "2. You'll receive a DM with the result\n"
                "3. If approved, you'll get the Booster role"
            ), inline=False)
            await interaction.followup.send(embed=embed, ephemeral=True)

            await _tell_staff(interaction, {**data, "application_id": result["id"]}, advertiser=False)
        else:
            embed = discord.Embed(
                title="Application Failed",
                description=error or "Failed to submit application.",
                color=discord.Color.red()
            )
            await interaction.followup.send(embed=embed, ephemeral=True)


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
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match: __import__('re').Match):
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
        await interaction.response.defer()

        result = await self.api.review_booster_application(
            self.application_id,
            self.approved,
            str(interaction.user.id),
            self.admin_notes.value if self.admin_notes.value else None
        )

        if result and "error" not in result:
            status = "approved" if self.approved else "rejected"

            # Get applicant info from the original embed before deleting
            original_embed = interaction.message.embeds[0] if interaction.message.embeds else None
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
                await interaction.message.delete()
            except discord.NotFound:
                pass

            # Send confirmation
            await interaction.followup.send(
                f"Application from **{as_text(applicant_name)}** has been **{status}** by {interaction.user.mention}",
                ephemeral=False
            )
        else:
            await interaction.followup.send(result["error"] if result else "Failed to process review.", ephemeral=True)


class SpecialtySelectView(ui.View):
    """View for selecting specialties before showing the main form."""

    def __init__(self, api: ApplicationsAPIClient):
        super().__init__(timeout=300)
        self.api = api
        self.specialties = []
        self.region = "EU"
        self.payment_pref = "trade"

    @ui.select(
        placeholder="Select your specialties (multiple allowed)",
        min_values=1,
        max_values=5,
        options=[
            discord.SelectOption(label=label, value=value, description=about) for value, (label, about) in SPECIALTIES.items()
        ]
    )
    async def specialty_select(self, interaction: discord.Interaction, select: ui.Select):
        self.specialties = select.values
        await interaction.response.defer()

    @ui.select(
        placeholder="Select your region",
        options=[
            discord.SelectOption(label="Europe (EU)", value="EU"),
            discord.SelectOption(label="Americas (US)", value="US"),
            discord.SelectOption(label="Korea (KR)", value="KR"),
            discord.SelectOption(label="Taiwan (TW)", value="TW"),
        ]
    )
    async def region_select(self, interaction: discord.Interaction, select: ui.Select):
        self.region = select.values[0]
        await interaction.response.defer()

    @ui.select(
        placeholder="Preferred payout method",
        options=[
            discord.SelectOption(label="Direct Trade", value="trade", description="In-person gold trade"),
            discord.SelectOption(label="In-game Mail", value="mail", description="Gold via mailbox"),
            discord.SelectOption(label="Auction House", value="auction", description="AH undercut method"),
        ]
    )
    async def payment_select(self, interaction: discord.Interaction, select: ui.Select):
        self.payment_pref = select.values[0]
        await interaction.response.defer()

    @ui.button(label="Continue to Application", style=discord.ButtonStyle.primary)
    async def continue_button(self, interaction: discord.Interaction, button: ui.Button):
        if not self.specialties:
            await interaction.response.send_message("Please select at least one specialty.", ephemeral=True)
            return

        modal = BoosterApplicationModal(self.api, self.region, self.specialties, self.payment_pref)
        await interaction.response.send_modal(modal)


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
            logger.info("[Applications] Showed %s in %s", app_id, channel.name)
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
        """Start the booster application process."""
        await interaction.response.defer(ephemeral=True)  # Discord waits three seconds, and the API can take more
        # Check if already applied
        status = await self.api.check_booster_status(str(interaction.user.id))

        if status and status.get("has_applied") and not status.get("can_reapply"):
            current_status = status.get("status", "pending")
            status_colors = {
                "pending": discord.Color.yellow(),
                "reviewing": discord.Color.blue(),
                "approved": discord.Color.green(),
                "rejected": discord.Color.red()
            }

            embed = discord.Embed(
                title="Application Already Submitted",
                description="You have already submitted a booster application.",
                color=status_colors.get(current_status, discord.Color.greyple())
            )
            embed.add_field(name="Current Status", value=current_status.title(), inline=True)
            if status.get("applied_at"):
                embed.add_field(name="Applied On", value=local_time(status["applied_at"], "D"), inline=True)

            if current_status == "approved":
                embed.add_field(name="Congratulations!", value="Check your DMs for next steps.", inline=False)
            elif current_status == "rejected":
                embed.add_field(name="Note", value="You may reapply in the future.", inline=False)
            else:
                embed.add_field(name="Note", value="Our team is reviewing your application.", inline=False)

            await interaction.followup.send(embed=embed, ephemeral=True)
            return

        # Show selection view
        embed = discord.Embed(
            title="Booster Application",
            description=(
                "Welcome! We're excited you want to join our boosting team.\n\n"
                "**Benefits:**\n"
                "- Competitive commission on all orders\n"
                "- Flexible hours - work when you want\n"
                "- Access to premium customers\n\n"
                "Please select your options below, then click Continue."
            ),
            color=discord.Color.gold()
        )

        view = SpecialtySelectView(self.api)
        await interaction.followup.send(embed=embed, view=view, ephemeral=True)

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
                hours, more = app["hours_per_week"], f"Specialties: {specialties_text(app.get('specialties', [])[:2])}"
            else:
                hours, more = app["availability"], f"Languages: {as_text(', '.join(app['languages']), 100) or 'Not specified'}"
            name = f"{emoji} {as_text(app['discord_username'])} · {kind}"
            value = (
                f"Character: {as_text(app['character_name'] + '-' + app['character_realm'])}\n"
                f"Region: {app['region']} | Hours: {hours}h\n{more}"
            )[:FIELD]
            if len(embed) + len(name) + len(value) > MAX_LISTED:  # with one more, Discord would refuse all of them
                break
            embed.add_field(name=name, value=value, inline=True)

        embed.set_footer(text=f"Showing {len(embed.fields)} of {total} applications")
        await interaction.followup.send(embed=embed, ephemeral=True)


# =============================================================================
# ADVERTISER APPLICATION SYSTEM
# =============================================================================

class AdvertiserApplicationModal(ui.Modal, title="Advertiser Application"):
    """Modal for advertiser application form."""

    character_name = ui.TextInput(
        label="Main Character Name",
        placeholder="e.g., Arthas",
        max_length=50,
        required=True
    )

    character_realm = ui.TextInput(
        label="Realm",
        placeholder="e.g., Illidan",
        max_length=50,
        required=True
    )

    previous_communities = ui.TextInput(
        label="Previous Communities (optional)",
        placeholder="Names of communities you've advertised for before",
        max_length=300,
        required=False
    )

    languages = ui.TextInput(
        label="Languages You Speak",
        placeholder="e.g., English, Spanish, German",
        max_length=200,
        required=True
    )

    why_join = ui.TextInput(
        label="Why do you want to join? (min 20 chars)",
        style=discord.TextStyle.paragraph,
        placeholder="Tell us about yourself and why you'd be a great advertiser...",
        min_length=20,
        max_length=1000,
        required=True
    )

    def __init__(self, api: ApplicationsAPIClient, region: str, experience_level: str, availability: str):
        super().__init__()
        self.api = api
        self.region = region
        self.experience_level = experience_level
        self.availability = availability

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)

        # Parse languages
        languages = [lang.strip() for lang in self.languages.value.split(',') if lang.strip()]
        if not languages:
            languages = [self.languages.value.strip()]

        # Submit application
        data = {
            "discord_id": str(interaction.user.id),
            "discord_username": str(interaction.user),
            "character_name": self.character_name.value,
            "character_realm": self.character_realm.value,
            "region": self.region,
            "experience_level": self.experience_level,
            "previous_communities": self.previous_communities.value if self.previous_communities.value else None,
            "languages": languages,
            "availability": self.availability,
            "why_join": self.why_join.value
        }

        result, error = await self.api.submit_advertiser_application(data)

        if result:
            embed = discord.Embed(
                title="Application Submitted!",
                description="Thank you for applying to become an advertiser!",
                color=discord.Color.purple()
            )
            embed.add_field(name="What happens next?", value=(
                "1. Our team will review your application\n"
                "2. You'll receive a DM with the result\n"
                "3. If approved, you'll get the Advertiser role"
            ), inline=False)
            await interaction.followup.send(embed=embed, ephemeral=True)

            await _tell_staff(interaction, {**data, "application_id": result["id"]}, advertiser=True)
        else:
            embed = discord.Embed(
                title="Application Failed",
                description=error or "Failed to submit application.",
                color=discord.Color.red()
            )
            await interaction.followup.send(embed=embed, ephemeral=True)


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
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match: __import__('re').Match):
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
        await interaction.response.defer()

        result = await self.api.review_advertiser_application(
            self.application_id,
            self.approved,
            str(interaction.user.id),
            self.admin_notes.value if self.admin_notes.value else None
        )

        if result and "error" not in result:
            status = "approved" if self.approved else "rejected"

            original_embed = interaction.message.embeds[0] if interaction.message.embeds else None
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
                await interaction.message.delete()
            except discord.NotFound:
                pass

            await interaction.followup.send(
                f"Advertiser application from **{as_text(applicant_name)}** has been **{status}** by {interaction.user.mention}",
                ephemeral=False
            )
        else:
            await interaction.followup.send(result["error"] if result else "Failed to process review.", ephemeral=True)


class AdvertiserSelectView(ui.View):
    """View for selecting options before showing the advertiser application form."""

    def __init__(self, api: ApplicationsAPIClient):
        super().__init__(timeout=300)
        self.api = api
        self.region = "EU"
        self.experience_level = "none"
        self.availability = "10-20"

    @ui.select(
        placeholder="Select your region",
        options=[
            discord.SelectOption(label="Europe (EU)", value="EU"),
            discord.SelectOption(label="Americas (US)", value="US"),
            discord.SelectOption(label="Korea (KR)", value="KR"),
            discord.SelectOption(label="Taiwan (TW)", value="TW"),
        ]
    )
    async def region_select(self, interaction: discord.Interaction, select: ui.Select):
        self.region = select.values[0]
        await interaction.response.defer()

    @ui.select(
        placeholder="Advertising experience",
        options=[
            discord.SelectOption(label="No prior experience", value="none", description="New to advertising"),
            discord.SelectOption(label="Some experience (1-6 months)", value="some"),
            discord.SelectOption(label="Experienced (6+ months)", value="experienced"),
            discord.SelectOption(label="Veteran (2+ years)", value="veteran"),
        ]
    )
    async def experience_select(self, interaction: discord.Interaction, select: ui.Select):
        self.experience_level = select.values[0]
        await interaction.response.defer()

    @ui.select(
        placeholder="Weekly availability",
        options=[
            discord.SelectOption(label="5-10 hours/week", value="5-10"),
            discord.SelectOption(label="10-20 hours/week", value="10-20"),
            discord.SelectOption(label="20-30 hours/week", value="20-30"),
            discord.SelectOption(label="30+ hours/week", value="30+"),
        ]
    )
    async def availability_select(self, interaction: discord.Interaction, select: ui.Select):
        self.availability = select.values[0]
        await interaction.response.defer()

    @ui.button(label="Continue to Application", style=discord.ButtonStyle.primary)
    async def continue_button(self, interaction: discord.Interaction, button: ui.Button):
        modal = AdvertiserApplicationModal(self.api, self.region, self.experience_level, self.availability)
        await interaction.response.send_modal(modal)


class AdvertiserApplicationsCog(BaseCog):
    def __init__(self, bot):
        self.bot = bot
        self.api = bot.applications_api

    @app_commands.command(name="apply-advertiser", description="Apply to become an advertiser")
    @app_commands.checks.cooldown(1, 120.0)
    async def apply_advertiser(self, interaction: discord.Interaction):
        """Start the advertiser application process."""
        await interaction.response.defer(ephemeral=True)  # Discord waits three seconds, and the API can take more
        # Check if already applied
        status, rates = await asyncio.gather(
            self.api.check_advertiser_status(str(interaction.user.id)), self.bot.shared_api.get_advertiser_rates(),
        )

        if status and status.get("is_advertiser"):
            embed = discord.Embed(
                title="Already an Advertiser!",
                description="You already have the Advertiser role. Start booking orders!",
                color=discord.Color.green()
            )
            embed.add_field(name="Commands", value=(
                "`/book-order` - Book an order for a customer\n"
                "`/my-ad-orders` - View your orders\n"
                "`/ad-earnings` - Check your earnings"
            ), inline=False)
            await interaction.followup.send(embed=embed, ephemeral=True)
            return

        if status and status.get("has_applied") and not status.get("can_reapply"):
            current_status = status.get("status", "pending")
            status_colors = {
                "pending": discord.Color.yellow(),
                "reviewing": discord.Color.blue(),
                "approved": discord.Color.green(),
                "rejected": discord.Color.red()
            }

            embed = discord.Embed(
                title="Application Already Submitted",
                description="You have already submitted an advertiser application.",
                color=status_colors.get(current_status, discord.Color.greyple())
            )
            embed.add_field(name="Current Status", value=current_status.title(), inline=True)
            if status.get("applied_at"):
                embed.add_field(name="Applied On", value=local_time(status["applied_at"], "D"), inline=True)

            if current_status == "approved":
                embed.add_field(name="Congratulations!", value="Check your DMs for next steps.", inline=False)
            elif current_status == "rejected":
                embed.add_field(name="Note", value="You may reapply in the future.", inline=False)
            else:
                embed.add_field(name="Note", value="Our team is reviewing your application.", inline=False)

            await interaction.followup.send(embed=embed, ephemeral=True)
            return

        # Show selection view
        embed = discord.Embed(
            title="Advertiser Application",
            description=(
                "Welcome! We're excited you want to become an advertiser.\n\n"
                "**Benefits:**\n"
                "- Gold commission on every order" + (f": {rates}" if rates else "") + "\n"
                "- No boosting skills required\n"
                "- Work whenever you want\n"
                "- Top advertisers earn 200K+ gold/week\n\n"
                "Please select your options below, then click Continue."
            ),
            color=discord.Color.purple()
        )

        view = AdvertiserSelectView(self.api)
        await interaction.followup.send(embed=embed, view=view, ephemeral=True)


async def setup(bot):
    await bot.add_cog(ApplicationsCog(bot))
    await bot.add_cog(AdvertiserApplicationsCog(bot))
