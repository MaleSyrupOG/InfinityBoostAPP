"""The night of a run with the buttons of Discord: Start, how it went, Close and "This is not right".

They come from Manage and My raid (run_buttons.py) and from the private message of the report. Each step is for whoever pressed, and nothing is
sent until the last one, which says what it does. The rules and the gold are of the API, as on the web.
"""
from collections.abc import Awaitable, Callable

import discord

import looks
from menus import PickMany
from raid_embed import as_many, plays, run_title
from talk import name_of, refused_by_the_api, say
from validation import as_text
from wording import counted

FIELD = 1024  # the characters that Discord takes in a field
NOBODY = "Nobody: all of them did"
ONLY_WHO_MANAGES = "Only the leader of **{run}** or an admin can do this."
# What happened with an item that a customer paid for. The web says the same (utils/status.ts)
ITEM = {"given": "they got it", "not_given": "it did not drop", "their_fault": "they could not receive it"}

Then = Callable[[discord.Interaction, list[str]], Awaitable[None]]


class Pick(PickMany):
    """Choose the ones of a list that did not do something, and go on. Without anybody in the list there is nothing to choose."""

    def __init__(self, options: list[discord.SelectOption], what: str, picked, label: str, then: Then, style=discord.ButtonStyle.primary) -> None:
        self.label, self.then, self.style = label, then, style
        super().__init__(options, what, picked)

    def show_from(self, first: int) -> None:
        if self.options:
            super().show_from(first)
        go_on = discord.ui.Button(label=self.label, style=self.style, row=4)
        go_on.callback = self.go_on
        self.add_item(go_on)

    async def go_on(self, interaction: discord.Interaction) -> None:
        await self.then(interaction, [option.value for option in self.options if option.value in self.picked])


async def _show(interaction: discord.Interaction, content: str, view: discord.ui.View) -> None:
    await interaction.response.edit_message(content=content, embed=None, view=view)


async def _read_again(interaction: discord.Interaction, page: dict) -> dict | None:
    """The run as it is now: the message can have been open for minutes, and a payment can have come since. None: whoever pressed reads why not.
    What is shown after this goes in edit_original_response."""
    await interaction.response.defer()
    now = await interaction.client.shared_api.get_run_crew(page["run"]["number"], interaction.user.id)
    if await refused_by_the_api(interaction, now):
        return None
    if not now["can_manage"]:
        await say(interaction, ONLY_WHO_MANAGES.format(run=name_of(now)))
        return None
    return now


async def _show_table(interaction: discord.Interaction, page: dict, classes: list[dict]) -> None:
    from run_buttons import TableView, table_embed  # it opens what is here

    await interaction.edit_original_response(content=None, embed=table_embed(page), view=TableView(page, classes))


def objects(one: dict, *, is_over: bool = False) -> str:
    """What somebody said that is not right. It can be of a report that was corrected after that."""
    how = "did not agree with the report of before" if one.get("objected_before") else "did not agree" if is_over else "does not agree"
    return f"{how}: “{as_text(one['objection'], 200)}”"


def _as_character(who: dict) -> str:
    return f"{who['character_name']}-{who['character_realm']}"


# ------------------------------------------------------------------------------------------------ start


async def start(interaction: discord.Interaction, page: dict, classes: list[dict]) -> None:
    """Who has not come, first. Whoever cannot play any more is chosen already: the run does not start with them."""
    if (page := await _read_again(interaction, page)) is None:
        return
    if page["run"]["status"] != "scheduled":
        await _show_table(interaction, page, classes)
        return
    if page["cannot_start"]:
        await say(interaction, page["cannot_start"])
        return
    going = [row for row in page["table"] if row["status"] == "accepted" and not row["is_leader"]]
    options = [
        discord.SelectOption(label=f"{row['name']} · {plays(row)}"[:100], value=row["booster_id"], description=row["problem"] or None)
        for row in going
    ]

    async def ready(event: discord.Interaction, absent: list[str]) -> None:
        if not (waiting := page["unchecked_payments"]):
            await _start(event, page, classes, absent)
            return
        what = counted(waiting, "payment waits for an admin to check it", "payments wait for an admin to check them")
        await _show(event, f"{what}. If **{name_of(page)}** starts now, whoever sent them gets no seat and their gold goes back. Is it right?", _sure(
            "Yes, start it", lambda last: _start(last, page, classes, absent), page, classes))

    await interaction.edit_original_response(
        content=f"**{name_of(page)}** starts with everybody who has a spot. Choose who has **not** come: they are not paid, and you can take "
        "somebody else in their place.", embed=None,
        view=Pick(options, "Who has not come", {row["booster_id"] for row in going if row["problem"]}, "Start the run", ready, discord.ButtonStyle.success),
    )


