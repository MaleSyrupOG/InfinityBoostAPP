"""Advertiser cog for order booking and earnings management."""
import logging
import re

import discord
import looks
from cogs.base import BaseCog, RoleNeeded, has_admin_role, refused
from cogs.orders import receiver, went_on
from discord import app_commands
from datetime import datetime, timezone
from config import Config
from gold_by_mail import CopyButton
from hand_over import debt, in_a_list, its_button, the_gold_of
from pages import add_page
from roll_embed import order_price
from validation import as_text, validate_order_number
from wording import counted, region_and_faction

logger = logging.getLogger(__name__)

MOST = 20  # orders in one message: Discord takes 25 fields

# "Name-Realm (EU Horde)", or as it was asked for before: "Name - Realm (EU/Horde)". The region and the faction are in the last parentheses: a
# realm can have its own. Both are asked for, as in every other form: who receives the gold, and who can invite the customer in the game, depend
# on them. A name has no hyphen, and a realm can have one.
_CHARACTER = re.compile(
    r"(?P<name>[^-]+?)\s*-\s*(?P<realm>[^\s/(][^/]*?)\s*\(\s*(?P<region>EU|US|KR|TW)\s*[/ ]\s*(?P<faction>Alliance|Horde)\s*\)",
    re.IGNORECASE,
)


def _has_advertiser_role(member: discord.Member) -> bool:
    return any(role.id == Config.ADVERTISER_ROLE_ID for role in member.roles)


class BookOrderModal(discord.ui.Modal, title="Book Order for Customer"):
    """Modal for advertisers to book orders for customers."""

    def __init__(self, cog, collect: bool = False):
        """`collect`: whoever books it collects its gold. Discord takes five boxes, so the command asks for it."""
        super().__init__()
        self.cog = cog
        self.collect = collect

    customer_discord_id = discord.ui.TextInput(
        label="Customer Discord ID",
        placeholder="Right-click them, Copy User ID (e.g., 123456789012345678)",
        required=True,
        max_length=20
    )

    service_description = discord.ui.TextInput(
        label="Service Description",
        placeholder="e.g., Mythic+ 20, a PvP rating of 2100...",
        required=True,
        style=discord.TextStyle.paragraph,
        max_length=300
    )

    character_info = discord.ui.TextInput(
        label="Name-Realm (Region Faction)",
        placeholder="e.g., Brannor-Ragnaros (EU Horde)",
        required=True,
        max_length=100
    )

    total_gold = discord.ui.TextInput(
        label="Total",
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
                await interaction.followup.send("The total has to be more than 0g.", ephemeral=True)
                return
        except ValueError:
            await interaction.followup.send("Write the total as a number, for example 500000.", ephemeral=True)
            return

        # Gold amount max check (L6)
        if total_gold > 999_999_999:
            await interaction.followup.send("The total can be 999,999,999g at most.", ephemeral=True)
            return

        character = _CHARACTER.fullmatch(self.character_info.value.strip())
        if not character:
            await interaction.followup.send(
                "Write the character as `Name-Realm (EU Horde)`. The region is EU, US, KR or TW, and the faction Alliance or Horde.",
                ephemeral=True,
            )
            return
        character_name, character_realm = character["name"], character["realm"]
        region, faction = character["region"].lower(), character["faction"].lower()

        # Create order via API with advertiser_discord_id. It checks the customer, the character and the realm.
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
            "advertiser_discord_id": str(interaction.user.id),
            # An admin can be here without it: then the API asks for their permission, and pays them nothing.
            "is_advertiser": _has_advertiser_role(interaction.user),
            "advertiser_collects": self.collect,
        }

        result = await self.cog.api.create_order(order_data)

        if result and "error" not in result and (gone := went_on(result, "The", "Book it")):
            await interaction.followup.send(gone, ephemeral=True)
        elif result and "order_number" in result:
            total_gold = result["total_gold"]  # an admin can have changed the price of one that was made before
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
                            service_name=self.service_description.value,
                            total_gold=total_gold,
                            character_name=character_name,
                            character_realm=character_realm,
                            region=region
                        )
            except discord.Forbidden:
                logger.error("[Advertiser] No permission to create payment ticket")
            except discord.HTTPException as e:
                logger.error("[Advertiser] Discord error creating payment ticket: %s", e)
            except Exception as e:
                logger.error("[Advertiser] Could not create payment ticket: %s", e)
            if payment_channel is None:
                await self.cog.api.no_ticket(result["order_number"])

            # The rate that the order saved: the tier of the advertiser can change before they are paid.
            # An admin who is no advertiser books for the platform, and has none.
            rate = result["commission_rate_display"]
            cut = f"{result['advertiser_cut']:,}g ({rate})" if rate else None
            embed = discord.Embed(**looks.heading("order_made", "Order Booked"), timestamp=datetime.now(timezone.utc))
            embed.add_field(name="Order Number", value=result["order_number"], inline=True)
            embed.add_field(name="Total", value=f"{total_gold:,}g", inline=True)
            if gold := result.get("hand_over"):  # they collect it, and an admin gets the rest
                embed.add_field(name="Collect", value=f"{gold['price']:,}g with {receiver(gold['collect_with'])}", inline=False)
                embed.add_field(name="You Keep", value=cut, inline=True)
                embed.add_field(
                    name="Hand Over", inline=True,
                    value=f"{gold['left']:,}g to an admin, within 24 hours after your customer pays you. The order starts then. `/hand-over "
                          f"{result['order_number']}` says how, and with which code",
                )
            elif cut:
                embed.add_field(name="Commission", value=cut, inline=True)
            embed.add_field(name="Customer ID", value=self.customer_discord_id.value, inline=True)
            embed.add_field(name="Service", value=as_text(self.service_description.value, 100), inline=False)
            embed.add_field(name="Character", value=as_text(f"{character_name}-{character_realm} ({region_and_faction(region, faction)})"), inline=False)

            if payment_channel:
                embed.add_field(name="Payment Ticket", value=payment_channel.mention, inline=False)
                embed.set_footer(text="Your customer reads there how to pay it.")
            else:
                embed.set_footer(text="Its payment ticket could not be opened. The admins know it, and your customer can pay from the page of the order.")

            await interaction.followup.send(embed=embed, ephemeral=True)
        else:
            await interaction.followup.send(
                result["error"] if result and "error" in result
                else "The server does not answer, so the order may be booked already. Look in `/my-ad-orders` before you book it again.",
                ephemeral=True
            )


