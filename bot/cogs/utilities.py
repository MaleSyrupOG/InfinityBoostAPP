import logging

import discord
from discord.ext import commands, tasks
from cogs.base import BaseCog
from discord import app_commands
from config import Config
from datetime import datetime, timedelta, timezone
import asyncio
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
    async def generate(channel: discord.TextChannel, limit: int = 500) -> str:
        """Generate a transcript of a channel's messages."""
        messages = []
        async for message in channel.history(limit=limit, oldest_first=True):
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
        self.check_payment_deadlines.start()

    def cog_unload(self):
        self.update_order_status_channel.cancel()
        self.check_inactive_tickets.cancel()
        self.check_payment_deadlines.cancel()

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

            embed.add_field(
                name="Customer Benefits",
                value=(
                    "**Loyalty Tiers:** Earn discounts as you order more!\n"
                    "**Referrals:** Use `/referral` to get your code and earn 50,000g for each friend!\n"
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

    async def save_transcript(self, channel: discord.TextChannel, closed_by: discord.User) -> discord.Message | None:
        """Save a transcript of a ticket channel."""
        if not Config.TRANSCRIPT_CHANNEL_ID:
            return None

        guild = channel.guild
        transcript_channel = guild.get_channel(Config.TRANSCRIPT_CHANNEL_ID)
        if not transcript_channel:
            return None

        # Generate transcript
        transcript_text = await TranscriptGenerator.generate(channel)

        # Create file
        file = discord.File(
            io.BytesIO(transcript_text.encode('utf-8')),
            filename=f"transcript-{channel.name}-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}.txt"
        )

        # Create embed
        embed = discord.Embed(
            title=f"Ticket Transcript: #{channel.name}",
            color=discord.Color.blue(),
            timestamp=datetime.now(timezone.utc)
        )
        embed.add_field(name="Closed By", value=f"{closed_by.mention}", inline=True)
        embed.add_field(name="Channel", value=channel.name, inline=True)

        try:
            msg = await transcript_channel.send(embed=embed, file=file)
            return msg
        except discord.Forbidden:
            logger.warning("[Transcript] No permission to send to transcript channel")
            return None
        except discord.HTTPException as e:
            logger.error("[Transcript] Discord error saving: %s", e)
            return None
        except Exception as e:
            logger.error("[Transcript] Error saving: %s", e)
            return None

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
                    f"`{o['order_number']}` - {o['service_name'][:30]} ({o['total_gold']:,}g)"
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
                    f"`{o['order_number']}` - {o['service_name'][:30]} ({o['total_gold']:,}g)"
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
        """Check for inactive tickets and warn/close them."""
        if not Config.TICKET_CATEGORY_ID:
            return

        try:
            guild = self.bot.get_guild(Config.GUILD_ID)
            if not guild:
                return

            category = guild.get_channel(Config.TICKET_CATEGORY_ID)
            if not category:
                return

            inactive_hours = Config.TICKET_INACTIVE_HOURS
            warning_hours = inactive_hours // 2  # Warn at half time

            for channel in category.channels:
                if not isinstance(channel, discord.TextChannel):
                    continue

                if not channel.name.startswith(("ticket-", "order-")):
                    continue

                # Get last message
                last_message = None
                async for msg in channel.history(limit=1):
                    last_message = msg

                if not last_message:
                    continue

                hours_inactive = (datetime.now(timezone.utc) - last_message.created_at.replace(tzinfo=None)).total_seconds() / 3600

                # Check if we already warned
                warned = False
                async for msg in channel.history(limit=5):
                    if msg.author == self.bot.user and "will be automatically closed" in (msg.content or ""):
                        warned = True
                        break

                if hours_inactive >= inactive_hours:
                    # Close the ticket
                    embed = discord.Embed(
                        title="Ticket Auto-Closed",
                        description=f"This ticket has been automatically closed due to {inactive_hours} hours of inactivity.",
                        color=discord.Color.orange()
                    )
                    embed.set_footer(text="This channel will be deleted in 60 seconds.")
                    await channel.send(embed=embed)

                    # Save transcript before closing
                    await self.save_transcript(channel, self.bot.user)

                    await asyncio.sleep(60)
                    try:
                        await channel.delete(reason="Auto-closed due to inactivity")
                    except (discord.NotFound, discord.Forbidden):
                        pass
                    except discord.HTTPException as e:
                        logger.warning("[InactiveTickets] Failed to delete channel %s: %s", channel.name, e)

                elif hours_inactive >= warning_hours and not warned:
                    # Send warning
                    await channel.send(
                        f"This ticket has been inactive for {int(hours_inactive)} hours and "
                        f"will be automatically closed after {inactive_hours} hours of inactivity. "
                        f"Send a message to keep it open!"
                    )

        except discord.HTTPException as e:
            logger.error("[InactiveTickets] Discord error: %s", e)
        except Exception as e:
            logger.error("[InactiveTickets] Error: %s", e)

    @check_inactive_tickets.before_loop
    async def before_inactive_check(self):
        await self.bot.wait_until_ready()

    # ==================== PAYMENT DEADLINE AUTO-CANCEL ====================

    @tasks.loop(minutes=15)
    async def check_payment_deadlines(self):
        """Check for orders past payment deadline and cancel them."""
        try:
            orders = await self.api.list_orders(status="pending")
            deadline_hours = Config.PAYMENT_DEADLINE_HOURS

            for order in orders:
                created_at = datetime.fromisoformat(order["created_at"].replace("Z", "+00:00"))
                hours_old = (datetime.now(timezone.utc).replace(tzinfo=created_at.tzinfo) - created_at).total_seconds() / 3600

                if hours_old >= deadline_hours:
                    # Cancel the order
                    success = await self.api.update_order(order["order_number"], {
                        "status": "cancelled",
                        "notes": f"Auto-cancelled: Payment not received within {deadline_hours} hours"
                    })

                    if success:
                        logger.info("[PaymentDeadline] Auto-cancelled order %s", order["order_number"])

                        # Notify customer
                        try:
                            customer = await self.bot.fetch_user(int(order["customer_discord_id"]))
                            if customer:
                                embed = discord.Embed(
                                    title="Order Cancelled",
                                    description=f"Your order **{order['order_number']}** has been automatically cancelled "
                                                f"because payment was not received within {deadline_hours} hours.",
                                    color=discord.Color.red()
                                )
                                embed.add_field(name="Service", value=order["service_name"], inline=True)
                                embed.add_field(name="Total", value=f"{order['total_gold']:,}g", inline=True)
                                embed.set_footer(text="Feel free to create a new order when you're ready!")
                                await customer.send(embed=embed)
                        except discord.Forbidden:
                            logger.warning("[PaymentDeadline] Cannot DM customer for %s - DMs disabled", order["order_number"])
                        except discord.HTTPException as e:
                            logger.error("[PaymentDeadline] Failed to DM customer for %s: %s", order["order_number"], e)

        except discord.HTTPException as e:
            logger.error("[PaymentDeadline] Discord error: %s", e)
        except Exception as e:
            logger.error("[PaymentDeadline] Error: %s", e)

    @check_payment_deadlines.before_loop
    async def before_payment_check(self):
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

        all_orders = await self.api.list_orders(limit=500)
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
                "- Tiered commission (Bronze to Diamond — the more you sell, the higher your rate)\n"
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
        # Send as a code block so the user can easily copy the raw text
        await interaction.response.send_message(
            f"**Copy-paste this anywhere** (right-click the text block → Copy Text):\n\n"
            f"{text}\n\n"
            f"───────────────────────\n"
            f"*Raw version for easy copying:*",
            ephemeral=True,
        )
        # Follow up with a plain-text version in a code block for easy copying
        await interaction.followup.send(
            f"```\n{text.replace('**', '').replace('*', '')}\n```",
            ephemeral=True,
        )


async def setup(bot):
    cog = UtilitiesCog(bot)
    await bot.add_cog(cog)
    # Make audit logger accessible to other cogs
    bot.audit_logger = cog
