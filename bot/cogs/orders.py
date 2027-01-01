import asyncio
import logging
import re
import time
import uuid
from datetime import datetime, timezone

import aiohttp
import discord
import looks
from addon_text import FIELD
from discord.ext import commands
from cogs.base import BaseCog, is_booster_or_admin, refused
from discord import app_commands
from config import Config
from menus import PagedMenu, game_options
from pages import add_page
from paid_to_advertiser import IT_WAS_PAID, add_already_paid, collector, comes_back, named, paid_to, who_has_it
from raid_embed import about_a_seat
from roll_embed import NO_PRICE, local_time, order_price, requested_time
from service_prices import (
    REGIONS, add_team, add_total, balance_used, loyalty_notice, menu_price, nothing_sold, options_notice, raid_notice, with_team,
)
from talk import NO_ANSWER
from validation import as_text, validate_order_number
from views import AlreadyPaidButton, PaymentSentButton, PaymentSentView
from wording import counted, percent, region_and_faction

logger = logging.getLogger(__name__)

# It can be saved, with an answer that did not arrive: ordered again, there would be two
MAY_EXIST = "The server does not answer, so your order may be made already. Look in `/my-orders` before you order it again."
NO_ORDERS = "You have no orders yet. Use `/order` to create one."
FRIENDS_SHOWN = 5  # of the ones whose order has not come yet, in /referral: Discord takes 1024 characters in a field

ANOTHER_ONE = "Another Character Receives Your Gold"  # the title of what a payment ticket says then
# The titles of what the ticket of a seat says, and how its steps begin: the pass of every minute reads there what it said last (cogs/tickets.py)
WAIT_WITH_THE_GOLD, SEAT_IS_FREE, HOW_TO_PAY = "Wait, Do Not Send the Gold Yet", "Your Seat Is Free Again", "📋 How to Pay"
NOT_YET = "Do not send the gold yet"
MADE_IT_ALREADY = f"If you had made the trade already, press **{PaymentSentButton.LABEL}**: an admin looks for it."
# What comes after an order: the time to pay runs from the moment that somebody can be paid
PAY_IT = "Pay it in its ticket: it says which character gets the gold and until when."
WRITES_ITS_PRICE = "An admin writes its price in its ticket"
COSTS_NOTHING = "The total is 0g: there is no gold to trade now. An admin will review your order."  # a sale can take the whole price off


class RefundModal(discord.ui.Modal, title="Confirm Refund"):
    code = discord.ui.TextInput(label="Refund Code", placeholder="REF-…", max_length=64)

    def __init__(self, view):
        super().__init__(timeout=300)
        self.receipt = view
        self.title = f"Received {view.amount:,}g? Confirm"

    async def on_submit(self, interaction: discord.Interaction):
        view = self.receipt
        if interaction.user.id != view.owner_id:
            await interaction.response.send_message("Only the customer can confirm.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)
        try:
            status, data = await view.api.confirm_refund(
                view.number, str(interaction.user.id), self.code.value.strip()
            )
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError):
            await interaction.followup.send("Check /my-status before trying again.", ephemeral=True)
            return
        if status == 200:
            message = f"Refunded · {view.number} · {data['amount']:,}g. Receipt confirmed."
        else:
            message = {
                400: "Invalid refund code.",
                403: "Only the customer can confirm.",
                409: "No refund awaiting confirmation. Check /my-status.",
                410: "This code has expired. Ask an admin for a new one with /ticket.",
                429: "Too many attempts. Please wait a minute.",
            }.get(status, "Check /my-status before trying again.")
        await interaction.followup.send(message, ephemeral=True)


class RefundView(discord.ui.View):
    def __init__(self, api, owner_id, number, amount):
        super().__init__(timeout=600)
        self.api = api
        self.owner_id = owner_id
        self.number = number
        self.amount = amount

    @discord.ui.button(label="Confirm Refund", style=discord.ButtonStyle.success)
    async def confirm(self, interaction: discord.Interaction, button: discord.ui.Button):
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("Only the customer can confirm.", ephemeral=True)
            return
        await interaction.response.send_modal(RefundModal(self))


def customer_look(order: dict) -> tuple[str, str]:
    """The icon and the name of how an order is, for its customer: the booster's current step only while it is active."""
    status, look = order["status"], looks.of(order["status"])
    if status == "in_progress" and not order.get("seat"):
        name, icon = looks.STAGES.get(order.get("current_step") or "waiting", look[:2])
        return icon, name
    if order.get("seat") and status in ("confirmed", "in_progress"):
        return look.icon, looks.FOR_CUSTOMERS["reserved"] if status == "confirmed" else look.name
    # A part of a seat goes back once its raid run is closed. After that it is a completed order, and not one that was given back. The web has
    # this rule too (refundToShow in status.ts)
    if order.get("refund") and (status == "cancelled" or order["refund"]["status"] != "refunded"):
        return look.icon, f"{look.name} · {looks.REFUND[order['refund']['status']]}"
    return look.icon, looks.for_customer(order)


def team_reads(order: dict) -> str | None:
    """What a customer reads of the team that builds their order, as on its page (OrderLookup.tsx). Nothing once it plays: its
    stage says more."""
    if order["status"] == "rolling":
        return "Finding a team leader"
    if order["status"] == "confirmed":
        return {
            "assembling": "The leader is recruiting the team.", "ready": "Team ready to start",
        }.get(order.get("assembly_status"))
    return None


def asks_for_gold(payment: dict | None) -> bool:
    """Is there gold to send now, and somebody to send it to? `payment` (shared_api.get_payment) says it: asks_for_gold of the
    backend. Only then does a ticket have the button that says that it was sent."""
    return bool(payment and payment.get("left") and not payment.get("waits"))


def sent_button(order_number: str, customer_discord_id: int | str, payment: dict | None) -> discord.ui.View | None:
    """For every message that asks for the gold of an order in the ticket where it is paid. With the one that says that they had
    paid its advertiser, if an admin collects it now: add_how_to_pay says it. And for the one that says to wait with it: they can have made
    the trade before they read it."""
    view = PaymentSentView(order_number, str(customer_discord_id)) if asks_for_gold(payment) or (payment or {}).get("hold") else None
    if payment and payment.get("collected_by") and payment["collected_by"]["can_say_paid"]:
        view = view or discord.ui.View(timeout=None)
        view.add_item(AlreadyPaidButton(order_number, str(customer_discord_id)))
    return view


def add_payment_deadline(embed: discord.Embed, order: dict | None, *, has_button: bool = True) -> None:
    """Say until when the order can be paid, if the backend cancels it at the time saved in it.

    Nothing edits the message later, so it also says what stops the deadline and where to see a new one. `has_button`: the
    message has the one that says that the gold was sent.
    """
    if not order or not order.get("payment_due_at") or order["status"] != "pending" or order.get("gold_paid"):
        return
    due = datetime.fromisoformat(order["payment_due_at"]).replace(tzinfo=timezone.utc)
    where = "here, or on" if has_button else "on"
    embed.add_field(
        name="Pay Before",
        value=(
            f"{discord.utils.format_dt(due, 'f')} ({discord.utils.format_dt(due, 'R')})\n"
            "If no payment has arrived by then, and you have not said that you sent it, the order is cancelled automatically.\n"
            f"Already paid? Press **{PaymentSentButton.LABEL}** {where} [your order page]({Config.FRONTEND_URL}/lookup?order={order['order_number']}), "
            "which always shows the current deadline."
        ),
        inline=False,
    )


def where_they_play() -> discord.ui.Label:
    """The region and the faction, in one list: /schedule has the five boxes that Discord takes. Nothing is chosen before, or
    whoever does not look at it would be saved on the wrong side."""
    return discord.ui.Label(text="Region and Faction", component=discord.ui.Select(
        placeholder="Where does your character play?",
        options=[
            discord.SelectOption(label=region_and_faction(region, faction), value=f"{region}:{faction}")
            for region in REGIONS for faction in ("alliance", "horde")
        ],
    ))


