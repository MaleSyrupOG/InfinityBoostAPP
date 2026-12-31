"""What an advertiser who collects the gold of their customer does with it, in the words of the web (HandOver.tsx): how much to collect,
to keep and to hand over, to whom, with which code and until when. And the two things that they can say of it.

The API says everything (shared_api.get_hand_over), and only to the advertiser of the order. Only they read these messages.
"""
import discord

from cogs.orders import receiver
from gold_by_mail import CopyButton
from paid_to_advertiser import is_over, named
from roll_embed import local_time

HAS_IT, HANDED_IT = "I Have the Gold", "I Handed It Over"


def _g(gold: int) -> str:
    return f"{gold:,}g"


def _to_whom(order: dict) -> str:
    if not order["to"]:
        return "An admin will tell you which character receives it."
    return f"Trade it to {receiver(order['to'])} and whisper the payment code `{order['code']}`, or mail it with the code as the subject, or let the addon do it."


def _to_hand_over(order: dict) -> list[str]:
    left, before = _g(order["left"]), local_time(order["before"])
    lines = []
    if order["is_cancelled"]:
        lines.append("This order was cancelled, so its customer gets everything back.")
    if order["arrived"]:
        lines.append(f"An admin has {_g(order['arrived'])}. {left} is left to hand over.")
    what = "all " if order["is_cancelled"] and not order["arrived"] else ""
    lines.append(f"**Hand over {what}{left}{'' if order['is_late'] else f' before {before}'}.**")
    if order["is_late"]:
        lines.append(f"It was due on {before}. Hand it over now: you can collect other orders again when an admin writes it down.")
    lines.append(_to_whom(order))
    if order["is_cancelled"] and order["commission"]:
        lines.append(f"If you keep your {_g(order['commission'])}, you owe them, and they come off your next commissions.")
    elif order["keep"]:
        lines.append(f"You keep {_g(order['keep'])}: it is your commission.")
    if order["only_customer_says"]:
        lines.append(f"{named(order['customer'])} says that they paid you. If they did not, tell an admin with `/ticket` before {before}.")
    return lines


def _arrived(order: dict) -> list[str]:
    keep, kept = order["keep"], order["kept"]
    if order["is_cancelled"]:
        return ["This order was cancelled, and its customer gets everything back."
                + (f" The {_g(kept)} that you kept count as gold that was already paid to you." if kept else "")]
    if not kept:
        what = f"Your commission of {_g(keep)} is paid to you when the order is completed."
    elif kept >= keep:
        what = f"Your commission of {_g(keep)} is paid: you kept it."
    else:
        what = f"You kept {_g(kept)} of your commission, and the other {_g(keep - kept)} is paid to you when the order is completed."
    return [f"An admin has the {_g(order['arrived'])}. {what}"]


def _handed_over(order: dict) -> list[str]:
    return ["You said that you handed it over. An admin is checking it."] + ([
        "You said it when its day had passed, so you can collect other orders again when an admin writes it down."
    ] if order["is_late"] else []) + ([
        f"The order was cancelled, so there is no commission. If you kept your {_g(order['commission'])}, hand them over too, or you owe them and "
        "they come off your next commissions."
    ] if order["is_cancelled"] and order["commission"] else [])


def _to_collect(order: dict) -> list[str]:
    with_them = f" with {receiver(order['collect_with'])}" if order["collect_with"] else ""
    return [
        f"Collect **{_g(order['price'])}** from {named(order['customer'])}{with_them}. They whisper you the payment code `{order['code']}`.",
        f"You keep {_g(order['keep'])} ({order['rate_display']}) and hand over {_g(order['left'])} to an admin. The order starts then.",
    ]


TEXTS = {
    "to_collect": _to_collect,
    "to_hand_over": _to_hand_over,
    "handed_over": _handed_over,
    "arrived": _arrived,
    "closed": lambda order: ["This order was cancelled. Do not take its gold."],
    "moved": lambda order: ["An admin collects this order now. Do not take its gold. Your commission is paid to you when it is completed."],
}


