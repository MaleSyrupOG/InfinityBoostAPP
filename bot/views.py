import discord
import asyncio
import logging
import re

import aiohttp

import looks
from config import Config
from paid_to_advertiser import SAY_IT, they_know
from shared_api import SharedAPIClient
from validation import as_text

_PAYMENT_CODE_RE = re.compile(r"^PAY-[A-Z0-9]{6,20}$")

logger = logging.getLogger(__name__)

# Module-level bot reference — set via set_bot() from main.py
_bot = None


def set_bot(bot_instance):
    global _bot
    _bot = bot_instance


# The button to review an order that is completed
class FeedbackView(discord.ui.View):
    def __init__(self, order_number: str):
        super().__init__(timeout=None)  # Persistent view
        self.order_number = order_number
        # It opens the page of the order, where the review is written
        feedback_url = f"{Config.FRONTEND_URL}/lookup?order={order_number}"
        self.add_item(discord.ui.Button(
            label=looks.LEAVE_A_REVIEW,
            style=discord.ButtonStyle.primary,
            emoji="\u2b50",
            url=feedback_url
        ))


def receipt_embed(discord_id: str, amount: int, code: str, team: bool) -> discord.Embed:
    """What a ticket reads when somebody has their gold. The rest of a team does not read how much, nor the code."""
    return discord.Embed(
        title="\u2705 Payout Confirmed",
        description=f"<@{discord_id}> confirmed their payout." if team
        else f"<@{discord_id}> confirmed receipt of **{amount:,}g** (code: `{code}`).",
        color=discord.Color.green(),
    )


def payout_embed(description: str, amount: int, code: str, order_numbers: list[str]) -> discord.Embed:
    """A payout with its amount and its code: only for whoever gets it, and the admins."""
    embed = discord.Embed(title="\U0001f4b0 Payout Sent", description=description, color=0xFFD700)
    embed.add_field(name="Amount", value=f"{amount:,}g", inline=True)
    embed.add_field(name="Payout Code", value=f"`{code}`", inline=True)
    if order_numbers:
        orders = ", ".join(order_numbers) if len(order_numbers) <= 5 else f"{len(order_numbers)} orders"
        embed.add_field(name="Orders", value=orders, inline=False)
    return embed


class PaymentSentButton(discord.ui.DynamicItem[discord.ui.Button],
                        template=r"payment:sent:(?P<number>[A-Z0-9\-]+):(?P<uid>\d+)"):
    """In the ticket where an order is paid: its customer says that they sent the gold, as on its page. It stays when they have
    pressed it: an admin can refuse the payment, and then they say it again."""

    LABEL = looks.SENT_THE_GOLD

    def __init__(self, order_number: str, customer_discord_id: str):
        super().__init__(discord.ui.Button(
            label=self.LABEL, style=discord.ButtonStyle.success, custom_id=f"payment:sent:{order_number}:{customer_discord_id}",
        ))
        self.order_number = order_number
        self.customer_discord_id = customer_discord_id

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match: re.Match):
        return cls(match.group("number"), match.group("uid"))

    async def callback(self, interaction: discord.Interaction):
        if str(interaction.user.id) != self.customer_discord_id:
            await interaction.response.send_message("Only the customer of this order can say it.", ephemeral=True)
            return
        # Its page asks too: whoever receives the gold hears it at once, and the order is not cancelled any more if there is none.
        # The button does not know if that is an admin or the advertiser of the order.
        await interaction.response.send_message(
            looks.ARE_YOU_SURE.format(number=f"**{self.order_number}**"),
            view=SureItWasSentView(self.order_number), ephemeral=True,
        )


