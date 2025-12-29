import discord
from discord.ext import commands
from discord import app_commands
import aiohttp
from config import Config


class ServicesCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.api_url = Config.API_URL
        # Backend uses uppercase enum values
        self.category_emojis = {
            "MYTHIC_PLUS": "🔑",
            "RAID": "⚔️",
            "PVP": "🏆",
            "LEVELING": "📈",
            "BUNDLES": "📦",
        }
        self.category_names = {
            "MYTHIC_PLUS": "Mythic+ Dungeons",
            "RAID": "Raid Boosts",
            "PVP": "PvP Services",
            "LEVELING": "Leveling",
            "BUNDLES": "Bundles & Deals",
        }

    async def fetch_services(self, category: str = None) -> list:
        """Fetch services from the API."""
        try:
            params = {"active_only": "true"}
            if category:
                params["category"] = category

            async with aiohttp.ClientSession() as session:
                async with session.get(
                    f"{self.api_url}/services",
                    params=params
                ) as resp:
                    if resp.status == 200:
                        return await resp.json()
                    return []
        except Exception as e:
            print(f"Error fetching services: {e}")
            return []

    async def fetch_bundles(self, region: str = "eu") -> list:
        """Fetch bundles from the API."""
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(
                    f"{self.api_url}/marketing/bundles",
                    params={"region": region}
                ) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        bundles = data.get("bundles", [])
                        # Filter to only active bundles
                        return [b for b in bundles if b.get("is_active", True)]
                    return []
        except Exception as e:
            print(f"Error fetching bundles: {e}")
            return []

    def format_gold(self, amount: int) -> str:
        """Format gold amount for display."""
        if amount >= 1000000:
            return f"{amount / 1000000:.1f}M"
        elif amount >= 1000:
            return f"{amount / 1000:.0f}K"
        return str(amount)

    @app_commands.command(name="services", description="Browse available boosting services")
    @app_commands.describe(category="Filter by category")
    @app_commands.choices(category=[
        app_commands.Choice(name="Mythic+", value="MYTHIC_PLUS"),
        app_commands.Choice(name="Raids", value="RAID"),
        app_commands.Choice(name="PvP", value="PVP"),
        app_commands.Choice(name="Leveling", value="LEVELING"),
        app_commands.Choice(name="Bundles & Deals", value="BUNDLES"),
    ])
    async def services(self, interaction: discord.Interaction, category: str = None):
        await interaction.response.defer(ephemeral=True)

        # Handle bundles separately
        if category == "BUNDLES":
            bundles = await self.fetch_bundles()
            embed = discord.Embed(
                title="📦 Bundles & Deals",
                description="Save gold with our special bundle packages!",
                color=discord.Color.purple()
            )
            if bundles:
                for bundle in bundles:
                    price_eu = self.format_gold(bundle.get("price_eu", 0))
                    price_us = self.format_gold(bundle.get("price_us", 0))
                    discount = ""
                    if bundle.get("discount_type") == "percentage":
                        discount = f" (-{bundle.get('discount_value', 0)}%)"
                    elif bundle.get("discount_type") == "fixed":
                        discount = f" (-{self.format_gold(bundle.get('discount_value', 0))}g)"
                    embed.add_field(
                        name=f"{bundle['name']}{discount}",
                        value=f"**{price_eu}g** EU / **{price_us}g** US\n_{bundle.get('description', '')[:60]}_",
                        inline=False
                    )
            else:
                embed.description = "No bundles available at the moment."
            embed.set_footer(text="Visit infinityboost.me/bundles to order")
            view = ServiceCategoryView(self)
            await interaction.followup.send(embed=embed, view=view, ephemeral=True)
            return

        services = await self.fetch_services(category)

        if not services:
            embed = discord.Embed(
                title="No Services Available",
                description="No services are currently available. Please check back later.",
                color=discord.Color.red()
            )
            await interaction.followup.send(embed=embed, ephemeral=True)
            return

        if category:
            # Show services for a specific category
            emoji = self.category_emojis.get(category, "🎮")
            cat_name = self.category_names.get(category, category.title())

            embed = discord.Embed(
                title=f"{emoji} {cat_name}",
                color=discord.Color.gold()
            )

            for service in services:
                price_eu = self.format_gold(service.get("price_eu", 0))
                price_us = self.format_gold(service.get("price_us", 0))
                embed.add_field(
                    name=service["name"],
                    value=f"{price_eu}g EU / {price_us}g US\n{service.get('description', '')[:50]}",
                    inline=True
                )
        else:
            # Show all categories with their services
            embed = discord.Embed(
                title="Available Services",
                description="Select a category to view our services and pricing.",
                color=discord.Color.gold()
            )

            # Group services by category
            by_category = {}
            for service in services:
                cat = service.get("category", "other")
                if cat not in by_category:
                    by_category[cat] = []
                by_category[cat].append(service)

            for cat_key, cat_services in by_category.items():
                emoji = self.category_emojis.get(cat_key, "🎮")
                cat_name = self.category_names.get(cat_key, cat_key.title())
                services_text = "\n".join([f"• {s['name']}" for s in cat_services[:4]])
                if len(cat_services) > 4:
                    services_text += f"\n• +{len(cat_services) - 4} more..."
                embed.add_field(
                    name=f"{emoji} {cat_name}",
                    value=services_text or "No services",
                    inline=True
                )

            # Add bundles section
            bundles = await self.fetch_bundles()
            if bundles:
                bundles_text = "\n".join([f"• {b['name']}" for b in bundles[:3]])
                if len(bundles) > 3:
                    bundles_text += f"\n• +{len(bundles) - 3} more..."
                embed.add_field(
                    name="📦 Bundles & Deals",
                    value=bundles_text,
                    inline=True
                )

        embed.set_footer(text="Use /order to place an order | Prices in WoW Gold")

        # Add category selection dropdown
        view = ServiceCategoryView(self)
        await interaction.followup.send(embed=embed, view=view, ephemeral=True)


