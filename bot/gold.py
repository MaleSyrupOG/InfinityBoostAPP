"""The windows where an admin writes down the gold of an order, or gives back the one of a cancelled order.

Both begin with whose the gold is: with several payments alike, only the code of the order says it. The API decides everything:
who can do it, if the code is right and what the order becomes. Nobody else sees these messages.
"""
import discord

from config import Config
from validation import as_text

WITHOUT_CODE = "The gold came without the payment code"  # as the API writes it in the notes of a payment (payment_confirmation.py)


def whose(title: str, gold: dict, text: str) -> discord.Embed:
    """`gold` is what the API says of the order (shared_api.get_gold)."""
    embed = discord.Embed(title=title, description=text, color=discord.Color.gold())
    embed.add_field(name="Character", value=as_text(f"{gold['character_name']}-{gold['character_realm']}"), inline=True)
    embed.add_field(name="Service", value=as_text(gold["service_name"], 1024), inline=True)
    return embed


class OnceView(discord.ui.View):
    """Its buttons do something that cannot be done twice: the gold would be in the order two times. A press that comes while the
    API works does nothing, and the window closes when it is done, or when nobody knows if it was."""

    def __init__(self, api):
        super().__init__(timeout=600)
        self.api = api
        self.busy = False

    async def once(self, interaction: discord.Interaction, work) -> None:
        """`work` answers False if the API refused it, and only then it can be tried again here."""
        if self.busy or self.is_finished():
            await interaction.response.send_message("It is done, or on its way. Wait for the answer.", ephemeral=True)
            return
        self.busy, is_over = True, False
        try:
            await interaction.response.defer(ephemeral=True)
            is_over = True  # also if this fails: it can be saved already
            is_over = await work(interaction)
        finally:
            self.busy = False
            if is_over:
                self.stop()
        if is_over:
            try:
                await interaction.edit_original_response(view=None)
            except discord.HTTPException:
                pass  # they dismissed the message


# ------------------------------------------------------------------------------------------------ it arrived


def ask_for_code(gold: dict, sent: dict) -> discord.Embed:
    """Before anything is saved."""
    number = gold["order_number"]
    if gold["status"] == "cancelled":
        text = "This order is cancelled, and stays so. The gold is written down to give it back.\n\n"
        money = f"{sent['gold_amount']:,}g arrived. It will be given back"
    else:
        text = ""
        total = sent.get("total_gold") or gold["total_gold"]
        money = f"{sent['gold_amount']:,}g arrived. {max(0, total - gold['gold_paid']):,}g of {total:,}g is left to pay"
    embed = whose(
        f"Whose Is This Gold? {number}", gold,
        f"{text}Write the code that came with the gold. If it is not the one of this order, nothing is saved.",
    )
    embed.add_field(name="Gold", value=money, inline=False)
    embed.add_field(name="Code of the Order", value=f"`{gold['code']}`", inline=True)
    return embed


async def write_down(interaction: discord.Interaction, api, gold: dict, sent: dict) -> bool:
    """Send it to the API, and say what happened. False if it was refused. The interaction was answered already."""
    number, received = gold["order_number"], f"{sent['gold_amount']:,}g"
    result = await api.create_transaction(sent)
    if not result:  # it can have been saved, with an answer that did not arrive
        await interaction.followup.send(
            f"The API did not answer, so the gold may be written down already. See `/admin payments` of order **{number}** before you "
            "try again.", ephemeral=True,
        )
        return True
    if "error" in result:
        await interaction.followup.send(result["error"], ephemeral=True)
        return False

    late = result["order_status"] == "cancelled"
    if late:
        text = f"Order **{number}** stays cancelled. Trade the gold back in the game, and then use `/admin refund`."
    elif result.get("fully_paid"):
        text = "Payment fully confirmed! Order is ready for boosting."
    else:
        text = f"Partial payment recorded. {result['total_gold'] - result['gold_paid']:,}g remaining."
    embed = whose("Gold Written Down" if late else "Payment Recorded", gold, text)
    embed.color = discord.Color.green()
    embed.add_field(name="Order", value=number, inline=True)
    embed.add_field(name="Received", value=received, inline=True)
    if late:
        embed.add_field(name="To Give Back", value=f"{result['gold_paid']:,}g", inline=True)
    else:
        embed.add_field(name="Total Paid", value=f"{result['gold_paid']:,}g / {result['total_gold']:,}g", inline=True)
    embed.add_field(name="Received By", value=as_text(f"{sent['character_received']}-{sent['realm_received']}"), inline=True)
    embed.add_field(name="Method", value=sent["payment_method"].title(), inline=True)
    embed.add_field(
        name="Code", inline=True,
        value="It is the one of the order" if not sent["without_code"]
        else f"It came without one. {'`/admin payments`' if late else 'The history of the order'} says it",
    )
    embed.add_field(name="Transaction ID", value=result["transaction_id"][:8], inline=True)
    if sent.get("total_gold") is not None:
        embed.add_field(name="Price Override", value=f"Total changed to {sent['total_gold']:,}g", inline=False)
    await interaction.followup.send(embed=embed, ephemeral=True)
    return True


