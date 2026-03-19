import logging

import discord
from discord.ext import commands, tasks
from discord import app_commands
from config import Config
from validation import validate_order_number
import asyncio
import random

logger = logging.getLogger(__name__)


class APIClient:
    """Thin wrapper delegating HTTP to the shared bot session."""

    def __init__(self, bot):
        self._bot = bot

    @property
    def _session(self):
        return self._bot.api_client.session

    async def list_orders(self, customer_discord_id: str = None, status: str = None) -> list:
        try:
            params = {}
            if customer_discord_id:
                params["customer_discord_id"] = customer_discord_id
            if status:
                params["status"] = status

            async with self._session.get(
                "/bot/orders",
                params=params,
            ) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    return data.get("orders", [])
                return []
        except Exception as e:
            logger.error("API connection error: %s", e)
            return []

    async def get_order(self, order_number: str) -> dict | None:
        try:
            async with self._session.get(
                f"/bot/orders/{order_number}",
            ) as resp:
                if resp.status == 200:
                    return await resp.json()
                return None
        except Exception as e:
            logger.error("API connection error: %s", e)
            return None

    async def update_order(self, order_number: str, update_data: dict) -> bool:
        try:
            async with self._session.patch(
                f"/bot/orders/{order_number}",
                json=update_data,
            ) as resp:
                return resp.status == 200
        except Exception as e:
            logger.error("API connection error: %s", e)
            return False

    async def toggle_booster_availability(self, discord_id: str) -> dict | None:
        """Toggle booster availability status."""
        try:
            async with self._session.post(
                f"/bot/boosters/{discord_id}/toggle-availability",
            ) as resp:
                if resp.status == 200:
                    return await resp.json()
                return None
        except Exception as e:
            logger.error("API connection error: %s", e)
            return None

    async def start_roll(self, order_number: str, duration_minutes: int = 5) -> dict | None:
        """Start roll period for an order."""
        try:
            async with self._session.post(
                f"/bot/orders/{order_number}/start-roll",
                json={"roll_duration_minutes": duration_minutes},
            ) as resp:
                if resp.status == 200:
                    return await resp.json()
                return None
        except Exception as e:
            logger.error("API connection error: %s", e)
            return None

    async def roll_on_order(self, order_number: str, discord_id: str, metadata: dict = None) -> dict | None:
        """Booster rolls on an order. Returns roll value and all current rolls."""
        try:
            payload = {"discord_id": discord_id}
            if metadata:
                payload["metadata"] = metadata

            async with self._session.post(
                f"/bot/orders/{order_number}/roll",
                json=payload,
            ) as resp:
                if resp.status == 200:
                    return await resp.json()
                elif resp.status == 400:
                    data = await resp.json()
                    return {"error": data.get("detail", "Roll failed")}
                return None
        except Exception as e:
            logger.error("API connection error: %s", e)
            return None

    async def get_order_rolls(self, order_number: str) -> dict | None:
        """Get all rolls for an order."""
        try:
            async with self._session.get(
                f"/bot/orders/{order_number}/rolls",
            ) as resp:
                if resp.status == 200:
                    return await resp.json()
                return None
        except Exception as e:
            logger.error("API connection error: %s", e)
            return None

    async def end_roll(self, order_number: str) -> dict | None:
        """End roll period and determine winner (highest roll wins)."""
        try:
            async with self._session.post(
                f"/bot/orders/{order_number}/end-roll",
            ) as resp:
                if resp.status == 200:
                    return await resp.json()
                return None
        except Exception as e:
            logger.error("API connection error: %s", e)
            return None

    async def mark_cancellation_dm_sent(self, order_id: str) -> bool:
        """Mark that cancellation DM has been sent for an order."""
        try:
            async with self._session.post(
                f"/bot/orders/{order_id}/mark-cancellation-dm-sent",
            ) as resp:
                return resp.status == 200
        except Exception as e:
            logger.error("API connection error: %s", e)
            return False


def is_booster_or_admin():
    """Check if user is a booster or admin."""
    async def predicate(interaction: discord.Interaction) -> bool:
        if not interaction.guild:
            return False
        member = interaction.guild.get_member(interaction.user.id)
        if not member:
            return False
        # Admins can always use booster commands
        if member.guild_permissions.administrator:
            return True
        if Config.ADMIN_ROLE_ID:
            if any(role.id == Config.ADMIN_ROLE_ID for role in member.roles):
                return True
        # Check for booster role
        if Config.BOOSTER_ROLE_ID:
            if any(role.id == Config.BOOSTER_ROLE_ID for role in member.roles):
                return True
        return False
    return app_commands.check(predicate)


class TicketsCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.active_tickets = {}
        self._active_roll_views: dict[str, OrderRollView] = {}  # order_number -> view
        # Register persistent roll view for button interactions surviving restarts
        self.bot.add_view(PersistentRollView())
        logger.info("[TicketsCog] Registered PersistentRollView")

    async def cog_app_command_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError):
        if isinstance(error, app_commands.CommandOnCooldown):
            await interaction.response.send_message(
                f"Please wait {error.retry_after:.0f}s before using this command again.",
                ephemeral=True
            )
        else:
            raise error

    @app_commands.command(name="ticket", description="Create a support ticket")
    @app_commands.checks.cooldown(1, 30.0)
    @app_commands.describe(reason="Reason for creating the ticket")
    async def create_ticket(self, interaction: discord.Interaction, reason: str = "General Support"):
        await interaction.response.defer(ephemeral=True)

        # Check if user already has an open ticket
        if interaction.user.id in self.active_tickets:
            channel_id = self.active_tickets[interaction.user.id]
            channel = interaction.guild.get_channel(channel_id)
            if channel:
                await interaction.followup.send(
                    f"You already have an open ticket: {channel.mention}",
                    ephemeral=True
                )
                return

        # Get ticket category
        category = None
        if Config.TICKET_CATEGORY_ID:
            category = interaction.guild.get_channel(Config.TICKET_CATEGORY_ID)

        # Create ticket channel
        overwrites = {
            interaction.guild.default_role: discord.PermissionOverwrite(read_messages=False),
            interaction.user: discord.PermissionOverwrite(
                read_messages=True,
                send_messages=True,
                attach_files=True
            ),
            interaction.guild.me: discord.PermissionOverwrite(
                read_messages=True,
                send_messages=True,
                manage_channels=True
            )
        }

        # Add admin role permissions
        if Config.ADMIN_ROLE_ID:
            admin_role = interaction.guild.get_role(Config.ADMIN_ROLE_ID)
            if admin_role:
                overwrites[admin_role] = discord.PermissionOverwrite(
                    read_messages=True,
                    send_messages=True,
                    manage_channels=True
                )

        # Add booster role permissions
        if Config.BOOSTER_ROLE_ID:
            booster_role = interaction.guild.get_role(Config.BOOSTER_ROLE_ID)
            if booster_role:
                overwrites[booster_role] = discord.PermissionOverwrite(
                    read_messages=True,
                    send_messages=True
                )

        channel_name = f"ticket-{interaction.user.name}"[:100]

        try:
            channel = await interaction.guild.create_text_channel(
                name=channel_name,
                category=category,
                overwrites=overwrites,
                reason=f"Support ticket by {interaction.user}"
            )
        except discord.Forbidden:
            await interaction.followup.send(
                "I don't have permission to create channels.",
                ephemeral=True
            )
            return

        self.active_tickets[interaction.user.id] = channel.id

        # Send welcome message in ticket
        embed = discord.Embed(
            title="Support Ticket",
            description=f"Welcome {interaction.user.mention}!\n\nA staff member will be with you shortly.",
            color=discord.Color.blue()
        )
        embed.add_field(name="Reason", value=reason, inline=False)
        embed.add_field(
            name="Information",
            value=(
                "Please provide as much detail as possible:\n"
                "- If this is about an order, include your order number\n"
                "- Your character name and realm\n"
                "- Any relevant screenshots"
            ),
            inline=False
        )
        embed.set_footer(text="Use the button below to close this ticket when resolved.")

        view = TicketControlView(self)
        await channel.send(embed=embed, view=view)

        # Ping staff
        staff_ping = ""
        if Config.ADMIN_ROLE_ID:
            staff_ping = f"<@&{Config.ADMIN_ROLE_ID}>"
        await channel.send(f"{staff_ping} New ticket from {interaction.user.mention}")

        await interaction.followup.send(
            f"Ticket created! Please continue in {channel.mention}",
            ephemeral=True
        )

    @app_commands.command(name="close-ticket", description="Close the current ticket (Staff only)")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_messages=True)
    @app_commands.checks.cooldown(2, 15.0)
    async def close_ticket(self, interaction: discord.Interaction):
        # Check if user is staff (admin or booster)
        member = interaction.guild.get_member(interaction.user.id)
        is_staff = member.guild_permissions.administrator
        if Config.ADMIN_ROLE_ID:
            is_staff = is_staff or any(role.id == Config.ADMIN_ROLE_ID for role in member.roles)
        if Config.BOOSTER_ROLE_ID:
            is_staff = is_staff or any(role.id == Config.BOOSTER_ROLE_ID for role in member.roles)

        if not is_staff:
            await interaction.response.send_message(
                "Only staff members can close tickets.",
                ephemeral=True
            )
            return

        # Check if this is a ticket channel
        user_id = None
        for uid, channel_id in self.active_tickets.items():
            if channel_id == interaction.channel.id:
                user_id = uid
                break

        if user_id is None:
            await interaction.response.send_message(
                "This is not a ticket channel.",
                ephemeral=True
            )
            return

        await self.close_ticket_channel(interaction.channel, interaction.user)
        await interaction.response.send_message("Closing ticket...", ephemeral=True)

    async def close_ticket_channel(self, channel: discord.TextChannel, closed_by: discord.User):
        # Remove from active tickets
        for uid, channel_id in list(self.active_tickets.items()):
            if channel_id == channel.id:
                del self.active_tickets[uid]
                break

        # Save transcript before closing
        try:
            if hasattr(self.bot, 'audit_logger') and hasattr(self.bot.audit_logger, 'save_transcript'):
                utilities_cog = self.bot.get_cog('UtilitiesCog')
                if utilities_cog:
                    await utilities_cog.save_transcript(channel, closed_by)
        except Exception as e:
            logger.error("[Tickets] Error saving transcript: %s", e)

        # Send closing message
        embed = discord.Embed(
            title="Ticket Closed",
            description=f"This ticket was closed by {closed_by.mention}",
            color=discord.Color.red()
        )
        embed.add_field(name="Transcript", value="A transcript has been saved.", inline=False)
        embed.set_footer(text="This channel will be deleted in 5 seconds.")
        await channel.send(embed=embed)

        # Wait and delete
        await asyncio.sleep(5)

        try:
            await channel.delete(reason=f"Ticket closed by {closed_by}")
        except discord.Forbidden:
            pass


