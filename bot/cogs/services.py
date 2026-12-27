import asyncio
import logging

import aiohttp
import discord
from discord.ext import commands
from cogs.base import BaseCog
from discord import app_commands
from config import Config
from service_prices import NOT_SOLD, REGIONS, TIER_DISCOUNT, WHOLE_TEAM, embed_price, with_team

logger = logging.getLogger(__name__)


def _footer(text: str, listed: list[dict]) -> str:
    """What is said once for the page: in each service it would not fit."""
    notes = [WHOLE_TEAM] if any(sold["required_boosters"] > 1 for sold in listed) else []
    return " · ".join([text, *notes, TIER_DISCOUNT])


# Discord refuses an embed with more than 25 fields or 6,000 characters. The footer and the line that says how many
# are left out are written after the list.
MAX_FIELDS, MAX_LISTED = 25, 5600


class ServicesCog(BaseCog):
    def __init__(self, bot):
        self.bot = bot
        # Backend uses uppercase enum values
        self.category_emojis = {
            "MYTHIC_PLUS": "\U0001f511",
            "RAID": "\u2694\ufe0f",
            "PVP": "\U0001f3c6",
            "LEVELING": "\U0001f4c8",
            "BUNDLES": "\U0001f4e6",
        }
        self.category_names = {
            "MYTHIC_PLUS": "Mythic+ Dungeons",
            "RAID": "Raid Boosts",
            "PVP": "PvP Services",
            "LEVELING": "Leveling",
            "BUNDLES": "Bundles & Deals",
        }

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

    async def fetch_bundles(self, region: str = "eu") -> list:
        """Fetch bundles from the API."""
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
                return []
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.warning("API connection error fetching bundles: %s", e)
            return []
        except Exception as e:
            logger.error("Error fetching bundles: %s", e)
            return []

    def format_gold(self, amount: int) -> str:
        """Format gold amount for display."""
        if amount >= 1000000:
            return f"{amount / 1000000:.1f}M"
        elif amount >= 1000:
            return f"{amount / 1000:.0f}K"
        return str(amount)

    @app_commands.command(name="services", description="Browse available boosting services")
    @app_commands.checks.cooldown(2, 15.0)
    async def services(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)

        games = await self.fetch_games()

        if not games:
            # No games configured: fall back to showing all services without game filter
            embed = discord.Embed(
                title="Available Services",
                description="Select a category to view our services and pricing.",
                color=discord.Color.gold(),
            )
            view = ServiceCategoryView(self, game_id=None)
            await interaction.followup.send(embed=embed, view=view, ephemeral=True)
            return

        if len(games) == 1:
            # Only one game: skip game selection, go straight to categories
            game = games[0]
            label = game["name"]
            if game.get("subtitle"):
                label += f" - {game['subtitle']}"
            embed = discord.Embed(
                title=f"🎮 {label}",
                description="Select a category to view our services and pricing.",
                color=discord.Color.gold(),
            )
            view = ServiceCategoryView(self, game_id=game["id"])
            await interaction.followup.send(embed=embed, view=view, ephemeral=True)
            return

        # Multiple games: show game selection
        embed = discord.Embed(
            title="🎮 Select a Game",
            description="Choose the game you want to browse services for.",
            color=discord.Color.gold(),
        )
        for game in games:
            subtitle = game.get("subtitle", "")
            desc = game.get("description", "")[:80] or "Browse services"
            embed.add_field(
                name=f"{game['name']}{f' - {subtitle}' if subtitle else ''}",
                value=desc,
                inline=False,
            )

        view = GameSelectView(self, games)
        await interaction.followup.send(embed=embed, view=view, ephemeral=True)