def receiver(pay_to: dict) -> str:
    """The character that receives the gold of an order, as it is found in the game."""
    name = as_text(discord.utils.escape_markdown(f"{pay_to['character']}-{pay_to['realm']}"))
    return f"**{name}** ({region_and_faction(pay_to['region'], pay_to['faction'])})"


def add_how_to_pay(embed: discord.Embed, order_number: str, payment: dict | None, *, is_seat: bool = False) -> None:
    """The steps of the web to pay an order. Only for the ticket where its customer pays: `payment` (shared_api.get_payment)
    has the code that proves that the gold is theirs. None: the API does not say.

    While no character receives that gold, no time runs: the API gives no date then (add_payment_deadline), and `waits`. If its
    advertiser receives it they hand it to an admin, and if they did until now the customer can have paid them already."""
    payment = payment or {}
    if payment.get("hold"):
        embed.add_field(
            name=HOW_TO_PAY, inline=False,
            value=f"{NOT_YET}: somebody else says that they paid for the last seat that you can have. This ticket says it when it is free, and no time "
                  f"to pay runs meanwhile. {MADE_IT_ALREADY}",
        )
        return
    advertiser = collector(payment)
    whose = f", the character of {named(advertiser['name'])}, your advertiser" if advertiser else ""
    then = f"{named(advertiser['name'])} hands it to an admin, and your order starts then. Pay only this amount, and only to this character" \
        if advertiser else "An admin will confirm it. You can post a screenshot of the trade here, but you do not need one"
    if is_seat:
        then = "An admin will confirm it, and your seat is reserved then. It is not yours before that"
    add_already_paid(embed, payment.get("collected_by"))
    pay_to, code = payment.get("pay_to"), payment.get("code")
    where = "below, or on" if asks_for_gold(payment) else "on"
    steps = [
        f"Trade **{payment['left']:,}g** to {receiver(pay_to)}{whose}" if pay_to
        else "Wait here: an admin will tell you which character receives the gold"
        + (". Your time to pay starts then" if payment.get("waits") else ""),
        f"Whisper your payment code `{code}` during the trade" if code else "Whisper your payment code during the trade: your order page has it",
        f"Press **{PaymentSentButton.LABEL}** {where} [your order page]({Config.FRONTEND_URL}/lookup?order={order_number})",
        then,
    ]
    embed.add_field(name=HOW_TO_PAY, value="\n".join(f"{n}. {step}" for n, step in enumerate(steps, 1)), inline=False)


def how_its_payment_is(number: str, order: dict, payment: dict, not_to: str | None) -> tuple[str | None, dict] | None:
    """What the ticket of a payment says when that changes: who is called and the message. None if nobody pays there any more.
    `not_to`: whom it told the customer to pay until now."""
    if who := who_has_it(payment):  # they said it, or an admin did. Nobody has anything to do in the ticket
        text = comes_back(who) if order["status"] == "cancelled" else paid_to(who)
        return None, {"embed": discord.Embed(title=f"Paid to {as_text(who['name'])}", description=text, color=discord.Color.gold())}
    if payment.get("hold"):
        embed = discord.Embed(
            title=WAIT_WITH_THE_GOLD, color=discord.Color.gold(),
            description=f"{looks.WAIT_FOR_A_SEAT} You will read here if it is free. No time to pay runs meanwhile.\n\n{MADE_IT_ALREADY}",
        )
        return f"<@{order['customer_discord_id']}>", {"embed": embed, "view": sent_button(number, order["customer_discord_id"], payment)}
    if not payment.get("left"):
        return None
    if not (payment.get("pay_to") or not_to):
        if not order.get("seat"):
            return None
        embed = discord.Embed(  # it had to wait until now, and nobody can be paid
            title=SEAT_IS_FREE, color=discord.Color.gold(),
            description=f"The seat of order **{number}** is free. An admin will tell you which character receives its gold: do not send it before that. "
                        "Your time to pay starts then.",
        )
        return f"<@{order['customer_discord_id']}>", {"embed": embed}
    text = f"You can pay order **{number}** now."
    if not_to:
        former = named(not_to)
        text = f"Order **{number}** is paid to {receiver(payment['pay_to'])} now, and not to {former}." if payment.get("pay_to") else \
            f"Do not pay {former} for order **{number}**. An admin will tell you which character receives the gold."
    embed = discord.Embed(
        title=ANOTHER_ONE if not_to else "Where to Send Your Gold", description=text, color=discord.Color.gold(),
    )
    add_how_to_pay(embed, number, payment, is_seat=bool(order.get("seat")))
    add_payment_deadline(embed, order, has_button=asks_for_gold(payment))
    return f"<@{order['customer_discord_id']}>", {"embed": embed, "view": sent_button(number, order["customer_discord_id"], payment)}


def what_they_wrote(order: dict) -> str:
    """The notes of an order, without who booked it: the form of a booking writes that by itself, also when nobody asked for anything."""
    return re.sub(r"^\[Booked by (an admin|advertiser: .*)\]\n?", "", order.get("notes") or "", count=1, flags=re.M).strip()


def add_custom_request(embed: discord.Embed, order: dict) -> None:
    """Show the whole request of a custom order: its name is only the beginning, and there is no other description."""
    notes = what_they_wrote(order)
    if notes.startswith("Custom Request: "):
        # In the description because a field takes 1024 characters, and the form can send that many.
        embed.description += f"\n\n**Request**\n{as_text(notes.removeprefix('Custom Request: '), 1900)}"


def add_what_was_asked(embed: discord.Embed, order: dict) -> None:
    """For whoever does the order, or has to say if they do: what its customer wrote and when they want it, as on their pages of the web."""
    add_custom_request(embed, order)
    notes = what_they_wrote(order)
    if notes and not notes.startswith("Custom Request: "):
        embed.add_field(name="Notes", value=as_text(notes, FIELD), inline=False)
    if order.get("scheduled_for"):
        embed.add_field(name="Requested Time", value=requested_time(order["scheduled_for"]), inline=False)


def went_on(made: dict, whose: str = "Your", again: str = "Order") -> str | None:
    """What whoever orders reads if it was asked for before, its answer was lost and it is not new any more, as on the web (given_before): it was
    paid or it ended, and its ticket would ask for its gold again. None: it waits for its payment, or their balance pays it."""
    status = made.get("status", "pending")
    if status == "pending" or made.get("paid_with_balance") and status in ("confirmed", "rolling"):
        return None
    return (
        f"{whose} order **{made['order_number']}** was created, and it is {looks.of(status).name.lower()} now. "
        f"{again} again if you want another one."
    )


def _where(order: dict | None, region: str) -> str:
    """The side of the character too, if the API says how the order is."""
    return region_and_faction(order["region"], order["faction"]) if order else region.upper()


