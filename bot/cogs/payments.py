import logging

import discord
from discord.ext import commands

import looks
from cogs.base import BaseCog
from discord import app_commands
from config import Config

logger = logging.getLogger(__name__)


class PaymentsCog(BaseCog):
    def __init__(self, bot):
        self.bot = bot
        self.api = bot.shared_api

    @app_commands.command(name="confirm-payout", description="Confirm you received a payout")
    @app_commands.checks.cooldown(1, 60.0)
    @app_commands.describe(code=f"The payout code that you received (e.g., {looks.PAYOUT_CODE})")
    async def confirm_payout(self, interaction: discord.Interaction, code: str):
        await interaction.response.defer(ephemeral=True)

        result = await self.api.confirm_booster_payment(str(interaction.user.id), code)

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
                title="Payout Confirmed!",
                description="Your payout has been verified and recorded.",
                color=discord.Color.green(),
            )
            embed.add_field(name="Amount", value=f"{amount:,}g", inline=True)
            embed.add_field(name="Orders Updated", value=str(orders_updated), inline=True)
            embed.set_footer(text="Thank you for boosting with Infinity Boost!")
            try:
                await interaction.followup.send(embed=embed, ephemeral=True)
            except Exception as e:
                # It is saved. An error that leaves the command, also a lost connection, says that something went wrong.
                logger.warning("[Payout] Could not show the confirmation of a payout: %s", e)
                try:
                    await interaction.followup.send(f"Payout confirmed! {amount:,}g", ephemeral=True)
                except Exception as again:
                    logger.error("[Payout] %s confirmed a payout and could not be told: %s", interaction.user.id, again)
        else:
            await interaction.followup.send(
                embed=discord.Embed(
                    title="Confirmation Failed",
                    description=result["error"],
                    color=discord.Color.red(),
                ),
                ephemeral=True,
            )


async def setup(bot):
    await bot.add_cog(PaymentsCog(bot))
