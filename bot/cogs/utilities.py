import logging

import discord
import looks
from discord.ext import commands, tasks
from cogs.admin import add_orders
from cogs.base import BaseCog, is_administrator, refused
from discord import app_commands
from config import Config
from roll_embed import order_price
from validation import as_text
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
        embed.add_field(name="Performed By", value=f"{user.mention} ({as_text(str(user))})", inline=True)
        if target:
            embed.add_field(name="Target", value=as_text(target), inline=True)
        if details:
            embed.add_field(name="Details", value=as_text(details), inline=False)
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
        """Send welcome DM when a new member joins the server of the settings: the commands that it names are only there."""
        if member.bot or member.guild.id != Config.GUILD_ID:
            return

        try:
            embed = discord.Embed(
                title="Welcome to Infinity Boost",
                description=f"Hello **{as_text(member.display_name)}**, this is how to start.",
                color=discord.Color.gold()
            )

            embed.add_field(
                name="Getting Started",
                value=(
                    "**1.** See what we sell with `/services`\n"
                    "**2.** Order with `/order`, or with **Browse Services** or **Custom Order**\n"
                    "**3.** See how your order goes with `/my-status`\n"
                    "**4.** See your loyalty tier with `/profile`"
                ),
                inline=False
            )

            reward = await self.api.get_friend_reward()
            embed.add_field(
                name="What You Get",
                value=(
                    "**Loyalty Tiers:** The more you order, the higher your discount."
                    + (f"\n**Bring a Friend:** Use `/referral` to get your code: {reward}" if reward else "")
                ),
                inline=False
            )

            embed.add_field(
                name="Need Help?",
                value="Open a ticket with `/ticket`: an admin or a booster answers you there.",
                inline=False
            )

            embed.set_thumbnail(url=member.guild.icon.url if member.guild.icon else None)

            await member.send(embed=embed)
            logger.info("[Welcome] Sent welcome DM to %s", member.id)

        except discord.Forbidden:
            logger.warning("[Welcome] Could not DM %s - DMs disabled", member.id)
        except discord.HTTPException as e:
            logger.error("[Welcome] Error sending DM to %s: %s", member.id, e)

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
            logger.error("[Transcript] Channel <#%s> not found", Config.TRANSCRIPT_CHANNEL_ID)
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
            logger.error("[Transcript] Error saving %s: %s", channel.mention, e)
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

            # Each status on its own: in one list of the newest orders, the ones that have waited longest are not there
            listed = {status: await self.api.newest_orders(status, 5) for status in looks.ORDER if status != "cancelled"}

            # Create embed
            embed = discord.Embed(
                title="Order Status Dashboard",
                description="Live overview of all orders",
                color=discord.Color.gold(),
                timestamp=datetime.now(timezone.utc)
            )

            for status, (orders, total) in listed.items():
                look, is_open = looks.ORDER[status], status != "completed"
                lines = [
                    f"`{o['order_number']}` - {as_text(o['service_name'], 30)}"
                    + (f" ({order_price(o)})" if status in ("pending", "confirmed") else "") for o in orders
                ]
                if is_open and total > len(orders):
                    lines.append(f"*...and {total - len(orders):,} more*")
                embed.add_field(
                    name=f"{look.icon} " + (f"{look.name} ({total:,})" if is_open else f"Recently {look.name}"),
                    value="\n".join(lines) or "*None*", inline=False,
                )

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
                logger.error("[InactiveTickets] Could not look at %s: %s", channel.mention, e)

    @check_inactive_tickets.before_loop
    async def before_inactive_check(self):
        await self.bot.wait_until_ready()

    # ==================== MANUAL COMMANDS ====================

    @app_commands.command(name="report", description="Post how many orders there are, for everybody in this channel")
    @app_commands.guild_only()
    @app_commands.default_permissions(administrator=True)
    @is_administrator()
    @app_commands.checks.cooldown(3, 30.0)
    async def manual_report(self, interaction: discord.Interaction):
        """Manually trigger a report."""
        await interaction.response.defer()

        stats = await self.api.order_stats(interaction.user.id)
        if await refused(interaction, stats, public=True):
            return

        embed = discord.Embed(
            title="Report of the Orders",
            color=discord.Color.gold(),
            timestamp=datetime.now(timezone.utc)
        )
        add_orders(embed, stats)

        await interaction.followup.send(embed=embed)

        # Log action
        await self.log_action(
            "Report Posted",
            interaction.user,
            "The report of the orders was posted in a channel",
            color=discord.Color.blue()
        )


    # ==================== RECRUITMENT ====================

    @app_commands.command(name="recruit", description="Get a message to look for boosters, advertisers or customers, to paste anywhere")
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
        share = await self.api.get_booster_rate() if target.value == "booster" else ""
        sold = ", ".join(one["name"] for one in await self.api.fetch_categories() or ()) if target.value != "advertiser" else ""
        what_we_sell = f"- {sold}\n" if sold else ""

        def links(page: str) -> str:
            return f"{Config.FRONTEND_URL}/{page}\nDiscord: {Config.DISCORD_INVITE_URL}"

        messages = {
            "booster": (
                "**Infinity Boost — Recruiting Boosters**\n\n"
                "Gold-only boosting community looking for skilled players.\n\n"
                f"- **{share or 'A part'} of the price** of every order\n"
                "- Tracked orders, verified payouts (payout codes, no trust trading)\n"
                "- Set your own hours, pick from a queue\n"
                f"{what_we_sell}\n"
                f"Apply: {links('join-team?as=booster')}"
            ),
            "advertiser": (
                "**Infinity Boost — Earn Gold Without Boosting**\n\n"
                "Looking for advertisers — find customers, earn commission on every sale.\n\n"
                "- No boosting required, just find people who need services\n"
                "- Tiered commission" + (f": {rates}" if rates else "") + "\n"
                "- The more orders you complete in 30 days, the higher your tier\n"
                "- Professional platform with tracked orders\n\n"
                f"Apply: {links('join-team?as=advertiser')}"
            ),
            "customer": (
                "**Infinity Boost — WoW Boosting, Gold Only**\n\n"
                "Professional boosting services paid with the gold of the game. No real money.\n\n"
                f"{what_we_sell}"
                "- Tracked orders with live progress\n"
                "- Verified boosters with ratings\n"
                "- Dispute protection if anything goes wrong\n\n"
                f"Browse: {links('services')}"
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
