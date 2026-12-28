import logging

import discord
from discord.ext import commands, tasks
from cogs.base import BaseCog, refused
from discord import app_commands
from config import Config
from roll_embed import order_price
from datetime import datetime, timezone
import io

logger = logging.getLogger(__name__)


class AuditLogger:
    """Utility class for logging admin actions."""

    def __init__(self, bot):
        self.bot = bot

    async def log(
        self,
        action: str,
        user: discord.User,
        details: str = None,
        target: str = None,
        color: discord.Color = discord.Color.blue()
    ):
        """Log an action to the audit log channel."""
        if not Config.AUDIT_LOG_CHANNEL_ID:
            return

        guild = self.bot.get_guild(Config.GUILD_ID)
        if not guild:
            return

        channel = guild.get_channel(Config.AUDIT_LOG_CHANNEL_ID)
        if not channel:
            return

        embed = discord.Embed(
            title=f"Audit Log: {action}",
            color=color,
            timestamp=datetime.now(timezone.utc)
        )
        embed.add_field(name="Performed By", value=f"{user.mention} ({user})", inline=True)
        if target:
            embed.add_field(name="Target", value=target, inline=True)
        if details:
            embed.add_field(name="Details", value=details, inline=False)
        embed.set_footer(text=f"User ID: {user.id}")

        try:
            await channel.send(embed=embed)
        except discord.Forbidden:
            logger.warning("[AuditLog] No permission to send to audit channel")
        except discord.HTTPException as e:
            logger.error("[AuditLog] Discord error: %s", e)
        except Exception as e:
            logger.error("[AuditLog] Error: %s", e)


class TranscriptGenerator:
    """Generate ticket transcripts."""

    @staticmethod
    async def generate(channel: discord.TextChannel) -> str:
        """Generate a transcript of a channel's messages. All of them: the channel is deleted after it."""
        messages = []
        async for message in channel.history(limit=None, oldest_first=True):
            timestamp = message.created_at.strftime("%Y-%m-%d %H:%M:%S")
            content = message.content or "[No text content]"

            # Handle embeds
            if message.embeds:
                embed_text = []
                for embed in message.embeds:
                    if embed.title:
                        embed_text.append(f"[Embed: {embed.title}]")
                    if embed.description:
                        embed_text.append(embed.description[:200])
                if embed_text:
                    content += " " + " ".join(embed_text)

            # Handle attachments
            if message.attachments:
                attachments = [f"[Attachment: {a.filename}]" for a in message.attachments]
                content += " " + " ".join(attachments)

            messages.append(f"[{timestamp}] {message.author}: {content}")

        header = f"=== Ticket Transcript: #{channel.name} ===\n"
        header += f"Generated: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}\n"
        header += f"Total Messages: {len(messages)}\n"
        header += "=" * 50 + "\n\n"

        return header + "\n".join(messages)