def debt(owes: int, to: dict | None) -> str:
    """What they owe in all, and never worked out from one order."""
    where = f"trade or mail it to {receiver(to)}, and tell an admin" if to else "ask an admin which character receives it"
    return f"You owe {_g(owes)} in all. It comes off your next commissions. To pay it back now, {where}."


def in_a_list(order: dict) -> str | None:
    """What they have to do with the gold of one of their orders, in one line. `order`: one of shared_api.get_advertiser_orders."""
    gold = order.get("hand_over")
    if not gold:
        return None
    number = order["order_number"]
    if gold["state"] == "to_hand_over":
        when = f"it was due on {local_time(gold['before'])}" if is_over(gold["before"]) else f"before {local_time(gold['before'])}"
        return f"Hand over {_g(gold['left'])}, {when}: `/hand-over {number}`"
    if gold["state"] == "to_collect":
        return f"You collect it, and hand over {_g(gold['left'])}: `/hand-over {number}`"
    if gold["state"] == "handed_over":
        return "Being checked: you said that you handed it over"
    return f"Kept {_g(gold['kept'])}" if gold["kept"] else None


def the_gold_of(number: str, order: dict) -> discord.Embed:
    lines = TEXTS[order["state"]](order)
    if order["owes"]:
        lines.append(debt(order["owes"], order["pay_back_to"]))
    return discord.Embed(title=f"The Gold of {number}", description="\n\n".join(lines), color=discord.Color.gold())


def _question(order: dict) -> tuple[str, str] | None:
    """The button that they have now, and what it asks before it says anything."""
    if order["state"] == "to_collect" or order["can_say_paid"]:
        return HAS_IT, (
            f"Has {named(order['customer'])} given you the {_g(order['price'])}? They hear that you have it, and you have 24 hours to hand it over."
        )
    if order["state"] == "to_hand_over":
        to = f" to {receiver(order['to'])}" if order["to"] else ""
        return HANDED_IT, f"Have you traded or mailed the {_g(order['left'])}{to}? The admins look for it now."
    return None


def its_button(api, number: str, order: dict) -> "HandOverView | None":
    asks = _question(order)
    return HandOverView(api, number, *asks) if asks else None


class HandOverView(discord.ui.View):
    """Under how the gold of an order is: what its advertiser can say of it now. It asks if it is true, and then says it."""

    def __init__(self, api, number: str, label: str, question: str):
        super().__init__(timeout=600)
        self.api, self.number, self.question = api, number, question
        self.say.label = label
        if label == HANDED_IT:
            self.add_item(CopyButton(api, number))

    @discord.ui.button(style=discord.ButtonStyle.success)
    async def say(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_message(
            self.question, view=SureView(self.api, self.number, self.question), ephemeral=True,
        )


class SureView(discord.ui.View):
    def __init__(self, api, number: str, question: str):
        super().__init__(timeout=600)
        self.api, self.number, self.question = api, number, question

    @discord.ui.button(label="Yes", style=discord.ButtonStyle.success)
    async def yes(self, interaction: discord.Interaction, button: discord.ui.Button):
        """The order can have changed since it asked: a Yes to another question is never sent."""
        await interaction.response.defer()
        person = str(interaction.user.id)
        order = await self.api.get_hand_over(self.number, person)
        asks, note = _question(order) if order and "error" not in order else None, None
        if asks and asks[1] == self.question:
            answer = await (
                self.api.submit_payment(self.number, person, paid_advertiser=True) if asks[0] == HAS_IT else self.api.hand_over(self.number, person)
            )
            order = answer.get("hand_over", answer) if answer else None
        elif order and "error" not in order:
            note = "This order has changed. Look at it again."
        if not order or "error" in order:
            text = order["error"] if order else f"The server does not answer. See how it is with `/hand-over {self.number}` before you try again."
            await interaction.edit_original_response(content=text, view=None)
            return
        await interaction.edit_original_response(
            content=note, embed=the_gold_of(self.number, order), view=its_button(self.api, self.number, order),
        )
