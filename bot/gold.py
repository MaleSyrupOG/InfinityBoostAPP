"""The windows where an admin writes down the gold of an order, or gives back the one of a cancelled order.

Both begin with whose the gold is: with several payments alike, only the code of the order says it. What they read of the order goes with the
gold (`arrived_before`), and the API writes nothing if it changed since then. The gold of an order that its
advertiser collects, or did, comes from them or from its customer, and that changes what it is: the admin says it first. The API
decides everything: who can do it, if the code is right and what the order becomes. Nobody else sees these messages.
"""
import discord

from config import Config
from looks import Question
from pages import link
from paid_to_advertiser import named, who_has_it
from raid_embed import your_seat
from validation import as_text

WITHOUT_CODE = "The gold came without the payment code"  # as the API writes it in the notes of a payment (payment_confirmation.py)
# And in the ones of what no character received (collected_orders.py): what each one is called here
STAYED = {
    "Kept by its advertiser as their commission": "Kept by its advertiser", "Not handed over by its advertiser": "Not handed over by its advertiser",
}
# What a refusal of the API names, and is only on the web
ONLY_ON_THE_WEB = ("Advertiser Payouts", "Nobody Paid")


def whose(title: str, gold: dict, text: str) -> discord.Embed:
    """`gold` is what the API says of the order (shared_api.get_gold)."""
    embed = discord.Embed(title=title, description=text, color=discord.Color.gold())
    embed.add_field(name="Character", value=as_text(f"{gold['character_name']}-{gold['character_realm']}"), inline=True)
    embed.add_field(name="Service", value=as_text(gold["service_name"], 1024), inline=True)
    if seat := gold.get("seat"):
        embed.add_field(name="Seat", value=f"{your_seat(seat)} in {seat['run_name']}", inline=False)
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


