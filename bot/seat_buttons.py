"""What a customer does in a run with the buttons of Discord: buy a seat, see how theirs is, cancel it or say that they cannot come.

Everything is for whoever pressed, and nobody else reads it. What each one can do and what it costs is of the API, with the rules of the
web (GET /bot/raids/{number}/seat): the bot shows its reason. The boosters have theirs in run_buttons.py.
"""
import discord

import looks
from cogs.orders import BalanceView
from menus import MENU
from raid_embed import (
    add_only_faction, add_what_is_sold, class_name, only_faction, run_title, until_when_it_is_cancelled, when, your_seat,
)
from roll_embed import local_time
from run_buttons import RunButton
from service_prices import add_total
from talk import name_of, refused_by_the_api, say
from config import Config
from validation import as_text
from wording import lasts, region_and_faction

NO_ITEM = "none"


def _add_buttons(view: discord.ui.View, buttons: list[tuple]) -> None:
    for label, style, does in buttons:
        button = discord.ui.Button(label=label, style=style)
        button.callback = does
        view.add_item(button)


# --------------------------------------------------------------------------------------------- buying one


def before_embed(page: dict) -> discord.Embed:
    """What a customer reads before they choose. The web says the same (components/raids/BuySeat.tsx)."""
    run = page["run"]
    embed = discord.Embed(
        title=f"A Seat in {run_title(run)}", color=looks.RUN[run["status"]].color,
        description="Read it, and then choose. Nothing is ordered until you confirm its price.",
    )
    embed.add_field(name="When", value=when(run), inline=False)
    if run["service"]["estimated_minutes"]:
        embed.add_field(name="Lasts", value=lasts(run["service"]["estimated_minutes"]), inline=False)
    add_only_faction(embed, run)
    embed.add_field(name="Cancel for Your Gold", value=until_when_it_is_cancelled(run), inline=False)
    add_what_is_sold(embed, run)
    embed.add_field(name="Who Gets What", value=looks.WHO_GETS_WHAT, inline=False)
    embed.add_field(name="Before You Pay", value="\n".join(f"• {line}" for line in looks.BEFORE_A_SEAT), inline=False)
    return embed


async def buy(interaction: discord.Interaction, page: dict, classes: list[dict]) -> None:
    if page["cannot_buy"]:
        await say(interaction, page["cannot_buy"])
        return
    await say(interaction, embed=before_embed(page), view=ChooseSeatView(page, classes))


def _options(sells: list[dict], kind: str) -> list[discord.SelectOption]:
    """What is left to buy. A menu takes 25: with more, the others are on the website."""
    return [
        discord.SelectOption(
            label=f"{sold['name'][:70]} · {'+ ' if kind == 'item' else ''}{sold['price']:,}g", value=sold["id"],
            description=sold["description"][:100] or None,
        ) for sold in sells if sold["kind"] == kind and sold["left"]
    ]


class ChooseSeatView(discord.ui.View):
    """The type of seat, an item if they want one, their class and, if the run takes both, their faction. Then a form asks for the character."""

    def __init__(self, page: dict, classes: list[dict]) -> None:
        super().__init__(timeout=600)
        self.page, self.chosen = page, {"item": NO_ITEM}
        run, worn = page["run"], [one for one in classes if page["run"]["armor"] in (None, one["armor"])]
        items = _options(run["sells"], "item")
        self._menu("seat", "Type of seat", _options(run["sells"], "seat")[:MENU])
        if items:
            none = discord.SelectOption(label="No item, only the seat", value=NO_ITEM)
            self._menu("item", "An item on top of it, if you want one", [none, *items[:MENU - 1]])
        self._menu("class", "Your class", [discord.SelectOption(label=one["name"], value=one["key"]) for one in worn])
        if only_faction(run):
            self.chosen["faction"] = run["faction"]
        else:
            self._menu("faction", "Your faction", [
                discord.SelectOption(label=name.capitalize(), value=name) for name in ("alliance", "horde")
            ])
        _add_buttons(self, [("Next", discord.ButtonStyle.success, self.write)])

    def _menu(self, what: str, asks: str, options: list[discord.SelectOption]) -> None:
        menu = discord.ui.Select(placeholder=asks, options=options)

        async def chosen(interaction: discord.Interaction) -> None:
            self.chosen[what] = menu.values[0]
            await interaction.response.defer()

        menu.callback = chosen
        self.add_item(menu)

    async def write(self, interaction: discord.Interaction) -> None:
        if not {"seat", "class", "faction"} <= self.chosen.keys():
            what = "your type of seat and your class" if only_faction(self.page["run"]) else "your type of seat, your class and your faction"
            await interaction.response.send_message(f"Choose {what} first.", ephemeral=True)
            return
        await interaction.response.send_modal(SeatModal(self.page, self.chosen))