class SureItWasSentView(discord.ui.View):
    def __init__(self, order_number: str):
        super().__init__(timeout=600)
        self.order_number = order_number

    @discord.ui.button(label=looks.YES_SENT, style=discord.ButtonStyle.success)
    async def yes(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.defer()
        answer = await _bot.shared_api.submit_payment(self.order_number, str(interaction.user.id))
        await interaction.edit_original_response(content=_after_paying(self.order_number, answer), view=None)


def _after_paying(order_number: str, answer: dict | None, button: str = PaymentSentButton.LABEL) -> str:
    """What the customer reads when they have said that they paid. `answer`: shared_api.submit_payment. `button`: the one that they pressed, which
    their page has too."""
    if answer is None:
        return f"The server does not answer. Try again, or press **{button}** on " \
            f"[your order page]({Config.FRONTEND_URL}/lookup?order={order_number})."
    return answer.get("error") or they_know(answer) or \
        "\u2705 The admins know that you sent it. One of them will check it and answer in this ticket."


class PaymentSentView(discord.ui.View):
    """Wrapper view to attach the DynamicItem PaymentSentButton."""
    def __init__(self, order_number: str, customer_discord_id: str):
        super().__init__(timeout=None)
        self.add_item(PaymentSentButton(order_number, customer_discord_id))


class AlreadyPaidButton(discord.ui.DynamicItem[discord.ui.Button],
                        template=r"payment:already:(?P<number>[A-Z0-9\-]+):(?P<uid>\d+)"):
    """Where a customer reads that an admin collects their order now, or that it was cancelled: they had paid its advertiser before,
    and had not said it. As on its page, it asks nothing else."""

    def __init__(self, order_number: str, customer_discord_id: str):
        super().__init__(discord.ui.Button(
            label=SAY_IT, style=discord.ButtonStyle.secondary, custom_id=f"payment:already:{order_number}:{customer_discord_id}",
        ))
        self.order_number = order_number
        self.customer_discord_id = customer_discord_id

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match: re.Match):
        return cls(match.group("number"), match.group("uid"))

    async def callback(self, interaction: discord.Interaction):
        if str(interaction.user.id) != self.customer_discord_id:
            await interaction.response.send_message("Only the customer of this order can say it.", ephemeral=True)
            return
        await interaction.response.defer(ephemeral=True)
        answer = await _bot.shared_api.submit_payment(self.order_number, self.customer_discord_id, paid_advertiser=True)
        await interaction.followup.send(_after_paying(self.order_number, answer, SAY_IT), ephemeral=True)


class AlreadyPaidView(discord.ui.View):
    """Wrapper view to attach the DynamicItem AlreadyPaidButton."""
    def __init__(self, order_number: str, customer_discord_id: str):
        super().__init__(timeout=None)
        self.add_item(AlreadyPaidButton(order_number, customer_discord_id))