class GameSelectView(discord.ui.View):
    """Dropdown to select a game before browsing categories."""

    def __init__(self, cog: ServicesCog, games: list):
        super().__init__(timeout=300)
        self.cog = cog

        options = []
        for game in games[:25]:
            label = game["name"]
            subtitle = game.get("subtitle", "")
            if subtitle:
                label = f"{label} - {subtitle}"
            desc = (game.get("description") or "")[:100]
            options.append(
                discord.SelectOption(
                    label=label[:100],
                    value=game["id"],
                    description=desc or None,
                    emoji="🎮",
                )
            )

        select = discord.ui.Select(placeholder="Choose a game...", options=options)
        select.callback = self.game_selected
        self.add_item(select)

    async def game_selected(self, interaction: discord.Interaction):
        game_id = interaction.data["values"][0]

        embed = discord.Embed(
            title="Select a Category",
            description="Choose a category to view services and pricing.",
            color=discord.Color.gold(),
        )
        embed.set_footer(text="Use /order to place an order | Prices in WoW Gold")

        view = ServiceCategoryView(self.cog, game_id=game_id)
        await interaction.response.edit_message(embed=embed, view=view)


class ServiceCategoryView(discord.ui.View):
    def __init__(self, cog: ServicesCog, game_id: str | None = None):
        super().__init__(timeout=300)
        self.cog = cog
        self.game_id = game_id

        options = [
            discord.SelectOption(label="Mythic+ Dungeons", value="MYTHIC_PLUS", emoji="🔑"),
            discord.SelectOption(label="Raid Boosts", value="RAID", emoji="⚔️"),
            discord.SelectOption(label="PvP Services", value="PVP", emoji="🏆"),
            discord.SelectOption(label="Leveling", value="LEVELING", emoji="📈"),
            discord.SelectOption(label="Bundles & Deals", value="BUNDLES", emoji="📦"),
        ]

        select = discord.ui.Select(placeholder="Select a category...", options=options)
        select.callback = self.category_select
        self.add_item(select)

    async def category_select(self, interaction: discord.Interaction):
        category = interaction.data["values"][0]

        # Handle bundles separately
        if category == "BUNDLES":
            bundles = await self.cog.fetch_bundles()
            embed = discord.Embed(
                title="📦 Bundles & Deals",
                description="Save gold with our special bundle packages!",
                color=discord.Color.purple()
            )
            if bundles:
                for bundle in bundles:
                    price = " / ".join(
                        f"**{self.cog.format_gold(bundle[f'price_{region}'])}g** {region.upper()}"
                        for region in REGIONS if bundle.get(f"price_{region}")
                    ) or NOT_SOLD
                    discount = ""
                    if bundle.get("discount_type") == "percentage":
                        discount = f" (-{bundle.get('discount_value', 0)}%)"
                    elif bundle.get("discount_type") == "flat":
                        discount = f" (-{self.cog.format_gold(bundle.get('discount_value', 0))}g)"
                    name = with_team(f"{bundle['name']}{discount}", bundle)
                    value = f"{price}\n_{bundle.get('description', '')[:60]}_"
                    if len(embed.fields) == MAX_FIELDS or len(embed) + len(name) + len(value) > MAX_LISTED:
                        embed.description += (
                            f"\nThese are the first {len(embed.fields)} of {len(bundles)}. "
                            "The others are on the website."
                        )
                        break
                    embed.add_field(name=name, value=value, inline=False)
            else:
                embed.description = "No bundles available at the moment."
            embed.set_footer(text=_footer("Visit infinityboost.me/bundles to order", bundles))
            await interaction.response.edit_message(embed=embed, view=self)
            return

        services = await self.cog.bot.shared_api.fetch_services(game_id=self.game_id, category=category)

        emoji = self.cog.category_emojis.get(category, "🎮")
        cat_name = self.cog.category_names.get(category, category.title())

        embed = discord.Embed(
            title=f"{emoji} {cat_name}",
            color=discord.Color.gold()
        )

        if services:
            for service in services:
                description = service.get("description", "")
                if len(description) > 60:
                    description = description[:60] + "..."
                embed.add_field(
                    name=with_team(service["name"], service),
                    value=f"{embed_price(service)}\n_{description}_",
                    inline=False
                )
        else:
            embed.description = "No services available in this category."

        embed.set_footer(text=_footer("Use /order to place an order", services))

        await interaction.response.edit_message(embed=embed, view=self)


async def setup(bot):
    await bot.add_cog(ServicesCog(bot))