class SeatModal(discord.ui.Modal):
    def __init__(self, page: dict, chosen: dict) -> None:
        super().__init__(title=f"Your Character in {page['run']['name']}"[:45])
        self.page, self.choice = page, dict(chosen)
        self.character = discord.ui.TextInput(label="Character", min_length=2, max_length=50)
        self.realm = discord.ui.TextInput(label="Realm", min_length=2, max_length=50)
        self.add_item(self.character)
        self.add_item(self.realm)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True, thinking=True)
        order = {
            "price_id": self.choice["seat"], "item_id": None if self.choice["item"] == NO_ITEM else self.choice["item"],
            "character_name": self.character.value, "character_realm": self.realm.value, "character_class": self.choice["class"],
            "faction": self.choice["faction"],
        }
        price = await interaction.client.shared_api.get_seat_price(self.page["run"]["number"], interaction.user.id, _choice(order))
        if await refused_by_the_api(interaction, price):
            return
        view = ReviewSeatView(interaction.client.get_cog("OrdersCog"), self.page["run"], order, price, interaction.user)
        await say(interaction, embed=view.review(), view=view)


def _choice(order: dict, affiliate: bool = False, loyalty: bool = False) -> dict:
    return {
        "price_id": order["price_id"], "item_id": order["item_id"], "use_affiliate_balance": affiliate, "use_loyalty_balance": loyalty,
    }


class ReviewSeatView(BalanceView):
    """The last step: what it costs, with the balance that they choose to use, and the button that orders it. As in any other order with
    balance, a lost answer or a double press orders once."""

    NOTHING_YET = "Nothing is ordered, and no balance is used, until you confirm it. The seat is yours when its payment is confirmed."

    def __init__(self, cog, run: dict, order: dict, price: dict, user) -> None:
        self.run, self.user = run, user
        super().__init__(cog, run["service"], {**order, "region": run["region"]}, price)

    def _bought(self, ident: str | None) -> dict | None:
        return next((sold for sold in self.run["sells"] if sold["id"] == ident), None)

    def review(self) -> discord.Embed:
        order, quote = self.order, self.quote
        embed = discord.Embed(title="Review Your Seat", description=self.NOTHING_YET, color=discord.Color.gold())
        embed.add_field(name="Run", value=as_text(run_title(self.run)), inline=False)
        embed.add_field(name="When", value=when(self.run), inline=False)
        embed.add_field(name="Seat", value=f"{as_text(self._bought(order['price_id'])['name'])} · {quote['seat']:,}g", inline=True)
        if order["item_id"]:
            embed.add_field(name="Item", value=f"{as_text(self._bought(order['item_id'])['name'])} · {quote['item']:,}g", inline=True)
        embed.add_field(
            name="Character", inline=False,
            value=as_text(f"{order['character_name']}-{order['character_realm']}")
            + f" ({region_and_faction(order['region'], order['faction'])}), {class_name(order['character_class'])}",
        )
        if how := (self.run.get("gets_in") or {}).get(order["faction"]):
            embed.add_field(name="How You Get In", value=as_text(how), inline=False)
        embed.add_field(name="Cancel for Your Gold", value=until_when_it_is_cancelled(self.run), inline=False)
        add_total(embed, {**quote, "total_gold": quote["to_pay"]}, "You Pay")
        return embed

    async def ask(self, uses: dict) -> dict | None:
        return await self.cog.api.get_seat_price(self.run["number"], self.user.id, _choice(self.order, **uses))

    async def place(self) -> dict | None:
        order = {name: value for name, value in self.order.items() if name != "region"}
        return await self.cog.api.buy_seat(self.run["number"], self.user, {
            **order, **_choice(self.order, **self.uses), "expected_price": self.quote["price"], "expected_to_pay": self.quote["to_pay"],
        })


