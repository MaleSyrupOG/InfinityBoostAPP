"""What somebody does in a run with the buttons of Discord: sign up, see how they are in it, and answer the boosters.

The buttons have the number of the run, so they work after the bot restarts. Everything is for whoever pressed, and nobody else reads
it. What each one may do and read is of the API, with the rules of the web (GET /bot/raids/{number}/crew): the bot shows its reason.
The night itself, from Start to Close, is in night_buttons.py.
"""
import re
from collections.abc import Awaitable
from datetime import datetime, timezone

import discord

import looks
import night_buttons
from menus import PagedMenu
from raid_embed import add_only_faction, as_many as _as_many, class_name, only_faction, plays, role_counts, run_title, when, who_leads
from roll_embed import ROLE_LABELS, local_time
from talk import NO_ANSWER, name_of as _name, refused_by_the_api as _refused, say as _say
from validation import as_text
from wording import counted, lasts

FIELD = 1024  # the characters that Discord takes in a field
WHILE_THEY_GO = ("scheduled", "in_progress")  # somebody can still sign up, get in or leave

# "leave" and "wrong" are of a booster, and "seat", "absent" and "seatwrong" of a customer (seat_buttons.py)
LABELS = {
    "seat": looks.RUN_SALES["open"], "signup": "Sign up", "mine": "My raid", "manage": "Manage", "leave": "I can't come",
    "absent": "I can't come", "wrong": looks.NOT_RIGHT, "seatwrong": looks.NOT_RIGHT,
}
STYLES = {
    "seat": discord.ButtonStyle.primary, "signup": discord.ButtonStyle.success, "leave": discord.ButtonStyle.danger,
    "absent": discord.ButtonStyle.danger,
}


class RunButton(
    discord.ui.DynamicItem[discord.ui.Button], template=r"raid:(?P<what>seat|signup|mine|manage|leave|absent|wrong|seatwrong):(?P<number>\d{1,9})",
):
    """One of the buttons of a run, in its message, in its channel or in a private message."""

    def __init__(self, what: str, number: int) -> None:
        super().__init__(discord.ui.Button(
            label=LABELS[what], style=STYLES.get(what, discord.ButtonStyle.secondary), custom_id=f"raid:{what}:{number}",
        ))
        self.what, self.number = what, number

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Button, match: re.Match):
        return cls(match.group("what"), int(match.group("number")))

    async def callback(self, interaction: discord.Interaction) -> None:
        if self.what in ("wrong", "seatwrong"):  # Discord only takes a form as the first answer. The API says if it is of no use any more
            await interaction.response.send_modal(night_buttons.WrongModal(self.number, self.what == "seatwrong"))
            return
        await interaction.response.defer(ephemeral=True, thinking=True)  # the API can take more than the three seconds of Discord
        api = interaction.client.shared_api
        if self.what in ("seat", "mine", "absent"):
            theirs = await api.get_seat(self.number, interaction.user.id)
            if await _refused(interaction, theirs):
                return
            if self.what != "mine" or theirs["seat"]:
                await self._of_a_customer(interaction, theirs)
                return
        page = await api.get_run_crew(self.number, interaction.user.id)
        if self.what == "mine" and page and "error" in page:  # they are no booster, so they are not told to sign up
            how = f" To get one, press **{LABELS['seat']}**." if theirs["run"]["sales"] == "open" else ""
            await _say(interaction, f"You have no seat in **{_name(theirs)}**.{how}")
            return
        if await _refused(interaction, page):
            return
        classes = await api.get_classes() if self.what != "leave" else []
        if classes is None:
            await _say(interaction, NO_ANSWER)
            return
        await {"signup": _sign_up, "mine": _my_raid, "manage": _manage, "leave": _leave}[self.what](interaction, page, classes)

    async def _of_a_customer(self, interaction: discord.Interaction, page: dict) -> None:
        import seat_buttons  # it uses the windows of the orders, which come after this in the start of the bot

        if self.what == "mine":
            await seat_buttons.my_seat(interaction, page)
        elif self.what == "absent":
            await seat_buttons.cannot_come(interaction, page)
        elif (classes := await interaction.client.shared_api.get_classes()) is None:
            await _say(interaction, NO_ANSWER)
        else:
            await seat_buttons.buy(interaction, page, classes)


# -------------------------------------------------------------------------------------------- signing up


def _pay(page: dict) -> str:
    """What whoever reads it gets, and nobody else: the web says the same (RunPay in components/raids/RunFacts.tsx)."""
    pay = page["pay"]
    gold = pay["leader" if page["is_leader"] else "share"]
    if pay.get("is_final"):
        return f"**{gold:,}g**. An admin sends it to you, and you confirm it." if gold else "Nothing: everything went back to its customers."
    if page["run"]["status"] in ("in_progress", "reported", "completed"):
        sure = "The run is being closed now, and it is final after that." if page["run"]["status"] == "completed" \
            else "An admin says it when they close the run."
        return f"About **{gold:,}g**. {sure}"
    if not gold:
        return "Nothing yet: no seat is sold, and the sales are closed."
    sold = f"{pay['sold']} of {pay['seats']} seats {'is' if pay['sold'] == 1 else 'are'} sold"
    return f"About **{gold:,}g** at least. {sold}" \
        + (", and the others count at the cheapest price." if pay["sold"] < pay["seats"] else ".")


