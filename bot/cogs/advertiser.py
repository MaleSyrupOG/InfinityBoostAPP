"""Advertiser cog for order booking and earnings management."""
import discord
from discord.ext import commands
from discord import app_commands
from datetime import datetime
import aiohttp
from config import Config


class AdvertiserAPIClient:
    """HTTP client for advertiser-specific API calls."""

    def __init__(self):
        self.base_url = Config.API_URL
        self.headers = {"X-Bot-Key": Config.BOT_API_KEY}

    async def create_order(self, order_data: dict) -> dict | None:
        """Create an order with advertiser_id set."""
        async with aiohttp.ClientSession() as session:
            try:
                async with session.post(
                    f"{self.base_url}/bot/orders",
                    json=order_data,
                    headers=self.headers
                ) as resp:
                    if resp.status == 200:
                        return await resp.json()
                    else:
                        error_text = await resp.text()
                        print(f"API Error: {resp.status} - {error_text}")
                        return None
            except Exception as e:
                print(f"API Connection Error: {e}")
                return None

    async def get_advertiser_orders(self, discord_id: str) -> list:
        """Get orders created by this advertiser."""
        async with aiohttp.ClientSession() as session:
            try:
                async with session.get(
                    f"{self.base_url}/bot/advertiser/orders/{discord_id}",
                    headers=self.headers
                ) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        return data.get("orders", [])
                    return []
            except Exception as e:
                print(f"API Connection Error: {e}")
                return []

    async def get_advertiser_earnings(self, discord_id: str) -> dict | None:
        """Get earnings summary for advertiser."""
        async with aiohttp.ClientSession() as session:
            try:
                async with session.get(
                    f"{self.base_url}/bot/advertiser/earnings/{discord_id}",
                    headers=self.headers
                ) as resp:
                    if resp.status == 200:
                        return await resp.json()
                    return None
            except Exception as e:
                print(f"API Connection Error: {e}")
                return None