# -------------------------------------------------------------------------------------------- their seat


# What the report says of an item, for who paid it
YOUR_ITEM = {"given": "you got your item", "not_given": "your item did not drop", "their_fault": "you could not receive your item"}


def _how_it_goes(seat: dict) -> str:
    """A seat that is paid, from the day before to the end of its run."""
    if seat["run_status"] in ("scheduled", "in_progress"):
        if seat["is_absent"]:
            return "You said that you cannot come. Its leader knows it."
        return "It has started." if seat["run_status"] == "in_progress" else "Your seat is reserved."
    died = f"{seat['bosses_killed']} of {seat['bosses_total']} bosses died"
    if seat["run_status"] == "completed":
        back = ""
        if seat["returned"]:
            # Why it goes back is in how it went. What somebody decided apart from that is not
            died += f" and {YOUR_ITEM['not_given']}" if seat["item_result"] == "not_given" else ""
            decided = next((why for why in seat["return_why"].split(". ") if why.endswith("decided it")), None)
            gold = f"{seat['returned']:,}g"
            back = (f" You got {gold} back." if seat["is_back"] else f" {gold} goes back to you.") + (f" {as_text(decided)}." if decided else "")
        how = died if not seat["is_absent"] else "you did not come" + ("" if back else ", so its gold is not given back")
        return f"This run is over: {how}.{back}"
    how = "you did not come" if seat["is_absent"] else " and ".join(filter(None, (died, YOUR_ITEM.get(seat["item_result"]))))
    return f"By the report of its leader, {how}. An admin looks at it and closes the run."


def _how_it_is(seat: dict) -> str:
    """As the page of the order says it (components/raids/SeatOfOrder.tsx)."""
    if seat["status"] != "pending":
        return _how_it_goes(seat)
    if seat["no_seat_left"]:
        return f"{seat['no_seat_left']}. An admin looks at your payment and gives your gold back."
    if seat["is_sent"]:
        return "An admin is looking for your payment. The seat is yours when it is confirmed."
    if seat["hold"]:
        return f"{looks.WAIT_FOR_A_SEAT} You will read here if it is free."
    if not seat["can_pay"]:
        return looks.SALES_ARE_CLOSED + (f" An admin decides about the {seat['gold_paid']:,}g that arrived." if seat["gold_paid"] else "")
    due = f", before {local_time(seat['pay_before'])}" if seat["pay_before"] else ""
    return f"It is not yours until its payment is confirmed. {seat['total_gold'] - seat['gold_paid']:,}g is left to pay{due}: its order says how."


def _who_invites(seat: dict) -> str:
    """As the page of the order says it (components/raids/SeatOfOrder.tsx). Once the run is over nobody invites them."""
    how, name = as_text(seat.get("gets_in") or ""), as_text(seat["leader"] or "")
    if how or not name:
        return ". ".join(filter(None, (name, how))) or "Nobody yet"
    invites = seat["leader_character"] and seat["run_status"] in ("scheduled", "in_progress")
    return f"{name}. {as_text(seat['leader_character'])} invites you in the game" if invites else name