async def _start(interaction: discord.Interaction, page: dict, classes: list[dict], absent: list[str]) -> None:
    from run_buttons import show_table  # it opens what is here

    api, sent, number = interaction.client.shared_api, {"absent": absent, "payments_seen": page["unchecked_payments"] or 0}, page["run"]["number"]
    await show_table(interaction, api.start_run(number, interaction.user.id, sent), classes, again=number)


def _sure(label: str, does, page: dict, classes: list[dict]) -> discord.ui.View:
    """What everybody hears is asked twice."""
    from run_buttons import SureView

    return SureView(label, None, page, classes, then=does)


# ------------------------------------------------------------------------------------------ how it went


class ReportModal(discord.ui.Modal):
    """The bosses and a note. Then some menus ask for the people, who can be more than a form takes."""

    def __init__(self, page: dict, classes: list[dict]) -> None:
        super().__init__(title=f"How {page['run']['name']} Went"[:45])
        self.page, self.classes, before = page, classes, page["report"] or {}
        self.how_many_died = discord.ui.TextInput(label="Bosses that died", max_length=2, default=_as_default(before.get("bosses_killed")))
        self.how_many_are = discord.ui.TextInput(label="Bosses of the raid", max_length=2, default=_as_default(before.get("bosses_total")))
        self.note = discord.ui.TextInput(
            label="Note for the admin who closes it", style=discord.TextStyle.paragraph, required=False, max_length=500,
            default=before.get("note") or None,
        )
        for part in (self.how_many_died, self.how_many_are, self.note):
            self.add_item(part)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        killed, total = self.how_many_died.value.strip(), self.how_many_are.value.strip()
        if not (killed.isdigit() and total.isdigit()):
            await interaction.response.send_message("Write how many bosses died and how many there are, in numbers.", ephemeral=True)
            return
        await Report(self.page, self.classes, int(killed), int(total), self.note.value.strip()).who_finished(interaction)


def _as_default(number: int | None) -> str | None:
    return None if number is None else str(number)


class Report:
    """What is written of a run, one menu after the other. Each one starts with what the report of before says."""

    def __init__(self, page: dict, classes: list[dict], killed: int, total: int, note: str) -> None:
        self.page, self.classes, self.killed, self.total, self.note = page, classes, killed, total, note
        self.went = [row for row in page["table"] if row["status"] in looks.WENT]
        self.out: list[str] = []
        self.missing: list[str] = []
        self.items: dict[str, str] = {}

    async def who_finished(self, interaction: discord.Interaction) -> None:
        async def then(event: discord.Interaction, out: list[str]) -> None:
            self.out = out
            await self.who_came(event)

        options = [discord.SelectOption(label=f"{row['name']} · {plays(row)}"[:100], value=row["booster_id"]) for row in self.went]
        await _show(interaction, "Who did **not** finish it? Only who finishes is paid.", Pick(
            options, "Who did not finish it", {row["booster_id"] for row in self.went if row["status"] in ("absent", "left")}, "Next", then))

    async def who_came(self, interaction: discord.Interaction) -> None:
        async def then(event: discord.Interaction, missing: list[str]) -> None:
            self.missing = missing
            await self.what_did_not_drop(event)

        customers = self.page["customers"]
        if not customers:
            await then(interaction, [])
            return
        await _show(interaction, "Which customers did **not** come? Nothing is given back to them.", Pick(
            [discord.SelectOption(label=_as_character(one)[:100], value=one["seat_id"]) for one in customers], "Who did not come",
            {one["seat_id"] for one in customers if one["is_absent"]}, "Next", then))

    async def what_did_not_drop(self, interaction: discord.Interaction) -> None:
        paid = [one for one in self.page["customers"] if one["item"] and one["seat_id"] not in self.missing]
        if not paid:
            await self.review(interaction)
            return

        def menu_of(among: list[dict], what: str, how: str, then: Then) -> Pick:
            options = [discord.SelectOption(label=f"{one['item']} · {_as_character(one)}"[:100], value=one["seat_id"]) for one in among]
            return Pick(options, what, {one["seat_id"] for one in among if one["item_result"] == how}, "Next", then)

        async def dropped(event: discord.Interaction, not_given: list[str]) -> None:
            self.items = dict.fromkeys(not_given, "not_given")
            did_drop = [one for one in paid if one["seat_id"] not in self.items]
            if not did_drop:
                await self.review(event)
                return

            async def received(last: discord.Interaction, theirs: list[str]) -> None:
                self.items |= dict.fromkeys(theirs, "their_fault")
                await self.review(last)

            await _show(
                event, "Which customers could not receive their item because of something of theirs, like having killed that boss this week? "
                "Nothing is given back to them.", menu_of(did_drop, "Who could not receive it", "their_fault", received),
            )

        await _show(interaction, "Which items did **not** drop? What they paid for them goes back.", menu_of(paid, "What did not drop", "not_given", dropped))

    def sent(self) -> dict:
        return {
            "version": self.page["version"], "bosses_killed": self.killed, "bosses_total": self.total, "note": self.note,
            "finished": [row["booster_id"] for row in self.went if row["booster_id"] not in self.out],
            "seats": [{
                "seat_id": one["seat_id"], "came": (came := one["seat_id"] not in self.missing),
                "item": self.items.get(one["seat_id"], "given") if one["item"] and came else None,
            } for one in self.page["customers"]],
        }

    async def review(self, interaction: discord.Interaction) -> None:
        embed = discord.Embed(
            title=f"How {run_title(self.page['run'])} Went", color=looks.RUN["reported"].color,
            description="Everybody reads their own line, and can say that it is not right. An admin closes the run after that.",
        )
        embed.add_field(name="Bosses", value=f"{self.killed} of {self.total}", inline=False)
        out = [as_text(row["name"]) for row in self.went if row["booster_id"] in self.out]
        embed.add_field(name="Did Not Finish", value=as_many(out, FIELD, "on the website") or NOBODY, inline=False)
        if customers := self.page["customers"]:
            missing = [as_text(_as_character(one)) for one in customers if one["seat_id"] in self.missing]
            embed.add_field(name="Did Not Come", value=as_many(missing, FIELD, "on the website") or NOBODY, inline=False)
        items = [
            f"{as_text(one['item'], 60)} ({as_text(_as_character(one))}): {ITEM[self.items.get(one['seat_id'], 'given')]}"
            for one in customers if one["item"] and one["seat_id"] not in self.missing
        ]
        if items:
            embed.add_field(name="Items", value=as_many(items, FIELD, "on the website"), inline=False)
        if self.note:
            embed.add_field(name="Note", value=as_text(self.note, FIELD), inline=False)

        async def send(event: discord.Interaction) -> None:
            from run_buttons import show_table

            number = self.page["run"]["number"]
            await show_table(event, event.client.shared_api.report_run(number, event.user.id, self.sent()), self.classes, again=number)

        await interaction.response.edit_message(content=None, embed=embed, view=_sure("Send the report", send, self.page, self.classes))


