import discord
from discord import app_commands
from discord.ext import commands
import asyncio
import logging
import math
from datetime import datetime, timedelta, timezone
from config import Config
from api_client import BackendAPIClient
from error_handler import setup_error_handler
from views import PayoutConfirmButton, PayoutShowButton, set_bot as set_views_bot
from webhook_handlers import set_bot as set_handlers_bot
from webhook_server import start_webhook_server

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-8s [%(name)s] %(message)s",
)
logger = logging.getLogger(__name__)

# Bot setup with intents
intents = discord.Intents.default()
intents.message_content = True
intents.members = True
intents.guilds = True
intents.presences = True


class WoWBoostBot(commands.Bot):
    def __init__(self):
        super().__init__(
            command_prefix="!",
            intents=intents,
            help_command=None
        )
        self.api_client: BackendAPIClient | None = None
        self.shared_api = None
        self.applications_api = None

    async def load_components(self):
        # Create and start the shared HTTP client for backend communication
        self.api_client = BackendAPIClient(
            base_url=Config.API_URL,
            bot_api_key=Config.BOT_API_KEY,
        )
        await self.api_client.start()

        # Shared API clients — eliminates per-cog APIClient duplication
        from shared_api import SharedAPIClient, ApplicationsAPIClient
        self.shared_api = SharedAPIClient(self)
        self.applications_api = ApplicationsAPIClient(self)

        # Register global tree error handler (responds to every interaction)
        setup_error_handler(self)

        # Register DynamicItem for persistent buttons (survive bot restarts)
        from cogs.recruitment import InvitationButton
        from cogs.applications import AppReviewButton, AdvAppReviewButton
        self.add_dynamic_items(InvitationButton)
        self.add_dynamic_items(PayoutConfirmButton)
        self.add_dynamic_items(PayoutShowButton)
        self.add_dynamic_items(AppReviewButton)
        self.add_dynamic_items(AdvAppReviewButton)

        # Load cogs
        cog_files = ["services", "orders", "admin", "tickets", "utilities", "applications", "advertiser", "recruitment", "payments", "characters", "macro_export", "order_export", "payout_export", "addon_imports", "presence"]
        for cog in cog_files:
            try:
                await self.load_extension(f"cogs.{cog}")
                logger.info("Loaded cog: %s", cog)
            except Exception as e:
                logger.error("Failed to load cog %s: %s", cog, e, exc_info=True)

    async def setup_hook(self):
        await self.load_components()
        # Sync slash commands only when logged into Discord.
        if Config.GUILD_ID:
            guild = discord.Object(id=Config.GUILD_ID)
            self.tree.copy_global_to(guild=guild)
            await self.tree.sync(guild=guild)
            logger.info("Synced commands to guild %s", Config.GUILD_ID)
        else:
            await self.tree.sync()
            logger.info("Synced global commands")

    async def on_ready(self):
        logger.info("Bot is ready! Logged in as %s", self.user)
        await self.change_presence(
            activity=discord.Activity(
                type=discord.ActivityType.watching,
                name="for /services"
            )
        )

        # Log background task health
        task_status = []
        for cog_name, cog in self.cogs.items():
            for attr_name in dir(cog):
                attr = getattr(cog, attr_name, None)
                if hasattr(attr, 'is_running') and callable(getattr(attr, 'is_running', None)):
                    running = attr.is_running()
                    task_status.append(f"  {cog_name}.{attr_name}: {'running' if running else 'STOPPED'}")
        if task_status:
            logger.info("[Tasks] Background task health:\n%s", "\n".join(task_status))
        else:
            logger.warning("[Tasks] No background tasks detected")

        # Cleanup archived order tickets older than 24h (survives bot restarts)
        asyncio.create_task(self._cleanup_archived_tickets())

    async def _cleanup_archived_tickets(self):
        """Scan for read-only order tickets older than 24h and delete them."""
        await asyncio.sleep(10)  # Wait for caches to populate
        cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
        for guild in self.guilds:
            if Config.TICKET_CATEGORY_ID:
                category = guild.get_channel(Config.TICKET_CATEGORY_ID)
                if not category:
                    continue
                for channel in category.text_channels:
                    if not channel.name.startswith("order-"):
                        continue
                    # Check if channel is archived (all non-default overwrites have send_messages=False)
                    non_default_overwrites = [
                        ov for target, ov in channel.overwrites.items()
                        if isinstance(target, (discord.Member, discord.Role)) and target != guild.default_role
                    ]
                    is_archived = bool(non_default_overwrites) and all(
                        ov.send_messages is False for ov in non_default_overwrites
                    )
                    if not is_archived:
                        continue
                    # Check last message time
                    try:
                        last_msg = [msg async for msg in channel.history(limit=1)]
                        if last_msg and last_msg[0].created_at < cutoff:
                            await channel.delete(reason="Archived order ticket — 24h cleanup")
                            logger.info("[Ticket] Cleaned up archived ticket %s", channel.name)
                    except (discord.Forbidden, discord.HTTPException) as e:
                        logger.warning("[Ticket] Cannot cleanup %s: %s", channel.name, e)

    async def close(self):
        if self.api_client is not None:
            await self.api_client.close()
        await super().close()


bot = WoWBoostBot()

