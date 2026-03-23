import logging
from urllib.parse import urlparse

import discord
from discord.ext import commands
from discord import app_commands, ui
from config import Config

logger = logging.getLogger(__name__)


class APIClient:
    """Thin wrapper delegating HTTP to the shared bot session."""

    def __init__(self, bot):
        self._bot = bot

    @property
    def _session(self):
        return self._bot.api_client.session

    async def submit_application(self, data: dict) -> tuple[dict | None, str | None]:
        """Submit a booster application. Returns (result, error_message)."""
        try:
            async with self._session.post(
                "/bot/booster-applications",
                json=data,
            ) as resp:
                if resp.status == 200:
                    return await resp.json(), None
                else:
                    error_text = await resp.text()
                    logger.error("Application API Error: %s - %s", resp.status, error_text)
                    # Try to extract a user-friendly error message
                    try:
                        import json
                        error_data = json.loads(error_text)
                        if "detail" in error_data:
                            if isinstance(error_data["detail"], list):
                                # Validation errors
                                errors = [e.get("msg", str(e)) for e in error_data["detail"]]
                                return None, "\n".join(errors)
                            else:
                                return None, error_data["detail"]
                    except Exception:
                        pass
                    return None, "Failed to submit application"
        except Exception as e:
            logger.error("API connection error: %s", e)
            return None, "An error occurred. Please try again or contact an admin."

    async def check_application_status(self, discord_id: str) -> dict | None:
        """Check if user has already applied."""
        try:
            async with self._session.get(
                f"/booster-applications/check/{discord_id}",
            ) as resp:
                if resp.status == 200:
                    return await resp.json()
                return None
        except Exception as e:
            logger.error("API connection error: %s", e)
            return None

    async def list_applications(self, status: str = None) -> list:
        """List all applications (admin)."""
        try:
            params = {}
            if status:
                params["status"] = status
            async with self._session.get(
                "/admin/booster-applications",
                params=params,
            ) as resp:
                if resp.status == 200:
                    return await resp.json()
                return []
        except Exception as e:
            logger.error("API connection error: %s", e)
            return []

    async def review_application(self, app_id: str, approved: bool, admin_discord_id: str, admin_notes: str = None) -> dict | None:
        """Review an application (admin)."""
        try:
            data = {"approved": approved}
            if admin_notes:
                data["admin_notes"] = admin_notes
            async with self._session.patch(
                f"/bot/booster-applications/{app_id}/review",
                json=data,
                params={"admin_discord_id": admin_discord_id},
            ) as resp:
                if resp.status == 200:
                    return await resp.json()
                else:
                    error = await resp.text()
                    logger.error("Review API Error: %s - %s", resp.status, error)
                    return None
        except Exception as e:
            logger.error("API connection error: %s", e)
            return None

    async def update_message_id(self, app_id: str, message_id: str) -> bool:
        """Update the Discord message ID for an application."""
        try:
            async with self._session.patch(
                f"/bot/booster-applications/{app_id}/message",
                json={"discord_message_id": message_id},
            ) as resp:
                if resp.status == 200:
                    return True
                else:
                    error = await resp.text()
                    logger.error("Update message ID API Error: %s - %s", resp.status, error)
                    return False
        except Exception as e:
            logger.error("API connection error: %s", e)
            return False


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

    def __init__(self, api: APIClient, region: str, specialties: list[str], payment_pref: str):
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

        # Parse and validate profile links
        raiderio_url = None
        warcraftlogs_url = None
        if self.profile_links.value:
            for line in self.profile_links.value.split('\n'):
                line = line.strip()
                if not line:
                    continue
                try:
                    parsed = urlparse(line)
                    if parsed.scheme not in ("http", "https") or not parsed.hostname:
                        continue
                    hostname = parsed.hostname.lower()
                    if hostname == "raider.io" or hostname.endswith(".raider.io"):
                        raiderio_url = line
                    elif hostname == "warcraftlogs.com" or hostname.endswith(".warcraftlogs.com"):
                        warcraftlogs_url = line
                except Exception:
                    continue

        # Submit application
        data = {
            "discord_id": str(interaction.user.id),
            "discord_username": str(interaction.user),
            "character_name": self.character_name.value,
            "character_realm": self.character_realm.value,
            "region": self.region,
            "experience_description": self.experience.value,
            "specialties": self.specialties,
            "hours_per_week": hours,
            "raiderio_url": raiderio_url,
            "warcraftlogs_url": warcraftlogs_url,
            "payment_preference": self.payment_pref
        }

        result, error = await self.api.submit_application(data)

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

            # Post to admin channel
            await self.post_to_admin_channel(interaction, result)
        else:
            embed = discord.Embed(
                title="Application Failed",
                description=error or "Failed to submit application.",
                color=discord.Color.red()
            )
            await interaction.followup.send(embed=embed, ephemeral=True)

    async def post_to_admin_channel(self, interaction: discord.Interaction, application: dict):
        """Post application to admin review channel."""
        logger.info("[Applications] Posting to admin channel, ID: %s", Config.BOOSTER_APPLICATIONS_CHANNEL_ID)
        if not Config.BOOSTER_APPLICATIONS_CHANNEL_ID:
            logger.warning("[Applications] No BOOSTER_APPLICATIONS_CHANNEL_ID configured")
            return

        channel = interaction.guild.get_channel(Config.BOOSTER_APPLICATIONS_CHANNEL_ID)
        if not channel:
            logger.warning("[Applications] Channel %s not found in guild", Config.BOOSTER_APPLICATIONS_CHANNEL_ID)
            return

        logger.info("[Applications] Found channel: %s", channel.name)

        embed = discord.Embed(
            title="New Booster Application",
            description=f"**{interaction.user}** has applied to become a booster.",
            color=discord.Color.blue()
        )
        embed.set_thumbnail(url=interaction.user.display_avatar.url)
        embed.add_field(name="Discord", value=f"{interaction.user.name}\n`{interaction.user.id}`", inline=True)
        embed.add_field(name="Character", value=f"{self.character_name.value}-{self.character_realm.value}", inline=True)
        embed.add_field(name="Region", value=self.region, inline=True)
        embed.add_field(name="Hours/Week", value=str(self.hours_per_week.value), inline=True)
        embed.add_field(name="Payment Pref", value=self.payment_pref.title(), inline=True)
        embed.add_field(name="Specialties", value=", ".join(self.specialties) if self.specialties else "None", inline=True)
        embed.add_field(name="Experience", value=self.experience.value[:500] + ("..." if len(self.experience.value) > 500 else ""), inline=False)

        if self.profile_links.value:
            embed.add_field(name="Profile Links", value=self.profile_links.value[:500], inline=False)

        # Create review buttons
        try:
            view = ApplicationReviewView(application["id"], self.api)
            message = await channel.send(embed=embed, view=view)
            logger.info("[Applications] Successfully posted application to %s", channel.name)

            # Save the message ID for later deletion when reviewed
            await self.api.update_message_id(application["id"], str(message.id))
            logger.info("[Applications] Saved message ID %s for application %s", message.id, application["id"])
        except Exception as e:
            logger.error("[Applications] Error posting to channel: %s", e)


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
        is_admin = interaction.user.guild_permissions.administrator
        if not is_admin and Config.ADMIN_ROLE_ID:
            is_admin = any(role.id == Config.ADMIN_ROLE_ID for role in interaction.user.roles)
        if not is_admin:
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

    def __init__(self, application_id: str, api: APIClient, approved: bool):
        super().__init__()
        self.application_id = application_id
        self.api = api
        self.approved = approved

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer()

        result = await self.api.review_application(
            self.application_id,
            self.approved,
            str(interaction.user.id),
            self.admin_notes.value if self.admin_notes.value else None
        )

        if result:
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

            # If approved, assign booster role and send welcome DM
            if self.approved and applicant_discord_id and interaction.guild:
                try:
                    member = interaction.guild.get_member(int(applicant_discord_id))
                    if not member:
                        member = await interaction.guild.fetch_member(int(applicant_discord_id))

                    if member:
                        # Assign booster role
                        if Config.BOOSTER_ROLE_ID:
                            booster_role = interaction.guild.get_role(Config.BOOSTER_ROLE_ID)
                            if booster_role:
                                await member.add_roles(booster_role, reason="Booster application approved")
                                logger.info("[Applications] Added booster role to %s", member)

                        # Send welcome DM
                        try:
                            welcome_embed = discord.Embed(
                                title="Welcome to the Infinity Boost Team!",
                                description="Congratulations! Your booster application has been approved.",
                                color=discord.Color.gold()
                            )
                            welcome_embed.add_field(
                                name="Getting Started",
                                value=(
                                    "1. **Toggle availability**: `/booster available`\n"
                                    "2. **Watch for orders**: Check the orders channel\n"
                                    "3. **Roll for orders**: Click the Roll button on orders you want\n"
                                    "4. **Complete orders**: A ticket is created for you and the customer\n"
                                    "5. **Get paid**: You earn gold for every order you complete"
                                ),
                                inline=False
                            )
                            welcome_embed.add_field(
                                name="Useful Commands",
                                value=(
                                    "`/booster my-orders` - View your assigned orders\n"
                                    "`/my-earnings` - Check your earnings\n"
                                    "`/booster available` - Toggle availability"
                                ),
                                inline=False
                            )
                            welcome_embed.add_field(
                                name="Web Dashboard",
                                value=f"[Open Booster Dashboard]({Config.FRONTEND_URL}/booster/queue)",
                                inline=False,
                            )
                            await member.send(embed=welcome_embed)
                            logger.info("[Applications] Sent welcome DM to %s", member)
                        except discord.Forbidden:
                            logger.warning("[Applications] Could not DM %s - DMs disabled", member)
                except Exception as e:
                    logger.error("[Applications] Error assigning role/sending DM: %s", e)

            # Delete the application message
            try:
                await interaction.message.delete()
            except discord.NotFound:
                pass

            # Send confirmation
            await interaction.followup.send(
                f"Application from **{applicant_name}** has been **{status.upper()}** by {interaction.user.mention}",
                ephemeral=False
            )
        else:
            await interaction.followup.send("Failed to process review.", ephemeral=True)


