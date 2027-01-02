import asyncio
import logging
from collections.abc import Callable

import aiohttp
import discord
from cogs.base import BaseCog
from discord import app_commands
from config import Config
from menus import PagedMenu, game_options
from service_prices import NOT_SOLD, REGIONS, TIER_DISCOUNT, WHOLE_TEAM, embed_price, nothing_sold, with_team
from talk import NO_ANSWER
from validation import as_text
from wording import percent

logger = logging.getLogger(__name__)


def _footer(text: str, listed: list[dict]) -> str:
    """What is said once for the page: in each service it would not fit."""
    notes = [WHOLE_TEAM] if any(sold["required_boosters"] > 1 for sold in listed) else []
    return " · ".join([text, *notes, TIER_DISCOUNT])


# Discord refuses an embed with more than 25 fields or 6,000 characters. The line that says how many are left out is
# written after the list, and takes less than 80.
MAX_FIELDS, MAX_LISTED = 25, 6000 - 80


def add_all(embed: discord.Embed, sold: list[dict], written: Callable[[dict], tuple[str, str]]) -> None:
    """The services, bundles or games that fit, and how many are left out. `written` gives the name and the text of one.

    The footer has to be there already: it counts too.
    """
    for one in sold:
        name, value = written(one)
        if len(embed.fields) == MAX_FIELDS or len(embed) + len(name) + len(value) > MAX_LISTED:
            rest = f"These are the first {len(embed.fields)} of {len(sold)}. The others are on the website."
            embed.description = "\n".join(filter(None, (embed.description, rest)))
            return
        embed.add_field(name=name, value=value, inline=False)


BUNDLES = {"slug": "BUNDLES", "name": "Bundles", "icon": "📦"}  # they have no category, on the web either


class ServicesCog(BaseCog):
    def __init__(self, bot):
        self.bot = bot

    async def category_menu(self, game_id: str | None) -> "ServiceCategoryView | str":
        """The menu with what is sold now: the categories of the web that have a service, and the bundles if there is one. Or why there is none."""
        categories = await self.bot.shared_api.fetch_categories(game_id)
        if categories is None:
            return NO_ANSWER
        bundles = await self.fetch_bundles()
        if bundles is None and not categories:
            return NO_ANSWER
        sold = [*categories, *([BUNDLES] if bundles else [])]
        return ServiceCategoryView(self, sold, game_id=game_id) if sold else nothing_sold()

    async def fetch_games(self) -> list:
        """Fetch active games from the API."""
        try:
            async with self.bot.api_client.session.get("/games") as resp:
                if resp.status == 200:
                    return await resp.json()
                return []
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.warning("API connection error fetching games: %s", e)
            return []
        except Exception as e:
            logger.error("Error fetching games: %s", e)
            return []

    async def fetch_bundles(self, region: str = "eu") -> list | None:
        """The bundles that are sold now. None if the API fails."""
        try:
            async with self.bot.api_client.session.get(
                "/marketing/bundles",
                params={"region": region},
            ) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    bundles = data.get("bundles", [])
                    # Filter to only active bundles
                    return [b for b in bundles if b.get("is_active", True)]
                return None
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.warning("API connection error fetching bundles: %s", e)
            return None
        except Exception as e:
            logger.error("Error fetching bundles: %s", e)
            return None

    @staticmethod
    def _written_game(game: dict) -> tuple[str, str]:
        subtitle = game.get("subtitle")
        name = f"{game['name']} - {subtitle}" if subtitle else game["name"]
        return as_text(name), as_text((game.get("description") or "")[:80]) or "Browse services"

    @app_commands.command(name="services", description="See what we sell, with its prices")
    @app_commands.checks.cooldown(2, 15.0)
    async def services(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)

        games = await self.fetch_games()

        if len(games) <= 1:
            # Without a game to choose, straight to the categories. None configured: the services of all of them.
            game = games[0] if games else None
            view = await self.category_menu(game["id"] if game else None)
            if isinstance(view, str):
                await interaction.followup.send(view, ephemeral=True)
                return
            embed = discord.Embed(
                title=f"🎮 {self._written_game(game)[0]}" if game else "Services",
                description="Choose a category to see its services and their prices.",
                color=discord.Color.gold(),
            )
            await interaction.followup.send(embed=embed, view=view, ephemeral=True)
            return

        # Multiple games: show game selection
        embed = discord.Embed(
            title="🎮 Choose a Game",
            description="Choose the game you want to browse services for.",
            color=discord.Color.gold(),
        )
        add_all(embed, games, self._written_game)

        view = GameSelectView(self, games)
        await interaction.followup.send(embed=embed, view=view, ephemeral=True)