class UtilitiesCog(BaseCog):
    """Utilities cog for various automated tasks."""

    def __init__(self, bot):
        self.bot = bot
        self.api = bot.shared_api
        self.audit_logger = AuditLogger(bot)
        self.order_status_message_id = None

        # Start background tasks
        self.update_order_status_channel.start()
        self.check_inactive_tickets.start()

    def cog_unload(self):
        self.update_order_status_channel.cancel()
        self.check_inactive_tickets.cancel()

    # ==================== WELCOME DM ====================

    @commands.Cog.listener()
    async def on_member_join(self, member: discord.Member):
        """Send welcome DM when a new member joins."""
        if member.bot:
            return

        try:
            embed = discord.Embed(
                title="Welcome to Infinity Boost!",
                description=f"Hey **{member.display_name}**, welcome to our community!",
                color=discord.Color.gold()
            )

            embed.add_field(
                name="Getting Started",
                value=(
                    "**1.** Browse our services with `/services`\n"
                    "**2.** Use `/order` or click the **Create Order** button to place an order\n"
                    "**3.** Check your order status with `/my-status`\n"
                    "**4.** View your loyalty profile with `/profile`"
                ),
                inline=False
            )

            reward = await self.api.get_friend_reward()
            embed.add_field(
                name="Customer Benefits",
                value=(
                    "**Loyalty Tiers:** Earn discounts as you order more!\n"
                    + (f"**Bring a Friend:** Use `/referral` to get your code: {reward}\n" if reward else "") +
                    "**Fast Service:** Our boosters are ready to help 24/7"
                ),
                inline=False
            )

            embed.add_field(
                name="Need Help?",
                value="Use `/ticket` to create a support ticket and our team will assist you!",
                inline=False
            )

            embed.set_footer(text="Thank you for choosing us!")
            embed.set_thumbnail(url=member.guild.icon.url if member.guild.icon else None)

            await member.send(embed=embed)
            logger.info("[Welcome] Sent welcome DM to %s", member)

        except discord.Forbidden:
            logger.warning("[Welcome] Could not DM %s - DMs disabled", member)
        except discord.HTTPException as e:
            logger.error("[Welcome] Error sending DM to %s: %s", member, e)

    # ==================== AUDIT LOGGING ====================

    async def log_action(self, action: str, user: discord.User, details: str = None,
                         target: str = None, color: discord.Color = discord.Color.blue()):
        """Public method to log actions from other cogs."""
        await self.audit_logger.log(action, user, details, target, color)

    # ==================== TICKET TRANSCRIPTS ====================

    async def save_transcript(self, channel: discord.TextChannel, closed_by: discord.User) -> bool | None:
        """Save a transcript of a ticket channel. False if it was not saved, None if no channel is set up for them."""
        if not Config.TRANSCRIPT_CHANNEL_ID:
            return None

        transcript_channel = channel.guild.get_channel(Config.TRANSCRIPT_CHANNEL_ID)
        if not transcript_channel:
            logger.error("[Transcript] Channel %s not found", Config.TRANSCRIPT_CHANNEL_ID)
            return False

        embed = discord.Embed(
            title=f"Ticket Transcript: #{channel.name}",
            color=discord.Color.blue(),
            timestamp=datetime.now(timezone.utc)
        )
        embed.add_field(name="Closed By", value=f"{closed_by.mention}", inline=True)
        embed.add_field(name="Channel", value=channel.name, inline=True)

        try:
            transcript_text = await TranscriptGenerator.generate(channel)
            file = discord.File(
                io.BytesIO(transcript_text.encode('utf-8')),
                filename=f"transcript-{channel.name}-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}.txt"
            )
            await transcript_channel.send(embed=embed, file=file)
            return True
        except Exception as e:  # whatever it was, the conversation is only in the ticket
            logger.error("[Transcript] Error saving %s: %s", channel.name, e)
            return False

    # ==================== ORDER STATUS CHANNEL ====================

    @tasks.loop(seconds=30)
    async def update_order_status_channel(self):
        """Update the order status channel with live order information."""
        if not Config.ORDER_STATUS_CHANNEL_ID:
            return

        try:
            guild = self.bot.get_guild(Config.GUILD_ID)
            if not guild:
                return

            channel = guild.get_channel(Config.ORDER_STATUS_CHANNEL_ID)
            if not channel:
                return

            # Get all orders
            all_orders = await self.api.list_orders(limit=100)

            # Categorize orders
            pending = [o for o in all_orders if o["status"] == "pending"]
            confirmed = [o for o in all_orders if o["status"] == "confirmed"]
            in_progress = [o for o in all_orders if o["status"] == "in_progress"]
            completed_today = [o for o in all_orders if o["status"] == "completed"][:5]

            # Create embed
            embed = discord.Embed(
                title="Order Status Dashboard",
                description="Live overview of all orders",
                color=discord.Color.gold(),
                timestamp=datetime.now(timezone.utc)
            )

            # Pending orders
            if pending:
                pending_text = "\n".join([
                    f"`{o['order_number']}` - {o['service_name'][:30]} ({order_price(o)})"
                    for o in pending[:5]
                ])
                if len(pending) > 5:
                    pending_text += f"\n*...and {len(pending) - 5} more*"
            else:
                pending_text = "*No pending orders*"
            embed.add_field(name=f"Awaiting Payment ({len(pending)})", value=pending_text, inline=False)

            # Confirmed orders (ready for boosters)
            if confirmed:
                confirmed_text = "\n".join([
                    f"`{o['order_number']}` - {o['service_name'][:30]} ({order_price(o)})"
                    for o in confirmed[:5]
                ])
                if len(confirmed) > 5:
                    confirmed_text += f"\n*...and {len(confirmed) - 5} more*"
            else:
                confirmed_text = "*No orders waiting for boosters*"
            embed.add_field(name=f"Ready for Boosters ({len(confirmed)})", value=confirmed_text, inline=False)

            # In progress
            if in_progress:
                progress_text = "\n".join([
                    f"`{o['order_number']}` - {o['service_name'][:30]}"
                    for o in in_progress[:5]
                ])
                if len(in_progress) > 5:
                    progress_text += f"\n*...and {len(in_progress) - 5} more*"
            else:
                progress_text = "*No orders in progress*"
            embed.add_field(name=f"In Progress ({len(in_progress)})", value=progress_text, inline=False)

            # Recently completed
            if completed_today:
                completed_text = "\n".join([
                    f"`{o['order_number']}` - {o['service_name'][:30]}"
                    for o in completed_today
                ])
            else:
                completed_text = "*No recent completions*"
            embed.add_field(name="Recently Completed", value=completed_text, inline=False)

            embed.set_footer(text="Updates every 30 seconds")

            # Update or send message
            if self.order_status_message_id:
                try:
                    msg = await channel.fetch_message(self.order_status_message_id)
                    await msg.edit(embed=embed)
                except discord.NotFound:
                    msg = await channel.send(embed=embed)
                    self.order_status_message_id = msg.id
            else:
                # Find existing message or create new
                async for message in channel.history(limit=10):
                    if message.author == self.bot.user and message.embeds:
                        if message.embeds[0].title == "Order Status Dashboard":
                            self.order_status_message_id = message.id
                            await message.edit(embed=embed)
                            return

                msg = await channel.send(embed=embed)
                self.order_status_message_id = msg.id

        except discord.HTTPException as e:
            logger.error("[OrderStatus] Discord error: %s", e)
        except Exception as e:
            logger.error("[OrderStatus] Error: %s", e)

    @update_order_status_channel.before_loop
    async def before_order_status(self):
        await self.bot.wait_until_ready()

    # ==================== AUTO-CLOSE INACTIVE TICKETS ====================

    @tasks.loop(minutes=30)
    async def check_inactive_tickets(self):
        """Look at the support tickets where nobody writes (TicketsCog.attend_quiet_ticket).

        Not at the ones of an order or a dispute: until something happens in it there is nothing to write, and its
        ticket ends when it does.
        """
        guild, tickets_cog = self.bot.get_guild(Config.GUILD_ID), self.bot.get_cog("TicketsCog")
        if not guild or guild.unavailable or not tickets_cog or Config.TICKET_INACTIVE_HOURS <= 0:
            return
        for channel in guild.text_channels:
            if not tickets_cog.is_support_ticket(channel):
                continue
            try:
                await tickets_cog.attend_quiet_ticket(channel)
            except Exception as e:  # the others do not wait for this one
                logger.error("[InactiveTickets] Could not look at %s: %s", channel.name, e)

    @check_inactive_tickets.before_loop
    async def before_inactive_check(self):
        await self.bot.wait_until_ready()

    # ==================== MANUAL COMMANDS ====================

    @app_commands.command(name="report", description="Generate a performance report")
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    @app_commands.checks.has_permissions(administrator=True)
    @app_commands.checks.cooldown(3, 30.0)
    async def manual_report(self, interaction: discord.Interaction):
        """Manually trigger a report."""
        await interaction.response.defer()

        answer = await self.api.staff_orders(interaction.user.id, limit=500)
        if await refused(interaction, answer, "The orders could not be read. Please try again later.", public=True):
            return
        all_orders = answer["orders"]
        completed = [o for o in all_orders if o["status"] == "completed"]
        cancelled = [o for o in all_orders if o["status"] == "cancelled"]
        pending = [o for o in all_orders if o["status"] == "pending"]
        in_progress = [o for o in all_orders if o["status"] == "in_progress"]
        total_gold = sum(o["total_gold"] for o in completed)

        embed = discord.Embed(
            title="Performance Report",
            color=discord.Color.gold(),
            timestamp=datetime.now(timezone.utc)
        )

        embed.add_field(name="Total Orders", value=str(len(all_orders)), inline=True)
        embed.add_field(name="Pending", value=str(len(pending)), inline=True)
        embed.add_field(name="In Progress", value=str(len(in_progress)), inline=True)
        embed.add_field(name="Completed", value=str(len(completed)), inline=True)
        embed.add_field(name="Cancelled", value=str(len(cancelled)), inline=True)
        embed.add_field(name="Total Gold", value=f"{total_gold:,}g", inline=True)

        await interaction.followup.send(embed=embed)

        # Log action
        await self.log_action(
            "Report Generated",
            interaction.user,
            "Manual performance report generated",
            color=discord.Color.blue()
        )


    # ==================== RECRUITMENT ====================

    @app_commands.command(name="recruit", description="Get a recruitment message you can copy-paste anywhere")
    @app_commands.choices(target=[
        app_commands.Choice(name="Boosters", value="booster"),
        app_commands.Choice(name="Advertisers", value="advertiser"),
        app_commands.Choice(name="Customers", value="customer"),
    ])
    @app_commands.guild_only()
    async def recruit(self, interaction: discord.Interaction, target: app_commands.Choice[str]):
        """Generate a copyable recruitment message for pasting in other servers/DMs."""
        await interaction.response.defer(ephemeral=True)
        rates = await self.api.get_advertiser_rates() if target.value == "advertiser" else ""
        messages = {
            "booster": (
                "**Infinity Boost — Recruiting Boosters**\n\n"
                "Gold-only boosting community looking for skilled players.\n\n"
                "- **65% cut** on every order\n"
                "- Tracked orders, verified payouts (payment codes, no trust trading)\n"
                "- Set your own hours, pick from a queue\n"
                "- M+, PvP, Leveling, Achievements\n\n"
                "Apply: https://infinityboost.me/join-team\n"
                "Discord: https://discord.gg/sNNhdhGRXB"
            ),
            "advertiser": (
                "**Infinity Boost — Earn Gold Without Boosting**\n\n"
                "Looking for advertisers — find customers, earn commission on every sale.\n\n"
                "- No boosting required, just find people who need services\n"
                "- Tiered commission" + (f": {rates}" if rates else "") + "\n"
                "- The more orders you complete in 30 days, the higher your tier\n"
                "- Professional platform with tracked orders\n\n"
                "Apply: https://infinityboost.me/become-advertiser\n"
                "Discord: https://discord.gg/sNNhdhGRXB"
            ),
            "customer": (
                "**Infinity Boost — WoW Boosting, Gold Only**\n\n"
                "Professional boosting services paid with in-game gold. No real money.\n\n"
                "- M+ 10-20 Timed | PvP Rating 1600-2100 | Leveling | Achievements\n"
                "- Tracked orders with live progress\n"
                "- Verified boosters with ratings\n"
                "- Dispute protection if anything goes wrong\n\n"
                "Browse: https://infinityboost.me/services\n"
                "Discord: https://discord.gg/sNNhdhGRXB"
            ),
        }
        text = messages[target.value]
        plain = text.replace('**', '').replace('*', '')
        await interaction.followup.send(
            f"Select the text below and copy it:\n```\n{plain}\n```",
            ephemeral=True,
        )


async def setup(bot):
    cog = UtilitiesCog(bot)
    await bot.add_cog(cog)
    # Make audit logger accessible to other cogs
    bot.audit_logger = cog
