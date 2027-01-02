import logging

import discord

import looks
from cogs.base import BaseCog
from discord import app_commands
from pages import add_page
from talk import NO_ANSWER
from wording import counted

logger = logging.getLogger(__name__)


class PaymentsCog(BaseCog):
    def __init__(self, bot):
        self.bot = bot
        self.api = bot.shared_api

    @app_commands.command(name="confirm-payout", description="Confirm a payout, once you have its gold")
    @app_commands.checks.cooldown(1, 60.0)
    @app_commands.describe(code=f"The payout code that you received (e.g., {looks.PAYOUT_CODE})")
    async def confirm_payout(self, interaction: discord.Interaction, code: str):
        await interaction.response.defer(ephemeral=True)

        result = await self.api.confirm_booster_payment(str(interaction.user.id), code)

        if result is None:
            await interaction.followup.send(NO_ANSWER, ephemeral=True)
            return

        if result.get("success"):
            amount = result.get("amount", 0)
            orders_updated = result.get("orders_updated", 0)
            said = f"You confirmed {amount:,}g, of {counted(orders_updated, 'order')}."
            embed = discord.Embed(**looks.heading("payout_confirmed", "Payout Confirmed"), description=said)
            try:
                await interaction.followup.send(embed=embed, ephemeral=True)
            except Exception as e:
                # It is saved. An error that leaves the command, also a lost connection, says that something went wrong.
                logger.warning("[Payout] Could not show the confirmation of a payout: %s", e)
                try:
                    await interaction.followup.send(said, ephemeral=True)
                except Exception as again:
                    logger.error("[Payout] %s confirmed a payout and could not be told: %s", interaction.user.id, again)
        else:
            embed = discord.Embed(title="Confirm Payout", description=result["error"], color=discord.Color.red())
            if result.get("url"):  # it is of another kind, and is confirmed there
                add_page(embed, result["url"])
            await interaction.followup.send(embed=embed, ephemeral=True)


async def setup(bot):
    await bot.add_cog(PaymentsCog(bot))