class OrdersCog(BaseCog):
    def __init__(self, bot):
        self.bot = bot
        self.api = bot.shared_api
        self.schedule_max_days = None  # the limit of the API, for the form of /schedule
        self._offer: tuple[discord.Message, dict] | None = None  # the message of the orders channel, and what it says
        self._looked_at = 0.0  # when the catalogue was read for it
        # Register persistent view
        self.bot.add_view(CreateOrderView(self))

    def cog_unload(self) -> None:
        logger.info("[Orders] OrdersCog unloading")

    async def create_payment_ticket(
        self,
        guild: discord.Guild,
        order_number: str,
        customer: discord.Member,
        service_name: str,
        total_gold: int,
        character_name: str,
        character_realm: str,
        region: str,
        again: bool = False
    ) -> discord.TextChannel | None:
        """Create a payment ticket for a pending order in WFPayment category. `again`: an admin sent it back to be paid."""
        if not Config.WFPAYMENT_CATEGORY_ID:
            return None

        category = guild.get_channel(Config.WFPAYMENT_CATEGORY_ID)
        if not category:
            logger.warning("[PaymentTicket] WFPayment category not found: <#%s>", Config.WFPAYMENT_CATEGORY_ID)
            return None

        # Create channel permissions - only customer and admin
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(read_messages=False),
            customer: discord.PermissionOverwrite(
                read_messages=True,
                send_messages=True,
                attach_files=True
            ),
            guild.me: discord.PermissionOverwrite(
                read_messages=True,
                send_messages=True,
                manage_channels=True
            )
        }

        # Add admin role permissions
        if Config.ADMIN_ROLE_ID:
            admin_role = guild.get_role(Config.ADMIN_ROLE_ID)
            if admin_role:
                overwrites[admin_role] = discord.PermissionOverwrite(
                    read_messages=True,
                    send_messages=True,
                    manage_channels=True
                )

        channel_name = f"payment-{order_number.lower()}"

        try:
            channel = await guild.create_text_channel(
                name=channel_name,
                category=category,
                overwrites=overwrites,
                reason=f"Payment ticket for {order_number}"
            )

            # A total of 0 is not always a price to set: a sale can take the whole price off. The API knows.
            # If it does not answer, the name says it: the form gives one of these and the web the other.
            order, view, advertiser = await self.api.get_order(order_number), None, None
            needs_price = (
                order.get("needs_price") if order else service_name.startswith("[CUSTOM]") or service_name == looks.CUSTOM_ORDER
            )

            if needs_price:
                # Custom order - price needs to be discussed
                embed = discord.Embed(
                    title=f"✨ Custom Order: {order_number}",
                    description=f"Hello {customer.mention},\n\nYour custom order has been created.",
                    color=discord.Color.purple()
                )
                embed.add_field(name="Request", value=as_text(service_name.removeprefix("[CUSTOM] "), FIELD), inline=False)
                embed.add_field(name="Character", value=as_text(f"{character_name}-{character_realm}"), inline=True)
                embed.add_field(name="Region", value=_where(order, region), inline=True)
                embed.add_field(name="Total", value=NO_PRICE, inline=True)
                embed.add_field(
                    name="📋 What Happens Next",
                    value=(
                        "1. An admin will review your request\n"
                        "2. We'll discuss the details here and set the price\n"
                        "3. You trade the gold and an admin confirms your payment\n"
                        "4. Boosters roll for your order, and a new ticket opens when one is assigned"
                    ),
                    inline=False
                )
                embed.set_footer(text="There is nothing to pay until the price is set.")
            else:
                # Standard order with fixed price
                embed, view, advertiser = await self._ask_to_pay(
                    order_number, order, customer, service_name=service_name, total_gold=total_gold,
                    character=f"{character_name}-{character_realm}", region=region, again=again,
                )

            await channel.send(embed=embed, view=view)

            # Ping admin. If its advertiser collects it, they have nothing to do yet
            if Config.ADMIN_ROLE_ID and not advertiser:
                if again:
                    task = "This order waits for its payment again."
                elif needs_price:
                    task = "New custom order. Set its price with `/admin setprice`."
                elif total_gold:
                    task = "New order that waits for its payment."
                else:
                    task = "New order with a total of 0g. Review it in the admin panel."
                await channel.send(f"<@&{Config.ADMIN_ROLE_ID}> {task}")

            # Update order with payment channel ID
            await self.api.update_order(order_number, {"discord_channel_id": str(channel.id)})

            logger.info("[PaymentTicket] Created payment ticket for %s: <#%s>", order_number, channel.id)
            return channel

        except discord.Forbidden:
            logger.warning("[PaymentTicket] Permission denied creating channel")
            return None
        except discord.HTTPException as e:
            logger.error("[PaymentTicket] Error creating ticket: %s", e)
            return None

    async def _ask_to_pay(
        self, order_number: str, order: dict | None, customer: discord.Member, *, service_name: str, total_gold: int,
        character: str, region: str, again: bool,
    ) -> tuple[discord.Embed, discord.ui.View | None, dict | None]:
        """What the ticket of a payment says: what was ordered, and how to pay it or why there is nothing to pay. With the button
        to say that it was sent, if there is something to send, and the advertiser who collects it, if it is not an admin. `order` is
        None if the API does not say how it is."""
        view = advertiser = None
        is_paid = bool(again and order and (order.get("gold_paid") or 0) >= order["total_gold"])  # also one that costs nothing
        title = "📦 Payment Under Review" if is_paid else "💰 Payment Required" if total_gold else "📦 Order Created"
        now = "Your order waits for its payment again." if again else \
            f"Your order has been created and is awaiting {'payment' if total_gold else 'review'}."
        embed = discord.Embed(
            title=f"{title}: {order_number}", description=f"Hello {customer.mention},\n\n{now}", color=discord.Color.gold(),
        )
        if order:  # its name is the one of its page. What was asked for can be longer
            service_name = order.get("service_name") or service_name
            add_custom_request(embed, order)
        embed.add_field(name="Service", value=as_text(service_name or looks.CUSTOM_ORDER), inline=True)
        # With balance, the staff has to know why less gold than the price arrives.
        add_total(embed, order if balance_used(order) else {"total_gold": total_gold})
        embed.add_field(name="Region", value=_where(order, region), inline=True)
        embed.add_field(name="Character", value=as_text(character), inline=False)
        add_team(embed, order)
        seat = order.get("seat") if order else None
        if seat:
            embed.add_field(name="Your Seat", value=about_a_seat(order), inline=False)
        if total_gold and not is_paid:
            payment = await self.api.get_payment(order_number)
            advertiser = collector(payment)
            if has_it := who_has_it(payment):  # they said it on the web before the ticket opened
                embed.add_field(name=f"Paid to {named(has_it['name'])}", value=paid_to(has_it), inline=False)
                return embed, None, advertiser
            view = sent_button(order_number, customer.id, payment)
            add_how_to_pay(embed, order_number, payment, is_seat=bool(seat))
            if not (payment or {}).get("hold"):
                add_payment_deadline(embed, order, has_button=asks_for_gold(payment))
        else:
            embed.add_field(
                name="📋 What Happens Next", inline=False,
                value="There is no gold to trade now. An admin is looking at its payment." if is_paid
                else COSTS_NOTHING,
            )
        return embed, view, advertiser

    async def ask_to_pay_again(self, channel: discord.TextChannel, order: dict, customer: discord.Member, **about) -> None:
        """The payment ticket of an order that waits for its payment again was still open: it says how it is now."""
        embed, view, _ = await self._ask_to_pay(order["order_number"], order, customer, again=True, **about)
        await channel.send(customer.mention, embed=embed, view=view)

    async def give_payment_ticket(self, interaction: discord.Interaction, order_number: str, **order) -> None:
        """The payment ticket of whoever has just ordered here, with its link. If it cannot be opened, because its category is full
        for example, they read it, and the backend tells the admins as with an order of the web."""
        channel = None
        try:
            channel = await self.create_payment_ticket(
                guild=interaction.guild, order_number=order_number, customer=interaction.user, **order,
            )
            if channel:
                await interaction.followup.send(
                    f"A payment ticket has been created for you: {channel.mention}", ephemeral=True,
                )
        except Exception as e:
            logger.error("[PaymentTicket] Could not give the ticket of %s: %s", order_number, e, exc_info=True)
        if channel is None:
            told = await self.api.no_ticket(order_number)
            who = "The admins know it and will write to you." if told and "error" not in told else "Please tell an admin with `/ticket`."
            page = f"[its page]({Config.FRONTEND_URL}/lookup?order={order_number})"
            # A custom order waits for its price, and another can cost nothing
            what_now = f"{page} says how to pay it." if order["total_gold"] else f"you can follow it on {page}."
            try:
                await interaction.followup.send(
                    f"The ticket of your order could not be opened. {who} The order is saved, and {what_now}", ephemeral=True,
                )
            except Exception as e:
                logger.warning("[PaymentTicket] Could not tell the customer of %s that it has no ticket: %s", order_number, e)

    @commands.Cog.listener()
    async def on_ready(self):
        """Send or update the Create Order embed on bot startup."""
        await self.setup_create_order_embed()

    async def setup_create_order_embed(self):
        """Setup the Create Order embed in the designated channel."""
        if not Config.CREATE_ORDER_CHANNEL_ID:
            return

        self._looked_at = time.monotonic()
        offer = self._what_we_sell(await self.api.fetch_categories())
        for guild in self.bot.guilds:
            channel = guild.get_channel(Config.CREATE_ORDER_CHANNEL_ID)
            if channel:
                # Check if we already have a create order message in this channel
                # Look for our existing message to avoid duplicates
                existing_message = None
                try:
                    async for message in channel.history(limit=50):
                        if message.author == self.bot.user and message.embeds:
                            for embed in message.embeds:
                                if embed.title and "Create Your Order" in embed.title:
                                    existing_message = message
                                    break
                        if existing_message:
                            break
                except Exception:
                    pass

                view = CreateOrderView(self)

                # Always delete old message and create fresh one to ensure buttons work
                if existing_message:
                    try:
                        await existing_message.delete()
                        logger.info("[Orders] Deleted old Create Order message")
                    except discord.HTTPException as e:
                        logger.warning("[Orders] Error deleting old message: %s", e)

                # Send new message with fresh view
                try:
                    self._offer = await channel.send(embed=offer, view=view), offer.to_dict()
                    logger.info("[Orders] Sent Create Order embed to %s", channel.mention)
                except discord.HTTPException as e:
                    logger.error("[Orders] Error sending embed: %s", e)
                break

    @staticmethod
    def _what_we_sell(sold: list[dict] | None) -> discord.Embed:
        """The message of the orders channel. Without the categories if the API does not say them, or there are none."""
        embed = discord.Embed(
            title="📦 Create Your Order",
            description=(
                "**📦 Browse Services**: choose from our catalog, with its prices.\n\n"
                "**✨ Custom Order**: say what you need, and an admin writes its price."
            ),
            color=discord.Color.gold()
        )
        if sold:
            embed.add_field(name="What We Sell", value="\n".join(f"{one['icon']} {as_text(one['name'])}" for one in sold), inline=False)
        return embed

    async def follow_the_catalogue(self) -> None:
        """The message of the orders channel names what is sold now. The loop of the raid runs calls this: nothing tells the bot that the
        catalogue has changed. It is read once a minute, and the message is written again only if it says something else."""
        if self._offer is None or time.monotonic() - self._looked_at < 60:
            return
        self._looked_at = time.monotonic()
        sold = await self.api.fetch_categories()
        if sold is None:
            return
        (message, says), offer = self._offer, self._what_we_sell(sold)
        if offer.to_dict() == says:
            return
        try:
            await message.edit(embed=offer)
            self._offer = message, offer.to_dict()
        except discord.NotFound:  # somebody deleted it. It is back when the bot starts
            self._offer = None

    @app_commands.command(name="order", description="Create an order")
    @app_commands.checks.cooldown(1, 30.0)
    async def create_order(self, interaction: discord.Interaction):
        await self.show_catalog(interaction, scheduled=False)

    async def show_catalog(self, interaction: discord.Interaction, *, scheduled: bool):
        await interaction.response.defer(ephemeral=True)
        if scheduled:
            # Asked here because the form cannot wait for it: Discord wants it within three seconds.
            # The last number stays if the API fails: somebody else may have the menu open.
            self.schedule_max_days = await self.api.get_schedule_max_days() or self.schedule_max_days
        games = await self.api.fetch_games()

        if not games or len(games) <= 1:
            # No games or single game: go straight to service selection
            game_id = games[0]["id"] if games else None
            services = await self.api.fetch_services(
                game_id=game_id, customer_discord_id=str(interaction.user.id)
            )

            if not services:
                await interaction.followup.send(NO_ANSWER if services is None else nothing_sold(), ephemeral=True)
                return

            await interaction.followup.send(**service_menu(self, services, scheduled=scheduled), ephemeral=True)
            return

        # Multiple games: show game selection first
        view = GameSelectForOrderView(self, games, scheduled=scheduled)
        embed = discord.Embed(
            title="🎮 Choose a Game",
            description="Choose the game you want to order a boost for:",
            color=discord.Color.gold()
        )
        await interaction.followup.send(embed=embed, view=view, ephemeral=True)

    @app_commands.command(name="my-status", description="See how your order goes")
    @app_commands.checks.cooldown(2, 15.0)
    @app_commands.describe(order_number="Your order number (e.g., WOW-0001)")
    async def check_status(self, interaction: discord.Interaction, order_number: str = None):
        await interaction.response.defer(ephemeral=True)

        if order_number:
            order_number = validate_order_number(order_number)
            if not order_number:
                await interaction.followup.send(
                    "Invalid order number format. Expected e.g. WOW-0001.", ephemeral=True,
                )
                return
            order = await self.api.read_order(order_number)
            if await refused(interaction, order):
                return

        else:
            orders = await self.api.list_orders(customer_discord_id=str(interaction.user.id))
            if not orders:
                await interaction.followup.send(NO_ORDERS, ephemeral=True)
                return
            order = orders[0]

        if order["customer_discord_id"] != str(interaction.user.id):
            await interaction.followup.send("This is not your order.", ephemeral=True)
            return
        if order.get("required_boosters", 1) > 1 and order.get("assembly_status"):
            group = await self.api.get_group(order["order_number"])
            if group:
                order = {**order, "filled_slots": group["filled_slots"], "assembly_status": group["assembly_status"]}
        embed = self.create_order_embed(order)
        refund = order.get("refund")
        if refund and refund["status"] == "awaiting_confirmation":
            view = RefundView(self.api, interaction.user.id, order["order_number"], refund["amount"])
            await interaction.followup.send(embed=embed, view=view, ephemeral=True)
        else:
            await interaction.followup.send(embed=embed, ephemeral=True)

    @app_commands.command(name="my-orders", description="View your orders")
    @app_commands.checks.cooldown(2, 15.0)
    async def my_orders(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)

        orders = await self.api.list_orders(customer_discord_id=str(interaction.user.id))

        if not orders:
            await interaction.followup.send(NO_ORDERS, ephemeral=True)
            return

        embed = discord.Embed(title="My Orders", color=discord.Color.blue())

        for order in orders[:10]:
            icon, status = customer_look(order)
            embed.add_field(
                name=f"{icon} {order['order_number']}",
                value=f"**{as_text(order['service_name'])}**\n{order_price(order)} | {status}",
                inline=True
            )

        await interaction.followup.send(embed=embed, ephemeral=True)

    @app_commands.command(name="profile", description="View your loyalty tier and your figures")
    @app_commands.checks.cooldown(2, 15.0)
    async def view_profile(self, interaction: discord.Interaction):
        """View customer profile with loyalty information."""
        await interaction.response.defer(ephemeral=True)

        profile = await self.api.get_profile(interaction.user.id)
        if await refused(interaction, profile):
            return

        embed = discord.Embed(
            title="🏅 Customer Profile",
            description=f"**{as_text(interaction.user.display_name)}**",
            color=discord.Color.from_str(profile["color"])
        )

        embed.add_field(name="Loyalty Tier", value=as_text(profile["tier"]), inline=True)
        embed.add_field(name="Current Discount", value=percent(profile["discount"]), inline=True)
        embed.add_field(name="\u200b", value="\u200b", inline=True)

        embed.add_field(name="Total Orders", value=str(profile["total_orders"]), inline=True)
        embed.add_field(name="Completed", value=str(profile["completed_orders"]), inline=True)
        embed.add_field(name="Gold of Completed Orders", value=f"{profile['total_gold_spent']:,}g", inline=True)

        if profile["next_tier"]:
            left, done, count = profile["orders_left"], int(profile["progress"] // 10), profile["orders_that_count"]
            embed.add_field(
                name="Next Tier", inline=False,
                value=f"{counted(left, 'more completed order')} to the {as_text(profile['next_tier'])} tier. {profile['what_counts']}"
                + (f". You have {count or 'none'} of them" if count < profile["completed_orders"] else ""),
            )
            embed.add_field(
                name="Progress", value=f"`{'█' * done}{'░' * (10 - done)}` {percent(int(profile['progress']))}", inline=False,
            )

        embed.set_thumbnail(url=interaction.user.display_avatar.url)

        await interaction.followup.send(embed=embed, ephemeral=True)

    @app_commands.command(name="referral", description="Get your code to bring a friend")
    @app_commands.checks.cooldown(2, 15.0)
    async def get_referral_code(self, interaction: discord.Interaction):
        """The code of whoever asks, and what it gives. The API says the rule: the owner changes it in the panel."""
        await interaction.response.defer(ephemeral=True)

        referral = await self.api.get_referral(interaction.user)
        if await refused(interaction, referral):
            return

        embed = discord.Embed(title="🎁 Bring a Friend", color=discord.Color.gold())
        if referral["reward"]:
            code = referral["referral_code"]
            embed.add_field(name="Your Link", value=referral["link"], inline=False)
            embed.add_field(name="Your Code", value=f"**`{code}`**", inline=False)
            rule = (
                "1. Share your link or your code with a friend\n"
                "2. Before their first order, they sign in on the website with your link, and have nothing to write. With the "
                f"code, they use `/apply-referral {code}` or write it on the website\n"
                f"3. The reward: **{referral['reward']}**\n\n"
            )
        else:
            rule = ""
        embed.add_field(name="How It Works", value=rule + referral["how_it_works"], inline=False)
        # Each code keeps what it promised the day that it was used, also if the owner changes the reward later.
        if used := referral["used"]:
            embed.add_field(
                name="The Code You Used", inline=False, value=f"It gave you {used['reward']:,}g"
                if used["claimed"] else f"Waiting for your order: {used['promise']}",
            )
        if referral["total_referrals"]:
            lines = [f"{referral['total_referrals']}, and you got {referral['total_reward']:,}g for them"]
            waiting = [friend for friend in referral["referrals"] if not friend["claimed"]]  # the newest one first
            if waiting:
                lines.append("Waiting for their order:")
                lines += [f"{as_text(discord.utils.escape_markdown(one['username']))}: {one['promise']}" for one in waiting[:FRIENDS_SHOWN]]
            if len(waiting) > FRIENDS_SHOWN:
                lines.append(f"and {len(waiting) - FRIENDS_SHOWN} more")
            embed.add_field(name="Your Friends", value="\n".join(lines), inline=False)
        if referral["reward"]:  # as the card of the web says it (FriendRewardCard.tsx)
            embed.add_field(
                name="Do You Bring Many Players?", inline=False,
                value=f"The [affiliate program]({Config.FRONTEND_URL}/affiliate) is a separate one: you earn a commission on the orders "
                      "that your customers make themselves, as balance for your own. Its code only works before their first order too.",
            )
        await interaction.followup.send(embed=embed, ephemeral=True)

    @app_commands.command(name="apply-referral", description="Use the code of a friend")
    @app_commands.checks.cooldown(1, 60.0)
    @app_commands.describe(code="The referral code you received")
    async def apply_referral_code(self, interaction: discord.Interaction, code: app_commands.Range[str, 1, 20]):
        """Use the code of a friend, before the first order."""
        await interaction.response.defer(ephemeral=True)

        used = await self.api.use_friend_code(interaction.user, code)
        if await refused(interaction, used, "The code was not used."):
            return

        embed = discord.Embed(**looks.heading("referral_reward", "Referral Code Applied"), description="The code of your friend is on your account.")
        embed.add_field(name="Your Reward", value=f"{used['reward']}\n{used['how_it_works']}", inline=False)
        await interaction.followup.send(embed=embed, ephemeral=True)

    # /confirm-payout REMOVED — duplicate of /confirm-payout in payments.py (same endpoint)

    @app_commands.command(name="my-payouts", description="View the payouts that wait for you to confirm them")
    @app_commands.checks.cooldown(2, 15.0)
    @app_commands.guild_only()
    @is_booster_or_admin()
    async def my_payouts(self, interaction: discord.Interaction):
        """The payouts that wait for a booster. Their totals are in /booster earnings."""
        await interaction.response.defer(ephemeral=True)

        pending = await self.api.get_pending_payments(str(interaction.user.id))
        if not pending:
            await interaction.followup.send(
                NO_ANSWER if pending is None else "No payout waits for you. What you have earned is in `/booster earnings`.", ephemeral=True)
            return

        embed = discord.Embed(
            title="Payouts to Confirm",
            description=(
                "Confirm each payout once you have its gold. Your totals, with what is confirmed already, are in "
                "`/booster earnings`."
            ),
            color=discord.Color.gold()
        )

        pending_total = sum(p.get("amount", 0) for p in pending)
        embed.add_field(name=f"Active Payouts ({len(pending)})", value=f"**Total Awaiting Confirmation: {pending_total:,}g**", inline=False)
        for p in pending[:5]:  # Show max 5 pending
            status = looks.PAYOUT.get(p.get("status"), looks.PAYOUT["pending"])
            if p.get("status") == "expired":
                status += ". Ask an admin for a new code with `/ticket`"
            lines = [f"Status: {status}"]
            if p.get("created_at"):
                lines.append(f"Created: {local_time(p['created_at'], 'D')}")
            embed.add_field(name=f"{p.get('amount', 0):,}g", value="\n".join(lines), inline=True)
        if len(pending) > 5:
            embed.add_field(name="\u200b", value=f"*...and {len(pending) - 5} more*", inline=False)

        embed.add_field(
            name="How to Confirm a Payout",
            value=(
                "1. An admin sends you the gold in the game\n"
                "2. You get a message with its payout code\n"
                "3. Once you have the gold, use `/confirm-payout <code>` or the button in the ticket of the order"
            ),
            inline=False
        )

        add_page(embed, "/booster/earnings")
        await interaction.followup.send(embed=embed, ephemeral=True)

    @app_commands.command(name="schedule", description="Order for a day and an hour (UTC)")
    @app_commands.checks.cooldown(2, 15.0)
    async def schedule_boost(self, interaction: discord.Interaction):
        await self.show_catalog(interaction, scheduled=True)

    def create_order_embed(self, order: dict) -> discord.Embed:
        status = order["status"]
        icon, label = customer_look(order)
        embed = discord.Embed(title=f"Order {order['order_number']}", color=looks.of(status).color)

        embed.add_field(name="Service", value=as_text(order["service_name"]), inline=True)
        embed.add_field(name="Status", value=f"{icon} {label}", inline=True)
        embed.add_field(name="Total", value=order_price(order), inline=True)
        if status == "pending" and order.get("needs_price"):
            embed.add_field(
                name="Awaiting Quote",
                value="An admin will review your request and set the price. There is nothing to pay yet.",
                inline=False,
            )
        elif looks.nothing_to_pay(order) and not order.get("paid_with_balance"):
            embed.add_field(name="What Happens Next", value=COSTS_NOTHING, inline=False)
        given_back = order.get("given_back") or 0
        if order.get("refund"):
            refund = order["refund"]
            detail = f"{refund['amount']:,}g"
            if refund["status"] == "awaiting_confirmation":
                detail += " · Confirm it once you have the gold in the game, with the code that an admin gave you in private."
            elif refund["status"] == "expired":
                detail += " · Ask an admin for another code with `/ticket`."
            embed.add_field(name="Refund", value=detail, inline=False)
            given_back -= refund["amount"] if refund["status"] == "refunded" else 0  # that line says it already
        if given_back > 0:  # by a dispute, or before the refund of above
            embed.add_field(name="Given Back", value=f"{given_back:,}g", inline=False)
        if who := who_has_it(order):  # its advertiser collects it, and no admin has all of its gold yet
            if status == "cancelled":
                embed.add_field(name="Gold With Your Advertiser", value=comes_back(who), inline=False)
            else:
                embed.add_field(name="Payment", value=f"{IT_WAS_PAID[0].upper()}{IT_WAS_PAID[1:]}.", inline=False)

        embed.add_field(name="Character", value=as_text(order["character_name"]), inline=True)
        embed.add_field(name="Realm", value=as_text(order["character_realm"]), inline=True)
        embed.add_field(name="Region", value=region_and_faction(order["region"], order["faction"]), inline=True)

        if order.get("seat"):
            embed.add_field(name="Your Seat", value=about_a_seat(order), inline=False)
        if order.get("scheduled_for"):
            embed.add_field(name="Requested Time", value=requested_time(order["scheduled_for"]))
        # Who does it, as on its page. Nobody does an order that was cancelled, and the boosters of a seat are the ones of its run.
        if status != "cancelled" and not order.get("seat"):
            required = order.get("required_boosters", 1)
            who = as_text(", ".join(order.get("booster_names") or []), 900) or "Not assigned yet"
            if required > 1:
                filled = order.get("filled_slots")
                lines = [f"{filled}/{required} boosters" if filled is not None else f"{required} boosters required", who, team_reads(order)]
                embed.add_field(name="Team", value="\n".join(filter(None, lines)), inline=True)
            else:
                embed.add_field(name="Booster", value=who, inline=True)

        if order.get("created_at"):
            embed.add_field(name="Created", value=local_time(order["created_at"]), inline=True)

        return embed


class CreateOrderView(discord.ui.View):
    """Persistent view with Create Order button."""

    def __init__(self, cog):
        super().__init__(timeout=None)  # Persistent view
        self.cog = cog

    @discord.ui.button(
        label="Browse Services",
        style=discord.ButtonStyle.success,
        emoji="📦",
        custom_id="create_order_button"
    )
    async def create_order_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.defer(ephemeral=True)
        games = await self.cog.api.fetch_games()

        if not games or len(games) <= 1:
            # No games or single game: go straight to service selection
            game_id = games[0]["id"] if games else None
            services = await self.cog.api.fetch_services(
                game_id=game_id, customer_discord_id=str(interaction.user.id)
            )

            if not services:
                await interaction.followup.send(NO_ANSWER if services is None else nothing_sold(), ephemeral=True)
                return

            await interaction.followup.send(**service_menu(self.cog, services), ephemeral=True)
            return

        # Multiple games: show game selection first
        view = GameSelectForOrderView(self.cog, games)
        embed = discord.Embed(
            title="🎮 Choose a Game",
            description="Choose the game you want to order a boost for:",
            color=discord.Color.gold()
        )
        await interaction.followup.send(embed=embed, view=view, ephemeral=True)

    @discord.ui.button(
        label="Custom Order",
        style=discord.ButtonStyle.primary,
        emoji="✨",
        custom_id="custom_order_button"
    )
    async def custom_order_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        """Open custom order modal for services not in the list."""
        try:
            logger.info("[CustomOrder] Button clicked by %s", interaction.user.id)
            modal = CustomOrderModal(self.cog)
            await interaction.response.send_modal(modal)
            logger.info("[CustomOrder] Modal sent to %s", interaction.user.id)
        except discord.HTTPException as e:
            logger.error("[CustomOrder] Discord error: %s", e, exc_info=True)
        except Exception as e:
            logger.error("[CustomOrder] Error: %s", e, exc_info=True)
            try:
                await interaction.response.send_message(
                    "Something went wrong. Please try again.",
                    ephemeral=True
                )
            except discord.HTTPException:
                pass


class CustomOrderModal(discord.ui.Modal, title="Custom Order Request"):
    """Modal for custom orders not in the service list."""

    def __init__(self, cog):
        super().__init__()
        self.cog = cog

    service_description = discord.ui.TextInput(
        label="What do you need?",
        placeholder="e.g., Mythic+ 20, a PvP rating of 2100, a mount...",
        required=True,
        style=discord.TextStyle.paragraph,
        max_length=500
    )

    character = discord.ui.TextInput(
        label="Character Name",
        placeholder="Your character name",
        required=True,
        max_length=50
    )

    realm = discord.ui.TextInput(
        label="Realm",
        placeholder="e.g., Illidan, Ragnaros, Kazzak",
        required=True,
        max_length=50
    )

    place = where_they_play()

    additional_info = discord.ui.TextInput(
        label="Additional Info (Optional)",
        placeholder="Class, preferred times, budget, etc.",
        required=False,
        style=discord.TextStyle.paragraph,
        max_length=500
    )

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)

        region, faction = self.place.component.values[0].split(":")

        # For custom orders, use placeholder price (admin will set actual price in ticket)
        total_gold = 0  # Price TBD - will be set by admin

        # Prepare order data for API
        order_data = {
            "discord_id": str(interaction.user.id),
            "discord_username": str(interaction.user),
            "discord_avatar": str(interaction.user.display_avatar.url) if interaction.user.display_avatar else None,
            "service_name": f"[CUSTOM] {self.service_description.value}",
            "character_name": self.character.value,
            "character_realm": self.realm.value,
            "region": region,
            "faction": faction,
            "notes": self.additional_info.value if self.additional_info.value else None,
            "total_gold": total_gold
        }

        # Create order via API
        result = await self.cog.api.create_order(order_data)

        if not result or "error" in result:
            await interaction.followup.send(result["error"] if result else MAY_EXIST, ephemeral=True)
            return

        order_number = result["order_number"]
        if gone := went_on(result):
            await interaction.followup.send(gone, ephemeral=True)
            return
        if result.get("total_gold"):  # it was asked for before, and it has its price now
            async def tell(embed: discord.Embed) -> None:
                await interaction.followup.send(embed=embed, ephemeral=True)

            await order_made(self.cog, interaction, order_data["service_name"].removeprefix("[CUSTOM] "), order_data, result, tell)
            return

        # Create confirmation embed
        embed = discord.Embed(
            title="✨ Custom Order Created",
            description=f"Your custom order **{order_number}** has been created.",
            color=discord.Color.purple()
        )

        embed.add_field(name="Request", value=as_text(self.service_description.value, FIELD), inline=False)
        embed.add_field(name="Character", value=as_text(f"{self.character.value}-{self.realm.value}"), inline=True)
        embed.add_field(name="Region", value=region_and_faction(region, faction), inline=True)
        embed.add_field(name="Total", value=NO_PRICE, inline=True)

        next_steps = (
            f"1. {WRITES_ITS_PRICE}\n"
            "2. Your time to pay starts then\n"
            "3. When your payment is confirmed, we look for a booster\n\n"
            f"Use `/my-status {order_number}` to see the price and check your order."
        )

        embed.add_field(
            name="Next Steps",
            value=next_steps,
            inline=False
        )

        await interaction.followup.send(embed=embed, ephemeral=True)

        # Create payment ticket for the order (price TBD)
        await self.cog.give_payment_ticket(
            interaction, order_number, service_name=f"[CUSTOM] {self.service_description.value}", total_gold=total_gold,
            character_name=self.character.value, character_realm=self.realm.value, region=region,
        )