# Payout confirmation button for order tickets (DynamicItem survives restarts)
class PayoutConfirmButton(discord.ui.DynamicItem[discord.ui.Button],
                          template=r"payout:confirm:(?P<payment_code>[A-Z0-9\-]+):(?P<uid>\d+)"):
    """Persistent button for boosters to confirm payout receipt in ticket channels."""

    def __init__(self, payment_code: str, booster_discord_id: str = "0"):
        super().__init__(discord.ui.Button(
            label="Confirm Payout Received",
            style=discord.ButtonStyle.success,
            emoji="\u2705",
            custom_id=f"payout:confirm:{payment_code}:{booster_discord_id}",
        ))
        self.payment_code = payment_code
        self.booster_discord_id = booster_discord_id

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match: __import__('re').Match):
        return cls(payment_code=match.group("payment_code"), booster_discord_id=match.group("uid"))

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        discord_id = str(interaction.user.id)

        # Client-side auth: only the target booster can confirm
        if discord_id != self.booster_discord_id:
            await interaction.followup.send("This confirmation button is not for you.", ephemeral=True)
            return

        # Validate payment code format before making API call
        if not _PAYMENT_CODE_RE.match(self.payment_code):
            logger.warning("[Payout] Invalid payment code format: %s", self.payment_code)
            await interaction.followup.send(
                f"Invalid payout code format. Expected {looks.PAYOUT_CODE}. Please try `/confirm-payout` instead.",
                ephemeral=True,
            )
            return

        try:
            timeout = aiohttp.ClientTimeout(total=10)
            async with _bot.api_client.session.post(
                "/booster-payments/bot/confirm",
                params={"discord_id": discord_id, "payment_code": self.payment_code},
                timeout=timeout,
            ) as resp:
                if resp.status == 429:
                    retry_after = resp.headers.get("Retry-After", "a few seconds")
                    logger.warning("[Payout] Rate limited on confirm for %s (retry-after: %s)", self.payment_code, retry_after)
                    await interaction.followup.send(
                        f"Too many requests. Please wait {retry_after} and try again.",
                        ephemeral=True,
                    )
                    return

                result = await SharedAPIClient._answer_or_reason(resp) or {}
                if result.get("success"):
                    await self._confirmed(interaction, result)
                else:
                    error_msg = result.get("error") or "Unknown error"
                    await interaction.followup.send(f"Confirmation failed: {as_text(error_msg)}", ephemeral=True)
        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            logger.warning("[Payout] Confirm button API error: %s", e)
            await interaction.followup.send("Could not reach the server. Please try `/confirm-payout` instead.", ephemeral=True)
        except discord.HTTPException as e:
            logger.error("[Payout] Confirm button Discord error: %s", e, exc_info=True)
            await interaction.followup.send("An error occurred. Please try `/confirm-payout` instead.", ephemeral=True)
        except Exception as e:
            logger.error("[Payout] Confirm button error: %s", e, exc_info=True)
            await interaction.followup.send("An error occurred. Please try `/confirm-payout` instead.", ephemeral=True)

    async def _confirmed(self, interaction: discord.Interaction, result: dict) -> None:
        """Tell it. The payout is already saved, so each message goes on its own: if Discord refuses one, the others
        still say that it is confirmed, and none says that there was an error."""
        discord_id = self.booster_discord_id
        logger.info("[Payout] Booster %s confirmed payout %s in ticket", discord_id, self.payment_code)
        of_a_team = {f"order-{number.lower()}" for number in result.get("team_orders", [])}
        receipt = receipt_embed(
            discord_id, result.get("amount", 0), self.payment_code,
            team=getattr(interaction.channel, "name", None) in of_a_team,
        )

        # Disable the button — reconstruct view for DynamicItem compatibility
        self.item.disabled = True
        self.item.label = "Payout Confirmed"
        self.item.emoji = None
        new_view = discord.ui.View(timeout=None)
        new_view.add_item(self.item)

        messages = [
            lambda: interaction.followup.send("Payout confirmed!", ephemeral=True),
            lambda: interaction.edit_original_response(view=new_view),  # also a message that only they see
        ]
        if not result.get("already_confirmed"):  # they pressed again, and the ticket does not need another receipt
            messages.insert(1, lambda: interaction.channel.send(embed=receipt))
        for tell in messages:
            try:
                await tell()
            except Exception as e:
                logger.warning("[Payout] Payout %s is confirmed, and Discord refused a message: %s", self.payment_code, e)

        # The last payout of an order ends its ticket, unless the order has something else open
        guild, cog = _bot.get_guild(Config.GUILD_ID), _bot.get_cog("BoosterCog")
        if result.get("all_confirmed") and guild and cog:
            cog.close_ended_tickets_soon(guild)