class CodeModal(discord.ui.Modal, title="Code of the payment"):
    code = discord.ui.TextInput(label="Code that came with the gold", placeholder="PAY-…", max_length=64)

    def __init__(self, view: "CodeView"):
        super().__init__(timeout=600)
        self.view = view

    async def on_submit(self, interaction: discord.Interaction):
        await self.view.save(interaction, payment_code=self.code.value)


class CodeView(OnceView):
    """For whoever used /admin confirm without the code: it is written here, or there was none."""

    def __init__(self, api, gold: dict, sent: dict):
        super().__init__(api)
        self.gold = gold
        self.sent = sent

    async def save(self, interaction: discord.Interaction, **code) -> None:
        # A code that was not right leaves the window as it is, to write it again
        await self.once(interaction, lambda event: write_down(event, self.api, self.gold, {**self.sent, **code}))

    @discord.ui.button(label="Write the Code", style=discord.ButtonStyle.success)
    async def write(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(CodeModal(self))

    @discord.ui.button(label="It Came Without a Code", style=discord.ButtonStyle.secondary)
    async def without(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.save(interaction, without_code=True)


# ----------------------------------------------------------------------------------------------- it goes back


def nothing_to_return(gold: dict) -> str | None:
    """Why there is nothing to give back. None: there is."""
    if gold["status"] != "cancelled":
        return "Only the gold of a cancelled order is given back here, and this one is not cancelled."
    if not gold["refund"]:
        return "This order has no gold to give back. If some arrived, write it down with `/admin confirm`."
    if gold["refund"]["status"] == "refunded":
        return "The customer has confirmed already that they have their gold."
    return None


def ask_to_return(gold: dict) -> discord.Embed:
    is_sent = gold["refund"]["status"] != "pending"
    embed = whose(f"Give the Gold Back: {gold['order_number']}", gold, (
        "The return is written down already, and the customer has not confirmed it. Do not send the gold again: only replace the code "
        "if they lost it, or if its 24 hours are over."
    ) if is_sent else (
        "Trade the gold back in the game first. This only writes it down, and gives you the code that the customer confirms it with."
    ))
    embed.add_field(name="Gold", value=f"{gold['refund']['amount']:,}g", inline=True)
    return embed


class ReturnView(OnceView):
    def __init__(self, api, gold: dict):
        super().__init__(api)
        self.number = gold["order_number"]
        self.amount = gold["refund"]["amount"]
        self.reissue = gold["refund"]["status"] != "pending"
        self.returned.label = "Replace the Code" if self.reissue else f"I Returned {self.amount:,}g"

    @discord.ui.button(style=discord.ButtonStyle.success)
    async def returned(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.once(interaction, self._send)

    async def _send(self, interaction: discord.Interaction) -> bool:
        answer = await self.api.send_refund(self.number, self.amount, self.reissue, interaction.user.id)
        if answer and "error" in answer:
            await interaction.followup.send(answer["error"], ephemeral=True)
            return False
        await interaction.followup.send(
            f"The code of the return of order **{self.number}** is `{answer['code']}`. Give it to the customer in private: it is only "
            f"shown now, and it ends in 24 hours. They confirm it with `/my-status {self.number}`, or on "
            f"[the page of the order]({Config.FRONTEND_URL}/lookup?order={self.number})." if answer
            else "The API does not answer. See how the order is with `/admin refund` before you try again.",
            ephemeral=True,
        )
        return True
