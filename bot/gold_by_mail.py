"""The lists of mails for the addon of the game, and the codes that it gives back, in Discord.

The API makes the lists and reads the codes (backend/app/services/addon_codes.py): here they are only shown, in the words of the web, and
carried. Only whoever asked reads these messages.
"""
from collections import Counter
from io import BytesIO

import discord

from addon_text import FIELD, add_import_text
from gold import OnceView
from talk import NO_ANSWER
from validation import as_text
from wording import counted, in_utc

MENU, MENUS = 25, 4  # the options of a menu of Discord, and how many go in a message with a row for the buttons
TEXT = 4000  # Discord takes 4,096 in the text of a message
MARKS = {"done": "✅", "already": "☑️", "refused": "❌"}


def _name(text: str) -> str:
    """Whoever wrote it cannot give it a link nor another look."""
    return as_text(discord.utils.escape_markdown(text))


def _fit(lines: list[str], most: int, filename: str) -> str:
    """The lines that fit, and where all of them are."""
    if len("\n".join(lines)) <= most:
        return "\n".join(lines)
    note, kept = f"… all of it in {filename}", []
    for line in lines:
        if len("\n".join([*kept, line, note])) > most:
            break
        kept.append(line)
    return "\n".join([*kept, note])


def _file(lines: list[str], most: int, filename: str) -> list[discord.File]:
    return [discord.File(BytesIO(in_utc("\n".join(lines)).encode()), filename=filename)] if len("\n".join(lines)) > most else []


# ------------------------------------------------------------------------------------------------ a list to send


def the_list(answer: dict) -> dict:
    """What the API gives for the addon, as a message: what it sends, what is left out and why, the code, and what to do with it."""
    mails = [f"**{_name(mail['what'])}**: {mail['gold']:,}g to `{as_text(mail['to'])}`" for mail in answer["mails"]]
    left_out = []
    for row in answer["left_out"]:
        gold = "" if row["gold"] is None else f", {row['gold']:,}g"
        left_out.append(f"**{_name(row['what'])}**{gold}: {as_text(row['why'])}")
    embed = discord.Embed(title="Gold List for the Addon", color=discord.Color.gold())
    if not answer["code"]:
        embed.description = "There is nothing to send with the addon now."
    else:
        title = f"{counted(len(mails), 'Mail')}, {answer['total']:,}g"
        embed.add_field(name=title, value=_fit(mails, FIELD, "ib_mails.txt"), inline=False)
    if left_out:
        embed.add_field(name="Not in the List", value=_fit(left_out, FIELD, "ib_mails.txt"), inline=False)
    files = _file([*mails, "", "Not in the list", *left_out], FIELD, "ib_mails.txt") if any(
        len("\n".join(lines)) > FIELD for lines in (mails, left_out)) else []
    if answer["code"]:
        embed.add_field(name="What to Do", value="\n".join(f"{n}. {step}" for n, step in enumerate(answer["how"], 1)), inline=False)
        code = add_import_text(embed, answer["code"], "ib_gold_list.txt")
        files += code.values()
    return {"embed": embed, **({"files": files} if files else {})}