class GameSelectView(PagedMenu):
    """Dropdown to select a game before browsing categories."""

    def __init__(self, cog: ServicesCog, games: list):
        self.cog = cog
        super().__init__(game_options(games), "Choose a game")

    async def chosen(self, interaction: discord.Interaction):
        await interaction.response.defer()  # Discord waits three seconds, and the API can take more
        view = await self.cog.category_menu(interaction.data["values"][0])
        if isinstance(view, str):
            await interaction.edit_original_response(content=view, embed=None, view=None)
            return

        embed = discord.Embed(
            title="Choose a Category",
            description="Choose a category to see its services and their prices.",
            color=discord.Color.gold(),
        )
        embed.set_footer(text="Use /order to order")

        await interaction.edit_original_response(embed=embed, view=view)


class ServiceCategoryView(discord.ui.View):
    def __init__(self, cog: ServicesCog, categories: list[dict], game_id: str | None = None):
        super().__init__(timeout=300)
        self.cog = cog
        self.game_id = game_id
        self.categories = {category["slug"]: category for category in categories}

        options = [
            discord.SelectOption(label=category["name"], value=slug, emoji=category["icon"])
            for slug, category in self.categories.items()
        ]

        select = discord.ui.Select(placeholder="Choose a category...", options=options)
        select.callback = self.category_select
        self.add_item(select)

    def _written_bundle(self, bundle: dict) -> tuple[str, str]:
        price = " / ".join(
            f"**{bundle[f'price_{region}']:,}g** {region.upper()}"
            for region in REGIONS if bundle.get(f"price_{region}")
        ) or NOT_SOLD
        discount = ""
        if bundle.get("discount_type") == "percentage":
            discount = f" (-{percent(bundle.get('discount_value', 0))})"
        elif bundle.get("discount_type") == "flat":
            discount = f" (-{bundle.get('discount_value', 0):,}g)"
        return with_team(as_text(f"{bundle['name']}{discount}"), bundle), f"{price}\n_{as_text(bundle.get('description', '')[:60])}_"

    @staticmethod
    def _written_service(service: dict) -> tuple[str, str]:
        description = service.get("description", "")
        if len(description) > 60:
            description = description[:60] + "..."
        runs = "\nSold in its runs: `/raids`" if service["is_raid"] else ""
        return with_team(as_text(service["name"]), service), f"{embed_price(service)}{runs}\n_{as_text(description)}_"

    async def category_select(self, interaction: discord.Interaction):
        await interaction.response.defer()  # Discord waits three seconds, and the API can take more
        category = self.categories[interaction.data["values"][0]]
        title = f"{category['icon']} {as_text(category['name'])}"

        # Handle bundles separately
        if category is BUNDLES:
            bundles = await self.cog.fetch_bundles()
            embed = discord.Embed(
                title=title,
                description="Several services together, for less than each one on its own.",
                color=discord.Color.purple()
            )
            embed.set_footer(text=_footer(f"Order them in Bundles, on {Config.FRONTEND_URL}/services", bundles or []))
            if bundles:
                add_all(embed, bundles, self._written_bundle)
            else:
                embed.description = NO_ANSWER if bundles is None else "There are no bundles now."
            await interaction.edit_original_response(embed=embed, view=self)
            return

        services = await self.cog.bot.shared_api.fetch_services(game_id=self.game_id, category=category["slug"])

        embed = discord.Embed(title=title, color=discord.Color.gold())

        embed.set_footer(text=_footer("Use /order to order", services or []))
        if services:
            add_all(embed, services, self._written_service)
        else:
            embed.description = NO_ANSWER if services is None else "Nothing of this category is sold now."

        await interaction.edit_original_response(embed=embed, view=self)


async def setup(bot):
    await bot.add_cog(ServicesCog(bot))
