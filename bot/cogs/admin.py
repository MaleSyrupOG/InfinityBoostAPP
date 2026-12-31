from contextlib import nullcontext
import logging

import discord
import looks
from discord.ext import commands
from cogs.base import BaseCog, is_admin, refused
from cogs.orders import add_how_to_pay, add_payment_deadline, asks_for_gold, sent_button
from gold import (
    STAYED, WITHOUT_CODE, CodeView, GiveBackView, GiverView, OtherGoldView, ReturnView, ask_first, ask_for_code, ask_if_it_is_other_gold,
    ask_to_give_back, ask_to_return, ask_who_gave_it, nothing_to_return, refusal, write_down,
)
from gold_by_mail import ArrivedView, what_arrived
from paid_to_advertiser import named
from service_prices import add_team
from discord import app_commands
from addon_text import FIELD
from config import Config
from roll_embed import local_time, order_price
from ticket_access import kind_of_ticket, saved_channel
from validation import as_text, validate_order_number
from wording import counted, percent

logger = logging.getLogger(__name__)

NOT_READ = "The API does not answer. Please try again later."


def add_orders(embed: discord.Embed, stats: dict) -> None:
    """How many orders there are, as /admin stats, /admin summary and /report say it. With every status, or they would not
    add up."""
    embed.add_field(name="Total Orders", value=f"{sum(stats['counts'].values()):,}", inline=True)
    for status, look in looks.ORDER.items():
        embed.add_field(name=look.name, value=f"{look.icon} {stats['counts'][status]:,}", inline=True)
    embed.add_field(name="Value of Completed Orders", value=f"{stats['completed_gold']:,}g", inline=True)


def add_earnings(embed: discord.Embed, stats: dict) -> None:
    """What came in, and what the platform keeps of the completed orders: the figure of the web. Only for the admins, and not
    for /report, which the whole channel reads."""
    embed.add_field(name="Gold Received", value=f"{stats['gold_received']:,}g", inline=True)
    embed.add_field(name="Platform Earnings", value=f"{stats['platform_earnings']:,}g", inline=True)


def where_the_gold_is(order: dict, cancelled: dict) -> str | None:
    """Of an order that was cancelled now and that its advertiser collects, or did, in the words of the web. `cancelled`: the answer of
    the API. Only for whoever cancelled it: the customer does not read what was kept."""
    who = cancelled.get("collected_by")
    if who and who["has"]:
        return (
            f"{named(who['name'])} has the {who['has']:,}g of the customer. An admin of the payments writes it down when they hand it over, and then "
            "gives it back."
        )
    if who and cancelled["kept"]:
        return f"{named(who['name'])} kept {cancelled['kept']:,}g of it. The customer gets all of the {order['gold_paid']:,}g back."
    return None


