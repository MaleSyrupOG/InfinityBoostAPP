"""Payout export cog for addon integration.

/payout-export opens in Booster Payouts the payouts of some orders and raid runs and gives the list of their mails for the addon, and /gold-sent takes the
code that the addon gives back. The API makes the one and reads the other.
"""

import discord
from addon_text import WHICH
from cogs.base import BaseCog, can_act_as, refused
from discord import app_commands
from gold_by_mail import SILENT, OpenPayoutsView, open_and_list, what_it_opens, what_was_said


class PayoutExportCog(BaseCog):
    """Commands that send gold with the addon."""

    def __init__(self, bot):
        self.bot = bot

    @app_commands.command(
        name="payout-export",
        description="Open the payouts of some orders or raid runs, and get their list for the addon",
    )
    @app_commands.checks.cooldown(2, 15.0)
    @app_commands.describe(orders=WHICH)
    @app_commands.guild_only()
    async def payout_export(self, interaction: discord.Interaction, orders: str):
        if not can_act_as(interaction.user):
            await interaction.response.send_message(
                "Admin role required.", ephemeral=True
            )
            return

        await interaction.response.defer(ephemeral=True)

        characters_cog = self.bot.get_cog("CharactersCog")
        if characters_cog:
            char = await characters_cog._require_linked_character(interaction)
            if not char:
                return

        # Parse order numbers
        order_numbers = [o.strip().upper() for o in orders.split(",") if o.strip()]
        if not order_numbers:
            await interaction.followup.send("Provide at least one order number.", ephemeral=True)
            return

        # Booster Payouts knows who is owed what: the share that was saved, and not the ones paid or on their way
        api = self.bot.shared_api
        seen = await api.payouts_to_send(order_numbers, str(interaction.user.id))
        if not seen or "error" in seen:
            reason = seen["error"] if seen else "I could not read the payouts. Try again later."
            await interaction.followup.send(f"Nothing was exported. {reason}", ephemeral=True)
            return

        if seen["to_open"] or not seen["open_already"]:
            more = {"view": OpenPayoutsView(api, seen)} if seen["to_open"] else {}
            await interaction.followup.send(**what_it_opens(seen), **more, ephemeral=True)
            return
        if seen["left_out"] or any(one.get("problem") for one in seen["open_already"]):
            await interaction.followup.send(**what_it_opens(seen), ephemeral=True)
        await open_and_list(interaction, api, seen)  # they are open already: there is nothing to ask

    @app_commands.command(name="gold-sent", description="Paste the code that the addon gave you after it sent the mails")
    @app_commands.checks.cooldown(3, 30.0)
    @app_commands.describe(code="It starts with [IBSent:1]. If it is longer than what Discord takes, paste it on the website")
    @app_commands.guild_only()
    async def gold_sent(self, interaction: discord.Interaction, code: app_commands.Range[str, 1, 6000]):
        """It asks for no role: the API looks at whose each mail is."""
        await interaction.response.defer(ephemeral=True)
        answer = await self.bot.shared_api.gold_sent(str(interaction.user.id), code)
        if await refused(interaction, answer, f"{SILENT} You can paste the same code again: nothing is said twice."):
            return
        await interaction.followup.send(**what_was_said("Gold Sent", answer, "what"), ephemeral=True)


async def setup(bot):
    await bot.add_cog(PayoutExportCog(bot))
