"""A menu that shows everything it has: Discord takes 25 options in one, and two buttons show the rest."""
from functools import partial

import discord

MENU = 25  # the options that Discord takes in a menu


class PagedMenu(discord.ui.View):
    """Choose one of these options. `what` is how the menu asks for it, like "Choose a game". Whoever inherits it says what
    happens with the choice in `chosen`."""

    def __init__(self, options: list[discord.SelectOption], what: str, custom_id: str | None = None):
        super().__init__(timeout=300)
        self.options, self.what = options, what
        self.menu_id = {"custom_id": custom_id} if custom_id else {}
        self.show_from(0)

    def show_from(self, first: int) -> None:
        self.clear_items()
        shown = self.options[first:first + MENU]
        several = len(self.options) > MENU
        where = f" ({first + 1}-{first + len(shown)} of {len(self.options)})" if several else ""
        select = discord.ui.Select(placeholder=f"{self.what}...{where}", options=shown, **self.menu_id)
        select.callback = self.chosen
        self.add_item(select)
        if several:
            for label, start in (("Previous", first - MENU), ("Next", first + MENU)):
                button = discord.ui.Button(label=label, disabled=not 0 <= start < len(self.options))
                button.callback = partial(self.turn_page, start)
                self.add_item(button)

    async def turn_page(self, first: int, interaction: discord.Interaction) -> None:
        self.show_from(first)
        await interaction.response.edit_message(view=self)

    async def chosen(self, interaction: discord.Interaction) -> None:
        raise NotImplementedError


class PickMany(PagedMenu):
    """The same to choose several, or none. What was chosen in a part of the list stays when another one is shown. `picked`: what is chosen
    from the start."""

    def __init__(self, options: list[discord.SelectOption], what: str, picked=()):
        self.picked = set(picked)
        super().__init__(options, what)

    def show_from(self, first: int) -> None:
        super().show_from(first)
        self.menu = self.children[0]
        self.menu.min_values, self.menu.max_values = 0, len(self.menu.options)
        for option in self.menu.options:
            option.default = option.value in self.picked

    async def chosen(self, interaction: discord.Interaction) -> None:
        self.picked = self.picked - {option.value for option in self.menu.options} | set(interaction.data["values"])
        await interaction.response.defer()


def game_options(games: list[dict]) -> list[discord.SelectOption]:
    """The games, for a menu of them."""
    return [
        discord.SelectOption(
            label=" - ".join(filter(None, (game["name"], game.get("subtitle"))))[:100], value=game["id"],
            description=(game.get("description") or "")[:100] or None, emoji="🎮",
        )
        for game in games
    ]