class SpecialtySelectView(ui.View):
    """View for selecting specialties before showing the main form."""

    def __init__(self, api: APIClient):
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
            discord.SelectOption(label="Mythic+ Dungeons", value="mythic_plus", description="M+ key boosting"),
            discord.SelectOption(label="Raid Boosts", value="raid", description="Normal/Heroic/Mythic raids"),
            discord.SelectOption(label="PvP Services", value="pvp", description="Arena, RBG, Honor"),
            discord.SelectOption(label="Leveling", value="leveling", description="Character leveling"),
            discord.SelectOption(label="Achievements", value="achievement", description="Achievement hunting"),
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
        placeholder="Preferred payment method",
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


def is_admin():
    async def predicate(interaction: discord.Interaction) -> bool:
        if not interaction.guild:
            return False
        member = interaction.guild.get_member(interaction.user.id)
        if not member:
            return False
        if member.guild_permissions.administrator:
            return True
        if Config.ADMIN_ROLE_ID:
            return any(role.id == Config.ADMIN_ROLE_ID for role in member.roles)
        return False
    return app_commands.check(predicate)


class ApplicationsCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.api = APIClient(bot)

    async def cog_app_command_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError):
        if isinstance(error, app_commands.CommandOnCooldown):
            await interaction.response.send_message(
                f"Please wait {error.retry_after:.0f}s before using this command again.",
                ephemeral=True
            )
        else:
            raise error

    @app_commands.command(name="apply-booster", description="Apply to become a booster")
    @app_commands.checks.cooldown(1, 120.0)
    async def apply_booster(self, interaction: discord.Interaction):
        """Start the booster application process."""
        # Check if already applied
        status = await self.api.check_application_status(str(interaction.user.id))

        if status and status.get("has_applied"):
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
                color=status_colors.get(current_status, discord.Color.gray())
            )
            embed.add_field(name="Current Status", value=current_status.upper(), inline=True)
            if status.get("applied_at"):
                embed.add_field(name="Applied On", value=status["applied_at"][:10], inline=True)

            if current_status == "approved":
                embed.add_field(name="Congratulations!", value="Check your DMs for next steps.", inline=False)
            elif current_status == "rejected":
                embed.add_field(name="Note", value="You may reapply in the future.", inline=False)
            else:
                embed.add_field(name="Note", value="Our team is reviewing your application.", inline=False)

            await interaction.response.send_message(embed=embed, ephemeral=True)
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
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)

    @app_commands.command(name="applications", description="View pending booster applications")
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    @is_admin()
    @app_commands.checks.cooldown(3, 30.0)
    @app_commands.describe(status="Filter by status")
    @app_commands.choices(status=[
        app_commands.Choice(name="Pending", value="pending"),
        app_commands.Choice(name="Reviewing", value="reviewing"),
        app_commands.Choice(name="Approved", value="approved"),
        app_commands.Choice(name="Rejected", value="rejected"),
    ])
    async def view_applications(self, interaction: discord.Interaction, status: str = None):
        """View booster applications (admin only)."""
        await interaction.response.defer(ephemeral=True)

        applications = await self.api.list_applications(status)

        if not applications:
            await interaction.followup.send("No applications found.", ephemeral=True)
            return

        embed = discord.Embed(
            title="Booster Applications" + (f" ({status})" if status else ""),
            color=discord.Color.blue()
        )

        status_emoji = {
            "pending": "⏳",
            "reviewing": "🔍",
            "approved": "✅",
            "rejected": "❌"
        }

        for app in applications[:10]:
            emoji = status_emoji.get(app["status"], "❓")
            specialties = ", ".join(app.get("specialties", [])[:2])
            embed.add_field(
                name=f"{emoji} {app['discord_username']}",
                value=(
                    f"Character: {app['character_name']}-{app['character_realm']}\n"
                    f"Region: {app['region']} | Hours: {app['hours_per_week']}h\n"
                    f"Specialties: {specialties}"
                ),
                inline=True
            )

        embed.set_footer(text=f"Showing {len(applications[:10])} of {len(applications)} applications")
        await interaction.followup.send(embed=embed, ephemeral=True)