def _needs(embed: discord.Embed, page: dict) -> None:
    """Who is in, and who is missing."""
    run = page["run"]
    embed.add_field(name="Boosters", value=" · ".join([f"{page['spots_taken']} of {run['boosters']}", *role_counts(page["roles"])]), inline=False)
    if run["armor"]:
        embed.add_field(name="Armor", value=f"{page['armor_filled']} of {run['boosters']} wear {run['armor']}", inline=False)


def offer_embed(page: dict) -> discord.Embed:
    """What a booster reads before they sign up."""
    run = page["run"]
    embed = discord.Embed(title=f"Sign up for {run_title(run)}", color=looks.RUN[run["status"]].color, description="Read it, and then choose your class.")
    embed.add_field(name="When", value=when(run), inline=False)
    if run["service"]["estimated_minutes"]:
        embed.add_field(name="Lasts", value=lasts(run["service"]["estimated_minutes"]), inline=False)
    add_only_faction(embed, run)
    embed.add_field(name="Your Payout", value=_pay(page), inline=False)
    embed.add_field(name="Leader", value=who_leads(page), inline=False)
    _needs(embed, page)
    embed.set_footer(text="An estimate until the run is closed. Who does not come, or leaves, is not paid.")
    return embed


async def _sign_up(interaction: discord.Interaction, page: dict, classes: list[dict]) -> None:
    if page["cannot_sign_up"]:
        await _say(interaction, page["cannot_sign_up"])
        return
    await _say(interaction, embed=offer_embed(page), view=ClassView(page, classes))


def _comes_with(page: dict) -> dict:
    """The character that the form comes with: the one that they wrote, or the one that they linked. In a run of only one faction, not one of
    the other. The web does the same (components/raids/SignupForm.tsx)."""
    me, linked, run = page["me"] or {}, page["my_character"] or {}, page["run"]
    wrote = {"name": me.get("character_name"), "realm": me.get("character_realm"), "faction": me.get("faction")}
    return next((
        one for one in (wrote, linked) if one.get("name") and (not only_faction(run) or one.get("faction") in (None, run["faction"]))
    ), {})


class ClassView(discord.ui.View):
    """The class first: a form takes 25 choices in a list, and there are 40 specializations. The faction is here because a form takes five
    questions, and it has them. It opens once both are chosen."""

    def __init__(self, page: dict, classes: list[dict]) -> None:
        super().__init__(timeout=600)
        self.page, self.classes = page, {one["key"]: one for one in classes}
        now = self.classes.get((page["me"] or {}).get("character_class"))
        # What they play is said and not chosen: Discord does nothing when somebody chooses the same again, and the form would not open
        menu = discord.ui.Select(
            placeholder=f"Now {now['name']}. Choose it again, or another class..." if now else "Choose your class...",
            options=[discord.SelectOption(label=one["name"], value=one["key"]) for one in classes],
        )
        menu.callback = self.chosen
        self.add_item(menu)
        self.wow_class, comes, linked = None, _comes_with(page), page["my_character"] or {}
        if only_faction(page["run"]) and (not comes or comes.get("faction")):
            self.faction = page["run"]["faction"]
            return
        # Of a character that is written there and whose faction nobody has said, they are asked in a run of only one too
        is_linked = bool(comes) and (comes["name"], comes["realm"]) == (linked.get("name"), linked.get("realm"))
        self.faction = comes.get("faction") or (linked.get("faction") if is_linked else None)
        factions = discord.ui.Select(placeholder="Your faction", options=[
            discord.SelectOption(label=name.capitalize(), value=name, default=name == self.faction) for name in ("alliance", "horde")
        ])
        factions.callback = self.chosen_faction
        self.add_item(factions)

    async def chosen(self, interaction: discord.Interaction) -> None:
        self.wow_class = self.classes[interaction.data["values"][0]]
        if self.faction:
            await interaction.response.send_modal(SignupModal(self.page, self.wow_class, self.faction))
        else:
            await interaction.response.send_message("Choose your faction too, and the form opens.", ephemeral=True)

    async def chosen_faction(self, interaction: discord.Interaction) -> None:
        self.faction = interaction.data["values"][0]
        if self.wow_class:
            await interaction.response.send_modal(SignupModal(self.page, self.wow_class, self.faction))
        else:
            await interaction.response.defer()