def seat_embed(page: dict) -> discord.Embed:
    run, seat = page["run"], page["seat"]
    embed = discord.Embed(title=run_title(run), description=_how_it_is(seat), color=looks.RUN[run["status"]].color)
    embed.add_field(name="When", value=when(run), inline=False)
    embed.add_field(name="Your Seat", value=your_seat(seat), inline=False)
    embed.add_field(
        name="Character", inline=False, value=" · ".join(filter(None, (
            as_text(f"{seat['character_name']}-{seat['character_realm']}"),
            class_name(seat["character_class"]) if seat["character_class"] else None,
        ))),
    )
    embed.add_field(name="Leader", value=_who_invites(seat), inline=False)
    if seat["run_status"] == "scheduled":
        embed.add_field(name="Cancel for Your Gold", value=until_when_it_is_cancelled(run), inline=False)
    embed.add_field(name="Order", value=seat["order_number"], inline=True)
    return embed


async def my_seat(interaction: discord.Interaction, page: dict) -> None:
    await say(interaction, embed=seat_embed(page), view=MySeatView(page))


class MySeatView(discord.ui.View):
    def __init__(self, page: dict) -> None:
        super().__init__(timeout=600)
        self.page, seat = page, page["seat"]
        if seat["can_cancel"]:
            _add_buttons(self, [(looks.CANCEL_SEAT, discord.ButtonStyle.danger, self.ask)])
        elif seat["can_say_absent"]:
            _add_buttons(self, [(looks.CANNOT_COME, discord.ButtonStyle.danger, self.ask)])
        if seat.get("can_object"):
            self.add_item(RunButton("seatwrong", page["run"]["number"]))
        self.add_item(discord.ui.Button(label="See My Order", url=f"{Config.FRONTEND_URL}/lookup?order={seat['order_number']}"))

    async def ask(self, interaction: discord.Interaction) -> None:
        await interaction.response.edit_message(content=_what_comes_back(self.page), embed=None, view=NotGoingView(self.page))


def _what_comes_back(page: dict) -> str:
    seat, name = page["seat"], name_of(page)
    if not seat["can_cancel"]:
        return (
            f"The limit to cancel your seat in **{name}** has passed, so its gold is **not given back**. Its leader will know that you cannot "
            "come, and your seat stays in the run. Is it right?"
        )
    back = [
        f"an admin gives you your {seat['gold_paid']:,}g back in the game" if seat["gold_paid"] else None,
        f"you have your {seat['balance_used']:,}g of balance again at once" if seat["balance_used"] else None,
    ]
    said = " and ".join(filter(None, back))
    owed = " If you owe gold as an affiliate, your affiliate balance pays that first." if seat.get("affiliate_balance_used") else ""
    sent = " If you sent its gold already, an admin gives it back when it arrives." if seat["is_sent"] and not seat["gold_paid"] else ""
    return f"Your seat in **{name}** will be for somebody else{f': {said}' if said else ''}.{owed}{sent} Is it right?"


class NotGoingView(discord.ui.View):
    """They read what comes back before they say yes. The API looks at the limit again."""

    def __init__(self, page: dict) -> None:
        super().__init__(timeout=600)
        self.page, self.cancels = page, page["seat"]["can_cancel"]
        _add_buttons(self, [("Yes, cancel my seat" if self.cancels else "Yes, I can't come", discord.ButtonStyle.danger, self.yes)])

    async def yes(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer()
        api, number = interaction.client.shared_api, self.page["run"]["number"]
        answer = await (api.cancel_seat if self.cancels else api.cannot_come_to_run)(number, interaction.user.id)
        if await refused_by_the_api(interaction, answer):
            return
        name = name_of(self.page)
        done = f"Your seat in **{name}** is cancelled." if self.cancels else f"Whoever leads **{name}** knows that you cannot come: its leader, or the admins."
        await interaction.edit_original_response(content=done, view=None)


async def cannot_come(interaction: discord.Interaction, page: dict) -> None:
    """The button of the reminder, which can be pressed days later. Who can still cancel does not lose their gold with it."""
    seat = page["seat"]
    if not seat or not (seat["can_cancel"] or seat["can_say_absent"]):
        await say(interaction, _how_it_is(seat) if seat else f"You have no seat in **{name_of(page)}**.")
        return
    await say(interaction, _what_comes_back(page), view=NotGoingView(page))