class CopyButton(discord.ui.Button):
    """Under what an advertiser has to hand over: the list of one order, or of all of them."""

    def __init__(self, api, number: str | None = None):
        super().__init__(label="Copy for the Addon", style=discord.ButtonStyle.secondary, row=1)
        self.api, self.number = api, number

    async def callback(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        answer = await self.api.hand_overs_by_mail(str(interaction.user.id), self.number)
        if not answer or "error" in answer:
            await interaction.followup.send(answer["error"] if answer else NO_ANSWER, ephemeral=True)
            return
        await interaction.followup.send(**the_list(answer), ephemeral=True)


# ---------------------------------------------------------------------------------------------- what was sent


def what_was_said(title: str, answer: dict, name: str) -> dict:
    """What happened to each mail of a code. `name`: which field says what each one is."""
    lines = [
        f"{MARKS[row['outcome']]} **{_name(row[name] or 'A mail')}**, {row['gold']:,}g: {as_text(row['says'], 1000)}" for row in answer["rows"]]
    said = " ".join(filter(None, [answer["says"], answer.get("left")]))
    refused = any(row["outcome"] == "refused" for row in answer["rows"])
    embed = discord.Embed(
        title=title, description=f"{as_text(said)}\n\n{_fit(lines, TEXT - len(said) - 100, 'ib_answer.txt')}",
        color=discord.Color.orange() if refused else discord.Color.green(),
    )
    files = _file(lines, TEXT - len(said) - 100, "ib_answer.txt")
    return {"embed": embed, **({"files": files} if files else {})}


# ------------------------------------------------------------------------------------------- /payout-export


def _payout(one: dict) -> str:
    numbers = [order["order_number"] for order in one["orders"]]
    return f"**{_name(one['name'])}**: {one['amount']:,}g to `{as_text(one['to'])}` ({', '.join(numbers[:3])}{'...' if len(numbers) > 3 else ''})"


def what_to_look_at(payouts: list[dict]) -> list[str]:
    """What an admin reads before they pay these, as in Booster Payouts. It stops nothing. The accounts go first: the field of a message has room for
    some lines only."""
    lines = [f"**{_name(one['name'])}**: {one['problem']}" for one in payouts if one.get("problem")]
    for one in payouts:
        if said := one.get("confirmed_gold_of"):
            which = ", ".join(said) if len(said) < 4 else f"{', '.join(said[:3])} and {len(said) - 3} more"
            lines.append(f"**{_name(one['name'])}**: They confirmed the gold of {which} themselves")
    return lines


def what_it_opens(seen: dict) -> dict:
    """Before anything is open: who, how much, and what is left out."""
    new, old = seen["to_open"], seen["open_already"]
    left_out = [
        f"**{_name(row['order_number'])}**: {as_text(row['reason'])}"
        + (f" ({', '.join(map(_name, row['boosters']))})" if row["boosters"] else "") for row in seen["left_out"]
    ]
    embed = discord.Embed(title="Payout Export", color=discord.Color.gold())
    # Apart and first: among twenty payouts it can stay in the file, and the admin has to read it before the gold goes out
    parts = {
        "Look at This": what_to_look_at([*new, *old]), "To Open": [_payout(one) for one in new], "Open Already": [_payout(one) for one in old], "Not Exported": left_out,
    }
    if new:
        several = len(new) != 1
        embed.description = (
            f"This opens {counted(len(new), 'payout')} of {sum(one['amount'] for one in new):,}g in all: "
            f"{'their' if several else 'its'} orders are yours to pay, and nobody else pays them. Then you get the list for the addon."
        )
    elif not old:
        embed.description = "No payouts to export."
    for name, lines in parts.items():
        if lines:
            embed.add_field(name=name, value=_fit(lines, FIELD, "ib_payouts_details.txt"), inline=False)
    long = any(len("\n".join(lines)) > FIELD for lines in parts.values())
    everything = "\n".join(line for name, lines in parts.items() if lines for line in (name, *lines, ""))
    files = [discord.File(BytesIO(everything.encode()), filename="ib_payouts_details.txt")] if long else []
    return {"embed": embed, **({"files": files} if files else {})}


class OpenPayoutsView(OnceView):
    """The admin says yes to what /payout-export showed. A payout is opened before its gold goes out: that is what reserves its orders."""

    def __init__(self, api, seen: dict):
        super().__init__(api)
        self.seen = seen
        count = len(seen["to_open"])
        self.open.label = f"Open {counted(count, 'Payout')}"

    @discord.ui.button(style=discord.ButtonStyle.success)
    async def open(self, interaction: discord.Interaction, button: discord.ui.Button):
        await self.once(interaction, lambda event: open_and_list(event, self.api, self.seen))


async def open_and_list(interaction: discord.Interaction, api, seen: dict) -> bool:
    """Open them, if there is any, and give the list with the ones that were open already. False if the API refused it."""
    answer = await api.open_payouts(seen, interaction.user.id)
    if answer and "error" in answer:
        await interaction.followup.send(answer["error"], ephemeral=True)
        return False
    if not answer:
        await interaction.followup.send(
            "The server does not answer, so they may be open already. Use `/payout-export` again: it says which ones are.", ephemeral=True)
        return True
    await interaction.followup.send(**the_list(answer), ephemeral=True)
    return True


# --------------------------------------------------------------------------------------- /admin arrived


def _what_happens(mail: dict) -> str:
    """In one line: what the mail would do, and why it has no tick."""
    if mail["why_not"]:
        return as_text(mail["why_not"], 500)
    chosen = next((one for one in mail["outcomes"] if one["given_by"] == mail["given_by"]), None)
    does = [chosen["happens"] or chosen["why_not"]] if chosen else []
    return " ".join(as_text(text, 500) for text in (*does, *mail["doubts"], *mail["notes"]))


def what_arrived(answer: dict) -> dict:
    """Nothing of it is written down yet."""
    lines = [
        f"{'☑️' if mail['tick'] else '▫️'} **{_name(mail['order_number'] or mail['code'])}**, {mail['gold']:,}g from `{as_text(mail['sender'])}`: "
        + _what_happens(mail) for mail in answer["mails"]
    ]
    said = "Nothing is written down yet. Choose the ones that are right, and press Write Them Down."
    text = f"{said}\n\n{_fit(lines, TEXT - 200, 'ib_arrived.txt')}"
    embed = discord.Embed(title="What Arrived in the Mail", description=text, color=discord.Color.gold())
    files = _file(lines, TEXT - 200, "ib_arrived.txt")
    return {"embed": embed, **({"files": files} if files else {})}


class ArrivedView(OnceView):
    """The mails that can be written down, each one with who gave it. The ones that are as they should be are chosen already."""

    def __init__(self, api, answer: dict):
        super().__init__(api)
        self.character, self.mails = answer["character"], answer["mails"]
        options = [
            discord.SelectOption(
                label=f"{mail['order_number']}, {mail['gold']:,}g from {mail[one['given_by']]}"[:100], value=f"{n}:{one['given_by']}",
                description=in_utc(" ".join([one["happens"], *mail["doubts"]]))[:100], default=mail["tick"] and one["given_by"] == mail["given_by"],
            )
            for n, mail in enumerate(self.mails) for one in mail["outcomes"] if not mail["why_not"] and not one["why_not"]
        ]
        self.chosen: dict[int, list[str]] = {}
        for page in range(0, min(len(options), MENU * MENUS), MENU):
            shown = options[page:page + MENU]
            menu = discord.ui.Select(
                placeholder="Which ones are written down?", options=shown, min_values=0, max_values=len(shown), row=page // MENU)
            self.chosen[page] = [option.value for option in shown if option.default]
            menu.callback = self._chooses(page, menu)
            self.add_item(menu)
        self.write.disabled = not options

    def _chooses(self, page: int, menu: discord.ui.Select):
        async def chosen(interaction: discord.Interaction) -> None:
            self.chosen[page] = list(menu.values)
            await interaction.response.defer()
        return chosen

    @discord.ui.button(label="Write Them Down", style=discord.ButtonStyle.success, row=4)
    async def write(self, interaction: discord.Interaction, button: discord.ui.Button):
        chosen = [value.split(":") for page in sorted(self.chosen) for value in self.chosen[page]]
        twice = [n for n, times in Counter(n for n, _ in chosen).items() if times > 1]
        if not chosen or twice:
            why = f"Choose one of the two who can have given {self.mails[int(twice[0])]['order_number']}." if twice else "Choose at least one."
            await interaction.response.send_message(why, ephemeral=True)
            return
        ticked = []
        for n, given_by in sorted(chosen, key=lambda one: int(one[0])):
            mail = self.mails[int(n)]
            ticked.append({
                **{name: mail[name] for name in ("sender", "code", "copper", "at", "arrived_before")}, "given_by": given_by,
                "sure": bool(mail["doubts"]),
                # The seat is taken, and they read that its gold goes back
                "give_back": any(one["given_by"] == given_by and one.get("gives_back") for one in mail["outcomes"]),
            })
        await self.once(interaction, lambda event: self._send(event, ticked))

    async def _send(self, interaction: discord.Interaction, ticked: list[dict]) -> bool:
        answer = await self.api.write_arrived(self.character, ticked, interaction.user.id)
        if answer and "error" in answer:
            await interaction.followup.send(answer["error"], ephemeral=True)
            return False
        if not answer:
            await interaction.followup.send(
                "The server does not answer, so some may be written down already. Use `/admin arrived` again with the same code: it says which ones "
                "are.", ephemeral=True)
            return True
        await interaction.followup.send(**what_was_said("Gold Written Down", answer, "order_number"), ephemeral=True)
        return True