class SignupModal(discord.ui.Modal):
    def __init__(self, page: dict, wow_class: dict, faction: str) -> None:
        super().__init__(title=f"{page['run']['name']} as {wow_class['name']}")
        me, comes = page["me"] or {}, _comes_with(page)
        if not me.get("character_name") and comes.get("faction") not in (None, faction):  # not with the one that they linked
            comes = {}
        self.number, self.wow_class, self.faction = page["run"]["number"], wow_class, faction
        spec_now = me.get("spec") if me.get("character_class") == wow_class["key"] else None
        self.spec = discord.ui.Label(text="Specialization", component=discord.ui.Select(options=[
            discord.SelectOption(label=f"{one['name']} · {ROLE_LABELS[one['role']]}", value=one["key"], default=one["key"] == spec_now)
            for one in wow_class["specs"]
        ]))
        self.character = discord.ui.TextInput(
            label="Character", min_length=2, max_length=50, default=comes.get("name"),
        )
        self.realm = discord.ui.TextInput(label="Realm", min_length=2, max_length=50, default=comes.get("realm"))
        self.killed = discord.ui.Label(
            text="Has it killed bosses of this raid this week?", description="Then it brings less loot to the customers.",
            component=discord.ui.Select(options=[
                discord.SelectOption(label=label, value=value, default=bool(me.get("killed_bosses")) == (value == "yes"))
                for label, value in (("No", "no"), ("Yes", "yes"))
            ]),
        )
        self.written = me.get("note") or ""
        self.note = None if page["is_leader"] else discord.ui.TextInput(  # it is for the leader, who does not write to themselves
            label="Note for the leader", style=discord.TextStyle.paragraph, required=False, max_length=300, default=self.written or None,
            placeholder="What else you can play, for example",
        )
        for part in filter(None, (self.spec, self.character, self.realm, self.killed, self.note)):
            self.add_item(part)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True, thinking=True)
        spec = self.spec.component.values[0]
        answer = await interaction.client.shared_api.sign_up_for_run(self.number, interaction.user.id, {
            "character_name": self.character.value, "character_realm": self.realm.value, "character_class": self.wow_class["key"], "spec": spec,
            "killed_bosses": self.killed.component.values[0] == "yes", "note": self.note.value if self.note else self.written,
            "faction": self.faction,
        })
        if await _refused(interaction, answer):
            return
        name, what = _name(answer), plays({"character_class": self.wow_class["key"], "spec": spec})
        if answer["me"]["status"] == "accepted":
            await _say(interaction, f"You {'lead' if answer['is_leader'] else 'are in'} **{name}** as {what}.")
        else:
            await _say(interaction, f"You signed up for **{name}** as {what}. You will read here and on the website if you get a spot.")


# ----------------------------------------------------------------------------------------------- my raid


BY_THE_REPORT = ", by the report of its leader"
# Since it started. By how they are and how the run is
IN_THE_NIGHT = {
    ("accepted", "in_progress"): "It has started, and you are in it.", ("left", "in_progress"): "You left it. If you can play, tell its leader: they can "
    "take you back.", ("absent", "in_progress"): "You had a spot and you did not come. If you are there, tell its leader: they can take you back.",
    ("finished", "reported"): f"You finished it{BY_THE_REPORT}.",
    **dict.fromkeys((("left", "reported"), ("absent", "reported")), f"You did not finish it{BY_THE_REPORT}, so you are not paid for it."),
    ("finished", "completed"): "You finished it.",
    **dict.fromkeys((("left", "completed"), ("absent", "completed")), "You did not finish it, so you are not paid for it."),
    **{(status, run): says for run in ("reported", "completed") for status, says in (
        ("applied", "You were not in it: nobody else was needed."), ("declined", "You were not in it."), ("withdrawn", "You withdrew from it."),
    )},
}
HOW_THEY_ARE = {
    "applied": "You wait for an answer.", "accepted": "You have a spot.", "declined": "You were not chosen. You can still be accepted.",
    "withdrawn": "You withdrew. Press **Sign up** if you can come after all.",
}


def _how_they_are(page: dict) -> str:
    """How whoever pressed is in the run. The web says the same (pages/booster/RunPage.tsx)."""
    status, waiting = page["me"]["status"], page["waiting"]
    if page["run"]["status"] == "cancelled":
        return "This run is cancelled, " + ("so nobody is paid for it." if status in looks.WENT else "and your sign-up is over.")
    if page.get("kept_out"):  # and their leader cannot take them
        return f"You are not in it. {page['kept_out']}."
    if page["is_leader"] and page["run"]["status"] == "in_progress":
        return "You lead it, and it has started. When it ends, press **Manage** and say how it went."
    if how := IN_THE_NIGHT.get((status, page["run"]["status"])):
        return ("You lead it. " if page["is_leader"] else "") + how
    if page["is_leader"]:
        return "You lead it. " + (
            f"{counted(waiting, 'booster waits', 'boosters wait')} for your answer: press **Manage**." if waiting else "Nobody waits for your answer."
        )
    if status == "declined" and not page["cannot_sign_up"]:  # an admin named them the leader, and it is somebody else now
        return "You are out of it. Press **Sign up** to boost in it."
    return HOW_THEY_ARE.get(status, status.replace("_", " ").capitalize())


def _character(who: dict) -> str | None:
    return as_text(f"{who['character_name']}-{who['character_realm']}") if who["character_name"] else None