class TicketControlView(discord.ui.View):
    def __init__(self, cog):
        super().__init__(timeout=None)
        self.cog = cog

    @discord.ui.button(label="Close Ticket", style=discord.ButtonStyle.danger, emoji="🔒", custom_id="close_ticket_btn")
    async def close_ticket(self, interaction: discord.Interaction, button: discord.ui.Button):
        embed = discord.Embed(
            title="Close Ticket?",
            description="Are you sure you want to close this ticket?",
            color=discord.Color.orange()
        )
        view = ConfirmCloseView(self.cog, interaction.channel)
        await interaction.response.send_message(embed=embed, view=view, ephemeral=True)

    @discord.ui.button(label="Add User", style=discord.ButtonStyle.secondary, emoji="➕", custom_id="add_user_btn")
    async def add_user(self, interaction: discord.Interaction, button: discord.ui.Button):
        modal = AddUserModal(interaction.channel)
        await interaction.response.send_modal(modal)

    @discord.ui.button(label="Quick Replies", style=discord.ButtonStyle.primary, emoji="💬", custom_id="canned_responses_btn")
    async def canned_responses(self, interaction: discord.Interaction, button: discord.ui.Button):
        # Check if user is staff
        is_staff = False
        if Config.ADMIN_ROLE_ID or Config.BOOSTER_ROLE_ID:
            member = interaction.guild.get_member(interaction.user.id)
            if member:
                staff_roles = [Config.ADMIN_ROLE_ID, Config.BOOSTER_ROLE_ID]
                is_staff = any(role.id in staff_roles for role in member.roles)

        if not is_staff and not interaction.user.guild_permissions.administrator:
            await interaction.response.send_message("Only staff can use quick replies.", ephemeral=True)
            return

        view = CannedResponsesView(interaction.channel)
        await interaction.response.send_message("Select a quick reply:", view=view, ephemeral=True)


class CannedResponsesView(discord.ui.View):
    """View with canned response options."""

    RESPONSES = {
        "payment_info": {
            "label": "Payment Info",
            "emoji": "💰",
            "message": "**Payment Information**\n\n"
                       "Please trade gold to our designated character:\n"
                       "• **Character:** [Character Name]\n"
                       "• **Realm:** [Realm]\n"
                       "• **Faction:** [Faction]\n\n"
                       "Once you've sent the gold, please let us know and an admin will confirm your payment."
        },
        "eta": {
            "label": "ETA Info",
            "emoji": "⏱️",
            "message": "**Estimated Time**\n\n"
                       "Your boost will typically be completed within:\n"
                       "• **M+ Dungeons:** 30-60 minutes per run\n"
                       "• **Raid Clears:** 2-4 hours depending on difficulty\n"
                       "• **PvP Rating:** Varies based on current rating\n\n"
                       "Your booster will give you a more precise ETA once they start."
        },
        "requirements": {
            "label": "Requirements",
            "emoji": "📋",
            "message": "**Boost Requirements**\n\n"
                       "Please ensure:\n"
                       "• Your character meets the minimum item level\n"
                       "• You have completed any required attunements\n"
                       "• You're available at the scheduled time\n"
                       "• You have Discord notifications enabled\n\n"
                       "Let us know if you have any questions!"
        },
        "starting_soon": {
            "label": "Starting Soon",
            "emoji": "🚀",
            "message": "**Your boost is starting soon!**\n\n"
                       "Please:\n"
                       "• Log into your character\n"
                       "• Be ready to accept a group invite\n"
                       "• Stay in this ticket for communication\n\n"
                       "Your booster will contact you shortly!"
        },
        "completed": {
            "label": "Completed",
            "emoji": "✅",
            "message": "**Your boost has been completed!**\n\n"
                       "Thank you for using our services!\n\n"
                       "If you're satisfied, we'd appreciate:\n"
                       "• Leaving a review in our reviews channel\n"
                       "• Recommending us to friends\n\n"
                       "This ticket will be closed shortly. Feel free to create a new one if you need anything else!"
        },
        "need_info": {
            "label": "Need More Info",
            "emoji": "❓",
            "message": "**Additional Information Needed**\n\n"
                       "To proceed with your order, please provide:\n"
                       "• Your character name and realm\n"
                       "• Your preferred time for the boost\n"
                       "• Any specific requirements or preferences\n\n"
                       "Thank you!"
        }
    }

    def __init__(self, channel):
        super().__init__(timeout=60)
        self.channel = channel

        # Add buttons for each response
        for key, data in self.RESPONSES.items():
            button = discord.ui.Button(
                label=data["label"],
                emoji=data["emoji"],
                style=discord.ButtonStyle.secondary,
                custom_id=f"canned_{key}"
            )
            button.callback = self.make_callback(key)
            self.add_item(button)

    def make_callback(self, key: str):
        async def callback(interaction: discord.Interaction):
            response = self.RESPONSES[key]
            await self.channel.send(response["message"])
            await interaction.response.send_message(f"Sent: {response['label']}", ephemeral=True)
        return callback