# =============================================================================
# ADVERTISER APPLICATION SYSTEM
# =============================================================================

class AdvertiserAPIClient:
    """Thin wrapper delegating HTTP to the shared bot session."""

    def __init__(self, bot):
        self._bot = bot

    @property
    def _session(self):
        return self._bot.api_client.session

    async def submit_application(self, data: dict) -> tuple[dict | None, str | None]:
        """Submit an advertiser application. Returns (result, error_message)."""
        try:
            async with self._session.post(
                "/bot/advertiser-applications",
                json=data,
            ) as resp:
                if resp.status == 200:
                    return await resp.json(), None
                else:
                    error_text = await resp.text()
                    logger.error("Advertiser Application API Error: %s - %s", resp.status, error_text)
                    try:
                        import json
                        error_data = json.loads(error_text)
                        if "detail" in error_data:
                            if isinstance(error_data["detail"], list):
                                errors = [e.get("msg", str(e)) for e in error_data["detail"]]
                                return None, "\n".join(errors)
                            else:
                                return None, error_data["detail"]
                    except Exception:
                        pass
                    return None, "Failed to submit application"
        except Exception as e:
            logger.error("API connection error: %s", e)
            return None, "An error occurred. Please try again or contact an admin."

    async def check_application_status(self, discord_id: str) -> dict | None:
        """Check if user has already applied as advertiser."""
        try:
            async with self._session.get(
                f"/advertiser-applications/check/{discord_id}",
            ) as resp:
                if resp.status == 200:
                    return await resp.json()
                return None
        except Exception as e:
            logger.error("API connection error: %s", e)
            return None

    async def review_application(self, app_id: str, approved: bool, admin_discord_id: str, admin_notes: str = None) -> dict | None:
        """Review an advertiser application (admin)."""
        try:
            data = {"approved": approved}
            if admin_notes:
                data["admin_notes"] = admin_notes
            async with self._session.patch(
                f"/bot/advertiser-applications/{app_id}/review",
                json=data,
                params={"admin_discord_id": admin_discord_id},
            ) as resp:
                if resp.status == 200:
                    return await resp.json()
                else:
                    error = await resp.text()
                    logger.error("Review API Error: %s - %s", resp.status, error)
                    return None
        except Exception as e:
            logger.error("API connection error: %s", e)
            return None

    async def update_message_id(self, app_id: str, message_id: str) -> bool:
        """Update the Discord message ID for an advertiser application."""
        try:
            async with self._session.patch(
                f"/bot/advertiser-applications/{app_id}/message",
                json={"discord_message_id": message_id},
            ) as resp:
                if resp.status == 200:
                    return True
                else:
                    error = await resp.text()
                    logger.error("Update message ID API Error: %s - %s", resp.status, error)
                    return False
        except Exception as e:
            logger.error("API connection error: %s", e)
            return False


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

    def __init__(self, api: AdvertiserAPIClient, region: str, experience_level: str, availability: str):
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

        result, error = await self.api.submit_application(data)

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

            # Post to admin channel
            await self.post_to_admin_channel(interaction, result)
        else:
            embed = discord.Embed(
                title="Application Failed",
                description=error or "Failed to submit application.",
                color=discord.Color.red()
            )
            await interaction.followup.send(embed=embed, ephemeral=True)

    async def post_to_admin_channel(self, interaction: discord.Interaction, application: dict):
        """Post advertiser application to admin review channel."""
        logger.info("[AdvertiserApplications] Posting to admin channel, ID: %s", Config.ADVERTISER_APPLICATIONS_CHANNEL_ID)
        if not Config.ADVERTISER_APPLICATIONS_CHANNEL_ID:
            logger.warning("[AdvertiserApplications] No ADVERTISER_APPLICATIONS_CHANNEL_ID configured")
            return

        channel = interaction.guild.get_channel(Config.ADVERTISER_APPLICATIONS_CHANNEL_ID)
        if not channel:
            logger.warning("[AdvertiserApplications] Channel %s not found in guild", Config.ADVERTISER_APPLICATIONS_CHANNEL_ID)
            return

        logger.info("[AdvertiserApplications] Found channel: %s", channel.name)

        embed = discord.Embed(
            title="New Advertiser Application",
            description=f"**{interaction.user}** has applied to become an advertiser.",
            color=discord.Color.purple()
        )
        embed.set_thumbnail(url=interaction.user.display_avatar.url)
        embed.add_field(name="Discord", value=f"{interaction.user.name}\n`{interaction.user.id}`", inline=True)
        embed.add_field(name="Character", value=f"{self.character_name.value}-{self.character_realm.value}", inline=True)
        embed.add_field(name="Region", value=self.region, inline=True)
        embed.add_field(name="Experience", value=self.experience_level.title(), inline=True)
        embed.add_field(name="Availability", value=f"{self.availability} hrs/week", inline=True)
        embed.add_field(name="Languages", value=self.languages.value[:100], inline=True)

        if self.previous_communities.value:
            embed.add_field(name="Previous Communities", value=self.previous_communities.value[:200], inline=False)

        embed.add_field(name="Why Join?", value=self.why_join.value[:500] + ("..." if len(self.why_join.value) > 500 else ""), inline=False)

        try:
            view = AdvertiserApplicationReviewView(application["id"], self.api)
            message = await channel.send(embed=embed, view=view)
            logger.info("[AdvertiserApplications] Successfully posted application to %s", channel.name)

            await self.api.update_message_id(application["id"], str(message.id))
            logger.info("[AdvertiserApplications] Saved message ID %s for application %s", message.id, application["id"])
        except Exception as e:
            logger.error("[AdvertiserApplications] Error posting to channel: %s", e)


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
        is_admin = interaction.user.guild_permissions.administrator
        if not is_admin and Config.ADMIN_ROLE_ID:
            is_admin = any(role.id == Config.ADMIN_ROLE_ID for role in interaction.user.roles)
        if not is_admin:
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

    def __init__(self, application_id: str, api: AdvertiserAPIClient, approved: bool):
        super().__init__()
        self.application_id = application_id
        self.api = api
        self.approved = approved

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer()

        result = await self.api.review_application(
            self.application_id,
            self.approved,
            str(interaction.user.id),
            self.admin_notes.value if self.admin_notes.value else None
        )

        if result:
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

            # If approved, assign advertiser role and send welcome DM
            if self.approved and applicant_discord_id and interaction.guild:
                try:
                    member = interaction.guild.get_member(int(applicant_discord_id))
                    if not member:
                        member = await interaction.guild.fetch_member(int(applicant_discord_id))

                    if member:
                        # Assign advertiser role
                        if Config.ADVERTISER_ROLE_ID:
                            advertiser_role = interaction.guild.get_role(Config.ADVERTISER_ROLE_ID)
                            if advertiser_role:
                                await member.add_roles(advertiser_role, reason="Advertiser application approved")
                                logger.info("[AdvertiserApplications] Added advertiser role to %s", member)

                        # Send welcome DM
                        try:
                            welcome_embed = discord.Embed(
                                title="Welcome to Infinity Boost Advertisers!",
                                description="Congratulations! Your advertiser application has been approved.",
                                color=discord.Color.purple()
                            )
                            welcome_embed.add_field(
                                name="Getting Started",
                                value=(
                                    "1. **Find customers**: Advertise in Trade chat, Discord, forums\n"
                                    "2. **Book orders**: Use `/book-order` to create orders\n"
                                    "3. **Track earnings**: Use `/ad-earnings` to check commissions\n"
                                    "4. **Get paid**: Gold commission on completed orders"
                                ),
                                inline=False
                            )
                            welcome_embed.add_field(
                                name="Useful Commands",
                                value=(
                                    "`/book-order` - Book an order for a customer\n"
                                    "`/my-ad-orders` - View orders you've booked\n"
                                    "`/ad-earnings` - Check your earnings"
                                ),
                                inline=False
                            )
                            welcome_embed.add_field(
                                name="Web Dashboard",
                                value=f"[Open Advertiser Dashboard]({Config.FRONTEND_URL}/advertiser/orders)",
                                inline=False,
                            )
                            await member.send(embed=welcome_embed)
                            logger.info("[AdvertiserApplications] Sent welcome DM to %s", member)
                        except discord.Forbidden:
                            logger.warning("[AdvertiserApplications] Could not DM %s - DMs disabled", member)
                except Exception as e:
                    logger.error("[AdvertiserApplications] Error assigning role/sending DM: %s", e)

            try:
                await interaction.message.delete()
            except discord.NotFound:
                pass

            await interaction.followup.send(
                f"Advertiser application from **{applicant_name}** has been **{status.upper()}** by {interaction.user.mention}",
                ephemeral=False
            )
        else:
            await interaction.followup.send("Failed to process review.", ephemeral=True)