async def _my_raid(interaction: discord.Interaction, page: dict, classes: list[dict]) -> None:
    me, run = page["me"], page["run"]
    if not me:
        how = f"{page['kept_out']}." if page.get("kept_out") else "To boost in it, press **Sign up**."
        await _say(interaction, f"You are not in **{_name(page)}**. {how}")
        return
    embed = discord.Embed(title=run_title(run), description=_how_they_are(page), color=looks.RUN[run["status"]].color)
    embed.add_field(name="When", value=when(run), inline=False)
    view, character = MyRaidView(page, classes), _character(me)
    embed.add_field(name="You Play", inline=False, value=(
        f"{plays(me)}\nWrite your character, so that the others know whom to look for." if view.lacks == "character"
        else f"{plays(me)} · {character or 'no character yet'}"
        + ("\nSay the faction of your character: the game may not let Alliance and Horde invite each other." if view.lacks == "faction" else "")
    ))
    if me["status"] == "finished" and run["status"] != "cancelled" or me["status"] in ("applied", "accepted") and run["status"] in WHILE_THEY_GO:
        embed.add_field(name="Your Payout", value=_pay(page), inline=False)
        if not page["is_leader"]:
            embed.add_field(name="Leader", value=who_leads(page), inline=False)
    await _say(interaction, embed=embed, **({"view": view} if view.children else {}))


class MyRaidView(discord.ui.View):
    def __init__(self, page: dict, classes: list[dict]) -> None:
        super().__init__(timeout=600)
        self.page, self.classes, self.lacks, status = page, classes, None, page["me"]["status"]
        if page.get("can_object"):
            self.add_item(RunButton("wrong", page["run"]["number"]))
        if page["run"]["status"] not in WHILE_THEY_GO or status not in ("applied", "accepted"):
            return
        # Who waits, and whoever an admin named the leader, who did not write what they play
        writes = []
        if not page["cannot_sign_up"]:
            # Who signed up before anybody asked for their faction has none
            self.lacks = "character" if not page["me"]["character_name"] else None if page["me"].get("faction") else "faction"
            writes = [(f"Add your {self.lacks}", discord.ButtonStyle.primary, self.write) if self.lacks
                      else ("Edit", discord.ButtonStyle.secondary, self.write)]
        add_buttons(self, [*writes, ("Withdraw" if status == "applied" else LABELS["leave"], discord.ButtonStyle.danger, self.leave)])

    async def write(self, interaction: discord.Interaction) -> None:
        await interaction.response.edit_message(embed=offer_embed(self.page), view=ClassView(self.page, self.classes))

    async def leave(self, interaction: discord.Interaction) -> None:
        await interaction.response.edit_message(content=_is_it_right(self.page), embed=None, view=LeaveView(self.page))


def add_buttons(view: discord.ui.View, buttons: list[tuple]) -> None:
    for label, style, does in buttons:
        button = discord.ui.Button(label=label, style=style)
        button.callback = does
        view.add_item(button)


def _is_it_right(page: dict) -> str:
    name = _name(page)
    if page["me"]["status"] == "applied":
        return f"You will not wait for a spot in **{name}** any more. Is it right?"
    if page["is_leader"]:
        return f"**{name}** will have no leader, and the admins are told. Is it right?"
    return f"Your spot in **{name}** goes to somebody else, and {'its leader is' if page['leader'] else 'the admins are'} told. Is it right?"


async def _leave(interaction: discord.Interaction, page: dict, _: list[dict]) -> None:
    """The button of the reminder, which can be pressed days later."""
    if not page["me"] or page["me"]["status"] in ("declined", "withdrawn"):
        await _say(interaction, f"You are not in **{_name(page)}**.")
        return
    if page["me"]["status"] not in ("applied", "accepted") or page["run"]["status"] not in WHILE_THEY_GO:
        await _say(interaction, f"**{_name(page)}**: {_how_they_are(page)}")
        return
    await _say(interaction, _is_it_right(page), view=LeaveView(page))