class GameSelectForOrderView(PagedMenu):
    """Dropdown to select a game before browsing services for ordering."""

    def __init__(self, cog, games: list, *, scheduled: bool = False):
        self.scheduled = scheduled
        self.cog = cog
        super().__init__(game_options(games), "Choose a game")

    async def chosen(self, interaction: discord.Interaction):
        await interaction.response.defer()  # Discord waits three seconds, and the API can take more
        services = await self.cog.api.fetch_services(
            game_id=interaction.data["values"][0], customer_discord_id=str(interaction.user.id),
        )

        if not services:
            await interaction.edit_original_response(content=NO_ANSWER if services is None else nothing_sold(), embed=None, view=None)
            return

        await interaction.edit_original_response(**service_menu(self.cog, services, scheduled=self.scheduled))


def service_menu(cog, services: list, *, scheduled: bool = False) -> dict:
    """The message where a customer chooses a service. Only they see it: the prices are the ones that they pay."""
    embed = discord.Embed(
        title="Choose a Service",
        description="\n".join(filter(None, ("Choose the service you want to order:", loyalty_notice(services)))),
        color=discord.Color.gold(),
    )
    return {"embed": embed, "view": ServiceSelectView(cog, services, scheduled=scheduled)}


def price_and_kind(service: dict) -> str:
    """What the option of a service says under its name. The menu takes 100 characters."""
    kind = f" | {service['category_name']}"
    return f"{menu_price(service, len(kind))}{kind}"[:100]