class PayoutShowButton(discord.ui.DynamicItem[discord.ui.Button],
                       template=r"payout:show:(?P<payment_id>[0-9a-f\-]{36}):(?P<uid>\d+)"):
    """In the ticket of a team: whoever is paid sees their payout, and nobody else does. Their private messages can
    be closed. Its id has no code, because everybody in the ticket receives it."""

    def __init__(self, payment_id: str, booster_discord_id: str):
        super().__init__(discord.ui.Button(
            label="Show My Payout",
            style=discord.ButtonStyle.primary,
            custom_id=f"payout:show:{payment_id}:{booster_discord_id}",
        ))
        self.payment_id = payment_id
        self.booster_discord_id = booster_discord_id

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match: re.Match):
        return cls(match.group("payment_id"), match.group("uid"))

    async def callback(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        if str(interaction.user.id) != self.booster_discord_id:
            await interaction.followup.send("This payout is not yours.", ephemeral=True)
            return
        payout = await _bot.shared_api.get_payout(self.booster_discord_id, self.payment_id)
        if payout is None:
            await interaction.followup.send("Could not reach the server. Please try again later.", ephemeral=True)
        elif not payout:
            await interaction.followup.send("This payout is not waiting for you any more.", ephemeral=True)
        elif payout.get("status") == "pending":  # from a message of before, when they came before the gold
            await interaction.followup.send(
                "An admin is preparing this payout. You confirm it once the gold has been sent.", ephemeral=True,
            )
        elif not payout["payment_code"]:
            await interaction.followup.send("The code of this payout has expired. Ask an admin for a new one.", ephemeral=True)
        else:
            code = payout["payment_code"]
            await interaction.followup.send(
                embed=payout_embed(
                    f"Only you can see this. After receiving the gold, click the button below or use `/confirm-payout {code}`.",
                    payout["amount"], code, payout["order_numbers"],
                ),
                view=PayoutConfirmView(code, self.booster_discord_id), ephemeral=True,
            )


class WrongAmountModal(discord.ui.Modal, title=looks.WRONG_AMOUNT["button"]):
    reason = discord.ui.TextInput(
        label=looks.WRONG_AMOUNT["asks"], placeholder=looks.WRONG_AMOUNT["example"], max_length=500,
        style=discord.TextStyle.paragraph,
    )

    def __init__(self, payment_code: str):
        super().__init__(timeout=600)
        self.payment_code = payment_code

    async def on_submit(self, interaction: discord.Interaction):
        await interaction.response.defer(ephemeral=True)
        answer = await _bot.shared_api.flag_payout(str(interaction.user.id), self.payment_code, self.reason.value)
        if answer is None:
            text = "Could not reach the server. Please try again later."
        else:
            text = answer.get("error") or looks.WRONG_AMOUNT["thanks"]
        await interaction.followup.send(text, ephemeral=True)


class PayoutFlagButton(discord.ui.DynamicItem[discord.ui.Button],
                       template=r"payout:flag:(?P<payment_code>[A-Z0-9\-]+):(?P<uid>\d+)"):
    """Next to the one that confirms: the booster got another amount, as they can say on the web."""

    def __init__(self, payment_code: str, booster_discord_id: str):
        super().__init__(discord.ui.Button(
            label=looks.WRONG_AMOUNT["button"], style=discord.ButtonStyle.secondary,
            custom_id=f"payout:flag:{payment_code}:{booster_discord_id}",
        ))
        self.payment_code = payment_code
        self.booster_discord_id = booster_discord_id

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match: re.Match):
        return cls(match.group("payment_code"), match.group("uid"))

    async def callback(self, interaction: discord.Interaction):
        if str(interaction.user.id) != self.booster_discord_id:
            await interaction.response.send_message("This payout is not yours.", ephemeral=True)
            return
        await interaction.response.send_modal(WrongAmountModal(self.payment_code))


class PayoutConfirmView(discord.ui.View):
    """What the booster answers to a payout: that they have the gold, or that it is another amount."""
    def __init__(self, payment_code: str, booster_discord_id: str = "0"):
        super().__init__(timeout=None)
        self.add_item(PayoutConfirmButton(payment_code, booster_discord_id))
        self.add_item(PayoutFlagButton(payment_code, booster_discord_id))


class PayoutShowView(discord.ui.View):
    """Wrapper view to attach the DynamicItem PayoutShowButton."""
    def __init__(self, payment_id: str, booster_discord_id: str):
        super().__init__(timeout=None)
        self.add_item(PayoutShowButton(payment_id, booster_discord_id))