class BookOrderModal(discord.ui.Modal, title="Book Order for Customer"):
    """Modal for advertisers to book orders for customers."""

    def __init__(self, cog):
        super().__init__()
        self.cog = cog

    customer_discord_id = discord.ui.TextInput(
        label="Customer Discord ID",
        placeholder="Right-click user -> Copy User ID (e.g., 123456789012345678)",
        required=True,
        max_length=20
    )

    service_description = discord.ui.TextInput(
        label="Service Description",
        placeholder="e.g., Mythic+20 carry, Heroic Raid, PvP 2100...",
        required=True,
        style=discord.TextStyle.paragraph,
        max_length=300
    )

    character_info = discord.ui.TextInput(
        label="Character Name - Realm (Region/Faction)",
        placeholder="e.g., CharName - Ragnaros (EU/Horde)",
        required=True,
        max_length=100
    )

    total_gold = discord.ui.TextInput(
        label="Total Gold Price",
        placeholder="e.g., 500000",
        required=True,
        max_length=15
    )

    notes = discord.ui.TextInput(
        label="Additional Notes (Optional)",
        placeholder="Any extra details about the order...",
        required=False,
        style=discord.TextStyle.paragraph,
        max_length=500
    )

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)

        try:
            # Parse gold amount
            gold_str = self.total_gold.value.replace(",", "").replace("g", "").replace("k", "000").strip()
            total_gold = int(gold_str)
            if total_gold <= 0:
                await interaction.followup.send("Invalid gold amount.", ephemeral=True)
                return
        except ValueError:
            await interaction.followup.send("Please enter a valid number for gold.", ephemeral=True)
            return

        # Parse character info: "CharName - Realm (Region/Faction)"
        char_info = self.character_info.value.strip()
        character_name = char_info
        character_realm = "Unknown"
        region = "eu"
        faction = "horde"

        if " - " in char_info:
            parts = char_info.split(" - ", 1)
            character_name = parts[0].strip()
            rest = parts[1].strip()

            if "(" in rest and ")" in rest:
                realm_part = rest.split("(")[0].strip()
                extra = rest.split("(")[1].replace(")", "").strip().upper()
                character_realm = realm_part

                if "/" in extra:
                    region_part, faction_part = extra.split("/", 1)
                    region = region_part.strip().lower()
                    faction = faction_part.strip().lower()
                elif extra in ["EU", "US", "KR", "TW"]:
                    region = extra.lower()
            else:
                character_realm = rest

        if region not in ["eu", "us", "kr", "tw"]:
            region = "eu"
        if faction not in ["alliance", "horde"]:
            faction = "horde"

        # Create order via API with advertiser_discord_id
        order_data = {
            "discord_id": self.customer_discord_id.value.strip(),
            "discord_username": f"Customer_{self.customer_discord_id.value.strip()[-4:]}",
            "discord_avatar": None,
            "service_name": f"[ADVERTISER] {self.service_description.value}",
            "character_name": character_name,
            "character_realm": character_realm,
            "region": region,
            "faction": faction,
            "notes": f"[Booked by advertiser: {interaction.user.name}]\n{self.notes.value or ''}",
            "total_gold": total_gold,
            "advertiser_discord_id": str(interaction.user.id)
        }

        result = await self.cog.api.create_order(order_data)

        if result and "order_number" in result:
            # Calculate advertiser cut
            advertiser_cut = int(total_gold * 0.30)

            # Create payment ticket for the customer
            payment_channel = None
            try:
                customer_id = self.customer_discord_id.value.strip()
                customer = interaction.guild.get_member(int(customer_id))
                if not customer:
                    customer = await interaction.guild.fetch_member(int(customer_id))

                if customer:
                    # Get OrdersCog to use its create_payment_ticket method
                    orders_cog = self.cog.bot.get_cog("OrdersCog")
                    if orders_cog:
                        payment_channel = await orders_cog.create_payment_ticket(
                            guild=interaction.guild,
                            order_number=result["order_number"],
                            customer=customer,
                            service_name=f"[ADVERTISER] {self.service_description.value}",
                            total_gold=total_gold,
                            character_name=character_name,
                            character_realm=character_realm,
                            region=region
                        )
                        print(f"[Advertiser] Created payment ticket for {result['order_number']}")
            except Exception as e:
                print(f"[Advertiser] Could not create payment ticket: {e}")

            embed = discord.Embed(
                title="Order Booked Successfully",
                color=discord.Color.green(),
                timestamp=datetime.utcnow()
            )
            embed.add_field(name="Order Number", value=result["order_number"], inline=True)
            embed.add_field(name="Total Gold", value=f"{total_gold:,}g", inline=True)
            embed.add_field(name="Your Cut (30%)", value=f"{advertiser_cut:,}g", inline=True)
            embed.add_field(name="Customer ID", value=self.customer_discord_id.value, inline=True)
            embed.add_field(name="Service", value=self.service_description.value[:100], inline=False)
            embed.add_field(name="Character", value=f"{character_name} - {character_realm} ({region.upper()}/{faction.capitalize()})", inline=False)

            if payment_channel:
                embed.add_field(name="Payment Channel", value=payment_channel.mention, inline=False)
                embed.set_footer(text="Payment ticket created. Customer will be contacted.")
            else:
                embed.set_footer(text="Order is pending payment from customer")

            await interaction.followup.send(embed=embed, ephemeral=True)
        else:
            await interaction.followup.send(
                "Failed to create order. Please try again or contact an admin.",
                ephemeral=True
            )