class Advertiser(BaseCog):
    """Advertiser commands for booking orders and viewing earnings."""

    def __init__(self, bot):
        self.bot = bot
        self.api = bot.shared_api

    def is_advertiser(self, member: discord.Member) -> bool:
        """Can they use these commands? With the Advertiser role, or as an admin."""
        if not member:
            return False
        return _has_advertiser_role(member) or has_admin_role(member)

    @app_commands.command(name="book-order", description="Book an order for a customer (advertisers)")
    @app_commands.guild_only()
    @app_commands.checks.cooldown(1, 30.0)
    @app_commands.describe(collect="Do you collect the gold yourself? An admin has to allow it")
    async def book_order(self, interaction: discord.Interaction, collect: bool = False):
        """Open modal to book an order for a customer."""
        if not self.is_advertiser(interaction.user):
            await interaction.response.send_message(str(RoleNeeded("Advertiser")), ephemeral=True)
            return

        modal = BookOrderModal(self, collect)
        await interaction.response.send_modal(modal)

    @app_commands.command(name="my-ad-orders", description="View the orders that you have booked (advertisers)")
    @app_commands.guild_only()
    @app_commands.checks.cooldown(2, 15.0)
    async def my_ad_orders(self, interaction: discord.Interaction):
        """View orders created by this advertiser."""
        if not self.is_advertiser(interaction.user):
            await interaction.response.send_message(str(RoleNeeded("Advertiser")), ephemeral=True)
            return

        await interaction.response.defer(ephemeral=True)

        orders = await self.api.get_advertiser_orders(str(interaction.user.id))
        if await refused(interaction, orders):
            return

        if not orders:
            await interaction.followup.send(
                "You have not booked any order yet. Use `/book-order` to create one.",
                ephemeral=True
            )
            return

        embed = discord.Embed(
            title="My Orders",
            color=discord.Color.gold(),
            timestamp=datetime.now(timezone.utc)
        )

        for order in orders[:10]:  # Show last 10
            cut = f"{order['advertiser_cut']:,}g"
            if order["status"] != "cancelled":
                cut += f" ({order['commission_rate_display']})"
            if state := looks.COMMISSION.get(order["commission_state"]):
                kept = (order.get("hand_over") or {}).get("kept")  # said in its own line
                is_part = 0 < order["commission_paid"] < order["advertiser_cut"] and not kept
                cut += f" · {state}" + (f", and {order['commission_paid']:,}g of it is paid" if is_part else "")
            to_do = in_a_list(order)
            embed.add_field(
                name=f"{looks.of(order['status']).icon} {order['order_number']}",
                value=f"**{as_text(order['service_name'], 50)}**\n"
                      f"Status: {looks.for_customer(order)}\n"
                      f"Total: {order_price(order)} | Commission: {cut}" + (f"\n{to_do}" if to_do else ""),
                inline=False
            )

        add_page(embed, "/advertiser/orders", "All of them are in {}")
        await interaction.followup.send(embed=embed, ephemeral=True)

    @app_commands.command(name="ad-earnings", description="View your commissions, your rate and your tier (advertisers)")
    @app_commands.guild_only()
    @app_commands.checks.cooldown(2, 15.0)
    async def ad_earnings(self, interaction: discord.Interaction):
        """View earnings summary."""
        if not self.is_advertiser(interaction.user):
            await interaction.response.send_message(str(RoleNeeded("Advertiser")), ephemeral=True)
            return

        await interaction.response.defer(ephemeral=True)

        earnings = await self.api.get_advertiser_earnings(str(interaction.user.id))
        if await refused(interaction, earnings):
            return

        if not earnings:
            await interaction.followup.send("You have earned nothing yet. Use `/book-order` to book an order.", ephemeral=True)
            return

        embed = discord.Embed(
            title="Earnings",
            color=discord.Color.green(),
            timestamp=datetime.now(timezone.utc)
        )
        embed.add_field(name="Total Orders", value=str(earnings.get("total_orders", 0)), inline=True)
        embed.add_field(name="Completed", value=str(earnings.get("completed_orders", 0)), inline=True)
        embed.add_field(name="\u200b", value="\u200b", inline=True)  # spacer

        for state, name in looks.COMMISSION.items():
            embed.add_field(name=name, value=f"{earnings['commissions'][state]:,}g", inline=True)
        owes, theirs = earnings.get("owes", 0), earnings.get("to_hand_over") or {"gold": 0, "orders": 0}
        if theirs["orders"]:
            embed.add_field(
                name="To Hand Over", inline=False,
                value=f"{theirs['gold']:,}g, {counted(theirs['orders'], 'order')}. `/hand-over` says which",
            )
        if owes:
            embed.add_field(name="What You Owe", value=debt(owes, earnings.get("pay_back_to")), inline=False)

        embed.add_field(
            name="Your Rate", value=f"{earnings['current_rate_display']} of the gold paid ({as_text(earnings['current_tier'])})", inline=False,
        )
        if above := earnings["next_tier"]:
            embed.add_field(
                name="Next Tier", inline=False,
                value=f"{as_text(above['name'])} ({above['rate_display']}): {above['how_to_reach']}. {above['what_counts']}",
            )

        embed.set_footer(text="Each order keeps the rate of the day it was booked")
        await interaction.followup.send(embed=embed, ephemeral=True)

    @app_commands.command(name="hand-over", description="The gold that you collect for an order: how much, to whom and until when")
    @app_commands.guild_only()
    @app_commands.checks.cooldown(5, 30.0)
    @app_commands.describe(order_number="Order number (e.g., WOW-0001). Without it, all the orders whose gold you have or have to collect")
    async def hand_over(self, interaction: discord.Interaction, order_number: str = None):
        """It asks for no role: the API looks at whose the order is, and they can have lost it with the gold in their hands."""
        await interaction.response.defer(ephemeral=True)
        person = str(interaction.user.id)
        if order_number:
            number = validate_order_number(order_number)
            if not number:
                await interaction.followup.send("Invalid order number format. Expected e.g. WOW-0001.", ephemeral=True)
                return
            order = await self.api.get_hand_over(number, person)
            if await refused(interaction, order):
                return
            view = its_button(self.api, number, order)
            await interaction.followup.send(embed=the_gold_of(number, order), ephemeral=True, **({"view": view} if view else {}))
            return

        answer = await self.api.gold_to_hand_over(person)
        if await refused(interaction, answer):
            return
        orders, earnings = answer["orders"], await self.api.get_advertiser_earnings(person) or {}
        owes = debt(earnings["owes"], earnings["pay_back_to"]) if earnings.get("owes") else None
        if not orders:
            await interaction.followup.send(
                " ".join(filter(None, ["You have no gold of a customer to collect or to hand over.", owes])), ephemeral=True,
            )
            return
        embed = discord.Embed(title="The Gold That You Collect", description=owes, color=discord.Color.gold())
        for order in orders[:MOST]:
            embed.add_field(name=order["order_number"], value=in_a_list(order), inline=False)
        if len(orders) > MOST:
            add_page(embed, "/advertiser/orders", f"{len(orders) - MOST} more are in {{}}")
        more = {}
        if any(order["hand_over"]["state"] == "to_hand_over" for order in orders):
            more["view"] = discord.ui.View(timeout=600).add_item(CopyButton(self.api))
        await interaction.followup.send(embed=embed, ephemeral=True, **more)


async def setup(bot):
    await bot.add_cog(Advertiser(bot))
