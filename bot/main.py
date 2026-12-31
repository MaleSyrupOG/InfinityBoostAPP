import discord
from discord import app_commands
from discord.ext import commands
import asyncio
import logging
import math
import re
from config import Config
from api_client import BackendAPIClient
from cogs.base import can_act_as
from error_handler import setup_error_handler
from views import AlreadyPaidButton, PaymentSentButton, PayoutConfirmButton, PayoutFlagButton, PayoutShowButton, set_bot as set_views_bot
from webhook_handlers import set_bot as set_handlers_bot
from webhook_server import start_webhook_server

LOG_FORMAT = "%(asctime)s %(levelname)-8s [%(name)s] %(message)s"


class PrivateFormatter(logging.Formatter):
    """Takes the Discord IDs out of all that is written, the errors too: the log stays after an account is deleted. What happened is found by
    its order or its hour. A channel is of nobody: it is written as Discord does, <#ID>."""

    def format(self, record: logging.LogRecord) -> str:
        return re.sub(r"(?<![#\d])\d{17,20}(?!\d)", "[REDACTED_ID]", super().format(record))


_to_the_log = logging.StreamHandler()
_to_the_log.setFormatter(PrivateFormatter(LOG_FORMAT))
logging.basicConfig(
    level=logging.INFO,
    handlers=[_to_the_log],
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
        self.in_discord = False  # /health says it to the monitoring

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
        from run_buttons import RunButton
        self.add_dynamic_items(InvitationButton)
        self.add_dynamic_items(RunButton)
        self.add_dynamic_items(PaymentSentButton)
        self.add_dynamic_items(AlreadyPaidButton)
        self.add_dynamic_items(PayoutConfirmButton)
        self.add_dynamic_items(PayoutShowButton)
        self.add_dynamic_items(PayoutFlagButton)
        self.add_dynamic_items(AppReviewButton)
        self.add_dynamic_items(AdvAppReviewButton)

        # Load cogs
        cog_files = ["services", "orders", "admin", "tickets", "screenshots", "utilities", "applications", "advertiser", "recruitment", "payments", "characters", "macro_export", "order_export", "payout_export", "addon_imports", "presence", "raids", "notices"]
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

    async def on_disconnect(self):
        self.in_discord = False

    async def on_resumed(self):
        self.in_discord = True

    async def on_ready(self):
        self.in_discord = True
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

    async def close(self):
        if self.api_client is not None:
            await self.api_client.close()
        await super().close()


bot = WoWBoostBot()

# Wire up module-level bot references for views and webhook handlers
set_views_bot(bot)
set_handlers_bot(bot)


@bot.tree.command(name="ping", description="See if the bot answers")
async def ping(interaction: discord.Interaction):
    latency = bot.latency
    status = f"Latency: {round(latency * 1000)}ms" if math.isfinite(latency) else "Measuring latency..."
    await interaction.response.send_message(f"Pong. {status}", ephemeral=True)


@bot.tree.command(name="help", description="See the commands that you can use")
@app_commands.guild_only()
async def help_command(interaction: discord.Interaction):
    # What each one can use. The admins can use all of them.
    is_admin = can_act_as(interaction.user)
    is_booster, is_advertiser = (can_act_as(interaction.user, role) for role in ("BOOSTER_ROLE_ID", "ADVERTISER_ROLE_ID"))

    embed = discord.Embed(
        title="Infinity Boost Commands",
        color=discord.Color.gold()
    )

    # Everyone sees customer commands
    embed.add_field(
        name="Customer Commands",
        value=(
            "`/services` - See what we sell, with its prices\n"
            "`/raids` - The raid runs that come, sold by the seat\n"
            "`/order` - Create an order\n"
            "`/schedule` - Order for a day and an hour (UTC)\n"
            "`/my-status` - See how your order goes\n"
            "`/my-orders` - View your orders\n"
            "`/profile` - View your loyalty tier and your figures\n"
            "`/referral` - Get your code to bring a friend\n"
            "`/apply-referral` - Use the code of a friend\n"
            "`/apply-booster` - Apply to become a booster\n"
            "`/apply-advertiser` - Apply to become an advertiser"
        ),
        inline=False
    )

    # They are no commands, so nobody finds them by writing /
    buttons = [
        "**Buy a seat** - Choose it, and read its price before you order",
        *(["**Sign up** - Boost in it, after you read what it pays"] if is_booster else []),
        "**My raid** - How you are in it, and how to say that you cannot come",
        *(["**Manage** - Who goes, the start, how it went and the end, for its leader and the admins"] if is_booster else []),
    ]
    embed.add_field(
        name="Raid Runs", inline=False,
        value="\n".join([f"Each run has a message in <#{Config.RAIDS_CHANNEL_ID}>, with its buttons:", *buttons]) if Config.RAIDS_CHANNEL_ID
        else f"[See the runs on the website]({Config.FRONTEND_URL}/raids)",
    )

    if is_booster:
        embed.add_field(
            name="Booster Commands",
            value=(
                "`/booster available` - Say if you take orders now\n"
                "`/booster specialties` - Say what you boost\n"
                "`/booster my-orders` - View the orders that you boost\n"
                "`/booster track` - Say which stage your order is at\n"
                "`/booster complete` - Complete your order at its last stage\n"
                "`/booster progress` - Tell the customer how it goes\n"
                "`/booster earnings` - View what you have earned\n"
                "`/my-payouts` - View the payouts to confirm\n"
                "`/confirm-payout` - Confirm a payout\n"
                "`/link-character` - Link your WoW character\n"
                "`/verify-character` - Verify it with the addon\n"
                "`/set-payout-alt` - Choose a payout character\n"
                "`/my-character` - View your linked character\n"
                "`/invite` - Invite boosters to the team of an order\n"
                "`/remove` - Take a booster or an invitation out of a team\n"
                "`/start` - Begin the boost of a team\n"
                "`/leave` - Leave the team of an order"
            ),
            inline=False
        )

    if is_booster or is_advertiser:
        embed.add_field(
            name="Addon Commands",
            value=(
                "`/order-export` - Invite and whisper everybody of orders, or of a raid run\n"
                "`/roster-export` - The roster of orders, or of a raid run\n"
                "`/whisper-export` - Whisper to the customers of orders, or of a raid run\n"
                "`/report-session` - Send the figures of your session\n"
                "`/log-trades` - Send your trade log"
            ),
            inline=False
        )

    if is_advertiser:
        embed.add_field(
            name="Advertiser Commands",
            value=(
                "`/book-order` - Book an order for a customer\n"
                "`/my-ad-orders` - View the orders that you have booked\n"
                "`/ad-earnings` - View your commissions and your rate\n"
                "`/hand-over` - The gold that you collect for an order\n"
                "`/gold-sent` - Say what the addon sent by mail\n"
                "`/macro-export` - The price list for the addon"
            ),
            inline=False
        )

    if is_admin:
        embed.add_field(
            name="Admin Commands",
            value=(
                "`/admin orders` - View the orders\n"
                "`/admin assign` - Assign a booster to an order\n"
                "`/admin confirm` - Write down the gold that arrived\n"
                "`/admin refund` - Give back the gold of a cancelled order, or a part of a seat\n"
                "`/admin arrived` - Write down what the addon saw in your mail\n"
                "`/admin cancel` - Cancel an order\n"
                "`/admin complete` - Complete an order\n"
                "`/admin setprice` - Set the price of an order\n"
                "`/admin payout` - Write down a payout paid by hand\n"
                "`/admin payments` - View the gold of an order\n"
                "`/leader` - Choose another leader for a team\n"
                "`/admin stats` - View the figures\n"
                "`/admin summary` - The figures and the best boosters\n"
                "`/report` - Post how many orders there are\n"
                "`/applications` - View the applications\n"
                "`/announce-prices` - Post the price list for the addon\n"
                "`/payout-export` - Open the payouts of orders, or of a raid run, for the addon\n"
                "`/admin-link` - Change the character of a user\n"
                "`/close-ticket` - Close a support ticket"
            ),
            inline=False
        )

    embed.add_field(
        name="Support",
        value=(
            "`/ticket` - Ask us anything\n"
            "`/recruit` - Get a message to look for people\n"
            "`/ping` - See if the bot answers"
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