class AdvertiserSelectView(ui.View):
    """View for selecting options before showing the advertiser application form."""

    def __init__(self, api: AdvertiserAPIClient):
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


class AdvertiserApplicationsCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.api = AdvertiserAPIClient(bot)

    async def cog_app_command_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError):
        if isinstance(error, app_commands.CommandOnCooldown):
            await interaction.response.send_message(
                f"Please wait {error.retry_after:.0f}s before using this command again.",
                ephemeral=True
            )
        else:
            raise error

    @app_commands.command(name="apply-advertiser", description="Apply to become an advertiser")
    @app_commands.checks.cooldown(1, 120.0)
    async def apply_advertiser(self, interaction: discord.Interaction):
        """Start the advertiser application process."""
        # Check if already applied
        status = await self.api.check_application_status(str(interaction.user.id))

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
            await interaction.response.send_message(embed=embed, ephemeral=True)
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
                color=status_colors.get(current_status, discord.Color.gray())
            )
            embed.add_field(name="Current Status", value=current_status.upper(), inline=True)
            if status.get("applied_at"):
                embed.add_field(name="Applied On", value=status["applied_at"][:10], inline=True)

            if current_status == "approved":
                embed.add_field(name="Congratulations!", value="Check your DMs for next steps.", inline=False)
            elif current_status == "rejected":
                embed.add_field(name="Note", value="You may reapply in the future.", inline=False)
            else:
                embed.add_field(name="Note", value="Our team is reviewing your application.", inline=False)

            await interaction.response.send_message(embed=embed, ephemeral=True)
            return

        # Show selection view
        embed = discord.Embed(
            title="Advertiser Application",
            description=(
                "Welcome! We're excited you want to become an advertiser.\n\n"
                "**Benefits:**\n"
                "- Gold commission on every order\n"
                "- No boosting skills required\n"
                "- Work whenever you want\n"
                "- Top advertisers earn 200K+ gold/week\n\n"
                "Please select your options below, then click Continue."
            ),
            color=discord.Color.purple()
        )

        view = AdvertiserSelectView(self.api)
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)


async def setup(bot):
    await bot.add_cog(ApplicationsCog(bot))
    await bot.add_cog(AdvertiserApplicationsCog(bot))