# ------------------------------------------------------------------------------------- this is not right


class WrongModal(discord.ui.Modal):
    """Why somebody does not agree with what the report says of them. `of_a_seat`: as a customer."""

    def __init__(self, number: int, of_a_seat: bool) -> None:
        super().__init__(title=f"RUN-{number}: This Is Not Right"[:45])
        self.number, self.of_a_seat = number, of_a_seat
        self.objection = discord.ui.TextInput(
            label="What happened", style=discord.TextStyle.paragraph, max_length=500, placeholder="Its leader and the admins read it",
        )
        self.add_item(self.objection)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True, thinking=True)
        api = interaction.client.shared_api
        answer = await (api.seat_report_is_wrong if self.of_a_seat else api.report_is_wrong)(self.number, interaction.user.id, self.objection.value)
        if not await refused_by_the_api(interaction, answer):
            await say(interaction, f"Its leader and the admins have read it. An admin looks at it before **{name_of(answer)}** is closed.")


# ------------------------------------------------------------------------------------------------ close


def _seat_line(one: dict) -> str:
    back = f"{one['gives_back']:,}g" if one["gives_back"] else "nothing"
    why, by_report = one["why"] or ("did not come" if one["is_absent"] else None), one.get("by_report")
    return " · ".join(filter(None, (
        f"**{as_text(_as_character(one))}**", one["order_number"], f"{back} of {one['price']:,}g", as_text(why, 120) if why else None,
        f"by the report it is {by_report:,}g" if by_report is not None and by_report != one["gives_back"] else None,
    )))


def closing_embed(page: dict, closing: dict) -> discord.Embed:
    """What closing the run does. The web shows the same, with everybody in it."""
    embed = discord.Embed(
        title=f"Close {run_title(page['run'])}", color=looks.RUN["reported"].color,
        description=closing["cannot_close"] or "Read what goes back to each customer and what each booster earns. It is final.",
    )
    rest = "on the website"
    embed.add_field(name="Goes Back", value=as_many([_seat_line(one) for one in closing["seats"]], FIELD, rest) or "Nobody has a seat", inline=False)
    boosters = [
        ("👑 " if one["is_leader"] else "") + " · ".join(filter(None, (as_text(one["name"], 32), f"{one['earns']:,}g", one["problem"])))
        for one in closing["boosters"]
    ]
    embed.add_field(name="Each One Earns", value=as_many(boosters, FIELD, rest) or "Nobody finished it", inline=False)
    look_at = [
        *(f"{as_text(_as_character(one))} {objects(one)}" for one in closing["seats"] if one["objection"]),
        *(f"{as_text(row['name'])} {objects(row)}" for row in page["table"] if row.get("objection")),
        *(f"{as_text(_as_character(one))} has an open dispute: “{as_text(one['dispute'], 100)}”" for one in closing["seats"] if one["dispute"]),
    ]
    if note := (page["report"] or {}).get("note"):
        embed.add_field(name="Note of Its Leader", value=as_text(note, FIELD), inline=False)
    if look_at:
        embed.add_field(name="Look at This", value=as_many(look_at, FIELD, rest), inline=False)
    embed.add_field(name="In All", inline=False, value=(
        f"{closing['given_back']:,}g goes back, and {closing['stays']:,}g stays. The part of the boosters is {closing['boosters_part']:,}g of it."
    ))
    return embed