class AdminCog(BaseCog):
    def __init__(self, bot):
        self.bot = bot
        self.api = bot.shared_api

    admin_group = app_commands.Group(
        name="admin",
        description="Admin commands",
        default_permissions=discord.Permissions(administrator=True),
        guild_only=True
    )

    @admin_group.command(name="orders", description="View all orders")
    @is_admin()
    @app_commands.checks.cooldown(3, 30.0)
    @app_commands.describe(status="Filter by status")
    @app_commands.choices(status=[app_commands.Choice(name=look.name, value=status) for status, look in looks.ORDER.items()])
    async def view_orders(self, interaction: discord.Interaction, status: str = None):
        await interaction.response.defer(ephemeral=True)

        answer = await self.api.staff_orders(interaction.user.id, status)
        if await refused(interaction, answer, NOT_READ):
            return
        orders = answer["orders"]

        if not orders:
            await interaction.followup.send("No orders found.", ephemeral=True)
            return

        embed = discord.Embed(
            title="Orders" + (f" ({looks.of(status).name})" if status else ""),
            color=discord.Color.blue()
        )

        for order in orders[:15]:
            booster = "Unassigned" if not order.get("booster_id") else "Assigned"
            embed.add_field(
                name=f"{looks.of(order['status']).icon} {order['order_number']}",
                value=(
                    f"**{as_text(order['service_name'])}**\n"
                    f"Customer: {as_text(order['customer_name'])}\n"
                    f"Total: {order_price(order)}\n"
                    f"Booster: {booster}"
                ),
                inline=True
            )

        await interaction.followup.send(embed=embed, ephemeral=True)

    @admin_group.command(name="assign", description="Assign a booster to an order")
    @is_admin()
    @app_commands.checks.cooldown(3, 30.0)
    @app_commands.describe(
        order_number="Order number (e.g., WOW-0001)",
        booster="The booster to assign"
    )
    async def assign_booster(
        self,
        interaction: discord.Interaction,
        order_number: str,
        booster: discord.Member
    ):
        await interaction.response.defer()

        order_number = validate_order_number(order_number)
        if not order_number:
            await interaction.followup.send("Invalid order number format. Expected e.g. WOW-0001.", ephemeral=True)
            return

        booster_cog, ticket_channel = self.bot.get_cog("BoosterCog"), None
        async with booster_cog.opening_ticket(order_number) if booster_cog else nullcontext():
            # Read now: whoever was opening its ticket can have started it
            order = await self.api.get_order(order_number)
            if not order:
                await interaction.followup.send("Order not found.", ephemeral=True)
                return

            # Update order with booster
            result = await self.api.assign_booster(
                order_number, str(booster.id),
                "in_progress" if order["status"] == "confirmed" else order["status"], interaction.user.id,
            )

            if await refused(interaction, result, "Failed to assign booster.", public=True):
                return

            # Its ticket, as from the web: opened, or with the booster who had the order out of it
            now = await self.api.get_order(order_number)
            if booster_cog and now:
                try:
                    ticket_channel = await booster_cog.match_ticket(
                        interaction.guild, now, booster, former_id=order.get("booster_discord_id"),
                    )
                except discord.HTTPException as e:  # the check of the orders tries it again
                    logger.warning("[Admin] Could not match the ticket of %s: %s", order_number, e)

        embed = discord.Embed(
            title="Booster Assigned",
            description=f"**{as_text(booster.display_name)}** has been assigned to order **{order_number}**",
            color=discord.Color.green()
        )
        if ticket_channel:
            embed.add_field(name="Ticket Channel", value=ticket_channel.mention, inline=False)
        elif now and now["status"] == "pending":
            embed.add_field(name="Ticket Channel", value="It opens when the order is paid, and then it starts.", inline=False)

        await interaction.followup.send(embed=embed)

        # The backend tells the booster, the customer and whoever had the order. The ticket calls the two of them.

    @admin_group.command(name="confirm", description="Confirm payment received for an order")
    @is_admin()
    @app_commands.checks.cooldown(3, 30.0)
    @app_commands.describe(
        order_number="Order number (e.g., WOW-0001)",
        gold_amount="Amount of gold received",
        character_received="Character that received the gold",
        realm_received="Realm of the receiving character",
        payment_method="How the gold was received",
        total_gold="Override total gold for this order (for price negotiations)",
        code="The code that came with the gold (PAY-...). Without it, the bot asks for it",
        given_by="Only if its advertiser collects or collected it: who gave you the gold"
    )
    @app_commands.choices(payment_method=[
        app_commands.Choice(name="Trade", value="trade"),
        app_commands.Choice(name="Mail", value="mail"),
        app_commands.Choice(name="Auction House", value="auction"),
        app_commands.Choice(name="Other", value="other")
    ], given_by=[
        app_commands.Choice(name="Its advertiser", value="advertiser"),
        app_commands.Choice(name="Its customer", value="customer")
    ])
    async def confirm_payment(
        self,
        interaction: discord.Interaction,
        order_number: str,
        gold_amount: int,
        character_received: str,
        realm_received: str,
        payment_method: str = "trade",
        total_gold: int = None,
        code: app_commands.Range[str, 1, 64] = None,
        given_by: str = None
    ):
        order_number = validate_order_number(order_number)
        if not order_number:
            await interaction.response.send_message("Invalid order number format. Expected e.g. WOW-0001.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)  # Discord waits three seconds, and the API can take more
        gold = await self.api.get_gold(order_number, interaction.user.id)
        if await refused(interaction, gold, NOT_READ):
            return

        # What the API saves. The code says whose the gold is: with it, nothing else has to be asked.
        sent = {
            "order_number": order_number,
            "gold_amount": gold_amount,
            "paid_by_discord_id": gold["customer_discord_id"],
            "character_received": character_received,
            "realm_received": realm_received,
            "payment_method": payment_method,
            "confirmed_by_discord_id": str(interaction.user.id),
            "notes": f"Confirmed by {interaction.user.display_name}",
            "payment_code": code,
            "without_code": False,
            "arrived_before": gold["gold_paid"],  # what they read here: another admin can write the same gold meanwhile
        }
        if total_gold is not None:
            sent["total_gold"] = total_gold
        if given_by:
            sent["given_by"] = given_by
        if gold.get("collected_by") and not given_by:
            await interaction.followup.send(embed=ask_who_gave_it(gold, sent), view=GiverView(self.api, gold, sent), ephemeral=True)
        elif (gold.get("seat") or {}).get("no_seat_left"):
            await interaction.followup.send(embed=ask_to_give_back(gold, sent), view=GiveBackView(self.api, gold, sent), ephemeral=True)
        elif code and (asks := ask_first(self.api, gold, sent)):
            await interaction.followup.send(**asks, ephemeral=True)
        elif code:
            await write_down(interaction, self.api, gold, sent)
        else:
            await interaction.followup.send(embed=ask_for_code(gold, sent), view=CodeView(self.api, gold, sent), ephemeral=True)

        # The backend tells the customer, also when it is only a part

    @admin_group.command(name="refund", description="Give back the gold of a cancelled order, or a part of a seat")
    @is_admin()
    @app_commands.checks.cooldown(3, 30.0)
    @app_commands.describe(order_number="Order number (e.g., WOW-0001)")
    async def refund_order(self, interaction: discord.Interaction, order_number: str):
        """The receipt of the web: the admin returns the gold in the game, and the customer confirms it with a code."""
        order_number = validate_order_number(order_number)
        if not order_number:
            await interaction.response.send_message("Invalid order number format. Expected e.g. WOW-0001.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)
        gold = await self.api.get_gold(order_number, interaction.user.id)
        if await refused(interaction, gold, NOT_READ):
            return
        if why := nothing_to_return(gold):
            await interaction.followup.send(why, ephemeral=True)
            return
        await interaction.followup.send(embed=ask_to_return(gold), view=ReturnView(self.api, gold), ephemeral=True)

    @admin_group.command(name="payments", description="View payment history for an order")
    @is_admin()
    @app_commands.checks.cooldown(3, 30.0)
    @app_commands.describe(order_number="Order number (e.g., WOW-0001)")
    async def view_payments(
        self,
        interaction: discord.Interaction,
        order_number: str
    ):
        order_number = validate_order_number(order_number)
        if not order_number:
            await interaction.response.send_message("Invalid order number format. Expected e.g. WOW-0001.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)
        result = await self.api.get_transactions(order_number, interaction.user.id)
        if await refused(interaction, result, NOT_READ):
            return

        embed = discord.Embed(
            title=f"Payment History: {order_number}",
            description=f"Total: {result['gold_paid']:,}g / {result['total_gold']:,}g",
            color=discord.Color.gold()
        )

        if not result["transactions"]:
            embed.add_field(name="No Payments", value="No payments recorded yet.", inline=False)
        else:
            for i, t in enumerate(result["transactions"][:10], 1):
                method = t.get("payment_method", "unknown").title()
                confirmed_at = local_time(t["confirmed_at"], "D") if t.get("confirmed_at") else "Unknown"
                booster = named(t["booster_discord_username"]) if t.get("booster_discord_username") else None  # of a payout
                to = as_text(t["character_received"] + "-" + t["realm_received"]) + (f" ({booster})" if booster else "")
                if booster and t["realm_received"] in ("N/A", "Deleted"):  # with a code, which does not say the character, or of a deleted account
                    to = booster
                elif t["type"] == "payment" and t["realm_received"] == "N/A":  # an admin confirmed it, and nobody wrote the character
                    to = "The platform"
                stayed = STAYED[t["notes"]] if t["realm_received"] == "N/A" and t.get("notes") in STAYED else None  # no character has it
                embed.add_field(
                    name=f"#{i} - {t['gold_amount']:,}g ({'Booster Payout' if t['type'] == 'payout' else t['type'].title()})",
                    value=f"{stayed}\nDate: {confirmed_at}" if stayed else
                          f"To: {to}\n"
                          f"Method: {method} | Date: {confirmed_at}" + (" | Without a code" if WITHOUT_CODE in (t.get("notes") or "") else ""),
                    inline=False
                )

        await interaction.followup.send(embed=embed, ephemeral=True)

    @admin_group.command(name="stats", description="View order statistics")
    @is_admin()
    @app_commands.checks.cooldown(3, 30.0)
    async def view_stats(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)

        stats = await self.api.order_stats(interaction.user.id)
        if await refused(interaction, stats, NOT_READ):
            return

        embed = discord.Embed(title="Order Statistics", color=discord.Color.gold())
        add_orders(embed, stats)
        add_earnings(embed, stats)

        await interaction.followup.send(embed=embed, ephemeral=True)

    @admin_group.command(name="cancel", description="Cancel an order")
    @is_admin()
    @app_commands.checks.cooldown(3, 30.0)
    @app_commands.describe(order_number="Order number to cancel", reason="Reason for cancellation")
    async def cancel_order(
        self,
        interaction: discord.Interaction,
        order_number: str,
        reason: app_commands.Range[str, 1, 1000] = None
    ):
        await interaction.response.defer()

        order_number = validate_order_number(order_number)
        if not order_number:
            await interaction.followup.send("Invalid order number format. Expected e.g. WOW-0001.", ephemeral=True)
            return

        order = await self.api.get_order(order_number)
        if not order:
            await interaction.followup.send("Order not found.", ephemeral=True)
            return

        # The history of the order keeps the reason and who wrote it. Its notes are what the customer asked for.
        result = await self.api.change_order(order_number, {"status": "cancelled", "reason": reason}, interaction.user.id)
        if await refused(interaction, result, "Failed to cancel order. Please try again.", public=True):
            return

        embed = discord.Embed(
            title="Order Cancelled",
            description=f"Order **{order_number}** has been cancelled.",
            color=looks.ORDER["cancelled"].color
        )
        if reason:
            embed.add_field(name="Reason", value=as_text(reason, FIELD), inline=False)

        await interaction.followup.send(embed=embed)
        if where := where_the_gold_is(order, result):
            await interaction.followup.send(where, ephemeral=True)

        # The check of the cancelled orders (tickets.py) closes the ticket and tells the customer and the boosters

    @admin_group.command(name="complete", description="Mark an order as completed")
    @is_admin()
    @app_commands.checks.cooldown(3, 30.0)
    @app_commands.describe(order_number="Order number to complete")
    async def complete_order(
        self,
        interaction: discord.Interaction,
        order_number: str
    ):
        await interaction.response.defer()

        order_number = validate_order_number(order_number)
        if not order_number:
            await interaction.followup.send("Invalid order number format. Expected e.g. WOW-0001.", ephemeral=True)
            return

        order = await self.api.get_order(order_number)
        if not order:
            await interaction.followup.send("Order not found.", ephemeral=True)
            return

        if order["status"] != "in_progress":
            await interaction.followup.send(
                "This order is not in progress. Only in-progress orders can be completed.",
                ephemeral=True
            )
            return

        result = await self.api.change_order(order_number, {"status": "completed"}, interaction.user.id)
        if await refused(interaction, result, "Failed to complete order. Please try again.", public=True):
            return

        embed = discord.Embed(
            title="Order Completed!",
            description=f"Order **{order_number}** has been marked as completed.",
            color=looks.ORDER["completed"].color
        )
        embed.add_field(name="Service", value=as_text(order["service_name"]), inline=True)
        if order.get("booster_discord_id"):
            embed.add_field(name="Booster", value=f"<@{order['booster_discord_id']}>", inline=True)

        await interaction.followup.send(embed=embed)

        # The backend tells the customer, and the ticket stays open for the payouts (webhook_handlers.py)

    @admin_group.command(name="setprice", description="Set the price for a custom order")
    @is_admin()
    @app_commands.checks.cooldown(3, 30.0)
    @app_commands.describe(
        order_number="Order number (e.g., WOW-0001)",
        gold_amount="Total gold price for this order"
    )
    async def set_price(
        self,
        interaction: discord.Interaction,
        order_number: str,
        gold_amount: int
    ):
        """Set the price for a custom order after negotiation."""
        # Discord waits three seconds for an answer, and the API can take longer.
        await interaction.response.defer(ephemeral=True)
        order_number = validate_order_number(order_number)
        if not order_number:
            await interaction.followup.send("Invalid order number format. Expected e.g. WOW-0001.", ephemeral=True)
            return
        order = await self.api.get_order(order_number)
        if not order:
            await interaction.followup.send("Order not found.", ephemeral=True)
            return

        if order["status"] not in ["pending", "confirmed"]:
            await interaction.followup.send(
                "Can only set price for pending or confirmed orders.",
                ephemeral=True
            )
            return

        # Update order with new price
        result = await self.api.change_order(order_number, {"total_gold": gold_amount}, interaction.user.id)
        if await refused(interaction, result, "Failed to update price."):
            return

        embed = discord.Embed(
            title="Price Set",
            description=f"Price for order **{order_number}** has been set.",
            color=discord.Color.green()
        )
        embed.add_field(name="Service", value=as_text(order["service_name"]), inline=True)
        embed.add_field(name="New Price", value=f"{gold_amount:,}g", inline=True)
        embed.add_field(name="Previous Price", value=order_price(order), inline=True)

        await interaction.followup.send(embed=embed, ephemeral=True)

        # Update the payment ticket channel if it exists
        if order.get("discord_channel_id"):
            try:
                ticket_channel = saved_channel(interaction.guild, order)
                if ticket_channel:
                    price_embed = discord.Embed(
                        title="Price Confirmed!",
                        description=f"The price for this order has been set to **{gold_amount:,}g**",
                        color=discord.Color.gold()
                    )
                    price_embed.add_field(name="Service", value=as_text(order["service_name"]), inline=False)
                    add_team(price_embed, order)
                    payment, view = await self.api.get_payment(order_number), None
                    # An order that is paid already, or whose payment was marked as sent, can get another price
                    to_pay = not payment or payment["left"] > 0
                    if to_pay and kind_of_ticket(ticket_channel, order_number) == "payment":
                        view = sent_button(order_number, order["customer_discord_id"], payment)
                        add_how_to_pay(price_embed, order_number, payment)
                    elif to_pay:  # its booster reads this ticket, and the code is not for them
                        price_embed.add_field(
                            name="📋 How to Pay", inline=False,
                            value=f"The steps are on [your order page]({Config.FRONTEND_URL}/lookup?order={order_number})",
                        )
                    # Read again: the first price is what starts the deadline.
                    add_payment_deadline(
                        price_embed, await self.api.get_order(order_number), has_button=view is not None and asks_for_gold(payment),
                    )
                    await ticket_channel.send(embed=price_embed, view=view)

                    # Ping the customer
                    customer_id = order.get("customer_discord_id")
                    if customer_id:
                        await ticket_channel.send(
                            f"<@{customer_id}> The price has been set!" + (" Please proceed with payment." if to_pay else "")
                        )
            except discord.Forbidden:
                logger.warning("No permission to update ticket channel for price set")
            except discord.HTTPException as e:
                logger.error("Discord error updating ticket channel: %s", e)
            except Exception as e:
                logger.error("Error updating ticket channel: %s", e)
        # The backend tells the customer in private, also when a price changes

    @admin_group.command(name="payout", description="Record a payout to a booster for an order")
    @is_admin()
    @app_commands.checks.cooldown(3, 30.0)
    @app_commands.describe(
        order_number="Order number (e.g., WOW-0001)",
        gold_amount="Amount of gold paid to booster",
        booster_character="Booster's character that received the gold",
        booster_realm="Realm of the booster's character",
        booster="Only for an old order that names no booster: who did it, and gets this gold"
    )
    async def record_payout(
        self,
        interaction: discord.Interaction,
        order_number: str,
        gold_amount: int,
        booster_character: str,
        booster_realm: str,
        booster: discord.User = None  # and not a member: they can have left the server
    ):
        order_number = validate_order_number(order_number)
        if not order_number:
            await interaction.response.send_message("Invalid order number format. Expected e.g. WOW-0001.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)  # Discord waits three seconds, and the API can take more
        order = await self.api.get_order(order_number)
        if not order:
            await interaction.followup.send("Order not found.", ephemeral=True)
            return

        if not order.get("booster_discord_id") and order["status"] != "completed":
            await interaction.followup.send("This order has no booster assigned.", ephemeral=True)
            return

        if order.get("required_boosters", 1) > 1 or (await self.api.get_group(order_number) or {}).get("boosters"):
            await interaction.followup.send(
                "Use Booster Payouts in the admin panel. Each booster confirms their own payout code.",
                ephemeral=True,
            )
            return
        ledger = await self.api.get_transactions(order_number, interaction.user.id)
        if await refused(interaction, ledger, NOT_READ):
            return
        booster_earnings, before = order["booster_earnings"], sum(
            one["gold_amount"] for one in ledger["transactions"] if one["type"] == "payout")

        # Create payout transaction record
        transaction_data = {
            "order_number": order_number,
            "gold_amount": gold_amount,
            "type": "payout",
            "character_received": booster_character,
            "realm_received": booster_realm,
            "confirmed_by_discord_id": str(interaction.user.id),
            "notes": f"Payout to booster for order {order_number}",
            "arrived_before": before,
        }
        if booster:
            transaction_data["booster_discord_id"] = str(booster.id)

        async def record(event: discord.Interaction) -> bool:
            """As write_down: False if the API refused it."""
            # Without a booster it is sent too: the API says that one is missing only if there is nothing else to say
            result = await self.api.create_transaction(transaction_data)
            if not result or "error" in result:
                # Without an answer it can have been saved
                reason, is_over = refusal(result["error"]) if result else ("Failed to record payout.", True)
                await event.followup.send(reason, ephemeral=True)
                return is_over

            embed = discord.Embed(
                title="Booster Payout Recorded",
                description=f"Payout recorded for order **{order_number}**",
                color=discord.Color.green()
            )
            embed.add_field(name="Amount Paid", value=f"{gold_amount:,}g", inline=True)
            embed.add_field(name="Booster Payout", value=f"{booster_earnings:,}g", inline=True)
            embed.add_field(name="Sent To", value=as_text(f"{booster_character}-{booster_realm}"), inline=True)
            embed.add_field(name="Booster", value=f"<@{booster.id if booster else order['booster_discord_id']}>", inline=True)

            await event.followup.send(embed=embed, ephemeral=True)
            return True

        if before:
            await interaction.followup.send(
                embed=ask_if_it_is_other_gold(order_number, before, f"{gold_amount:,}g paid to its booster"),
                view=OtherGoldView(self.api, record), ephemeral=True)
        else:
            await record(interaction)

        # The backend tells the booster

    @admin_group.command(name="arrived", description="Write down the gold that the addon saw in your mail")
    @is_admin()
    @app_commands.checks.cooldown(3, 30.0)
    @app_commands.describe(code="What /ib arrived gives in the game. If it is longer than what Discord takes, paste it on the website")
    async def arrived(self, interaction: discord.Interaction, code: app_commands.Range[str, 1, 6000]):
        """It says what each mail would do, and writes down only the ones that the admin chooses."""
        await interaction.response.defer(ephemeral=True)
        answer = await self.api.what_arrived(code, interaction.user.id)
        if await refused(interaction, answer, NOT_READ):
            return
        view = ArrivedView(self.api, answer)
        await interaction.followup.send(**what_arrived(answer), view=view, ephemeral=True)

    @admin_group.command(name="summary", description="View the figures and the best boosters")
    @is_admin()
    @app_commands.checks.cooldown(3, 30.0)
    async def view_summary(self, interaction: discord.Interaction):
        """Generate a performance summary with top boosters."""
        await interaction.response.defer(ephemeral=True)

        stats = await self.api.order_stats(interaction.user.id)
        if await refused(interaction, stats, NOT_READ):
            return

        # An order names only the leader of its team, with the gold of all of it: the API knows who earned what
        top_boosters = await self.api.top_boosters(interaction.user.id)

        embed = discord.Embed(
            title="Performance Summary", description=f"All time, as of {discord.utils.format_dt(discord.utils.utcnow(), 'f')}",
            color=discord.Color.gold(),
        )
        add_orders(embed, stats)
        add_earnings(embed, stats)
        rate = stats["completion_rate"]  # of the ones that ended, as in Revenue & Trends. None: none has
        embed.add_field(name="Completion Rate", value="—" if rate is None else percent(rate), inline=True)

        # Top boosters leaderboard
        if top_boosters:
            leaderboard = []
            medals = ["🥇", "🥈", "🥉"]
            for i, row in enumerate(top_boosters):
                medal = medals[i] if i < 3 else "▫️"
                name = as_text(discord.utils.escape_markdown(row["discord_username"]))
                count = counted(row["orders"], "order")
                leaderboard.append(f"{medal} **{name}** - {count} ({row['gold']:,}g)")

            embed.add_field(name="Top Boosters", value="\n".join(leaderboard), inline=False)
        else:
            nobody = "*No completed orders yet*" if top_boosters is not None else "*Could not read it. Try again later*"
            embed.add_field(name="Top Boosters", value=nobody, inline=False)

        await interaction.followup.send(embed=embed, ephemeral=True)


async def setup(bot):
    await bot.add_cog(AdminCog(bot))
