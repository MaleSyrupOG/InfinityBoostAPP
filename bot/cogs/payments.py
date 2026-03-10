import logging

import discord
from discord.ext import commands
from discord import app_commands
from config import Config

logger = logging.getLogger(__name__)


class PaymentsAPIClient:
    """Thin wrapper delegating HTTP to the shared bot session for payment endpoints."""

    def __init__(self, bot):
        self._bot = bot

    @property
    def _session(self):
        return self._bot.api_client.session

    async def confirm_payout(self, discord_id: str, payment_code: str) -> dict | None:
        """Confirm a booster payout via the backend bot endpoint."""
        try:
            async with self._session.post(
                "/booster-payments/bot/confirm",
                params={"discord_id": discord_id, "payment_code": payment_code},
            ) as resp:
                return await resp.json()
        except Exception as e:
            logger.error("API connection error (confirm_payout): %s", e)
            return None


class PaymentsCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.api = PaymentsAPIClient(bot)

    async def cog_app_command_error(self, interaction: discord.Interaction, error: app_commands.AppCommandError):
        if isinstance(error, app_commands.CommandOnCooldown):
            await interaction.response.send_message(
                f"Please wait {error.retry_after:.0f}s before using this command again.",
                ephemeral=True
            )
        else:
            raise error

    @app_commands.command(name="confirm-payout", description="Confirm you received a payout")
    @app_commands.checks.cooldown(1, 60.0)
    @app_commands.describe(code="The PAY-XXXXXX verification code you received")
    async def confirm_payout(self, interaction: discord.Interaction, code: str):
        await interaction.response.defer(ephemeral=True)

        result = await self.api.confirm_payout(str(interaction.user.id), code)

        if result is None:
            await interaction.followup.send(
                embed=discord.Embed(
                    title="Error",
                    description="Could not reach the server. Please try again later.",
                    color=discord.Color.red(),
                ),
                ephemeral=True,
            )
            return

        if result.get("success"):
            amount = result.get("amount", 0)
            orders_updated = result.get("orders_updated", 0)
            embed = discord.Embed(
                title="Payment Confirmed!",
                description="Your payout has been verified and recorded.",
                color=discord.Color.green(),
            )
            embed.add_field(name="Amount", value=f"{amount:,}g", inline=True)
            embed.add_field(name="Orders Updated", value=str(orders_updated), inline=True)
            embed.set_footer(text="Thank you for boosting with Infinity Boost!")
            await interaction.followup.send(embed=embed, ephemeral=True)
        else:
            await interaction.followup.send(
                embed=discord.Embed(
                    title="Confirmation Failed",
                    description="Invalid or expired payment code. Please check your code and try again.",
                    color=discord.Color.red(),
                ),
                ephemeral=True,
            )


async def setup(bot):
    await bot.add_cog(PaymentsCog(bot))