class LeaveView(discord.ui.View):
    def __init__(self, page: dict) -> None:
        super().__init__(timeout=600)
        self.page, self.waits = page, page["me"]["status"] == "applied"
        add_buttons(self, [("Yes, withdraw" if self.waits else "Yes, I can't come", discord.ButtonStyle.danger, self.yes)])

    async def yes(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer()
        answer = await interaction.client.shared_api.withdraw_from_run(self.page["run"]["number"], interaction.user.id)
        if await _refused(interaction, answer):
            return
        by_the_admins = self.page["is_leader"] or not self.page["leader"]
        knows = "" if self.waits else " The admins know it." if by_the_admins else " Its leader knows it."
        await interaction.edit_original_response(content=f"You are not in **{_name(self.page)}** any more.{knows}", view=None)


# ------------------------------------------------------------------------------------------------ manage


KILLED = "has killed bosses this week"


async def _manage(interaction: discord.Interaction, page: dict, classes: list[dict]) -> None:
    if not page["can_manage"]:
        await _say(interaction, night_buttons.ONLY_WHO_MANAGES.format(run=_name(page)))
        return
    await _say(interaction, embed=table_embed(page), view=TableView(page, classes))


def _place(row: dict) -> str:
    return "Leads the run" if row["is_leader"] else looks.SIGNUP.get(row["status"], row["status"].replace("_", " ").title())


def _as_line(row: dict) -> str:
    other = [f"plays {row['faction'].capitalize()}"] if row.get("other_faction") else []
    return " · ".join([as_text(row["name"]), plays(row), *row["warnings"], *other, *([KILLED] if row["killed_bosses"] else [])])


def _not_invited(page: dict) -> str | None:
    """Who goes and may not be invited by the leader. There are two factions, so the reason is the same for all of them."""
    going = [(row["other_faction"], f"{as_text(row['name'])} · {_character(row) or 'no character yet'}") for row in page["table"]
             if row["status"] == "accepted" and row.get("other_faction")]
    going += [(one["other_faction"], _character(one)) for one in page["customers"] or () if one.get("other_faction")]
    if not going:
        return None
    why = going[0][0]
    return f"{why}\n{_as_many([name for _, name in going], FIELD // 2 - len(why), 'on the website')}"


def _customer(customer: dict, is_reported: bool) -> str:
    parts = (
        class_name(customer["character_class"]) if customer["character_class"] else None, customer["seat"], customer["item"],
        ("did not come" if is_reported else "cannot come") if customer.get("is_absent") else None,
        night_buttons.ITEM.get(customer.get("item_result")) if is_reported else None,
    )
    return " · ".join([as_text(f"{customer['character_name']}-{customer['character_realm']}"), *(as_text(part, 60) for part in parts if part)])


def _payment(seat: dict) -> str:
    """A seat that is not reserved, or whose gold has to go back: only an admin of the orders reads it. Without the command if it would say no:
    table_embed says who does it."""
    is_theirs = not seat.get("another_writes")
    if seat["to_give_back"]:
        how = f"{seat['to_give_back']:,}g to give back" + (" with `/admin refund`" if is_theirs else "")
    elif seat["no_seat_left"]:
        how = f"{seat['no_seat_left']}. If its {seat['total_gold']:,}g arrived, " + ("use `/admin confirm`: it gives it back" if is_theirs else "it goes back")
    else:
        how = f"{seat['total_gold']:,}g, " + (
            f"they say that they sent it{': `/admin confirm`' if is_theirs else ''}" if seat["is_sent"]
            else f"and only {seat['gold_paid']:,}g of it arrived" if seat["gold_paid"] else "not paid"
        )
    return f"**{seat['order_number']}** · {as_text(seat['customer'], 60)} · {as_text(seat['seat'], 60)} · {how}"


def table_embed(page: dict) -> discord.Embed:
    run, table = page["run"], page["table"]
    embed = discord.Embed(
        title=run_title(run), color=looks.RUN[run["status"]].color,
        description="Choose somebody to answer them or to change them." if table else "Nobody has signed up yet.",
    )
    embed.add_field(name="When", value=when(run), inline=False)
    embed.add_field(name="Leader", value=who_leads(page), inline=False)
    if report := page.get("report"):
        note = f"\n“{as_text(report['note'], 300)}”" if report["note"] else ""
        embed.add_field(name="How It Went", value=f"{report['bosses_killed']} of {report['bosses_total']} bosses died{note}", inline=False)
    _needs(embed, page)
    waiting = [_as_line(row) for row in table if row["status"] == "applied"]
    embed.add_field(name=f"Waiting ({len(waiting)})", value=_as_many(waiting, FIELD, "in the menu") or "Nobody", inline=False)
    cannot = [f"{as_text(row['name'])}: {row['problem']}" for row in table if row["status"] in ("accepted", "finished") and row["problem"]]
    if cannot:
        embed.add_field(name="Cannot Play", value=_as_many(cannot, FIELD, "in the menu"), inline=False)
    if not_invited := _not_invited(page):
        embed.add_field(name="May Not Be Invited", value=not_invited, inline=False)
    if disagree := [f"{as_text(row['name'])} {night_buttons.objects(row, is_over=run['status'] == 'completed')}" for row in table if row.get("objection")]:
        embed.add_field(name="This Is Not Right", value=_as_many(disagree, FIELD // 2, "on the website"), inline=False)
    if page["customers"]:
        customers = [_customer(one, bool(page.get("report"))) for one in page["customers"]]
        embed.add_field(name="Customers", value=_as_many(customers, FIELD, "on the website"), inline=False)
    # Not the ones that are reserved, but for the gold that goes back of them once the run is closed
    waits = [one for one in page.get("seats") or () if not one["is_reserved"] or one["to_give_back"]]
    if waits:
        embed.add_field(name="Payments", value=_as_many([_payment(one) for one in waits], FIELD, "on the website"), inline=False)
    # They have a seat in it, and it is late for that seat, or what they get of it is worked out with its report or is a part of that gold
    others = [page[why] for why in ("cannot_cancel", "cannot_report") if page.get(why)]
    others += dict.fromkeys(one["another_writes"] for one in waits if one.get("another_writes"))
    if others:
        embed.add_field(name="For Another Admin", value="\n".join(others), inline=False)
    return embed


def _option(row: dict) -> discord.SelectOption:
    return discord.SelectOption(label=f"{row['name']} · {plays(row)}"[:100], value=row["booster_id"], description=_place(row))


async def show_table(interaction: discord.Interaction, doing: Awaitable[dict | None], classes: list[dict], *, again: int | None = None) -> None:
    """Something was done with a button: the table is shown as it is now, or why it was not done. `again`: the number of a run that has to be
    read before they try once more, because what is on their screen would be refused each time."""
    await interaction.response.defer()
    page = await doing
    if await _refused(interaction, page):
        page = await interaction.client.shared_api.get_run_crew(again, interaction.user.id) if again else None
        if not page or "error" in page or not page["can_manage"]:
            return
    await interaction.edit_original_response(content=None, embed=table_embed(page), view=TableView(page, classes))


class TableView(PagedMenu):
    def __init__(self, page: dict, classes: list[dict]) -> None:
        self.page, self.classes = page, classes
        super().__init__([_option(row) for row in page["table"]], "Choose somebody")

    def show_from(self, first: int) -> None:
        if self.options:  # Discord refuses a menu without them. An admin still chooses the leader of a run where nobody is
            super().show_from(first)
        if self.page["can_choose_leader"]:
            add_buttons(self, [("Another leader", discord.ButtonStyle.secondary, self.another_leader)])
        status, style, buttons = self.page["run"]["status"], discord.ButtonStyle, []
        if self.page["can_choose_leader"] and self.page.get("version"):  # an admin of the orders
            if status == "scheduled":
                buttons += [("Seats", style.secondary, self.seats), ("Move", style.secondary, self.move)]
            no_boss_died = status == "reported" and self.page["report"] and not self.page["report"]["bosses_killed"]
            if (status == "scheduled" or no_boss_died) and not self.page.get("cannot_cancel"):
                buttons.append(("Cancel the run", style.danger, self.cancel))
        if status == "scheduled" and "cannot_start" in self.page:
            buttons.append(("Start", style.success, self.start))
        if status in ("in_progress", "reported") and not self.page.get("cannot_report"):
            buttons.append(("Say how it went" if status == "in_progress" else "Correct the report", style.primary, self.report))
        if self.page.get("closing"):
            buttons.append(("Close the run", style.success, self.close))
        add_buttons(self, buttons)

    async def start(self, interaction: discord.Interaction) -> None:
        await night_buttons.start(interaction, self.page, self.classes)

    async def report(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_modal(night_buttons.ReportModal(self.page, self.classes))

    async def close(self, interaction: discord.Interaction) -> None:
        await night_buttons.close(interaction, self.page, self.classes)

    async def seats(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_modal(SeatsModal(self.page, self.classes))

    async def move(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_modal(MoveModal(self.page, self.classes))

    async def cancel(self, interaction: discord.Interaction) -> None:
        number, version, going = self.page["run"]["number"], self.page["version"], sum(not one["to_give_back"] for one in self.page["seats"])
        back = f"Its {counted(going, 'customer gets', 'customers get')} everything back. " if going else ""
        await interaction.response.edit_message(
            content=f"**{_name(self.page)}** is cancelled for good. {back}Everybody in it is told. Is it right?", embed=None,
            view=SureView("Yes, cancel it", lambda event: event.client.shared_api.cancel_run(number, event.user.id, version), self.page, self.classes),
        )

    async def chosen(self, interaction: discord.Interaction) -> None:
        row = next((one for one in self.page["table"] if one["booster_id"] == interaction.data["values"][0]), None)
        if row is None:
            await interaction.response.defer()
            return
        await interaction.response.edit_message(content=None, embed=person_embed(self.page, row), view=PersonView(self.page, self.classes, row))

    async def another_leader(self, interaction: discord.Interaction) -> None:
        not_them = " Not whoever said that one of its seats was paid." if self.page.get("seats") else ""
        not_them += f"\n{self.page['cannot_lead']}." if self.page.get("cannot_lead") else ""
        await interaction.response.edit_message(content=f"Who leads it from now on? It can be somebody who is not in it.{not_them}", embed=None,
                                                view=NewLeaderView(self.page, self.classes))


class SureView(discord.ui.View):
    """What everybody hears is asked twice. `does` asks the API, and the table is shown as it is then. `then` does it all by itself."""

    def __init__(self, label: str, does, page: dict, classes: list[dict], *, then=None) -> None:
        super().__init__(timeout=600)
        self.does, self.page, self.classes, self.then = does, page, classes, then
        add_buttons(self, [(label, discord.ButtonStyle.danger, self.yes), ("Back", discord.ButtonStyle.secondary, self.back)])

    async def yes(self, interaction: discord.Interaction) -> None:
        if self.then:
            await self.then(interaction)
        else:
            await show_table(interaction, self.does(interaction), self.classes)

    async def back(self, interaction: discord.Interaction) -> None:
        await interaction.response.edit_message(content=None, embed=table_embed(self.page), view=TableView(self.page, self.classes))


class SeatsModal(discord.ui.Modal):
    """Room for more customers: for a payment that came without a seat, for example."""

    def __init__(self, page: dict, classes: list[dict]) -> None:
        super().__init__(title=f"Seats of {page['run']['name']}"[:45])
        self.page, self.classes = page, classes
        self.how_many = discord.ui.TextInput(label="How many customers go", max_length=2, default=str(page["run"]["seats"]))
        self.add_item(self.how_many)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        if not self.how_many.value.strip().isdigit():
            await interaction.response.send_message("Write a number.", ephemeral=True)
            return
        api, number = interaction.client.shared_api, self.page["run"]["number"]
        changes = {"seats": int(self.how_many.value), "version": self.page["version"]}
        await show_table(interaction, api.set_run_seats(number, interaction.user.id, changes), self.classes)


class MoveModal(discord.ui.Modal):
    def __init__(self, page: dict, classes: list[dict]) -> None:
        super().__init__(title=f"Move {page['run']['name']}"[:45])
        self.page, self.classes = page, classes
        self.new_date = discord.ui.TextInput(
            label="New date and time (UTC)", placeholder="YYYY-MM-DD HH:MM", max_length=16, default=page["run"]["start_at"][:16].replace("T", " "),
        )
        self.add_item(self.new_date)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        try:
            start = datetime.strptime(self.new_date.value.strip(), "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
        except ValueError:
            await interaction.response.send_message("Write the date as YYYY-MM-DD HH:MM, in UTC.", ephemeral=True)
            return
        run, changes = self.page["run"], {"version": self.page["version"]}
        changes["start_at"] = start.isoformat()
        what_it_gives = (
            "You have a seat in it, so you can only delay it, 3 hours at most: with another date it could be cancelled again."
            if self.page.get("cannot_cancel") else
            "After more than 3 hours of delay, or with an earlier date, its customers can cancel and get everything back."
        )
        await interaction.response.edit_message(
            content=f"**{_name(self.page)}** starts {local_time(changes['start_at'], 'F')}, and not {local_time(run['start_at'], 'F')}. Everybody "
            f"in it is told. {what_it_gives} Is it right?",
            embed=None,
            view=SureView("Yes, move it", lambda event: event.client.shared_api.move_run(run["number"], event.user.id, changes), self.page, self.classes),
        )


def person_embed(page: dict, row: dict) -> discord.Embed:
    embed = discord.Embed(title=f"{as_text(row['name'])} in {_name(page)}", color=looks.RUN[page["run"]["status"]].color)
    embed.add_field(name="Is", value=_place(row), inline=False)
    embed.add_field(
        name="Plays", value=" · ".join(filter(None, (plays(row), ROLE_LABELS[row["role"]], row["armor"], _character(row)))), inline=False,
    )
    look_at = [
        *filter(None, [row["problem"], row.get("kept_out"), row.get("cannot_lead")]), *row["warnings"], *filter(None, [row.get("other_faction")]),
        *(["Has killed bosses of it this week"] if row["killed_bosses"] else []),
    ]
    if look_at:
        embed.add_field(name="Look at This", value="\n".join(look_at), inline=False)
    if row["note"]:
        embed.add_field(name="Note", value=as_text(row["note"], FIELD), inline=False)
    if row.get("objection"):
        said = night_buttons.objects(row, is_over=page["run"]["status"] == "completed")
        embed.add_field(name="This Is Not Right", value=f"{said[0].upper()}{said[1:]}", inline=False)
    if _leads_with_another(page, row):
        embed.add_field(name="For Another Admin", value=page["cannot_lead"], inline=False)
    return embed


def _leads_with_another(page: dict, row: dict) -> bool:
    """It is whoever reads it, and another admin has to make them the leader."""
    return bool(row.get("is_you") and page.get("cannot_lead"))


class PersonView(discord.ui.View):
    """What can be done with somebody. The API looks at it again: the run can have changed since."""

    def __init__(self, page: dict, classes: list[dict], row: dict) -> None:
        super().__init__(timeout=600)
        self.page, self.classes, self.row, self.number = page, classes, row, page["run"]["number"]
        status, leads, style, buttons = row["status"], row["is_leader"], discord.ButtonStyle, []
        is_played, can_change = page["run"]["status"] == "reported", page["run"]["status"] in WHILE_THEY_GO
        kept_out = row.get("kept_out")  # the reason is over the buttons
        if status in ("applied", "declined", "absent", "left") and can_change and not kept_out:
            buttons += [("Accept", style.success, self.accept), ("Accept instead of...", style.primary, self.choose_who_leaves)]
        if status == "applied" and can_change:
            buttons.append(("Decline", style.danger, self.decline))
        if status == "accepted" and not leads:
            buttons.append(("Take out", style.danger, self.decline))
        if status == "accepted":
            buttons.append(("Another specialization", style.primary, self.choose_spec))
        is_kept = kept_out or row.get("cannot_lead") or _leads_with_another(page, row)
        if page["can_choose_leader"] and not leads and not is_kept and (status == "finished" if is_played else status != "withdrawn" and can_change):
            buttons.append(("Make them the leader", style.secondary, self.lead))
        add_buttons(self, [*buttons, ("Back", style.secondary, self.back)])

    async def accept(self, interaction: discord.Interaction, instead_of: str | None = None) -> None:
        api = interaction.client.shared_api
        await show_table(interaction, api.accept_booster(self.number, self.row["booster_id"], interaction.user.id, instead_of), self.classes)

    async def decline(self, interaction: discord.Interaction) -> None:
        api = interaction.client.shared_api
        await show_table(interaction, api.decline_booster(self.number, self.row["booster_id"], interaction.user.id), self.classes)

    async def choose_who_leaves(self, interaction: discord.Interaction) -> None:
        going = [row for row in self.page["table"] if row["status"] == "accepted" and not row["is_leader"]]
        if not going:
            await interaction.response.send_message("Nobody but the leader is in the run.", ephemeral=True)
            return
        menu = ChooseOne([_option(row) for row in going], "Who leaves their spot", self.accept)
        await interaction.response.edit_message(content=f"**{as_text(self.row['name'])}** gets the spot of...", embed=None, view=menu)

    async def choose_spec(self, interaction: discord.Interaction) -> None:
        wow_class = next(one for one in self.classes if one["key"] == self.row["character_class"])
        others = [
            discord.SelectOption(label=f"{one['name']} · {ROLE_LABELS[one['role']]}", value=one["key"])
            for one in wow_class["specs"] if one["key"] != self.row["spec"]
        ]

        async def change(event: discord.Interaction, spec: str) -> None:
            api = event.client.shared_api
            await show_table(event, api.change_run_spec(self.number, self.row["booster_id"], event.user.id, spec), self.classes)

        await interaction.response.edit_message(
            content=f"**{as_text(self.row['name'])}** plays...", embed=None, view=ChooseOne(others, "Choose a specialization", change),
        )

    async def lead(self, interaction: discord.Interaction) -> None:
        if self.page["run"]["status"] == "reported":  # the one of before stays as the report says
            choice = {"user_id": self.row["booster_id"], "keep": False}
            await show_table(interaction, interaction.client.shared_api.choose_run_leader(self.number, interaction.user.id, choice), self.classes)
            return
        await _ask_who_stays(interaction, self.page, self.classes, as_text(self.row["name"]), {"user_id": self.row["booster_id"]})

    async def back(self, interaction: discord.Interaction) -> None:
        await interaction.response.edit_message(content=None, embed=table_embed(self.page), view=TableView(self.page, self.classes))


class ChooseOne(PagedMenu):
    """A menu that gives what was chosen to a function."""

    def __init__(self, options: list[discord.SelectOption], what: str, then) -> None:
        self.then = then
        super().__init__(options, what)

    async def chosen(self, interaction: discord.Interaction) -> None:
        await self.then(interaction, interaction.data["values"][0])


# ---------------------------------------------------------------------------------------- another leader


async def _ask_who_stays(interaction: discord.Interaction, page: dict, classes: list[dict], name: str, choice: dict) -> None:
    """What happens with the leader of before, if there is one."""
    before, number = page["leader"], page["run"]["number"]

    def lead(keep: bool):
        async def do(event: discord.Interaction) -> None:
            await show_table(event, event.client.shared_api.choose_run_leader(number, event.user.id, {**choice, "keep": keep}), classes)
        return do

    if not before:
        await lead(False)(interaction)
        return
    view = discord.ui.View(timeout=600)
    add_buttons(view, [
        (f"{before[:50]} stays as a booster", discord.ButtonStyle.primary, lead(True)),
        (f"{before[:50]} leaves the run", discord.ButtonStyle.danger, lead(False)),
    ])
    leaves = as_text(before)
    await interaction.response.edit_message(
        content=f"**{name}** leads the run from now on. What does {leaves} do? If no spot is free, {leaves} leaves.", embed=None, view=view,
    )


class NewLeaderView(discord.ui.View):
    """Anybody of the server. Somebody who has not signed up needs a class and a specialization."""

    def __init__(self, page: dict, classes: list[dict]) -> None:
        super().__init__(timeout=600)
        self.page, self.classes = page, classes
        menu = discord.ui.UserSelect(placeholder="Choose who leads it...")
        menu.callback = self.chosen
        self.add_item(menu)

    async def chosen(self, interaction: discord.Interaction) -> None:
        self.discord_id = interaction.data["values"][0]
        options = [discord.SelectOption(label=one["name"], value=one["key"]) for one in self.classes]
        await interaction.response.edit_message(content=f"What does <@{self.discord_id}> play?", embed=None, view=ChooseOne(options, "Choose a class", self.of_class))

    async def of_class(self, interaction: discord.Interaction, key: str) -> None:
        wow_class = next(one for one in self.classes if one["key"] == key)

        async def of_spec(event: discord.Interaction, spec: str) -> None:
            choice = {"discord_id": self.discord_id, "character_class": key, "spec": spec}
            await _ask_who_stays(event, self.page, self.classes, f"<@{self.discord_id}>", choice)

        options = [discord.SelectOption(label=f"{one['name']} · {ROLE_LABELS[one['role']]}", value=one["key"]) for one in wow_class["specs"]]
        await interaction.response.edit_message(view=ChooseOne(options, "Choose a specialization", of_spec))