class ServiceCategoryView(discord.ui.View):
    def __init__(self, cog: ServicesCog):
        super().__init__(timeout=300)
        self.cog = cog

    @discord.ui.select(
        placeholder="Select a category...",
        options=[
            discord.SelectOption(label="Mythic+ Dungeons", value="MYTHIC_PLUS", emoji="🔑"),
            discord.SelectOption(label="Raid Boosts", value="RAID", emoji="⚔️"),
            discord.SelectOption(label="PvP Services", value="PVP", emoji="🏆"),
            discord.SelectOption(label="Leveling", value="LEVELING", emoji="📈"),
            discord.SelectOption(label="Bundles & Deals", value="BUNDLES", emoji="📦"),
        ]
    )
    async def category_select(self, interaction: discord.Interaction, select: discord.ui.Select):
        category = select.values[0]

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
                    price_eu = self.cog.format_gold(bundle.get("price_eu", 0))
                    price_us = self.cog.format_gold(bundle.get("price_us", 0))
                    discount = ""
                    if bundle.get("discount_type") == "percentage":
                        discount = f" (-{bundle.get('discount_value', 0)}%)"
                    elif bundle.get("discount_type") == "fixed":
                        discount = f" (-{self.cog.format_gold(bundle.get('discount_value', 0))}g)"
                    embed.add_field(
                        name=f"{bundle['name']}{discount}",
                        value=f"**{price_eu}g** EU / **{price_us}g** US\n_{bundle.get('description', '')[:60]}_",
                        inline=False
                    )
            else:
                embed.description = "No bundles available at the moment."
            embed.set_footer(text="Visit infinityboost.me/bundles to order")
            await interaction.response.edit_message(embed=embed, view=self)
            return

        services = await self.cog.fetch_services(category)

        emoji = self.cog.category_emojis.get(category, "🎮")
        cat_name = self.cog.category_names.get(category, category.title())

        embed = discord.Embed(
            title=f"{emoji} {cat_name}",
            color=discord.Color.gold()
        )

        if services:
            for service in services:
                price_eu = self.cog.format_gold(service.get("price_eu", 0))
                price_us = self.cog.format_gold(service.get("price_us", 0))
                description = service.get("description", "")
                if len(description) > 60:
                    description = description[:60] + "..."
                embed.add_field(
                    name=service["name"],
                    value=f"**{price_eu}g** EU / **{price_us}g** US\n_{description}_",
                    inline=False
                )
        else:
            embed.description = "No services available in this category."

        embed.set_footer(text="Use /order to place an order")

        await interaction.response.edit_message(embed=embed, view=self)


async def setup(bot):
    await bot.add_cog(ServicesCog(bot))