# Wire up module-level bot references for views and webhook handlers
set_views_bot(bot)
set_handlers_bot(bot)


@bot.tree.command(name="ping", description="Check if the bot is responsive")
async def ping(interaction: discord.Interaction):
    latency = bot.latency
    status = f"Latency: {round(latency * 1000)}ms" if math.isfinite(latency) else "Measuring latency..."
    await interaction.response.send_message(f"Pong! {status}", ephemeral=True)


@bot.tree.command(name="help", description="Show available commands")
@app_commands.guild_only()
async def help_command(interaction: discord.Interaction):
    # Determine user roles for filtering
    member = interaction.guild.get_member(interaction.user.id) if interaction.guild else None
    is_booster = member and Config.BOOSTER_ROLE_ID and any(r.id == Config.BOOSTER_ROLE_ID for r in member.roles)
    is_advertiser = member and Config.ADVERTISER_ROLE_ID and any(r.id == Config.ADVERTISER_ROLE_ID for r in member.roles)
    is_admin = member and (
        (Config.ADMIN_ROLE_ID and any(r.id == Config.ADMIN_ROLE_ID for r in member.roles))
        or (member.guild_permissions.administrator)
    )

    embed = discord.Embed(
        title="Infinity Boost Commands",
        color=discord.Color.gold()
    )

    # Everyone sees customer commands
    embed.add_field(
        name="Customer Commands",
        value=(
            "`/services` - Browse available services\n"
            "`/order` - Create a new order\n"
            "`/schedule` - Request an order for a future time (UTC)\n"
            "`/my-status` - Check your order status\n"
            "`/my-orders` - View your order history\n"
            "`/profile` - View your loyalty status & stats\n"
            "`/referral` - Get your referral code\n"
            "`/apply-referral` - Apply a referral code\n"
            "`/apply-booster` - Apply to join our boosting team\n"
            "`/apply-advertiser` - Apply to become an advertiser"
        ),
        inline=False
    )

    if is_booster or is_admin:
        embed.add_field(
            name="Booster Commands",
            value=(
                "`/booster available` - Toggle your availability\n"
                "`/booster my-orders` - View your assigned orders\n"
                "`/booster track` - Update tracking step for your order\n"
                "`/booster progress` - Post a progress update\n"
                "`/booster earnings` - View your earnings stats\n"
                "`/my-earnings` - View your pending payments\n"
                "`/confirm-payout` - Confirm payout receipt\n"
                "`/link-character` - Link your WoW character\n"
                "`/verify-character` - Verify a linked character\n"
                "`/set-payment-alt` - Choose a payout character\n"
                "`/my-character` - View your linked character\n"
                "`/invite` - Invite boosters to a group order\n"
                "`/remove` - Remove a booster or an invitation from a group order\n"
                "`/start` - Start a group boost\n"
                "`/leave` - Leave a group order"
            ),
            inline=False
        )

    if is_booster or is_admin:
        embed.add_field(
            name="Addon Integration",
            value=(
                "`/order-export` - Export order data for addon\n"
                "`/roster-export` - Export booster roster for addon\n"
                "`/whisper-export` - Export whisper templates\n"
                "`/report-session` - Submit addon session stats\n"
                "`/log-trades` - Submit addon trade log\n"
                "`/verify-gold` - Verify booster gold balance"
            ),
            inline=False
        )

    if is_advertiser or is_admin:
        embed.add_field(
            name="Advertiser Commands",
            value=(
                "`/book-order` - Book an order for a customer\n"
                "`/my-ad-orders` - View orders you've booked\n"
                "`/ad-earnings` - View your advertiser earnings\n"
                "`/macro-export` - Generate addon price list"
            ),
            inline=False
        )

    if is_admin:
        embed.add_field(
            name="Admin Commands",
            value=(
                "`/admin orders` - View all orders\n"
                "`/admin assign` - Assign booster to order\n"
                "`/admin confirm` - Confirm payment received\n"
                "`/admin cancel` - Cancel an order\n"
                "`/admin complete` - Mark order completed\n"
                "`/admin setprice` - Set custom order price\n"
                "`/admin payout` - Record a booster payout\n"
                "`/admin payments` - View payment history\n"
                "`/leader` - Choose another leader for a group order\n"
                "`/admin stats` - View statistics\n"
                "`/admin summary` - Weekly performance summary\n"
                "`/report` - Generate performance report\n"
                "`/applications` - View pending applications\n"
                "`/announce-prices` - Post price list in channel\n"
                "`/payout-export` - Export payout list for addon\n"
                "`/admin-link` - Link character for another user\n"
                "`/close-ticket` - Close a support ticket"
            ),
            inline=False
        )

    embed.add_field(
        name="Support",
        value=(
            "`/ticket` - Create a support ticket\n"
            "`/recruit` - Get a recruitment message\n"
            "`/ping` - Check bot responsiveness"
        ),
        inline=False
    )

    await interaction.response.send_message(embed=embed, ephemeral=True)


async def main():
    """Main entry point - starts both bot and webhook server."""
    Config.validate()

    # Start webhook server
    await start_webhook_server()

    # Start bot
    async with bot:
        await bot.start(Config.BOT_TOKEN)


if __name__ == "__main__":
    asyncio.run(main())
