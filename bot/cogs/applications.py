import discord
from discord.ext import commands
from discord import app_commands, ui
from config import Config
import aiohttp


class APIClient:
    """HTTP client for backend API communication."""

    def __init__(self):
        self.base_url = Config.API_URL
        self.headers = {"X-Bot-Key": Config.BOT_API_KEY}

    async def submit_application(self, data: dict) -> tuple[dict | None, str | None]:
        """Submit a booster application. Returns (result, error_message)."""
        async with aiohttp.ClientSession() as session:
            try:
                async with session.post(
                    f"{self.base_url}/bot/booster-applications",
                    json=data,
                    headers=self.headers
                ) as resp:
                    if resp.status == 200:
                        return await resp.json(), None
                    else:
                        error_text = await resp.text()
                        print(f"Application API Error: {resp.status} - {error_text}")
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
                        except:
                            pass
                        return None, "Failed to submit application"
            except Exception as e:
                print(f"API Connection Error: {e}")
                return None, f"Connection error: {e}"

    async def check_application_status(self, discord_id: str) -> dict | None:
        """Check if user has already applied."""
        async with aiohttp.ClientSession() as session:
            try:
                async with session.get(
                    f"{self.base_url}/booster-applications/check/{discord_id}",
                    headers=self.headers
                ) as resp:
                    if resp.status == 200:
                        return await resp.json()
                    return None
            except Exception as e:
                print(f"API Connection Error: {e}")
                return None

    async def list_applications(self, status: str = None) -> list:
        """List all applications (admin)."""
        async with aiohttp.ClientSession() as session:
            try:
                params = {}
                if status:
                    params["status"] = status
                async with session.get(
                    f"{self.base_url}/admin/booster-applications",
                    params=params,
                    headers=self.headers
                ) as resp:
                    if resp.status == 200:
                        return await resp.json()
                    return []
            except Exception as e:
                print(f"API Connection Error: {e}")
                return []

    async def review_application(self, app_id: str, approved: bool, admin_discord_id: str, admin_notes: str = None) -> dict | None:
        """Review an application (admin)."""
        async with aiohttp.ClientSession() as session:
            try:
                data = {"approved": approved}
                if admin_notes:
                    data["admin_notes"] = admin_notes
                async with session.patch(
                    f"{self.base_url}/bot/booster-applications/{app_id}/review",
                    json=data,
                    params={"admin_discord_id": admin_discord_id},
                    headers=self.headers
                ) as resp:
                    if resp.status == 200:
                        return await resp.json()
                    else:
                        error = await resp.text()
                        print(f"Review API Error: {resp.status} - {error}")
                        return None
            except Exception as e:
                print(f"API Connection Error: {e}")
                return None

    async def update_message_id(self, app_id: str, message_id: str) -> bool:
        """Update the Discord message ID for an application."""
        async with aiohttp.ClientSession() as session:
            try:
                async with session.patch(
                    f"{self.base_url}/bot/booster-applications/{app_id}/message",
                    json={"discord_message_id": message_id},
                    headers=self.headers
                ) as resp:
                    if resp.status == 200:
                        return True
                    else:
                        error = await resp.text()
                        print(f"Update message ID API Error: {resp.status} - {error}")
                        return False
            except Exception as e:
                print(f"API Connection Error: {e}")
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

        # Parse profile links
        raiderio_url = None
        warcraftlogs_url = None
        if self.profile_links.value:
            for line in self.profile_links.value.split('\n'):
                line = line.strip()
                if 'raider.io' in line.lower():
                    raiderio_url = line
                elif 'warcraftlogs' in line.lower():
                    warcraftlogs_url = line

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
        print(f"[Applications] Posting to admin channel, ID: {Config.BOOSTER_APPLICATIONS_CHANNEL_ID}")
        if not Config.BOOSTER_APPLICATIONS_CHANNEL_ID:
            print("[Applications] No BOOSTER_APPLICATIONS_CHANNEL_ID configured")
            return

        channel = interaction.guild.get_channel(Config.BOOSTER_APPLICATIONS_CHANNEL_ID)
        if not channel:
            print(f"[Applications] Channel {Config.BOOSTER_APPLICATIONS_CHANNEL_ID} not found in guild")
            return

        print(f"[Applications] Found channel: {channel.name}")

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
            print(f"[Applications] Successfully posted application to {channel.name}")

            # Save the message ID for later deletion when reviewed
            await self.api.update_message_id(application["id"], str(message.id))
            print(f"[Applications] Saved message ID {message.id} for application {application['id']}")
        except Exception as e:
            print(f"[Applications] Error posting to channel: {e}")


class ApplicationReviewView(ui.View):
    """View with Approve/Reject buttons for application review."""

    def __init__(self, application_id: str, api: APIClient):
        super().__init__(timeout=None)
        self.application_id = application_id
        self.api = api

    @ui.button(label="Approve", style=discord.ButtonStyle.success, custom_id="app_approve")
    async def approve_button(self, interaction: discord.Interaction, button: ui.Button):
        # Check admin permission
        if not interaction.user.guild_permissions.administrator:
            if Config.ADMIN_ROLE_ID:
                has_admin = any(role.id == Config.ADMIN_ROLE_ID for role in interaction.user.roles)
                if not has_admin:
                    await interaction.response.send_message("You don't have permission to review applications.", ephemeral=True)
                    return

        # Show notes modal
        modal = ReviewNotesModal(self.application_id, self.api, approved=True)
        await interaction.response.send_modal(modal)

    @ui.button(label="Reject", style=discord.ButtonStyle.danger, custom_id="app_reject")
    async def reject_button(self, interaction: discord.Interaction, button: ui.Button):
        # Check admin permission
        if not interaction.user.guild_permissions.administrator:
            if Config.ADMIN_ROLE_ID:
                has_admin = any(role.id == Config.ADMIN_ROLE_ID for role in interaction.user.roles)
                if not has_admin:
                    await interaction.response.send_message("You don't have permission to review applications.", ephemeral=True)
                    return

        # Show notes modal
        modal = ReviewNotesModal(self.application_id, self.api, approved=False)
        await interaction.response.send_modal(modal)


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
                                print(f"[Applications] Added booster role to {member}")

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
                                    "5. **Get paid**: You earn 65% of the gold paid"
                                ),
                                inline=False
                            )
                            welcome_embed.add_field(
                                name="Useful Commands",
                                value=(
                                    "`/booster myorders` - View your assigned orders\n"
                                    "`/my-earnings` - Check your earnings\n"
                                    "`/booster available` - Toggle availability"
                                ),
                                inline=False
                            )
                            await member.send(embed=welcome_embed)
                            print(f"[Applications] Sent welcome DM to {member}")
                        except discord.Forbidden:
                            print(f"[Applications] Could not DM {member} - DMs disabled")
                except Exception as e:
                    print(f"[Applications] Error assigning role/sending DM: {e}")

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
        self.api = APIClient()

    @app_commands.command(name="apply-booster", description="Apply to become a booster")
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
                "- 65% commission on all orders\n"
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


async def setup(bot):
    await bot.add_cog(ApplicationsCog(bot))