class CloseView(discord.ui.View):
    def __init__(self, page: dict, classes: list[dict], closing: dict) -> None:
        from run_buttons import add_buttons

        super().__init__(timeout=600)
        self.page, self.classes, self.closing = page, classes, closing
        style = discord.ButtonStyle
        add_buttons(self, [
            *([] if closing["cannot_close"] else [("Close it", style.danger, self.ask)]),
            *([("Change what goes back", style.primary, self.choose)] if closing["seats"] else []), ("Back", style.secondary, self.back),
        ])

    async def ask(self, interaction: discord.Interaction) -> None:
        await _show(interaction, (
            f"**{name_of(self.page)}** is closed for good: {self.closing['given_back']:,}g goes back to its customers, and what each booster earns is saved. "
            "They are paid in Booster Payouts after that. Is it right?"
        ), _sure("Yes, close it", self.close, self.page, self.classes))

    async def close(self, interaction: discord.Interaction) -> None:
        from run_buttons import show_table

        number, sent = self.page["run"]["number"], {
            "version": self.page["version"], "returns": [{"seat_id": one["seat_id"], "gold": one["gives_back"]} for one in self.closing["seats"]],
        }
        await show_table(interaction, interaction.client.shared_api.close_run(number, interaction.user.id, sent), self.classes, again=number)

    async def choose(self, interaction: discord.Interaction) -> None:
        from run_buttons import ChooseOne

        options = [discord.SelectOption(
            label=f"{_as_character(one)} · {one['gives_back']:,}g of {one['price']:,}g"[:100], value=one["seat_id"], description=one["order_number"],
        ) for one in self.closing["seats"]]

        async def chosen(event: discord.Interaction, ident: str) -> None:
            await event.response.send_modal(ReturnModal(self, next(one for one in self.closing["seats"] if one["seat_id"] == ident)))

        await _show(interaction, "Whose seat?", ChooseOne(options, "Choose a customer", chosen))

    async def back(self, interaction: discord.Interaction) -> None:
        from run_buttons import TableView, table_embed

        await interaction.response.edit_message(content=None, embed=table_embed(self.page), view=TableView(self.page, self.classes))


class ReturnModal(discord.ui.Modal):
    """Another amount for a seat. What it changes for everybody is worked out by the API."""

    def __init__(self, view: CloseView, seat: dict) -> None:
        super().__init__(title=f"{_as_character(seat)}"[:45])
        self.view, self.seat = view, seat
        self.amount = discord.ui.TextInput(label=f"Goes back, of {seat['price']:,}g"[:45], max_length=15, default=str(seat["gives_back"]))
        self.add_item(self.amount)

    async def on_submit(self, interaction: discord.Interaction) -> None:
        written = self.amount.value.replace(",", "").replace(".", "").strip()
        if not written.isdigit():
            await interaction.response.send_message("Write how much gold, in numbers.", ephemeral=True)
            return
        await interaction.response.defer()
        page, closing = self.view.page, self.view.closing
        # The ones that were changed before stay as they were written
        changed = {one["seat_id"]: one["gives_back"] for one in closing["seats"] if one["gives_back"] != _by_the_report(page, one["seat_id"])}
        changed[self.seat["seat_id"]] = int(written)
        answer = await interaction.client.shared_api.read_closing(
            page["run"]["number"], interaction.user.id, [{"seat_id": seat, "gold": gold} for seat, gold in changed.items()])
        if not await refused_by_the_api(interaction, answer):
            await interaction.edit_original_response(content=None, embed=closing_embed(page, answer), view=CloseView(page, self.view.classes, answer))


def _by_the_report(page: dict, seat_id: str) -> int:
    return next(one["gives_back"] for one in page["closing"]["seats"] if one["seat_id"] == seat_id)


async def close(interaction: discord.Interaction, page: dict, classes: list[dict]) -> None:
    if (page := await _read_again(interaction, page)) is None:
        return
    if closing := page["closing"]:
        await interaction.edit_original_response(content=None, embed=closing_embed(page, closing), view=CloseView(page, classes, closing))
    else:  # somebody has closed it, or it is not for them any more
        await _show_table(interaction, page, classes)