class Advertiser(commands.Cog):
    """Advertiser commands for booking orders and viewing earnings."""

    def __init__(self, bot):
        self.bot = bot
        self.api = AdvertiserAPIClient()

    def is_advertiser(self, member: discord.Member) -> bool:
        """Check if member has the Advertiser role."""
        if not member:
            return False
        return any(role.id == Config.ADVERTISER_ROLE_ID for role in member.roles) or \
               any(role.id == Config.ADMIN_ROLE_ID for role in member.roles)

    @app_commands.command(name="book-order", description="Book an order for a customer (Advertiser only)")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_messages=True)
    async def book_order(self, interaction: discord.Interaction):
        """Open modal to book an order for a customer."""
        if not self.is_advertiser(interaction.user):
            await interaction.response.send_message(
                "You need the Advertiser role to use this command.",
                ephemeral=True
            )
            return

        modal = BookOrderModal(self)
        await interaction.response.send_modal(modal)

    @app_commands.command(name="my-ad-orders", description="View orders you've booked (Advertiser only)")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_messages=True)
    async def my_ad_orders(self, interaction: discord.Interaction):
        """View orders created by this advertiser."""
        if not self.is_advertiser(interaction.user):
            await interaction.response.send_message(
                "You need the Advertiser role to use this command.",
                ephemeral=True
            )
            return

        await interaction.response.defer(ephemeral=True)

        orders = await self.api.get_advertiser_orders(str(interaction.user.id))

        if not orders:
            await interaction.followup.send(
                "You haven't booked any orders yet. Use `/book-order` to create one!",
                ephemeral=True
            )
            return

        embed = discord.Embed(
            title="Your Booked Orders",
            color=discord.Color.gold(),
            timestamp=datetime.utcnow()
        )

        for order in orders[:10]:  # Show last 10
            status_emoji = {
                "pending": "🟡",
                "confirmed": "🔵",
                "rolling": "🟣",
                "in_progress": "🔄",
                "completed": "✅",
                "cancelled": "❌"
            }.get(order.get("status", ""), "⚪")

            cut = int(order.get("gold_paid", 0) * 0.30)
            embed.add_field(
                name=f"{status_emoji} {order['order_number']}",
                value=f"**{order.get('service_name', '[Custom]')[:50]}**\n"
                      f"Total: {order.get('total_gold', 0):,}g | Your cut: {cut:,}g",
                inline=False
            )

        embed.set_footer(text="Use the web dashboard for full details")
        await interaction.followup.send(embed=embed, ephemeral=True)

    @app_commands.command(name="ad-earnings", description="View your advertiser earnings (Advertiser only)")
    @app_commands.guild_only()
    @app_commands.default_permissions(manage_messages=True)
    async def ad_earnings(self, interaction: discord.Interaction):
        """View earnings summary."""
        if not self.is_advertiser(interaction.user):
            await interaction.response.send_message(
                "You need the Advertiser role to use this command.",
                ephemeral=True
            )
            return

        await interaction.response.defer(ephemeral=True)

        earnings = await self.api.get_advertiser_earnings(str(interaction.user.id))

        if not earnings:
            await interaction.followup.send(
                "No earnings data found. Start booking orders with `/book-order`!",
                ephemeral=True
            )
            return

        embed = discord.Embed(
            title="Your Advertiser Earnings",
            color=discord.Color.green(),
            timestamp=datetime.utcnow()
        )
        embed.add_field(name="Total Orders", value=str(earnings.get("total_orders", 0)), inline=True)
        embed.add_field(name="Completed", value=str(earnings.get("completed_orders", 0)), inline=True)
        embed.add_field(name="\u200b", value="\u200b", inline=True)  # spacer

        embed.add_field(name="Total Earnings (30%)", value=f"{earnings.get('total_earnings', 0):,}g", inline=True)
        embed.add_field(name="Pending", value=f"{earnings.get('pending_earnings', 0):,}g", inline=True)
        embed.add_field(name="Unpaid", value=f"{earnings.get('unpaid', 0):,}g", inline=True)

        embed.set_footer(text="Earnings are 30% of completed order payments")
        await interaction.followup.send(embed=embed, ephemeral=True)


async def setup(bot):
    await bot.add_cog(Advertiser(bot))