class ConfirmCloseView(discord.ui.View):
    def __init__(self, cog, channel):
        super().__init__(timeout=60)
        self.cog = cog
        self.channel = channel

    @discord.ui.button(label="Yes, Close", style=discord.ButtonStyle.danger)
    async def confirm(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.cog.close_ticket_channel(self.channel, interaction.user)
        await interaction.response.send_message("Closing...", ephemeral=True)

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_message("Cancelled.", ephemeral=True)


class AddUserModal(discord.ui.Modal, title="Add User to Ticket"):
    def __init__(self, channel):
        super().__init__()
        self.channel = channel

    user_id = discord.ui.TextInput(
        label="User ID or @mention",
        placeholder="Enter user ID or @username",
        required=True
    )

    async def on_submit(self, interaction: discord.Interaction):
        try:
            user_input = self.user_id.value.strip()
            if user_input.startswith("<@") and user_input.endswith(">"):
                user_input = user_input[2:-1].replace("!", "")

            user_id = int(user_input)
            member = interaction.guild.get_member(user_id)

            if not member:
                await interaction.response.send_message(
                    "User not found in this server.",
                    ephemeral=True
                )
                return

            await self.channel.set_permissions(
                member,
                read_messages=True,
                send_messages=True,
                attach_files=True
            )

            await interaction.response.send_message(
                f"Added {member.mention} to this ticket.",
                ephemeral=False
            )

        except ValueError:
            await interaction.response.send_message(
                "Invalid user ID format.",
                ephemeral=True
            )


# Order Roll System
class PersistentRollView(discord.ui.View):
    """Lightweight persistent view registered on bot startup.

    Handles the roll button click for messages that survive bot restarts.
    Extracts order number from the embed title, fetches order data from API.
    """

    def __init__(self):
        super().__init__(timeout=None)

    async def on_error(self, interaction: discord.Interaction, error: Exception, item: discord.ui.Item):
        logger.error("[PersistentRollView] Error in interaction: %s", error, exc_info=True)
        try:
            if not interaction.response.is_done():
                await interaction.response.send_message("An error occurred. Please try again.", ephemeral=True)
        except Exception:
            pass

    @discord.ui.button(label="\U0001f3b2 Roll for Order", style=discord.ButtonStyle.success, custom_id="order_roll")
    async def roll_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        bot = interaction.client
        logger.info("[PersistentRollView] Roll button clicked by %s", interaction.user.display_name)

        if Config.BOOSTER_ROLE_ID:
            # Use interaction.user which has fresh role data from the interaction payload
            member = interaction.user
            member_roles = {role.id for role in member.roles} if hasattr(member, 'roles') and member.roles else set()
            allowed_roles = {Config.BOOSTER_ROLE_ID}
            if Config.ADMIN_ROLE_ID:
                allowed_roles.add(Config.ADMIN_ROLE_ID)
            if not member_roles & allowed_roles:
                await interaction.response.send_message("Only boosters can roll for orders.", ephemeral=True)
                return

        # Extract order number from embed title: "Order Available: WOW-XXXX"
        order_number = None
        if interaction.message and interaction.message.embeds:
            title = interaction.message.embeds[0].title or ""
            if ":" in title:
                order_number = title.split(":")[-1].strip()

        logger.info("[PersistentRollView] Order: %s, has embeds: %s", order_number, bool(interaction.message and interaction.message.embeds))

        if not order_number:
            await interaction.response.send_message("Could not identify order. Please contact an admin.", ephemeral=True)
            return

        # Use DirectRollModal — always works, no dependency on in-memory state
        logger.info("[PersistentRollView] Opening modal for %s / %s", order_number, interaction.user.display_name)
        try:
            modal = DirectRollModal(bot, order_number, interaction.message)
            await interaction.response.send_modal(modal)
            logger.info("[PersistentRollView] Modal sent successfully")
        except Exception as e:
            logger.error("[PersistentRollView] Failed to send modal: %s", e, exc_info=True)
            if not interaction.response.is_done():
                await interaction.response.send_message(f"Error opening roll dialog: {e}", ephemeral=True)


class DirectRollModal(discord.ui.Modal, title="Select Your Role"):
    """Fallback modal for when OrderRollView is not in memory (post-restart)."""

    def __init__(self, bot, order_number: str, message: discord.Message):
        super().__init__()
        self.bot = bot
        self.order_number = order_number
        self.message = message

    role = discord.ui.TextInput(
        label="Role (Tank/Healer/DPS)",
        placeholder="e.g. Tank, Resto Druid, Mage...",
        required=True,
        max_length=50
    )

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        api = APIClient(self.bot)
        result = await api.roll_on_order(
            self.order_number,
            str(interaction.user.id),
            metadata={"role": self.role.value}
        )
        if not result:
            await interaction.followup.send("Failed to register roll. Try again.", ephemeral=True)
            return
        if "error" in result:
            await interaction.followup.send(f"Roll failed: {result['error']}", ephemeral=True)
            return

        roll_value = result.get("your_roll", result.get("roll_value", "?"))
        await interaction.followup.send(
            f"\U0001f3b2 You rolled **{roll_value}** for order **{self.order_number}** as **{self.role.value}**!",
            ephemeral=True
        )
        # Post public roll announcement
        try:
            await self.message.channel.send(
                f"\U0001f3b2 **{interaction.user.display_name}** rolled **{roll_value}** for {self.order_number} ({self.role.value})\n"
                f"⏱️ Roll closes in 15 seconds..."
            )
        except Exception:
            pass

        # Schedule roll completion after 15 seconds
        # Check if there's already a pending timer for this order
        cog = self.bot.get_cog("TicketsCog")
        if cog and self.order_number not in getattr(cog, '_pending_roll_timers', set()):
            if not hasattr(cog, '_pending_roll_timers'):
                cog._pending_roll_timers = set()
            cog._pending_roll_timers.add(self.order_number)
            asyncio.create_task(self._finish_roll_after_delay(cog, interaction.guild))

    async def _finish_roll_after_delay(self, cog, guild: discord.Guild):
        """Wait 15 seconds then end the roll and process the winner."""
        await asyncio.sleep(15)
        try:
            api = APIClient(self.bot)
            result = await api.end_roll(self.order_number)

            if not result or not result.get("winner"):
                logger.warning("[DirectRollModal] No winner for %s", self.order_number)
                cog._pending_roll_timers.discard(self.order_number)
                return

            winner_data = result["winner"]
            winner_discord_id = winner_data.get("discord_id")
            winner_username = winner_data.get("username", "Unknown")
            winner_roll_value = winner_data.get("roll_value", 0)

            channel = guild.get_channel(Config.ORDER_CHANNEL_ID)
            if channel:
                embed = discord.Embed(
                    title=f"\U0001f3c6 Roll Complete: {self.order_number}",
                    description=f"**{winner_username}** won with a roll of **{winner_roll_value}**!",
                    color=discord.Color.green()
                )
                await channel.send(embed=embed)

            # Assign winner as booster
            await api.update_order(self.order_number, {
                "booster_discord_id": winner_discord_id,
                "status": "in_progress"
            })

            # Create order ticket for booster + customer
            order_data = await api.get_order(self.order_number)
            if order_data:
                booster = None
                if winner_discord_id:
                    try:
                        booster = await guild.fetch_member(int(winner_discord_id))
                    except Exception:
                        pass

                customer_discord_id = order_data.get("customer_discord_id")
                if booster and customer_discord_id:
                    ticket_channel = await cog.create_order_ticket(
                        guild, order_data, booster, int(customer_discord_id)
                    )
                    if ticket_channel:
                        await api.update_order(self.order_number, {
                            "discord_channel_id": str(ticket_channel.id)
                        })

                # DM the winner
                if booster:
                    try:
                        gold_paid = order_data.get("gold_paid", order_data.get("total_gold", 0))
                        booster_earnings = int(gold_paid * 0.65)
                        dm_embed = discord.Embed(
                            title=f"\U0001f389 You won order {self.order_number}!",
                            description=f"You rolled **{winner_roll_value}** and won! Get ready to start.",
                            color=discord.Color.green()
                        )
                        dm_embed.add_field(name="Service", value=order_data.get("service_name", "Unknown"), inline=True)
                        dm_embed.add_field(name="Your Earnings", value=f"{booster_earnings:,}g", inline=True)
                        await booster.send(embed=dm_embed)
                    except discord.Forbidden:
                        pass

            logger.info("[DirectRollModal] Roll completed for %s — winner: %s (%s)", self.order_number, winner_username, winner_roll_value)
        except Exception as e:
            logger.error("[DirectRollModal] Error finishing roll for %s: %s", self.order_number, e, exc_info=True)
        finally:
            cog._pending_roll_timers.discard(self.order_number)


class BoosterRollModal(discord.ui.Modal, title="Select Your Role"):
    def __init__(self, view):
        super().__init__()
        self.view = view

    role = discord.ui.TextInput(
        label="Role (Tank/Healer/DPS)",
        placeholder="e.g. Tank, Resto Druid, Mage...",
        required=True,
        max_length=50
    )

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        await self.view.handle_roll(interaction, self.role.value)


class OrderRollView(discord.ui.View):
    """View with Roll button for boosters to claim orders. Uses backend API for synchronized rolls."""

    def __init__(self, bot, order: dict, cog):
        super().__init__(timeout=None)  # Persistent view
        self.bot = bot
        self.order = order
        self.cog = cog
        self.api = APIClient(bot)
        self.rolls: list[dict] = []  # Stores roll data from API {discord_id, username, roll_value}
        self.rolled_discord_ids: set[str] = set()  # Track who has rolled locally for quick checks
        self.roll_started = False
        self.roll_task = None
        self.message = None
        self.roll_messages: list[discord.Message] = []  # Track roll announcement messages

    # Button clicks are handled by PersistentRollView (registered on startup).
    # That view delegates to this OrderRollView when it's in memory.

    async def handle_roll(self, interaction: discord.Interaction, role: str):
        """Handle the actual roll after role selection."""
        # Call backend API to register roll (generates random 1-100 value)
        # Passing role as metadata
        result = await self.api.roll_on_order(
            self.order["order_number"], 
            str(interaction.user.id),
            metadata={"role": role}
        )

        if not result:
            await interaction.followup.send(
                "Failed to register roll. Please try again.",
                ephemeral=True
            )
            return

        if "error" in result:
            await interaction.followup.send(
                result["error"],
                ephemeral=True
            )
            return

        # Get the roll value from API response
        roll_value = result.get("your_roll", 0)
        all_rolls = result.get("all_rolls", [])

        # Update local tracking
        self.rolled_discord_ids.add(str(interaction.user.id))
        self.rolls = all_rolls

        # Start 10 second timer on first roll
        if not self.roll_started:
            self.roll_started = True
            self.roll_task = asyncio.create_task(self.finish_roll(interaction.guild))

            # Send ephemeral confirmation
            await interaction.followup.send(f"You rolled {roll_value} as {role}!", ephemeral=True)
            
            # Send public announcement
            msg = await interaction.channel.send(
                f"🎲 **{interaction.user.display_name}** ({role}) rolled **{roll_value}**! Timer started - 10 seconds remaining!"
            )
            self.roll_messages.append(msg)
        else:
            # Send ephemeral confirmation
            await interaction.followup.send(f"You rolled {roll_value} as {role}!", ephemeral=True)
            
            # Send public announcement
            msg = await interaction.channel.send(
                f"🎲 **{interaction.user.display_name}** ({role}) rolled **{roll_value}**! ({len(self.rolls)} boosters in the roll)"
            )
            self.roll_messages.append(msg)

        # Update the embed to show who rolled
        await self.update_embed()

    async def update_embed(self):
        """Update the embed to show current rollers with their roll values."""
        if not self.message:
            return

        # Sort rolls by value descending to show leader at top
        sorted_rolls = sorted(self.rolls, key=lambda x: x.get("roll_value", 0), reverse=True)
        rollers_text = "\n".join([
            f"{'🥇' if i == 0 else '🎲'} {r.get('username', 'Unknown')}: **{r.get('roll_value', 0)}**"
            for i, r in enumerate(sorted_rolls)
        ]) or "No one yet"

        embed = discord.Embed(
            title=f"Order Available: {self.order['order_number']}",
            description="A new order is ready for boosters! Click the button to roll. **Highest roll wins!**",
            color=discord.Color.gold()
        )
        embed.add_field(name="Service", value=self.order["service_name"], inline=True)
        embed.add_field(name="Region", value=self.order["region"].upper(), inline=True)
        embed.add_field(name="Total", value=f"{self.order['total_gold']:,}g", inline=True)
        embed.add_field(name="Character", value=f"{self.order['character_name']}-{self.order['character_realm']}", inline=True)

        if self.roll_started:
            embed.add_field(name="🎲 Current Rolls", value=rollers_text, inline=False)
            embed.set_footer(text="⏱️ Roll ends in 10 seconds from first roll! Highest roll wins!")
        else:
            embed.set_footer(text="Click the button below to roll for this order!")

        try:
            await self.message.edit(embed=embed, view=self)
        except Exception:
            pass

    async def finish_roll(self, guild: discord.Guild):
        """Finish the roll after 10 seconds. Highest roll wins (determined by backend)."""
        await asyncio.sleep(10)

        # Disable the button
        for child in self.children:
            child.disabled = True

        # Call backend API to end roll and get winner
        result = await self.api.end_roll(self.order["order_number"])

        if not result:
            # Fallback: No winner
            try:
                embed = discord.Embed(
                    title=f"❌ Roll Failed: {self.order['order_number']}",
                    description="Failed to determine winner. Please contact an admin.",
                    color=discord.Color.red()
                )
                await self.message.edit(embed=embed, view=self)
            except Exception:
                pass
            return

        winner_data = result.get("winner")
        all_rolls = result.get("all_rolls", [])

        if not winner_data:
            # No one rolled
            try:
                embed = discord.Embed(
                    title=f"⏰ Roll Expired: {self.order['order_number']}",
                    description="No boosters rolled for this order.",
                    color=discord.Color.orange()
                )
                await self.message.edit(embed=embed, view=self)
            except Exception:
                pass
            return

        # Get winner Discord member
        winner_discord_id = winner_data.get("discord_id")
        winner_roll_value = winner_data.get("roll_value", 0)
        winner_username = winner_data.get("username", "Unknown")

        try:
            winner = await guild.fetch_member(int(winner_discord_id))
        except Exception:
            winner = None

        # Create ticket channel if we have the winner member
        ticket_channel = None
        if winner:
            ticket_channel = await self.cog.create_order_ticket(
                guild,
                self.order,
                winner,
                int(self.order["customer_discord_id"])
            )

            # Update order with ticket channel ID
            if ticket_channel:
                await self.api.update_order(self.order["order_number"], {
                    "discord_channel_id": str(ticket_channel.id)
                })

        # For multi-booster orders, post the initial group assembly embed
        required_boosters = self.order.get("required_boosters", 1)
        if required_boosters > 1 and ticket_channel and winner:
            recruitment_cog = self.bot.get_cog("RecruitmentCog")
            if recruitment_cog:
                await recruitment_cog.update_group_embed(
                    self.order["order_number"], ticket_channel
                )
                await ticket_channel.send(
                    f"{winner.mention} You are the lead booster for this group order. "
                    f"This order requires **{required_boosters}** boosters. "
                    f"Use `/invite @user1 @user2` to invite boosters to fill the remaining slots."
                )

        # Update embed with winner - show all rolls sorted by value
        embed = discord.Embed(
            title=f"🎉 Order Assigned: {self.order['order_number']}",
            description=f"**{winner_username}** won with a roll of **{winner_roll_value}**!",
            color=discord.Color.green()
        )
        embed.add_field(name="Service", value=self.order["service_name"], inline=True)
        embed.add_field(name="Region", value=self.order["region"].upper(), inline=True)
        embed.add_field(name="Winner", value=f"{winner.mention if winner else winner_username} (🎲 {winner_roll_value})", inline=True)

        # Show all rollers with their values
        sorted_rolls = sorted(all_rolls, key=lambda x: x.get("roll_value", 0), reverse=True)
        rollers_text = "\n".join([
            f"{'🏆' if r.get('discord_id') == winner_discord_id else '🎲'} {r.get('username', 'Unknown')}: **{r.get('roll_value', 0)}**"
            for r in sorted_rolls
        ])
        embed.add_field(name="All Rolls", value=rollers_text or "No rolls", inline=False)

        if ticket_channel:
            embed.add_field(name="Ticket", value=ticket_channel.mention, inline=False)

        try:
            await self.message.edit(embed=embed, view=self)
        except Exception:
            pass

        # Notify winner via DM
        try:
            # Calculate booster earnings (65% of gold paid)
            gold_paid = self.order.get("gold_paid", self.order.get("total_gold", 0))
            booster_earnings = int(gold_paid * 0.65)

            winner_embed = discord.Embed(
                title="🎉 You won the roll!",
                description=f"You have been assigned to order **{self.order['order_number']}**",
                color=discord.Color.green()
            )
            winner_embed.add_field(name="Service", value=self.order["service_name"], inline=True)
            winner_embed.add_field(name="Your Earnings", value=f"{booster_earnings:,}g", inline=True)
            winner_embed.add_field(name="Character", value=f"{self.order['character_name']}-{self.order['character_realm']}", inline=False)
            if required_boosters > 1:
                winner_embed.add_field(
                    name="Group Order",
                    value=(
                        f"This order requires **{required_boosters}** boosters. "
                        f"You are the lead. Use `/invite` in the ticket channel to recruit your team."
                    ),
                    inline=False,
                )
            if ticket_channel:
                winner_embed.add_field(name="Ticket", value=f"Go to {ticket_channel.mention}", inline=False)
            await winner.send(embed=winner_embed)
        except discord.Forbidden:
            logger.warning("[OrderRoll] Cannot DM winner %s - DMs disabled", winner.id)
        except discord.HTTPException as e:
            logger.error("[OrderRoll] Failed to DM winner: %s", e)

        # Notify customer via DM
        try:
            customer = await self.bot.fetch_user(int(self.order["customer_discord_id"]))
            if customer:
                customer_embed = discord.Embed(
                    title="Booster Assigned!",
                    description=f"**{winner.display_name}** has been assigned to your order **{self.order['order_number']}**",
                    color=discord.Color.green()
                )
                customer_embed.add_field(
                    name="Track Your Order",
                    value=f"[View on website]({Config.FRONTEND_URL}/lookup?order={self.order['order_number']})",
                    inline=False,
                )
                if ticket_channel:
                    customer_embed.add_field(name="Ticket", value=f"Go to {ticket_channel.mention}", inline=False)
                await customer.send(embed=customer_embed)
        except discord.Forbidden:
            logger.warning("[OrderRoll] Cannot DM customer %s - DMs disabled", self.order.get("customer_discord_id"))
        except discord.HTTPException as e:
            logger.warning("[OrderRoll] Failed to DM customer: %s", e)

        # Clean up: Delete all roll-related messages after 20 seconds to keep channel clean
        await asyncio.sleep(20)
        deleted_count = 0

        # Delete the main roll form message
        try:
            if self.message:
                await self.message.delete()
                deleted_count += 1
        except (discord.NotFound, discord.Forbidden):
            pass
        except discord.HTTPException as e:
            logger.warning("[OrderRoll] Error deleting main message: %s", e)

        # Delete all "X rolled!" announcement messages
        for msg in self.roll_messages:
            try:
                await msg.delete()
                deleted_count += 1
            except (discord.NotFound, discord.Forbidden):
                pass
            except discord.HTTPException as e:
                logger.warning("[OrderRoll] Error deleting roll message: %s", e)

        logger.info("[OrderRoll] Cleaned up %s messages for order %s", deleted_count, self.order["order_number"])


# Booster commands (without claim)
class BoosterCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.api = APIClient(bot)
        self.posted_orders: set[str] = set()  # Track orders already posted for roll
        self.processed_cancellations: set[str] = set()  # Track processed cancellation cleanups
        self.check_orders_task.start()
        self.check_cancellations_task.start()

    def cog_unload(self):
        self.check_orders_task.cancel()
        self.check_cancellations_task.cancel()

    @tasks.loop(seconds=15)
    async def check_orders_task(self):
        """Background task to check for confirmed orders and post them for roll or start pre-assigned orders."""
        try:
            # Get all confirmed orders
            orders = await self.api.list_orders(status="confirmed")
            logger.info("[OrderCheck] Found %s confirmed orders", len(orders))

            for order in orders:
                guild = self.bot.get_guild(Config.GUILD_ID)
                if not guild:
                    logger.warning("[OrderCheck] Guild not found! GUILD_ID: %s", Config.GUILD_ID)
                    continue

                # Check if booster is pre-assigned
                if order.get("booster_id"):
                    # Skip if already processed
                    if order["order_number"] in self.posted_orders:
                        continue

                    logger.info("[OrderCheck] Order %s has pre-assigned booster - starting order...", order["order_number"])

                    # Delete payment ticket if exists
                    if order.get("discord_channel_id"):
                        try:
                            payment_channel = guild.get_channel(int(order["discord_channel_id"]))
                            if payment_channel and Config.WFPAYMENT_CATEGORY_ID and payment_channel.category_id == Config.WFPAYMENT_CATEGORY_ID:
                                confirm_embed = discord.Embed(
                                    title="✅ Payment Confirmed!",
                                    description=f"Payment for order **{order['order_number']}** has been confirmed!\n\nYour booster has been notified and will start shortly.",
                                    color=discord.Color.green()
                                )
                                await payment_channel.send(embed=confirm_embed)
                                await asyncio.sleep(5)
                                await payment_channel.delete(reason=f"Payment confirmed for {order['order_number']}")
                                await self.api.update_order(order["order_number"], {"discord_channel_id": None})
                        except Exception as e:
                            logger.error("[OrderCheck] Error deleting payment ticket: %s", e)

                    # Get booster member
                    booster = None
                    if order.get("booster_discord_id"):
                        try:
                            booster = guild.get_member(int(order["booster_discord_id"]))
                            if not booster:
                                booster = await guild.fetch_member(int(order["booster_discord_id"]))
                        except discord.HTTPException:
                            pass

                    if booster:
                        # Create ticket for pre-assigned booster
                        ticket_channel = await self.create_order_ticket(
                            guild, order, booster, int(order["customer_discord_id"])
                        )

                        # Update order to in_progress and set ticket channel
                        update_data = {"status": "in_progress"}
                        if ticket_channel:
                            update_data["discord_channel_id"] = str(ticket_channel.id)
                        await self.api.update_order(order["order_number"], update_data)

                        # Notify booster via DM
                        try:
                            gold_paid = order.get("gold_paid", order.get("total_gold", 0))
                            booster_earnings = int(gold_paid * 0.65)

                            booster_embed = discord.Embed(
                                title="🎯 Order Ready to Start!",
                                description=f"Order **{order['order_number']}** payment is confirmed and ready!",
                                color=discord.Color.green()
                            )
                            booster_embed.add_field(name="Service", value=order["service_name"], inline=True)
                            booster_embed.add_field(name="Your Earnings", value=f"{booster_earnings:,}g", inline=True)
                            booster_embed.add_field(name="Character", value=f"{order['character_name']}-{order['character_realm']}", inline=False)
                            booster_embed.add_field(
                                name="Dashboard",
                                value=f"[View on website]({Config.FRONTEND_URL}/booster/assigned)",
                                inline=False,
                            )
                            if ticket_channel:
                                booster_embed.add_field(name="Ticket", value=f"Go to {ticket_channel.mention}", inline=False)
                            await booster.send(embed=booster_embed)
                        except discord.Forbidden:
                            logger.warning("[OrderCheck] Cannot DM booster for %s - DMs disabled", order["order_number"])
                        except discord.HTTPException as e:
                            logger.error("[OrderCheck] Failed to DM booster for %s: %s", order["order_number"], e)

                        # Notify customer
                        try:
                            customer = await self.bot.fetch_user(int(order["customer_discord_id"]))
                            if customer:
                                customer_embed = discord.Embed(
                                    title="🚀 Your Boost is Starting!",
                                    description=f"Your order **{order['order_number']}** is now in progress!",
                                    color=discord.Color.green()
                                )
                                customer_embed.add_field(name="Service", value=order["service_name"], inline=True)
                                customer_embed.add_field(name="Booster", value=booster.display_name, inline=True)
                                customer_embed.add_field(
                                    name="Track Your Order",
                                    value=f"[View on website]({Config.FRONTEND_URL}/lookup?order={order['order_number']})",
                                    inline=False,
                                )
                                if ticket_channel:
                                    customer_embed.add_field(name="Ticket", value=f"Check {ticket_channel.mention} to communicate with your booster.", inline=False)
                                await customer.send(embed=customer_embed)
                        except discord.Forbidden:
                            logger.warning("[OrderCheck] Cannot DM customer for %s - DMs disabled", order["order_number"])
                        except discord.HTTPException as e:
                            logger.warning("[OrderCheck] Failed to DM customer for %s: %s", order["order_number"], e)

                        logger.info("[OrderCheck] Started pre-assigned order %s with booster %s", order["order_number"], booster.display_name)
                    else:
                        logger.warning("[OrderCheck] Could not find booster for pre-assigned order %s", order["order_number"])

                    self.posted_orders.add(order["order_number"])
                    continue

                # No booster assigned - post for roll
                if order["order_number"] in self.posted_orders:
                    logger.debug("[OrderCheck] Skipping %s - already posted", order["order_number"])
                    continue

                logger.info("[OrderCheck] Posting order %s for roll...", order["order_number"])
                logger.debug("[OrderCheck] Guild found: %s, Channel ID: %s", guild.name, Config.ORDER_CHANNEL_ID)

                # Delete payment ticket if exists (payment is now confirmed)
                if order.get("discord_channel_id"):
                    try:
                        payment_channel = guild.get_channel(int(order["discord_channel_id"]))
                        if payment_channel:
                            # Check if it's a payment ticket (in WFPayment category)
                            if Config.WFPAYMENT_CATEGORY_ID and payment_channel.category_id == Config.WFPAYMENT_CATEGORY_ID:
                                # Send confirmation message before deleting
                                confirm_embed = discord.Embed(
                                    title="✅ Payment Confirmed!",
                                    description=f"Payment for order **{order['order_number']}** has been confirmed!\n\nYour order is now being posted for boosters. A new ticket will be created when a booster is assigned.",
                                    color=discord.Color.green()
                                )
                                await payment_channel.send(embed=confirm_embed)
                                await asyncio.sleep(5)
                                await payment_channel.delete(reason=f"Payment confirmed for {order['order_number']}")
                                logger.info("[OrderCheck] Deleted payment ticket for %s", order["order_number"])

                                # Clear the channel ID so the new ticket can be set
                                await self.api.update_order(order["order_number"], {"discord_channel_id": None})
                    except Exception as e:
                        logger.error("[OrderCheck] Error deleting payment ticket: %s", e)

                await self.post_order_for_roll(guild, order)
                self.posted_orders.add(order["order_number"])
                logger.info("[OrderCheck] Successfully posted order %s for roll", order["order_number"])
        except Exception as e:
            logger.error("[OrderCheck] Error: %s", e, exc_info=True)

    @check_orders_task.before_loop
    async def before_check_orders(self):
        await self.bot.wait_until_ready()

    @tasks.loop(seconds=20)
    async def check_cancellations_task(self):
        """Background task to check for cancelled orders and clean up tickets."""
        try:
            # Get all cancelled orders
            orders = await self.api.list_orders(status="cancelled")
            logger.info("[CancellationCheck] Found %s cancelled orders", len(orders))

            for order in orders:
                order_number = order["order_number"]
                order_id = order.get("id")

                # Skip if DM was already sent (persisted in database)
                if order.get("cancellation_dm_sent"):
                    continue

                # Skip if already processed in this session (local cache)
                if order_number in self.processed_cancellations:
                    continue

                logger.info("[CancellationCheck] Processing cancellation for %s", order_number)

                guild = self.bot.get_guild(Config.GUILD_ID)
                if not guild:
                    continue

                # Mark as processed immediately to prevent double processing in this session
                self.processed_cancellations.add(order_number)

                # Process ticket channel cleanup if exists
                if order.get("discord_channel_id"):
                    try:
                        ticket_channel = guild.get_channel(int(order["discord_channel_id"]))
                        if ticket_channel:
                            # Get cancellation reason from notes
                            reason = None
                            if order.get("notes") and order["notes"].startswith("Cancelled:"):
                                reason = order["notes"].replace("Cancelled:", "").strip()

                            # Send cancellation message to the ticket
                            cancel_embed = discord.Embed(
                                title="Order Cancelled",
                                description=f"Order **{order_number}** has been cancelled.\n\nThis ticket will be deleted in 60 seconds.",
                                color=discord.Color.red()
                            )
                            if reason:
                                cancel_embed.add_field(name="Reason", value=reason, inline=False)
                            await ticket_channel.send(embed=cancel_embed)

                            # Schedule channel deletion after 60 seconds
                            await asyncio.sleep(60)
                            try:
                                await ticket_channel.delete(reason=f"Order {order_number} cancelled")
                                logger.info("[CancellationCheck] Deleted ticket channel for %s", order_number)
                            except (discord.NotFound, discord.Forbidden):
                                pass
                    except Exception as e:
                        logger.error("[CancellationCheck] Error processing channel for %s: %s", order_number, e)

                # Notify customer via DM
                try:
                    customer = await self.bot.fetch_user(int(order["customer_discord_id"]))
                    if customer:
                        reason = None
                        if order.get("notes") and order["notes"].startswith("Cancelled:"):
                            reason = order["notes"].replace("Cancelled:", "").strip()

                        customer_embed = discord.Embed(
                            title="Order Cancelled",
                            description=f"Your order **{order_number}** has been cancelled.",
                            color=discord.Color.red()
                        )
                        customer_embed.add_field(name="Service", value=order["service_name"], inline=True)
                        if reason:
                            customer_embed.add_field(name="Reason", value=reason, inline=False)
                        customer_embed.add_field(
                            name="Browse Services",
                            value=f"[Order again]({Config.FRONTEND_URL}/services)",
                            inline=False,
                        )
                        customer_embed.set_footer(text="If you have any questions, please contact support.")
                        await customer.send(embed=customer_embed)
                        logger.info("[CancellationCheck] Notified customer for %s", order_number)
                except discord.Forbidden:
                    logger.warning("[CancellationCheck] Cannot DM customer for %s - DMs disabled", order_number)
                except discord.HTTPException as e:
                    logger.error("[CancellationCheck] Error notifying customer for %s: %s", order_number, e)

                # Notify booster via DM (if one was assigned)
                if order.get("booster_discord_id"):
                    try:
                        booster = await self.bot.fetch_user(int(order["booster_discord_id"]))
                        if booster:
                            reason = None
                            if order.get("notes") and order["notes"].startswith("Cancelled:"):
                                reason = order["notes"].replace("Cancelled:", "").strip()

                            booster_embed = discord.Embed(
                                title="Order Cancelled",
                                description=f"Order **{order_number}** that you were assigned to has been cancelled.",
                                color=discord.Color.red()
                            )
                            booster_embed.add_field(name="Service", value=order["service_name"], inline=True)
                            if reason:
                                booster_embed.add_field(name="Reason", value=reason, inline=False)
                            await booster.send(embed=booster_embed)
                            logger.info("[CancellationCheck] Notified booster for %s", order_number)
                    except discord.Forbidden:
                        logger.warning("[CancellationCheck] Cannot DM booster for %s - DMs disabled", order_number)
                    except discord.HTTPException as e:
                        logger.error("[CancellationCheck] Error notifying booster for %s: %s", order_number, e)

                # Mark in database that cancellation DM has been sent (persists across restarts)
                if order_id:
                    await self.api.mark_cancellation_dm_sent(order_id)
                    logger.info("[CancellationCheck] Marked cancellation DM as sent for %s", order_number)

        except Exception as e:
            logger.error("[CancellationCheck] Error: %s", e, exc_info=True)

    @check_cancellations_task.before_loop
    async def before_check_cancellations(self):
        await self.bot.wait_until_ready()

    async def cog_app_command_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError):
        if isinstance(error, app_commands.CommandOnCooldown):
            await interaction.response.send_message(
                f"Please wait {error.retry_after:.0f}s before using this command again.",
                ephemeral=True
            )
        else:
            raise error

    booster_group = app_commands.Group(
        name="booster",
        description="Booster commands",
        default_permissions=discord.Permissions(manage_messages=True),
        guild_only=True
    )

    async def create_order_ticket(
        self,
        guild: discord.Guild,
        order: dict,
        booster: discord.Member,
        customer_id: int
    ) -> discord.TextChannel | None:
        """Create a ticket channel for an order with booster assigned."""
        if not Config.TICKET_CATEGORY_ID:
            return None

        category = guild.get_channel(Config.TICKET_CATEGORY_ID)
        if not category:
            return None

        customer = guild.get_member(customer_id)

        overwrites = {
            guild.default_role: discord.PermissionOverwrite(read_messages=False),
            guild.me: discord.PermissionOverwrite(
                read_messages=True,
                send_messages=True,
                manage_channels=True
            ),
            booster: discord.PermissionOverwrite(
                read_messages=True,
                send_messages=True,
                attach_files=True
            )
        }

        if customer:
            overwrites[customer] = discord.PermissionOverwrite(
                read_messages=True,
                send_messages=True,
                attach_files=True
            )

        if Config.ADMIN_ROLE_ID:
            admin_role = guild.get_role(Config.ADMIN_ROLE_ID)
            if admin_role:
                overwrites[admin_role] = discord.PermissionOverwrite(
                    read_messages=True,
                    send_messages=True,
                    manage_channels=True
                )

        channel_name = f"order-{order['order_number'].lower()}"

        try:
            channel = await guild.create_text_channel(
                name=channel_name,
                category=category,
                overwrites=overwrites,
                reason=f"Order ticket for {order['order_number']} - Booster: {booster.display_name}"
            )

            customer_mention = customer.mention if customer else f"Customer (ID: {customer_id})"
            required = order.get("required_boosters", 1)
            is_multi = required > 1

            embed = discord.Embed(
                title=f"Order {order['order_number']}",
                description=(
                    f"Booster {booster.mention} has been assigned as **Lead** for this order."
                    if is_multi
                    else f"Booster {booster.mention} has been assigned to this order."
                ),
                color=discord.Color.green()
            )
            embed.add_field(name="Customer", value=customer_mention, inline=True)
            embed.add_field(name="Booster", value=booster.mention, inline=True)
            embed.add_field(name="Service", value=order["service_name"], inline=True)
            embed.add_field(name="Character", value=f"{order['character_name']}-{order['character_realm']}", inline=True)
            embed.add_field(name="Region", value=order["region"].upper(), inline=True)
            embed.add_field(name="Total", value=f"{order['total_gold']:,}g", inline=True)

            if is_multi:
                embed.add_field(
                    name="Group Size",
                    value=f"**1/{required}** boosters in party",
                    inline=False,
                )
                embed.add_field(
                    name="Next Steps",
                    value=(
                        f"Use `/invite @booster1 @booster2` to invite {required - 1} more booster(s).\n"
                        "Use `/invite` (no mentions) to see available boosters.\n"
                        "Use `/start` when the group is ready."
                    ),
                    inline=False,
                )

            await channel.send(embed=embed)
            await channel.send(f"{booster.mention} {customer_mention} - Your order ticket is ready!")

            # Post group composition embed for multi-booster orders
            if is_multi:
                recruitment_cog = self.bot.get_cog("RecruitmentCog")
                if recruitment_cog:
                    await recruitment_cog.update_group_embed(order["order_number"], channel)

            return channel
        except discord.Forbidden:
            return None

    async def post_order_for_roll(self, guild: discord.Guild, order: dict):
        """Post an order in the orders channel for boosters to roll."""
        if not Config.ORDER_CHANNEL_ID:
            return None

        channel = guild.get_channel(Config.ORDER_CHANNEL_ID)
        if not channel:
            return None

        # Start the roll in the backend (changes status to ROLLING)
        roll_result = await self.api.start_roll(order['order_number'], duration_minutes=60)
        if not roll_result:
            logger.warning("[OrderRoll] Failed to start roll for %s", order["order_number"])
            return None

        # Calculate booster earnings (65% of gold paid)
        gold_paid = order.get("gold_paid", order.get("total_gold", 0))
        booster_earnings = int(gold_paid * 0.65)

        embed = discord.Embed(
            title=f"Order Available: {order['order_number']}",
            description="A new order is ready for boosters! Click the button to roll.",
            color=discord.Color.gold()
        )
        embed.add_field(name="Service", value=order["service_name"], inline=True)
        embed.add_field(name="Region", value=order["region"].upper(), inline=True)
        embed.add_field(name="Your Earnings", value=f"{booster_earnings:,}g", inline=True)
        embed.add_field(name="Character", value=f"{order['character_name']}-{order['character_realm']}", inline=True)
        embed.set_footer(text="Click the button below to roll for this order!")

        # Ping booster role
        booster_ping = ""
        if Config.BOOSTER_ROLE_ID:
            booster_ping = f"<@&{Config.BOOSTER_ROLE_ID}>"

        roll_view = OrderRollView(self.bot, order, self)
        persistent_view = PersistentRollView()
        message = await channel.send(booster_ping, embed=embed, view=persistent_view)
        roll_view.message = message
        # Track so PersistentRollView can delegate to it
        cog = self.bot.get_cog("TicketsCog")
        if cog:
            cog._active_roll_views[order['order_number']] = roll_view

        return message

    @booster_group.command(name="available", description="Toggle your availability status")
    @is_booster_or_admin()
    @app_commands.checks.cooldown(2, 15.0)
    async def toggle_available(self, interaction: discord.Interaction):
        """Toggle booster availability for orders."""
        await interaction.response.defer(ephemeral=True)

        result = await self.api.toggle_booster_availability(str(interaction.user.id))

        # Record manual override so auto-presence doesn't immediately undo this
        presence_cog = self.bot.get_cog("PresenceCog")
        if presence_cog:
            presence_cog.record_manual_toggle(str(interaction.user.id))

        if not result:
            await interaction.followup.send(
                "❌ Could not toggle availability. Make sure you have the booster role in the system.",
                ephemeral=True
            )
            return

        is_available = result["is_available"]

        if is_available:
            embed = discord.Embed(
                title="🟢 You are now AVAILABLE",
                description=(
                    "**Your status:** Available for orders\n\n"
                    "✓ You will appear in the admin's assign booster list\n"
                    "✓ You will receive order recommendations\n"
                    "✓ You can roll for orders in the orders channel"
                ),
                color=discord.Color.green()
            )
            embed.add_field(
                name="💡 What's Next?",
                value="Watch the orders channel and click **Roll** to claim orders!",
                inline=False
            )
        else:
            embed = discord.Embed(
                title="🔴 You are now UNAVAILABLE",
                description=(
                    "**Your status:** Unavailable for orders\n\n"
                    "✗ You will NOT appear in the admin's assign booster list\n"
                    "✗ You will NOT receive order recommendations\n"
                    "✗ You can still roll for orders manually"
                ),
                color=discord.Color.red()
            )
            embed.add_field(
                name="💡 To Go Available Again",
                value="Use `/booster available` again to toggle back on.",
                inline=False
            )

        embed.set_footer(text=f"Status changed for {interaction.user.display_name}")

        await interaction.followup.send(embed=embed, ephemeral=True)

    @booster_group.command(name="my-orders", description="View your assigned orders")
    @app_commands.checks.cooldown(2, 15.0)
    @is_booster_or_admin()
    async def my_assigned_orders(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)

        orders = await self.api.list_orders()
        # Filter orders assigned to this booster
        user_id = str(interaction.user.id)
        my_orders = [o for o in orders if o.get("booster_discord_id") == user_id and o["status"] in ["in_progress", "completed"]]

        if not my_orders:
            await interaction.followup.send("You have no assigned orders.", ephemeral=True)
            return

        embed = discord.Embed(
            title="Your Assigned Orders",
            color=discord.Color.blue()
        )

        status_emoji = {
            "in_progress": "🔄",
            "completed": "✨"
        }

        for order in my_orders[:10]:
            emoji = status_emoji.get(order["status"], "❓")
            embed.add_field(
                name=f"{emoji} {order['order_number']}",
                value=(
                    f"**{order['service_name']}**\n"
                    f"{order['character_name']}-{order['character_realm']}\n"
                    f"Status: {order['status'].replace('_', ' ').title()}"
                ),
                inline=True
            )

        await interaction.followup.send(embed=embed, ephemeral=True)

    @booster_group.command(name="track", description="Update the tracking step for your order")
    @app_commands.checks.cooldown(2, 15.0)
    @is_booster_or_admin()
    @app_commands.describe(
        order_number="Order number",
        step="Current boost step"
    )
    @app_commands.choices(step=[
        app_commands.Choice(name="⏳ Waiting to Start", value="waiting"),
        app_commands.Choice(name="⚙️ Preparing", value="preparing"),
        app_commands.Choice(name="🎮 In Progress", value="in_progress"),
        app_commands.Choice(name="🏁 Final Stage", value="final_stage"),
        app_commands.Choice(name="✨ Wrapping Up", value="wrapping_up"),
    ])
    async def update_track(
        self,
        interaction: discord.Interaction,
        order_number: str,
        step: app_commands.Choice[str]
    ):
        """Update the tracking step for an order."""
        await interaction.response.defer(ephemeral=True)

        order_number = validate_order_number(order_number)
        if not order_number:
            await interaction.followup.send("Invalid order number format. Expected e.g. WOW-0001.", ephemeral=True)
            return

        order = await self.api.get_order(order_number)
        if not order:
            await interaction.followup.send("Order not found.", ephemeral=True)
            return

        # Verify booster is assigned to this order
        if order.get("booster_discord_id") != str(interaction.user.id):
            # Allow admins to update any order
            member = interaction.guild.get_member(interaction.user.id)
            is_admin = member.guild_permissions.administrator or (Config.ADMIN_ROLE_ID and any(role.id == Config.ADMIN_ROLE_ID for role in member.roles))
            if not is_admin:
                await interaction.followup.send("You are not assigned to this order.", ephemeral=True)
                return

        if order["status"] != "in_progress":
            await interaction.followup.send("This order is not in progress.", ephemeral=True)
            return

        # Update tracking via API
        try:
            async with self.bot.api_client.session.patch(
                f"/bot/orders/{order_number}/tracking",
                json={"step": step.value},
            ) as resp:
                if resp.status != 200:
                    error_text = await resp.text()
                    logger.error("Tracking update failed: %s", error_text)
                    await interaction.followup.send("Failed to update tracking.", ephemeral=True)
                    return
        except Exception as e:
            logger.error("Error updating tracking: %s", e)
            await interaction.followup.send("Failed to update tracking.", ephemeral=True)
            return

        # Get step info for display
        step_names = {
            "waiting": "⏳ Waiting to Start",
            "preparing": "⚙️ Preparing",
            "in_progress": "🎮 In Progress",
            "final_stage": "🏁 Final Stage",
            "wrapping_up": "✨ Wrapping Up",
            "completed": "🏆 Completed"
        }

        step_display = step_names.get(step.value, step.value)

        # Send update to ticket channel
        if order.get("discord_channel_id"):
            try:
                ticket_channel = interaction.guild.get_channel(int(order["discord_channel_id"]))
                if ticket_channel:
                    track_embed = discord.Embed(
                        title="📍 Tracking Update",
                        description=f"Order status has been updated!",
                        color=discord.Color.blue()
                    )
                    track_embed.add_field(name="Order", value=order_number, inline=True)
                    track_embed.add_field(name="Current Step", value=step_display, inline=True)
                    track_embed.set_footer(text=f"Updated by {interaction.user.display_name}")
                    await ticket_channel.send(embed=track_embed)
            except Exception as e:
                logger.error("Error sending to ticket channel: %s", e)

        await interaction.followup.send(
            f"✅ Tracking updated for order **{order_number}**\n"
            f"Current step: **{step_display}**",
            ephemeral=True
        )

    @booster_group.command(name="progress", description="Post a progress update for your current order")
    @app_commands.checks.cooldown(2, 15.0)
    @is_booster_or_admin()
    @app_commands.describe(
        order_number="Order number",
        message="Progress update message",
        percent="Progress percentage (0-100)"
    )
    async def post_progress(
        self,
        interaction: discord.Interaction,
        order_number: str,
        message: str,
        percent: int = None
    ):
        """Post a progress update for an order."""
        await interaction.response.defer(ephemeral=True)

        order_number = validate_order_number(order_number)
        if not order_number:
            await interaction.followup.send("Invalid order number format. Expected e.g. WOW-0001.", ephemeral=True)
            return

        order = await self.api.get_order(order_number)
        if not order:
            await interaction.followup.send("Order not found.", ephemeral=True)
            return

        # Verify booster is assigned to this order
        if order.get("booster_discord_id") != str(interaction.user.id):
            await interaction.followup.send("You are not assigned to this order.", ephemeral=True)
            return

        if order["status"] != "in_progress":
            await interaction.followup.send("This order is not in progress.", ephemeral=True)
            return

        # Validate percent
        if percent is not None and (percent < 0 or percent > 100):
            await interaction.followup.send("Progress percentage must be between 0 and 100.", ephemeral=True)
            return

        # Post progress via API
        try:
            async with self.bot.api_client.session.post(
                f"/bot/orders/{order_number}/progress",
                json={
                    "booster_discord_id": str(interaction.user.id),
                    "message": message,
                    "progress_percent": percent
                },
            ) as resp:
                if resp.status != 200:
                    await interaction.followup.send("Failed to post progress update.", ephemeral=True)
                    return
        except Exception as e:
            logger.error("Error posting progress: %s", e)
            await interaction.followup.send("Failed to post progress update.", ephemeral=True)
            return

        # Send progress update to ticket channel
        if order.get("discord_channel_id"):
            try:
                ticket_channel = interaction.guild.get_channel(int(order["discord_channel_id"]))
                if ticket_channel:
                    progress_embed = discord.Embed(
                        title="📊 Progress Update",
                        description=message,
                        color=discord.Color.blue()
                    )
                    progress_embed.add_field(name="Order", value=order_number, inline=True)
                    if percent is not None:
                        progress_bar = "█" * (percent // 10) + "░" * (10 - percent // 10)
                        progress_embed.add_field(name="Progress", value=f"{progress_bar} {percent}%", inline=True)
                    progress_embed.set_footer(text=f"Posted by {interaction.user.display_name}")
                    await ticket_channel.send(embed=progress_embed)
            except Exception as e:
                logger.error("Error sending to ticket channel: %s", e)

        # Notify customer via DM
        try:
            customer = await self.bot.fetch_user(int(order["customer_discord_id"]))
            if customer:
                dm_embed = discord.Embed(
                    title="📊 Order Progress Update",
                    description=f"Your order **{order_number}** has a new update!",
                    color=discord.Color.blue()
                )
                dm_embed.add_field(name="Update", value=message, inline=False)
                if percent is not None:
                    progress_bar = "█" * (percent // 10) + "░" * (10 - percent // 10)
                    dm_embed.add_field(name="Progress", value=f"{progress_bar} {percent}%", inline=True)
                dm_embed.set_footer(text=f"From booster: {interaction.user.display_name}")
                await customer.send(embed=dm_embed)
        except discord.Forbidden:
            logger.warning("[Progress] Cannot DM customer for %s - DMs disabled", order_number)
        except discord.HTTPException as e:
            logger.warning("[Progress] Failed to DM customer for %s: %s", order_number, e)

        await interaction.followup.send(f"Progress update posted for order {order_number}!", ephemeral=True)

    @booster_group.command(name="earnings", description="View your earnings statistics")
    @app_commands.checks.cooldown(2, 15.0)
    @is_booster_or_admin()
    async def view_earnings(self, interaction: discord.Interaction):
        """View booster earnings and statistics."""
        await interaction.response.defer(ephemeral=True)

        # Check if user is a booster
        if Config.BOOSTER_ROLE_ID:
            member = interaction.guild.get_member(interaction.user.id)
            if not any(role.id == Config.BOOSTER_ROLE_ID for role in member.roles):
                await interaction.followup.send("You are not a booster.", ephemeral=True)
                return

        orders = await self.api.list_orders(limit=500)
        user_id = str(interaction.user.id)

        # Filter orders for this booster
        my_orders = [o for o in orders if o.get("booster_discord_id") == user_id]
        completed_orders = [o for o in my_orders if o["status"] == "completed"]
        in_progress_orders = [o for o in my_orders if o["status"] == "in_progress"]

        # Calculate earnings (assuming 65% cut for boosters)
        booster_cut = 0.65
        total_gold = sum(o["total_gold"] for o in completed_orders)
        booster_earnings = int(total_gold * booster_cut)

        # Calculate this week's earnings (simplified - counts all)
        weekly_gold = sum(o["total_gold"] for o in completed_orders[:20])  # Last 20 as proxy
        weekly_earnings = int(weekly_gold * booster_cut)

        embed = discord.Embed(
            title="Your Booster Statistics",
            description=f"Earnings overview for {interaction.user.display_name}",
            color=discord.Color.gold()
        )

        embed.add_field(name="Total Orders Completed", value=str(len(completed_orders)), inline=True)
        embed.add_field(name="Orders In Progress", value=str(len(in_progress_orders)), inline=True)
        embed.add_field(name="\u200b", value="\u200b", inline=True)

        embed.add_field(name="Total Gold Generated", value=f"{total_gold:,}g", inline=True)
        embed.add_field(name="Your Earnings", value=f"{booster_earnings:,}g", inline=True)
        embed.add_field(name="\u200b", value="\u200b", inline=True)

        # Recent orders
        if completed_orders:
            recent = completed_orders[:5]
            recent_text = "\n".join([
                f"`{o['order_number']}` - {o['service_name'][:25]} ({o['total_gold']:,}g)"
                for o in recent
            ])
            embed.add_field(name="Recent Completions", value=recent_text, inline=False)

        embed.set_footer(text="Earnings are calculated based on order value")

        await interaction.followup.send(embed=embed, ephemeral=True)


async def setup(bot):
    await bot.add_cog(TicketsCog(bot))
    await bot.add_cog(BoosterCog(bot))