class ServiceSelectView(PagedMenu):
    """View with service selection dropdown."""

    def __init__(self, cog, services: list, *, scheduled: bool = False):
        self.scheduled = scheduled
        self.cog = cog
        self.services = {s["id"]: s for s in services}
        super().__init__(
            [
                discord.SelectOption(
                    label=with_team(service["name"], service, limit=100), value=service["id"],
                    description=price_and_kind(service),
                )
                for service in self.services.values()
            ],
            "Choose a service", "scheduled_service_select" if scheduled else "service_select",
        )

    async def chosen(self, interaction: discord.Interaction):
        service_id = interaction.data["values"][0]
        service = self.services.get(service_id)

        if not service:
            await interaction.response.send_message("Service not found.", ephemeral=True)
            return

        notice = raid_notice(service) or options_notice(service)
        if notice:
            await interaction.response.send_message(notice, ephemeral=True)
            return

        modal = OrderModalWithService(self.cog, service, scheduled=self.scheduled)
        await interaction.response.send_modal(modal)


class OrderModalWithService(discord.ui.Modal):
    """Order modal with pre-selected service."""

    def __init__(self, cog, service: dict, *, scheduled: bool = False):
        prefix = "Schedule" if scheduled else "Order"
        super().__init__(title=f"{prefix}: {service['name']}"[:45])
        self.cog = cog
        self.service = service
        self.schedule_time = None
        if scheduled:
            placeholder, days = "YYYY-MM-DD HH:MM", cog.schedule_max_days
            if days:
                placeholder += f", within the next {counted(days, 'day')}"
            self.schedule_time = discord.ui.TextInput(
                label="Preferred Date and Time (UTC)", placeholder=placeholder, max_length=16,
            )
            self.add_item(self.schedule_time)

    character = discord.ui.TextInput(
        label="Character Name",
        placeholder="Your character name",
        required=True,
        max_length=50
    )

    realm = discord.ui.TextInput(
        label="Realm",
        placeholder="e.g., Illidan, Ragnaros, Kazzak",
        required=True,
        max_length=50
    )

    place = where_they_play()

    notes = discord.ui.TextInput(
        label="Additional Notes",
        placeholder="Any special requests or information...",
        required=False,
        style=discord.TextStyle.paragraph,
        max_length=500
    )

    async def refusal(self, reason: str, price: str, customer_discord_id: str) -> dict:
        """The reason and, if the service has another price now, a menu to order it again. The menu that they used
        keeps the old price, so every order from it would be refused."""
        services = await self.cog.api.fetch_services(customer_discord_id=customer_discord_id)
        now = next((service for service in services or () if service["id"] == self.service["id"]), None)
        if now is None or now[price] == self.service[price]:
            return {"content": reason}
        return {
            # The reason has the price without their discount, and the menu the one with it.
            "content": "\n".join(filter(None, (reason, loyalty_notice([now])))),
            "view": ServiceSelectView(self.cog, [now], scheduled=self.schedule_time is not None),
        }

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)

        region, faction = self.place.component.values[0].split(":")

        # The price of the service when the menu was opened, which can be 0 in a sale. If it is no longer that
        # one the API refuses the order and says the new price. It takes the loyalty discount off itself.
        price = self.service[f"price_{region}"]
        if self.service[f"full_price_{region}"] <= 0:
            await interaction.followup.send("This service is unavailable in your region.", ephemeral=True)
            return

        # Prepare order data for API
        order_data = {
            "discord_id": str(interaction.user.id),
            "discord_username": str(interaction.user),
            "discord_avatar": str(interaction.user.avatar.url) if interaction.user.avatar else None,
            "service_id": self.service["id"],
            "service_name": self.service["name"],
            "character_name": self.character.value,
            "character_realm": self.realm.value,
            "region": region,
            "faction": faction,
            "notes": self.notes.value or None,
            "total_gold": price
        }

        if self.schedule_time is not None:
            try:
                requested = datetime.strptime(self.schedule_time.value.strip(), "%Y-%m-%d %H:%M")
                requested = requested.replace(tzinfo=timezone.utc)
                if requested <= datetime.now(timezone.utc):
                    raise ValueError
            except ValueError:
                await interaction.followup.send(
                    "Use a future date in YYYY-MM-DD HH:MM format (UTC).", ephemeral=True,
                )
                return
            order_data["scheduled_for"] = requested.isoformat()

        # Whoever has balance chooses first if they use it. Without an answer nothing is ordered: they would pay the
        # whole price without knowing that they could.
        result = await self.cog.api.get_quote(order_data["discord_id"], self.service["id"], order_data["region"])
        if result and (result.get("affiliate_balance") or result.get("loyalty_balance")):
            view = BalanceView(self.cog, self.service, order_data, result)
            await interaction.followup.send(embed=view.review(), view=view, ephemeral=True)
            return
        no_answer = NO_ANSWER  # nothing is ordered yet
        if result and "error" not in result:
            result, no_answer = await self.cog.api.create_order(order_data), MAY_EXIST

        if not result or "error" in result:
            answer = {"content": no_answer}
            if result:
                answer = await self.refusal(
                    result["error"], f"price_{region}", str(interaction.user.id)
                )
            await interaction.followup.send(**answer, ephemeral=True)
            return
        if gone := went_on(result):
            await interaction.followup.send(gone, ephemeral=True)
            return

        async def tell(embed: discord.Embed) -> None:
            await interaction.followup.send(embed=embed, ephemeral=True)

        await order_made(self.cog, interaction, self.service["name"], order_data, result, tell)


