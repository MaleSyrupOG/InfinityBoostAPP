"""What a booster says that they boost, with /booster specialties. Settings on the web has the same list and saves the same."""
import discord

from cogs.applications import SPECIALTIES, specialties_text
from cogs.base import refused
from menus import PickMany

# Settings says the same (services/api/services.ts)
ABOUT = "It counts when an admin looks for a booster for an order, and the public profile of a booster shows it."
NONE = "Choose none if you would rather not say it."


def _embed(said: list[str] | None) -> discord.Embed:
    """`said`: None if nobody has asked them yet, and empty if they do not say it."""
    nothing = "You have not said it yet" if said is None else "You do not say it"
    embed = discord.Embed(title="What You Boost", description=f"{ABOUT} {NONE}", color=discord.Color.gold())
    embed.add_field(name="You Boost", value=specialties_text(said) if said else nothing, inline=False)
    return embed


class SpecialtiesMenu(PickMany):
    """What they said is chosen already. It is saved when they close the menu, and the message says what is saved."""

    def __init__(self, api, said: list[str] | None):
        self.api, self.said = api, said
        super().__init__([
            discord.SelectOption(label=name, value=value, description=about) for value, (name, about) in SPECIALTIES.items()
        ], "Choose what you boost", said or ())

    def show_from(self, first: int) -> None:
        super().show_from(first)
        if self.said is None:  # Discord sends nothing when a menu is closed as it was, so to answer none needs something else
            none = discord.ui.Button(label="I would rather not say it")  # the words of the question on the web
            none.callback = self.say_none
            self.add_item(none)

    async def chosen(self, interaction: discord.Interaction) -> None:
        await super().chosen(interaction)
        await self.save(interaction)

    async def say_none(self, interaction: discord.Interaction) -> None:
        self.picked = set()
        await interaction.response.defer()
        await self.save(interaction)

    async def save(self, interaction: discord.Interaction) -> None:
        answer = await self.api.say_specialties(interaction.user.id, [one for one in SPECIALTIES if one in self.picked])
        if not await refused(interaction, answer, "What you boost could not be saved. Please try again later."):
            self.said = answer["specialties"]
        self.picked = set(self.said or ())
        self.show_from(0)
        await interaction.edit_original_response(embed=_embed(self.said), view=self)


async def show_specialties(interaction: discord.Interaction, api) -> None:
    answer = await api.get_specialties(interaction.user.id)
    if await refused(interaction, answer, "What you boost could not be read. Please try again later."):
        return
    await interaction.followup.send(embed=_embed(answer["specialties"]), view=SpecialtiesMenu(api, answer["specialties"]), ephemeral=True)