class SureView(OnceView):
    """The button of a question. `work`: as in OnceView.once."""

    def __init__(self, api, yes: str, work):
        super().__init__(api)
        self.work = work
        self.yes.label = yes

    @discord.ui.button(style=discord.ButtonStyle.danger)
    async def yes(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.once(interaction, self.work)


async def ask_if_sure(interaction: discord.Interaction, api, question: Question, work, **words: str) -> None:
    """One question before something that nobody takes back, with the words of the web (looks.QUESTIONS). Only whoever pressed reads it, and
    nothing is done until they press its button."""
    await interaction.response.send_message(
        f"**{question.title}** {question.message.format(**words)}", view=SureView(api, question.yes, work), ephemeral=True,
    )


# ------------------------------------------------------------------------------------- it arrived, and who gave it


def ask_who_gave_it(gold: dict, sent: dict) -> discord.Embed:
    """80,000g of the advertiser can be the whole order less their commission, and of the customer it is a part. As the form of the
    web (HandOverForm.tsx)."""
    order, name, customer = gold["hand_over"], named(gold["collected_by"]["name"]), named(gold["hand_over"]["customer"])
    if order["state"] == "arrived":
        text = f"An admin has all the gold that {name} had to hand over. What comes now is of {customer}."
    elif order["is_cancelled"]:
        text = f"{name} hands over all {order['price']:,}g." + (f" If they keep {order['commission']:,}g, they owe them." if order["commission"] else "")
    else:
        text = f"{customer} pays {order['price']:,}g. {name} keeps {order['keep']:,}g and hands over {order['price'] - order['keep']:,}g. If less " \
               "arrives, the order goes on waiting for the rest."
    embed = whose(f"Who Gave You This Gold? {gold['order_number']}", gold, text)
    embed.add_field(name="Gold", value=f"{sent['gold_amount']:,}g arrived", inline=False)
    return embed


def ask_to_give_back(gold: dict, sent: dict) -> discord.Embed:
    """The gold is for a seat of a run that somebody else has. Before anything is saved."""
    return whose(
        f"No Seat Left: {gold['order_number']}", gold,
        f"{gold['seat']['no_seat_left']}. If there is room for one more in the run, make it with **Manage**, and use this command again.\n\nIf not, give "
        f"the gold back: the {sent['gold_amount']:,}g that arrived is written down, the order is cancelled, and `/admin refund` gives its customer "
        "the receipt.",
    )


class GiveBackView(OnceView):
    """The gold came without a seat for it. With the code of the order, as any other gold."""

    def __init__(self, api, gold: dict, sent: dict):
        super().__init__(api)
        # Another price that they wrote was for the order to go on
        self.gold, self.sent = gold, {**{name: value for name, value in sent.items() if name != "total_gold"}, "give_back": True}

    @discord.ui.button(label="Give the Gold Back", style=discord.ButtonStyle.danger)
    async def give_back(self, interaction: discord.Interaction, button: discord.ui.Button):
        if not self.sent["payment_code"]:
            await interaction.response.send_message(
                embed=ask_for_code(self.gold, self.sent), view=CodeView(self.api, self.gold, self.sent), ephemeral=True)
        elif asks := ask_first(self.api, self.gold, self.sent):
            await interaction.response.edit_message(**asks)
            self.stop()
        else:
            await self.once(interaction, lambda event: write_down(event, self.api, self.gold, self.sent))


def _what_arrived(gold: dict, sent: dict) -> tuple[str, str]:
    """What this gold does to the order, and what is left of it."""
    order, arrived = gold.get("hand_over"), f"{sent['gold_amount']:,}g arrived."
    text = "This order is cancelled, and stays so. The gold is written down to give it back.\n\n" if gold["status"] == "cancelled" else ""
    if sent.get("give_back"):
        text = "No seat is left for it: the order is cancelled, and the gold is written down to give it back.\n\n"
    if order and sent.get("given_by") == "advertiser":
        name = named(gold["collected_by"]["name"])
        if order["is_cancelled"]:
            money = f"{arrived} {name} hands over all of it, and {order['left']:,}g is left to hand over"
            if order["commission"]:
                money += f". If they keep {order['commission']:,}g, they owe them"
        else:
            money = f"{arrived} {name} keeps {order['keep']:,}g of the {order['price']:,}g, and {order['left']:,}g is left to hand over"
    elif gold["status"] == "cancelled" or sent.get("give_back"):
        money = f"{arrived} It will be given back"
    else:
        total = sent.get("total_gold") or gold["total_gold"]
        money = f"{arrived} {max(0, total - gold['gold_paid']):,}g of {total:,}g is left to pay"
        if order and order["state"] != "arrived":
            text = f"{named(gold['collected_by']['name'])} does not collect this order any more: what is left is paid to you, and their commission " \
                   "is paid when it is completed.\n\n"
    return text, money


def ask_for_code(gold: dict, sent: dict) -> discord.Embed:
    """Before anything is saved."""
    text, money = _what_arrived(gold, sent)
    embed = whose(
        f"Whose Is This Gold? {gold['order_number']}", gold,
        f"{text}Write the code that came with the gold. If it is not the one of this order, nothing is saved.",
    )
    embed.add_field(name="Gold", value=money, inline=False)
    if gold["gold_paid"]:
        embed.add_field(name="Written Down Already", value=f"{gold['gold_paid']:,}g", inline=True)
    embed.add_field(name="Payment Code", value=f"`{gold['code']}`", inline=True)
    return embed


CHANGED = "Look at it again before you write more"  # how the API ends that refusal (collected_orders.py)


def refusal(why: str) -> tuple[str, bool]:
    """What the API refused, and if the window is over with it: what it read of the order is not so any more, and it would send it each time."""
    is_over = CHANGED in why
    return f"{why} Use the command again: it says what the order has now." if is_over else why, is_over


async def write_down(interaction: discord.Interaction, api, gold: dict, sent: dict) -> bool:
    """Send it to the API, and say what happened. False if it was refused and can be tried again. The interaction was answered already."""
    number, received = gold["order_number"], f"{sent['gold_amount']:,}g"
    result = await api.create_transaction(sent)
    if not result:  # it can have been saved, with an answer that did not arrive
        await interaction.followup.send(
            f"The server does not answer, so the gold may be written down already. See `/admin payments` of order **{number}** before you "
            "try again.", ephemeral=True,
        )
        return True
    if "error" in result:
        page = f"\n{link('/admin/payments/advertiser#gold-with-advertisers')}" if any(
            name in result["error"] for name in ONLY_ON_THE_WEB) else ""
        why, is_over = refusal(result["error"])
        await interaction.followup.send(why + page, ephemeral=True)
        return is_over

    late, is_open = result["order_status"] == "cancelled", result.get("refund_open", True)
    order = gold.get("hand_over") if sent.get("given_by") == "advertiser" else None
    name = named(gold["collected_by"]["name"]) if order else None
    # What did not arrive is what they kept, once nothing more has to come from them
    kept = result["gold_paid"] - gold["gold_paid"] - sent["gold_amount"] if order else 0
    if result["order_status"] == "completed" and gold.get("seat") and is_open:
        text = "The run of this seat is over, so this gold goes back. Trade it in the game, and then use `/admin refund`."
    elif late and is_open:
        text = f"Order **{number}** {'is' if sent.get('give_back') else 'stays'} cancelled. Trade the gold back in the game, and then use `/admin refund`."
    elif late:
        text = f"Order **{number}** stays cancelled. **Do not give anything back yet: {result['with_advertiser']:,}g is still with {name}.**"
    elif result.get("fully_paid"):
        text = "It is paid in full, and " + ("the seat is reserved." if gold.get("seat") else "a booster can do the order.")
    elif order:
        text = f"Part of the payment is written down. {result['with_advertiser'] - order['keep']:,}g is left to hand over."
    else:
        text = f"Part of the payment is written down. {result['total_gold'] - result['gold_paid']:,}g is left to pay."
    embed = whose("Gold Written Down" if late else "Payment Recorded", gold, text)
    embed.color = discord.Color.green()
    embed.add_field(name="Order", value=number, inline=True)
    embed.add_field(name="Received", value=received, inline=True)
    if late and is_open:
        embed.add_field(name="To Give Back", value=f"{result['gold_paid']:,}g", inline=True)
    elif late:
        embed.add_field(name="Arrived", value=f"{result['gold_paid']:,}g / {result['total_gold']:,}g", inline=True)
    else:
        embed.add_field(name="Total Paid", value=f"{result['gold_paid']:,}g / {result['total_gold']:,}g", inline=True)
    if kept:
        embed.add_field(name=f"Kept by {name}", value=f"{kept:,}g" + (". The customer gets all of it back" if late else ""), inline=True)
    embed.add_field(name="Received By", value=as_text(f"{sent['character_received']}-{sent['realm_received']}"), inline=True)
    embed.add_field(name="Method", value=sent["payment_method"].title(), inline=True)
    embed.add_field(
        name="Payment Code", inline=True,
        value="It is the one of the order" if not sent["without_code"]
        else f"It came without one. {'`/admin payments`' if late else 'The history of the order'} says it",
    )
    embed.add_field(name="Transaction ID", value=result["transaction_id"][:8], inline=True)
    if sent.get("total_gold") is not None:
        embed.add_field(name="Total", value=f"Changed to {sent['total_gold']:,}g", inline=False)
    await interaction.followup.send(embed=embed, ephemeral=True)
    return True


def ask_if_it_is_other_gold(number: str, already: int, money: str) -> discord.Embed:
    """The command brought all that it needs, and the order has gold of the same kind: it can be this one, if they use the command again because
    its answer did not come, or if another admin was first."""
    embed = discord.Embed(
        title=f"Is This Other Gold? {number}", color=discord.Color.gold(),
        description=f"{already:,}g of this order is written down already, as `/admin payments` says. If this gold is one of those, do nothing.",
    )
    embed.add_field(name="Gold", value=money, inline=False)
    return embed


class OtherGoldView(OnceView):
    def __init__(self, api, work):
        """`work`: as in OnceView.once."""
        super().__init__(api)
        self.work = work

    @discord.ui.button(label="It Is Other Gold: Write It Down", style=discord.ButtonStyle.success)
    async def write(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.once(interaction, self.work)


def ask_first(api, gold: dict, sent: dict) -> dict | None:
    """The window of a payment that has its code, if some gold is written down already. None: write it down."""
    if not gold["gold_paid"]:
        return None
    return {
        "embed": ask_if_it_is_other_gold(gold["order_number"], gold["gold_paid"], _what_arrived(gold, sent)[1]),
        "view": OtherGoldView(api, lambda event: write_down(event, api, gold, sent)),
    }


class GiverView(OnceView):
    """Who gave the gold of an order that its advertiser collects, or did. Then it asks for the code, if it was not in the
    command."""

    def __init__(self, api, gold: dict, sent: dict):
        super().__init__(api)
        self.gold, self.sent = gold, sent
        self.advertiser.label = f"{gold['collected_by']['name']}, its advertiser"
        self.customer.label = f"{gold['hand_over']['customer']}, its customer"
        self.advertiser.disabled = gold["hand_over"]["state"] == "arrived"  # what comes now is of a higher price

    @discord.ui.button(style=discord.ButtonStyle.primary)
    async def advertiser(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.gave_it(interaction, "advertiser")

    @discord.ui.button(style=discord.ButtonStyle.primary)
    async def customer(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.gave_it(interaction, "customer")

    async def gave_it(self, interaction: discord.Interaction, who: str) -> None:
        sent = {**self.sent, "given_by": who}
        asks = ask_first(self.api, self.gold, sent) if sent["payment_code"] else {
            "embed": ask_for_code(self.gold, sent), "view": CodeView(self.api, self.gold, sent)}
        if not asks:
            await self.once(interaction, lambda event: write_down(event, self.api, self.gold, sent))
            return
        await interaction.response.edit_message(**asks)
        self.stop()


class CodeModal(discord.ui.Modal, title="Payment Code"):
    code = discord.ui.TextInput(label="The Code That Came With the Gold", placeholder="PAY-…", max_length=64)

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
    is_part = gold["status"] == "completed" and gold.get("seat")  # of a seat of a raid run that is closed
    if is_part and not gold["refund"]:
        return "Nothing of this order goes back. A part of a seat does if an admin writes it when they close the run, or if a dispute decides it."
    if gold["status"] != "cancelled" and not is_part:
        return (
            "Only the gold of a cancelled order is given back here, and this one is not cancelled. The gold that a dispute gave back is written "
            f"down in Refunds to Send, in {link('/admin/payments/transactions?refund=' + gold['order_number'])} on the website."
        )
    if who := who_has_it(gold):
        return (
            f"{named(who['name'])} still has {who['has']:,}g of the customer. Write it down with `/admin confirm` when they hand it over: then all of "
            "it is given back at once."
        )
    if not gold["refund"]:
        return "This order has no gold to give back. If some arrived, write it down with `/admin confirm`."
    if gold["refund"]["status"] == "refunded":
        return "The customer has confirmed already that they have their gold."
    return None


def ask_to_return(gold: dict) -> discord.Embed:
    is_sent = gold["refund"]["status"] != "pending"
    order, kept = gold.get("hand_over"), ""
    if order and order["kept"]:
        kept = f"\n\n{named(gold['collected_by']['name'])} kept {order['kept']:,}g of it, and the customer gets all of it back."
        if order["owes"]:
            kept += f" They owe {order['owes']:,}g now in all."
    embed = whose(f"Give the Gold Back: {gold['order_number']}", gold, ((
        "The return is written down already, and the customer has not confirmed it. Do not send the gold again: only replace the code "
        "if they lost it, or if its 24 hours are over."
    ) if is_sent else (
        "Trade the gold back in the game first. This only writes it down, and gives you the code that the customer confirms it with."
    )) + kept)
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
            f"The refund code of order **{self.number}** is `{answer['code']}`. Give it to the customer in private: it is only "
            f"shown now, and it ends in 24 hours. They confirm it with `/my-status {self.number}`, or in "
            f"[the page of the order]({Config.FRONTEND_URL}/lookup?order={self.number})." if answer
            else "The server does not answer, so it may be written down already. See how the order is with `/admin refund` before you try again.",
            ephemeral=True,
        )
        return True