class BalanceView(discord.ui.View):
    """The last step for who has balance, in a message that only they see: they choose which one to use, read what is
    left to pay and confirm it. Nothing is ordered or taken before.

    The API works out every figure when the message opens and after each choice, because the web spends the same
    balance, and checks them again in the order.
    """

    def __init__(self, cog, service: dict, order: dict, quote: dict):
        super().__init__(timeout=600)
        self.cog = cog
        self.service = service
        # The same id each time that they confirm this message: a lost answer or a double press orders once.
        self.order = {**order, "order_id": str(uuid.uuid4())}
        self.uses = {"affiliate": False, "loyalty": False}
        self.busy = False
        self.unanswered = False  # they confirmed and no answer came: the order may exist
        self.read(quote)

    def read(self, quote: dict) -> None:
        self.quote = quote
        self.uses = {name: used and quote[f"{name}_balance"] > 0 for name, used in self.uses.items()}
        self.show_buttons()

    def show_buttons(self) -> None:
        self.clear_items()
        if self.unanswered:
            self._add("Finish or See My Order", discord.ButtonStyle.primary, self.confirm)
            return
        for name, called in (("affiliate", "Affiliate Balance"), ("loyalty", "Milestone Balance")):
            if self.quote[f"{name}_balance"]:
                used = self.uses[name]
                self._add(
                    f"{'Using' if used else 'Use'} My {called} ({self.quote[f'{name}_balance']:,}g)",
                    discord.ButtonStyle.primary if used else discord.ButtonStyle.secondary,
                    lambda interaction, name=name: self.choose(interaction, name),
                )
        covered = not self.quote["to_pay"] and balance_used(self.quote)
        self._add(
            "Order With Your Balance" if covered else f"Order for {self.quote['to_pay']:,}g",
            discord.ButtonStyle.success, self.confirm, row=1,
        )
        self._add("Cancel", discord.ButtonStyle.secondary, self.leave, row=1)

    def _add(self, label: str, style: discord.ButtonStyle, action, row: int = 0) -> None:
        async def press(interaction: discord.Interaction) -> None:
            if self.busy or self.is_finished():
                await interaction.response.defer()
                return
            self.busy = True
            try:
                await action(interaction)
            finally:
                self.busy = False

        button = discord.ui.Button(label=label, style=style, row=row)
        button.callback = press
        self.add_item(button)

    def review(self) -> discord.Embed:
        embed = discord.Embed(
            title="Review Your Order",
            description=(
                "You have balance in your account, the same one as on the web. Choose if you use it and confirm the "
                "order. Nothing is ordered, and no balance is used, before that."
            ),
            color=discord.Color.gold(),
        )
        embed.add_field(name="Service", value=as_text(self.service["name"]), inline=True)
        embed.add_field(
            name="Character",
            value=as_text(f"{self.order['character_name']}-{self.order['character_realm']}")
            + f" ({region_and_faction(self.order['region'], self.order['faction'])})",
            inline=True,
        )
        if self.order.get("scheduled_for"):
            embed.add_field(name="Requested Time", value=requested_time(self.order["scheduled_for"]))
        add_total(embed, {**self.quote, "total_gold": self.quote["to_pay"]}, "You Pay")
        add_team(embed, self.service)
        return embed

    async def ask(self, uses: dict) -> dict | None:
        return await self.cog.api.get_quote(self.order["discord_id"], self.service["id"], self.order["region"], **uses)

    async def place(self) -> dict | None:
        """Order it, as they read it. None if no answer came."""
        return await self.cog.api.create_order({
            **self.order, "total_gold": self.quote["price"], "affiliate_balance": self.quote["affiliate_balance_used"],
            "loyalty_balance": self.quote["loyalty_balance_used"], "expected_to_pay": self.quote["to_pay"],
        })

    async def show(self, interaction: discord.Interaction, content: str | None = None) -> None:
        await self._put(interaction, content, self.review(), self)

    async def end(self, interaction: discord.Interaction, content: str | None = None, embed: discord.Embed | None = None):
        self.stop()
        await self._put(interaction, content, embed, None)

    @staticmethod
    async def _put(interaction: discord.Interaction, content, embed, view) -> None:
        try:
            await interaction.edit_original_response(content=content, embed=embed, view=view)
        except discord.HTTPException:  # they dismissed the message, and an order can exist: they read it in a new one
            more = {name: part for name, part in (("embed", embed), ("view", view)) if part is not None}
            await interaction.followup.send(content, **more, ephemeral=True)

    async def choose(self, interaction: discord.Interaction, name: str) -> None:
        await interaction.response.defer()
        uses = {**self.uses, name: not self.uses[name]}
        quote = await self.ask(uses)
        if not quote:
            await interaction.followup.send(NO_ANSWER, ephemeral=True)
        elif "error" in quote:
            await self.end(interaction, quote["error"])
        else:
            self.uses = uses
            self.read(quote)
            await self.show(interaction)

    async def confirm(self, interaction: discord.Interaction) -> None:
        for button in self.children:
            button.disabled = True
        await interaction.response.edit_message(view=self)
        result = await self.place()
        self.unanswered = result is None
        if result is None:
            self.show_buttons()
            await self.show(interaction, (
                "The answer did not arrive, so your order may already exist. Press the button to see it. If it was not "
                "created, the button creates it with these figures. It is created only once, and your balance is used "
                "only once. If you do not want it any more, dismiss this message and check `/my-orders`."
            ))
        elif "error" in result:
            quote = await self.ask(self.uses)
            # With the same figures the reason is another one, such as the name or the date, which they cannot
            # change here: the same button would be refused every time.
            if not quote or "error" in quote or quote == self.quote:
                await self.end(interaction, result["error"])
                return
            self.read(quote)
            await self.show(interaction, result["error"])
        elif gone := went_on(result):
            await self.end(interaction, gone)
        else:
            async def tell(embed: discord.Embed) -> None:
                await self.end(interaction, embed=embed)

            await order_made(self.cog, interaction, result.get("service_name") or self.service["name"], self.order, result, tell)

    async def leave(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer()
        await self.end(interaction, "Nothing was ordered, and your balance is as it was.")


async def order_made(cog, interaction: discord.Interaction, service_name: str, order: dict, result: dict, tell) -> None:
    """Tell the customer that their order exists, and open its payment ticket if something is left to pay."""
    order_number, paid = result["order_number"], result.get("paid_with_balance")
    embed = discord.Embed(**looks.heading("order_made", "Order Created"), description=f"Your order **{order_number}** has been created.")

    costs_nothing = not paid and not result["total_gold"]
    look = looks.ORDER["confirmed" if paid else "pending"]
    status = f"{look.icon} " + ("Paid with balance" if paid else looks.FOR_CUSTOMERS["nothing_to_pay" if costs_nothing else "pending"])
    embed.add_field(name="Service", value=as_text(service_name), inline=True)
    add_total(embed, result)
    embed.add_field(name="Status", value=status, inline=True)
    add_team(embed, result)

    if result.get("scheduled_for"):
        embed.add_field(name="Requested Time", value=requested_time(result["scheduled_for"]))
    next_steps = f"{WRITES_ITS_PRICE}." if result.get("needs_price") else COSTS_NOTHING if costs_nothing else PAY_IT
    if paid:
        next_steps = "Your balance covers this order, so there is no gold to send. " + (
            "It is confirmed, and your seat is reserved." if result.get("seat") else "It is confirmed and goes to our boosters now."
        )
    embed.add_field(
        name="Next Steps",
        value=f"{next_steps} Check your order with `/my-status {order_number}`.",
        inline=False,
    )

    try:
        await tell(embed)
    except (discord.HTTPException, aiohttp.ClientError, OSError) as e:
        # The order exists and can have taken their balance: without its ticket nobody would ask for the rest.
        logger.warning("[Order] Could not tell the customer about %s: %s", order_number, e)
    if paid:
        return

    # Create payment ticket for the order
    await cog.give_payment_ticket(
        interaction, order_number, service_name=service_name, total_gold=result["total_gold"],
        character_name=order["character_name"], character_realm=order["character_realm"], region=order["region"].upper(),
    )


async def setup(bot):
    await bot.add_cog(OrdersCog(bot))
