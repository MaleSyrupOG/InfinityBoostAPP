"""The night of a run in Discord: Start, how it went, "This is not right" and Close, with the buttons of Manage and of My raid.

Covers:
- Start says what is missing, asks who has not come with more people than a menu takes, and asks once more if a payment waits
- While it is played the leader takes back or changes people, and My raid and Manage stay in the messages of the run
- The report is a form and some menus, which start with what is written already, and nothing is sent until the summary
- Whoever does not agree says why, from the private message or from My raid, on both kinds of people
- Close shows what goes back and what each one earns, takes another amount and is asked twice. Only an admin has it
- A message can be open for minutes: Start and Close read the run again first, and after a refusal the table is the one of now
- After the report Manage says how it went, who does not agree and whose gold goes back
- What each one earned is said once it is closed. The rules are of the API, and the bot shows its reason
"""
import pytest

import looks
from cogs.notices import notice_message
from cogs.orders import customer_look
from gold import ask_to_return, nothing_to_return
from raid_embed import channel_embed, channel_view, run_view
from tests.fakes import embed_fields, fill
from tests.test_raid_crew import EVIL, ME, SEEN, asked, button, crew, event, menu, press, row, said  # noqa: F401  fixtures
from tests.test_raid_runs import api, channel, cog, run  # noqa: F401  fixtures
from tests.test_seats import gold, mine, page, seat, shop  # noqa: F401  a fixture

GOES = [
    row("Ana", "b-1", is_leader=True), row("Bea", "b-2", character_class="mage", spec="fire", role="rdps", armor="cloth"), row("Cruz", "b-3"),
]
WENT = [{**one, "status": "finished"} for one in GOES[:2]] + [{**GOES[2], "status": "left"}]


def customer(name="Eva", ident="o-1", **more) -> dict:
    return {
        "seat_id": ident, "character_name": name, "character_realm": "Draenor", "character_class": "paladin", "armor": "plate", "seat": "VIP",
        "item": None, "is_absent": False, "item_result": None, **more,
    }


CUSTOMERS = [customer(item="Voidheart"), customer("Leo", "o-2", seat="Shared loot")]
CLOSING = {
    "seats": [
        {"seat_id": "o-1", "order_number": "WOW-0001", "customer": "Eva", "character_name": "Eva", "character_realm": "Draenor", "seat": "VIP",
         "item": "Voidheart", "is_absent": False, "item_result": "not_given", "price": 1_400_000, "gives_back": 500_000,
         "why": "The item did not drop, and 2 of 8 bosses were left", "objection": None, "dispute": None},
        {"seat_id": "o-2", "order_number": "WOW-0002", "customer": "Leo", "character_name": "Leo", "character_realm": "Draenor",
         "seat": "Shared loot", "item": None, "is_absent": True, "item_result": None, "price": 400_000, "gives_back": 0, "why": "",
         "objection": EVIL, "dispute": "Nobody invited me"},
    ],
    "boosters": [
        {"booster_id": "b-1", "name": "Ana", "is_leader": True, "earns": 409_500, "problem": None, "objection": None},
        {"booster_id": "b-2", "name": "Bea", "is_leader": False, "earns": 370_500, "problem": "Their account is suspended", "objection": None},
    ],
    "given_back": 500_000, "stays": 1_300_000, "boosters_part": 845_000, "cannot_close": None,
}


@pytest.fixture
def manage(press, asked, fake_api):  # noqa: F811
    fake_api.responses |= {name: lambda *_, **__: asked.page for name in ("start_run", "report_run", "close_run", "cancel_run", "report_is_wrong")}

    async def open_it(status="scheduled", **more):
        shown = crew(**{
            "can_manage": True, "waiting": 0, "table": GOES, "crew": GOES, "customers": CUSTOMERS, "version": 4, "cannot_start": None,
            "unchecked_payments": 0, "report": None, "closing": None, **more,
        })
        shown["run"] |= {"status": status, "sales": "closed"}
        asked.page = shown
        return said(await press("manage"))[1]
    return open_it


def _changes(asked, status: str | None = None, **more) -> None:  # noqa: F811
    """The run is another one since then: what is on the screen of whoever pressed stays as it was."""
    asked.page = {**asked.page, **more, "run": {**asked.page["run"], **({"status": status} if status else {})}}


def _labels(view) -> list[str]:
    return [getattr(one, "item", one).label for one in view.children if getattr(getattr(one, "item", one), "label", None)]


def _shown(click) -> dict:
    """At once, or once the API has answered."""
    return (click.response.edit_message.call_args or click.edit_original_response.call_args).kwargs


async def _press(event, view, label: str, *chosen) -> dict:  # noqa: F811
    """Choose in the menu that is there, press a button, and what is shown then."""
    if chosen:
        picks = event(*chosen)
        await menu(view).callback(picks)
        picks.response.defer.assert_awaited_once_with()
    click = event()
    await button(view, label).callback(click)
    return click


# ---------------------------------------------------------------------------------------------- the buttons


async def test_the_messages_of_a_run_that_is_played_keep_its_buttons():
    """Who leads it needs them then more than before. Nobody buys, and somebody can still sign up to take a place."""
    assert _labels(run_view(run(status="in_progress", sales="closed"))) == ["Sign up", "My raid", "Manage", "See the run"]
    assert _labels(run_view(run(status="reported", sales="closed"))) == ["My raid", "Manage", "See the run"]
    assert _labels(channel_view(run(status="in_progress"))) == _labels(channel_view(run(status="reported"))) == ["My raid", "Manage", "See the run"]
    assert _labels(run_view(run(status="completed", sales="closed"))) == ["See the run"]


@pytest.mark.parametrize("status, more, buttons", [
    ("scheduled", {}, ["Start"]), ("in_progress", {}, ["Say how it went"]), ("reported", {}, ["Correct the report"]),
    ("reported", {"closing": CLOSING, "can_choose_leader": True}, ["Another leader", "Correct the report", "Close the run"]),
    ("reported", {"closing": CLOSING, "can_choose_leader": True, "report": {"bosses_killed": 0, "bosses_total": 8, "note": "", "number": 1}},
     ["Another leader", "Cancel the run", "Correct the report", "Close the run"]),
    ("completed", {}, []),
])
async def test_what_manage_has_in_each_moment(status, more, buttons, manage):
    assert _labels((await manage(status, **more))["view"]) == buttons


# ----------------------------------------------------------------------------------------------- start


async def test_start_says_what_is_missing(manage, event, fake_api):  # noqa: F811
    sent = await manage(cannot_start="RUN-12 can start from an hour before its time")

    click = await _press(event, sent["view"], "Start")

    assert said(click)[0] == "RUN-12 can start from an hour before its time" and not click.edit_original_response.called
    assert fake_api.called("start_run") == []


async def test_start_is_of_the_run_as_it_is_now(manage, event, asked, fake_api):  # noqa: F811
    """Manage was opened before its hour, and somebody said since then that they paid."""
    sent = await manage(cannot_start="RUN-12 can start from an hour before its time")
    _changes(asked, cannot_start=None, unchecked_payments=1)

    asks = _shown(await _press(event, sent["view"], "Start"))
    again = _shown(await _press(event, asks["view"], "Start the run"))

    assert again["content"].startswith("1 payment waits for an admin to check it.") and fake_api.called("start_run") == []
    _changes(asked, "in_progress")  # and somebody else starts it
    assert "Say how it went" in _labels(_shown(await _press(event, sent["view"], "Start"))["view"])
    _changes(asked, can_manage=False, table=None)  # or they do not lead it any more
    assert said(await _press(event, sent["view"], "Start"))[0] == "Only the leader of **RUN-12** or an admin can do this."


async def test_a_payment_that_comes_while_it_is_started_is_asked_after_the_refusal(manage, event, asked, fake_api):  # noqa: F811
    asks = _shown(await _press(event, (await manage())["view"], "Start"))
    fake_api.responses["start_run"] = {"error": "1 payment of RUN-12 waits for an admin to check it. If it starts now, they get no seat and their gold goes back"}
    _changes(asked, unchecked_payments=1)

    refused = await _press(event, asks["view"], "Start the run")

    assert said(refused)[0].startswith("1 payment of RUN-12 waits")
    asks = _shown(await _press(event, _shown(refused)["view"], "Start"))  # the table is there again, and it knows of the payment
    again = _shown(await _press(event, asks["view"], "Start the run"))
    fake_api.responses["start_run"] = lambda *_: asked.page
    await _press(event, again["view"], "Yes, start it")
    assert [args[2]["payments_seen"] for args, _ in fake_api.called("start_run")] == [0, 1]


async def test_the_leader_says_who_has_not_come(manage, event, asked, fake_api):  # noqa: F811
    sent = await manage()
    asks = _shown(await _press(event, sent["view"], "Start"))
    assert "Choose who has **not** come" in asks["content"]
    assert [option.label for option in menu(asks["view"]).options] == ["Bea · Fire Mage", "Cruz · Protection Paladin"]  # not the leader
    assert (menu(asks["view"]).min_values, menu(asks["view"]).max_values) == (0, 2)
    asked.page["run"]["status"] = "in_progress"

    click = await _press(event, asks["view"], "Start the run", "b-3")

    assert fake_api.called("start_run") == [((12, 111, {"absent": ["b-3"], "payments_seen": 0}), {})]
    assert "Say how it went" in _labels(click.edit_original_response.call_args.kwargs["view"])


async def test_somebody_who_was_accepted_and_cannot_play_does_not_stop_it(manage, event, fake_api):  # noqa: F811
    """They are chosen already, with why: the run does not start with them."""
    sent = await manage(table=[*GOES[:2], {**GOES[2], "problem": "Their account is suspended"}])

    asks = _shown(await _press(event, sent["view"], "Start"))
    assert [(option.default, option.description) for option in menu(asks["view"]).options] == [(False, None), (True, "Their account is suspended")]
    await _press(event, asks["view"], "Start the run")

    assert fake_api.called("start_run")[0][0][2]["absent"] == ["b-3"]


async def test_a_payment_that_waits_is_said_before_it_starts(manage, event, fake_api):  # noqa: F811
    sent = await manage(unchecked_payments=2)
    asks = _shown(await _press(event, sent["view"], "Start"))

    again = _shown(await _press(event, asks["view"], "Start the run"))

    assert again["content"].startswith("2 payments wait for an admin to check them.") and fake_api.called("start_run") == []
    await _press(event, again["view"], "Yes, start it")
    assert fake_api.called("start_run") == [((12, 111, {"absent": [], "payments_seen": 2}), {})]


async def test_who_has_not_come_with_more_people_than_a_menu_takes(manage, event, fake_api):  # noqa: F811
    """What was chosen in a part of the list stays when another one is shown."""
    many = [GOES[0], *(row(f"Booster{n:02}", f"b-{n}") for n in range(10, 49))]
    asks = _shown(await _press(event, (await manage(table=many))["view"], "Start"))
    view = asks["view"]
    await menu(view).callback(event("b-10", "b-11"))
    await button(view, "Next").callback(event())
    await menu(view).callback(event("b-40"))
    await button(view, "Previous").callback(event())
    assert [option.value for option in menu(view).options if option.default] == ["b-10", "b-11"]

    await _press(event, view, "Start the run", "b-11")

    assert sorted(fake_api.called("start_run")[0][0][2]["absent"]) == ["b-11", "b-40"]


@pytest.mark.parametrize("status, buttons", [("left", ["Accept", "Accept instead of...", "Back"]), ("absent", ["Accept", "Accept instead of...", "Back"])])
async def test_who_left_can_be_taken_back(status, buttons, manage, event):  # noqa: F811
    sent = await manage("in_progress", table=[*GOES[:2], {**GOES[2], "status": status}])
    chosen = event("b-3")
    await menu(sent["view"]).callback(chosen)

    assert _labels(_shown(chosen)["view"]) == buttons and embed_fields(_shown(chosen)["embed"])["Is"] == looks.SIGNUP[status]


async def test_another_leader_after_the_report(manage, event, fake_api):  # noqa: F811
    """They keep how they went, so there is nothing to ask of the one of before."""
    sent = await manage("reported", table=WENT, can_choose_leader=True)
    chosen = event("b-2")
    await menu(sent["view"]).callback(chosen)
    assert _labels(_shown(chosen)["view"]) == ["Make them the leader", "Back"]

    await _press(event, _shown(chosen)["view"], "Make them the leader")

    assert fake_api.called("choose_run_leader") == [((12, 111, {"user_id": "b-2", "keep": False}), {})]


async def test_an_admin_who_was_in_it_leaves_its_report_and_its_leader_to_another_one(manage, event):  # noqa: F811
    """What they earn is worked out with both, so the buttons are not there and it says who does it."""
    not_them, nor_leads = "You were in RUN-12, so its leader or another admin says how it went", "You finished RUN-12, so another admin makes you its leader"
    table = [{**one, "is_you": one["booster_id"] == "b-2"} for one in WENT]
    sent = await manage("reported", table=table, can_choose_leader=True, closing=CLOSING, cannot_report=not_them, cannot_lead=nor_leads)
    assert _labels(sent["view"]) == ["Another leader", "Close the run"]
    assert embed_fields(sent["embed"])["For Another Admin"] == not_them

    chosen = event("b-2")
    await menu(sent["view"]).callback(chosen)
    assert _labels(_shown(chosen)["view"]) == ["Back"] and embed_fields(_shown(chosen)["embed"])["For Another Admin"] == nor_leads
    other = event("b-1")
    await menu(sent["view"]).callback(other)
    assert "For Another Admin" not in embed_fields(_shown(other)["embed"])
    asks = event()
    await button(sent["view"], "Another leader").callback(asks)
    assert _shown(asks)["content"] == f"Who leads it from now on? It can be somebody who is not in it.\n{nor_leads}."


async def test_and_they_read_it_before_the_report_too(manage, event):  # noqa: F811
    """While they play, who says how it went. Before that, who makes them the leader of a run that does not pay the usual."""
    not_them = "You have a seat in RUN-12, so its leader or another admin says how it went"
    playing = await manage("in_progress", table=GOES, can_choose_leader=True, cannot_report=not_them)
    assert "Say how it went" not in _labels(playing["view"])
    assert embed_fields(playing["embed"])["For Another Admin"] == not_them

    not_usual = "What the leader or the boosters of RUN-12 get is not the usual: another admin, or the owner, makes you its leader"
    table = [{**one, "is_you": one["booster_id"] == "b-2"} for one in GOES]
    sent = await manage("scheduled", table=table, can_choose_leader=True, cannot_lead=not_usual)
    for who, leads in (("b-2", False), ("b-3", True)):
        chosen = event(who)
        await menu(sent["view"]).callback(chosen)
        assert ("Make them the leader" in _labels(_shown(chosen)["view"])) is leads
        assert embed_fields(_shown(chosen)["embed"]).get("For Another Admin") == (None if leads else not_usual)


# ------------------------------------------------------------------------------------------ how it went


async def test_the_leader_says_how_it_went(manage, event, fake_api):  # noqa: F811
    sent = await manage("in_progress")
    opened = await _press(event, sent["view"], "Say how it went")
    form = opened.response.send_modal.call_args.args[0]
    assert (form.how_many_died.default, form.how_many_are.default, form.note.default) == (None, None, None)
    fill(form, how_many_died="6", how_many_are="8", note="We were tired")
    sends = event()
    await form.on_submit(sends)

    finished = _shown(sends)
    assert "Who did **not** finish it" in finished["content"] and len(menu(finished["view"]).options) == 3  # its leader too
    came = _shown(await _press(event, finished["view"], "Next", "b-3"))
    assert "Which customers did **not** come" in came["content"]
    assert [option.label for option in menu(came["view"]).options] == ["Eva-Draenor", "Leo-Draenor"]
    items = _shown(await _press(event, came["view"], "Next", "o-2"))
    assert "Which items did **not** drop" in items["content"]
    assert [option.label for option in menu(items["view"]).options] == ["Voidheart · Eva-Draenor"]
    review = _shown(await _press(event, items["view"], "Next", "o-1"))  # no other item is left to ask for

    assert fake_api.called("report_run") == []  # they read it first
    fields = embed_fields(review["embed"])
    assert fields["Bosses"] == "6 of 8" and fields["Did Not Finish"] == "Cruz" and fields["Did Not Come"] == "Leo-Draenor"
    assert fields["Items"] == "Voidheart (Eva-Draenor): it did not drop" and fields["Note"] == "We were tired"
    await _press(event, review["view"], "Send the report")
    assert fake_api.called("report_run") == [((12, 111, {
        "version": 4, "bosses_killed": 6, "bosses_total": 8, "note": "We were tired", "finished": ["b-1", "b-2"], "seats": [
            {"seat_id": "o-1", "came": True, "item": "not_given"}, {"seat_id": "o-2", "came": False, "item": None}],
    }), {})]


async def test_a_report_starts_with_what_is_written(manage, event, fake_api):  # noqa: F811
    sent = await manage("reported", table=WENT, report={"bosses_killed": 6, "bosses_total": 8, "note": "Tired", "number": 1}, customers=[
        {**CUSTOMERS[0], "item_result": "their_fault"}, {**CUSTOMERS[1], "is_absent": True}])
    form = (await _press(event, sent["view"], "Correct the report")).response.send_modal.call_args.args[0]
    assert (form.how_many_died.default, form.how_many_are.default, form.note.default) == ("6", "8", "Tired")
    fill(form, how_many_died="7", how_many_are="8", note="Tired")
    sends = event()
    await form.on_submit(sends)
    view = _shown(sends)["view"]
    for already in (["b-3"], ["o-2"], [], ["o-1"]):
        assert [option.value for option in menu(view).options if option.default] == already
        shown = _shown(await _press(event, view, "Next"))
        view = shown["view"]
    await _press(event, view, "Send the report")

    said_ = fake_api.called("report_run")[0][0][2]
    assert (said_["bosses_killed"], said_["finished"], said_["seats"]) == (7, ["b-1", "b-2"], [
        {"seat_id": "o-1", "came": True, "item": "their_fault"}, {"seat_id": "o-2", "came": False, "item": None}])


async def test_a_run_without_items_asks_nothing_of_them(manage, event):  # noqa: F811
    sent = await manage("in_progress", customers=[CUSTOMERS[1]])
    form = (await _press(event, sent["view"], "Say how it went")).response.send_modal.call_args.args[0]
    fill(form, how_many_died="8", how_many_are="8", note="")
    sends = event()
    await form.on_submit(sends)
    came = _shown(await _press(event, _shown(sends)["view"], "Next"))

    review = _shown(await _press(event, came["view"], "Next"))

    assert _labels(review["view"]) == ["Send the report", "Back"]
    assert embed_fields(review["embed"]) == {"Bosses": "8 of 8", "Did Not Finish": "Nobody: all of them did", "Did Not Come": "Nobody: all of them did"}


async def test_the_bosses_are_numbers(manage, event):  # noqa: F811
    form = (await _press(event, (await manage("in_progress"))["view"], "Say how it went")).response.send_modal.call_args.args[0]
    fill(form, how_many_died="six", how_many_are="8", note="")
    sends = event()
    await form.on_submit(sends)

    sends.response.send_message.assert_awaited_once_with("Write how many bosses died and how many there are, in numbers.", ephemeral=True)


async def test_the_reason_of_the_api_is_read_at_the_end(manage, event, fake_api):  # noqa: F811
    form = (await _press(event, (await manage("in_progress", customers=[]))["view"], "Say how it went")).response.send_modal.call_args.args[0]
    fill(form, how_many_died="9", how_many_are="8", note="")
    sends = event()
    await form.on_submit(sends)
    review = _shown(await _press(event, _shown(sends)["view"], "Next"))  # without customers there is nobody to ask for
    fake_api.responses["report_run"] = {"error": "The bosses that died are 9, and the raid has 8"}

    click = await _press(event, review["view"], "Send the report")

    assert said(click)[0] == "The bosses that died are 9, and the raid has 8"
    assert "Say how it went" in _labels(_shown(click)["view"])  # they write it again, of the run as it is now


async def test_the_table_after_the_report_says_how_it_went(manage, event):  # noqa: F811
    """For its leader too: they correct it, or leave it for the admin who closes the run."""
    table = [WENT[0], {**WENT[1], "objection": "More of them died", "objected_before": True}, {**WENT[2], "objection": EVIL, "objected_before": False}]
    customers = [{**CUSTOMERS[0], "item_result": "not_given"}, {**CUSTOMERS[1], "is_absent": True}]
    report = {"bosses_killed": 6, "bosses_total": 8, "note": "We were tired", "number": 2}

    sent = await manage("reported", table=table, customers=customers, report=report)

    fields = embed_fields(sent["embed"])
    assert fields["How It Went"] == "6 of 8 bosses died\n“We were tired”"
    assert fields["This Is Not Right"].split("\n") == [
        "Bea did not agree with the report of before: “More of them died”", f"Cruz does not agree: “{SEEN}”"]
    assert fields["Customers"].split("\n") == [
        "Eva-Draenor · Paladin · VIP · Voidheart · it did not drop", "Leo-Draenor · Paladin · Shared loot · did not come"]
    chosen = event("b-3")
    await menu(sent["view"]).callback(chosen)
    assert embed_fields(_shown(chosen)["embed"])["This Is Not Right"] == f"Does not agree: “{SEEN}”"
    over = embed_fields((await manage("completed", table=table, customers=customers, report=report))["embed"])
    assert f"Cruz did not agree: “{SEEN}”" in over["This Is Not Right"]


async def test_the_table_with_everybody_and_all_of_it_fits(manage):
    many = [row(f"Áccéntúatíon{n}", f"b-{n}", status="finished" if n % 2 else "applied", problem="Their account is suspended", objection="x" * 500) for n in range(38)]
    seats = [{"order_number": f"WOW-{n}", "customer": "Eva" * 10, "seat": "V" * 100, "is_reserved": True, "to_give_back": 5, "total_gold": 5} for n in range(12)]

    sent = await manage("reported", table=many, customers=[customer("Áccéntúatíon", f"o-{n}", seat="V" * 100, item="W" * 100) for n in range(12)], seats=seats, report={
        "bosses_killed": 6, "bosses_total": 8, "note": "y" * 500, "number": 1})

    assert len(sent["embed"]) <= 6000 and all(len(field.value) <= 1024 for field in sent["embed"].fields)


def test_the_channel_says_who_did_not_come_once_it_is_known():
    def shown(status: str) -> str:
        about = {"roles": [], "crew": [], "customers": [customer(is_absent=True, item="Voidheart", item_result="not_given")]}
        return channel_embed({**run(status=status), "channel": about}).description

    assert "cannot come" in shown("in_progress") and "did not come" in shown("reported") and "cannot come" not in shown("completed")
    assert "did not drop" not in shown("reported")  # each customer reads what is of theirs


# ------------------------------------------------------------------------------------- this is not right


@pytest.mark.parametrize("what, does", [("wrong", "report_is_wrong"), ("seatwrong", "seat_report_is_wrong")])
async def test_who_does_not_agree_says_why(what, does, event, fake_api, press, asked):  # noqa: F811
    """The button is under the private message, which can be pressed days later. A form has to be the first answer."""
    import run_buttons

    made = event()
    await run_buttons.RunButton(what, 12).callback(made)
    form = made.response.send_modal.call_args.args[0]
    fake_api.responses[does] = {"run": asked.page["run"]}
    fill(form, objection="I was there")
    sends = event()
    await form.on_submit(sends)

    assert fake_api.called(does) == [((12, 111, "I was there"), {})]
    assert said(sends)[0] == "Its leader and the admins have read it. An admin looks at it before **RUN-12** is closed."
    fake_api.responses[does] = {"error": "You have said it already. Its leader or an admin looks at it"}
    sends = event()
    await form.on_submit(sends)
    assert said(sends)[0] == "You have said it already. Its leader or an admin looks at it"


def test_the_private_message_of_the_report_has_its_button():
    booster = notice_message({"title": "How RUN-12 Went", "message": "6 of 8 bosses died", "status": "run_report", "url": "/booster/raids/12"})
    seat = notice_message({"title": "How RUN-12 Went", "message": "6 of 8 bosses died", "status": "seat_report", "url": "/lookup?order=WOW-1"})

    assert [[getattr(one, "item", one).custom_id for one in made["view"].children] for made in (booster, seat)] == [
        ["raid:wrong:12"], ["raid:seatwrong:12"]]


@pytest.mark.parametrize("status, run_status, can, says, buttons", [
    ("finished", "reported", True, "You finished it, by the report of its leader.", ["This is not right"]),
    ("left", "reported", False, "You did not finish it, by the report of its leader, so you are not paid for it.", []),
    ("absent", "in_progress", False, "You had a spot and you did not come. If you are there, tell its leader: they can take you back.", []),
    ("left", "in_progress", False, "You left it. If you can play, tell its leader: they can take you back.", []),
    ("accepted", "in_progress", False, "It has started, and you are in it.", ["I can't come"]),
    ("finished", "completed", False, "You finished it.", []),
    ("left", "completed", False, "You did not finish it, so you are not paid for it.", []),
    ("applied", "in_progress", False, "You wait for an answer.", ["Withdraw"]),
    ("applied", "reported", False, "You were not in it: nobody else was needed.", []),
    ("declined", "completed", False, "You were not in it.", []),
    ("withdrawn", "completed", False, "You withdrew from it.", []),
])
async def test_my_raid_of_a_booster_in_each_moment(status, run_status, can, says, buttons, press, asked):  # noqa: F811
    asked.page = crew(me={**ME, "status": status}, can_object=can, cannot_sign_up="No", pay={
        "sold": 2, "seats": 8, "share": 370_500, "leader": None, "is_final": run_status == "completed"})
    asked.page["run"] |= {"status": run_status, "sales": "closed"}

    _, sent = said(await press("mine"))

    assert sent["embed"].description == says
    assert (_labels(sent["view"]) if "view" in sent else []) == buttons
    payout = embed_fields(sent["embed"]).get("Your Payout")
    if status == "finished" and run_status == "completed":
        assert payout == "**370,500g**. An admin sends it to you, and you confirm it."
    elif status in ("finished", "accepted") or run_status == "in_progress" and status == "applied":
        assert payout.startswith("About **370,500g**")
    else:
        assert payout is None  # they are not paid for it


async def test_while_the_seats_are_closed_the_payout_is_not_final(press, asked):  # noqa: F811
    asked.page = crew(me={**ME, "status": "finished"}, cannot_sign_up="No", pay={"sold": 2, "seats": 8, "share": 370_500, "leader": None, "is_final": False})
    asked.page["run"] |= {"status": "completed", "sales": "closed"}

    _, sent = said(await press("mine"))

    assert embed_fields(sent["embed"])["Your Payout"] == (
        "About **370,500g**. The run is being closed now, and it is final after that.")


@pytest.mark.parametrize("status, run_status, says", [
    ("finished", "completed", "You finished it."), ("applied", "reported", "You were not in it: nobody else was needed."),
    ("absent", "in_progress", "You had a spot and you did not come. If you are there, tell its leader: they can take you back."),
])
async def test_an_old_button_to_leave_says_how_they_are(status, run_status, says, press, asked):  # noqa: F811
    asked.page = crew(me={**ME, "status": status}, cannot_sign_up="No")
    asked.page["run"] |= {"status": run_status}

    assert said(await press("leave"))[0] == f"**RUN-12**: {says}"


@pytest.mark.parametrize("more, says", [
    ({"run_status": "in_progress", "status": "in_progress"}, "It has started."),
    ({"run_status": "reported", "status": "in_progress", "bosses_killed": 6, "bosses_total": 8, "item_result": "not_given", "can_object": True},
     "By the report of its leader, 6 of 8 bosses died and your item did not drop. An admin looks at it and closes the run."),
    ({"run_status": "reported", "status": "in_progress", "bosses_killed": 6, "bosses_total": 8, "is_absent": True, "can_object": True},
     "By the report of its leader, you did not come. An admin looks at it and closes the run."),
    ({"run_status": "completed", "status": "completed", "bosses_killed": 6, "bosses_total": 8, "returned": 500_000,
      "return_why": "The item did not drop, and 2 of 8 bosses were left", "item_result": "not_given", "is_back": False},
     "This run is over: 6 of 8 bosses died and your item did not drop. 500,000g goes back to you."),
    ({"run_status": "completed", "status": "completed", "bosses_killed": 6, "bosses_total": 8, "returned": 300_000,
      "return_why": "2 of 8 bosses were left. A dispute decided it", "item_result": "given", "is_back": True},
     "This run is over: 6 of 8 bosses died. You got 300,000g back. A dispute decided it."),
])
async def test_my_raid_of_a_customer_in_each_moment(more, says, press, shop):  # noqa: F811
    shop.page = page(seat=mine(**{"can_cancel": False, "can_object": False, **more}))
    shop.page["run"] |= {"status": more["run_status"]}

    _, sent = said(await press("mine"))

    assert sent["embed"].description == says
    assert ("This is not right" in _labels(sent["view"])) is more.get("can_object", False)
    assert "Cancel for Your Gold" not in embed_fields(sent["embed"])


# ----------------------------------------------------------------------------------------------- close


async def test_an_admin_reads_what_goes_back_before_they_close_it(manage, event):  # noqa: F811
    sent = await manage("reported", closing=CLOSING, can_choose_leader=True)

    shown = _shown(await _press(event, sent["view"], "Close the run"))

    fields = embed_fields(shown["embed"])
    assert fields["Goes Back"].split("\n") == [
        "**Eva-Draenor** · WOW-0001 · 500,000g of 1,400,000g · The item did not drop, and 2 of 8 bosses were left",
        "**Leo-Draenor** · WOW-0002 · nothing of 400,000g · did not come",
    ]
    assert fields["Each One Earns"].split("\n") == ["👑 Ana · 409,500g", "Bea · 370,500g · Their account is suspended"]
    assert fields["Look at This"].split("\n") == [f"Leo-Draenor does not agree: “{SEEN}”", "Leo-Draenor has an open dispute: “Nobody invited me”"]
    assert fields["In All"] == "500,000g goes back, and 1,300,000g stays. The part of the boosters is 845,000g of it."
    assert _labels(shown["view"]) == ["Close it", "Change what goes back", "Back"]


async def test_another_amount_is_worked_out_and_it_is_closed_after_asking(manage, event, fake_api):  # noqa: F811
    sent = await manage("reported", closing=CLOSING, can_choose_leader=True)
    shown = _shown(await _press(event, sent["view"], "Close the run"))
    changed = {**CLOSING, "seats": [{**CLOSING["seats"][0], "gives_back": 7, "why": "An admin decided it"}, CLOSING["seats"][1]]}
    fake_api.responses["read_closing"] = changed
    which = _shown(await _press(event, shown["view"], "Change what goes back"))
    chosen = event("o-1")
    await menu(which["view"]).callback(chosen)
    form = chosen.response.send_modal.call_args.args[0]
    assert form.amount.default == "500000"
    fill(form, amount="1,000,000")
    sends = event()
    await form.on_submit(sends)

    assert fake_api.called("read_closing") == [((12, 111, [{"seat_id": "o-1", "gold": 1_000_000}]), {})]
    now = sends.edit_original_response.call_args.kwargs
    assert "7g of 1,400,000g · An admin decided it" in embed_fields(now["embed"])["Goes Back"]
    asks = _shown(await _press(event, now["view"], "Close it"))
    assert asks["content"].startswith("**RUN-12** is closed for good") and fake_api.called("close_run") == []
    await _press(event, asks["view"], "Yes, close it")
    # What they read is what is sent, also of the seats that they did not change
    assert fake_api.called("close_run") == [((12, 111, {"version": 4, "returns": [{"seat_id": "o-1", "gold": 7}, {"seat_id": "o-2", "gold": 0}]}), {})]


async def test_close_is_of_the_run_as_it_is_now(manage, event, asked):  # noqa: F811
    """A dispute can be opened while an admin has Manage on their screen, and another admin can close it."""
    sent = await manage("reported", closing=CLOSING, can_choose_leader=True)
    _changes(asked, closing={**CLOSING, "seats": [{**CLOSING["seats"][0], "dispute": "Two bosses were left"}, CLOSING["seats"][1]]})

    shown = _shown(await _press(event, sent["view"], "Close the run"))

    assert "Eva-Draenor has an open dispute: “Two bosses were left”" in embed_fields(shown["embed"])["Look at This"]
    _changes(asked, "completed", closing=None)
    assert _labels(_shown(await _press(event, sent["view"], "Close the run"))["view"]) == ["Another leader"]


async def test_a_close_that_is_refused_shows_the_run_of_now(manage, event, asked, fake_api):  # noqa: F811
    sent = await manage("reported", closing=CLOSING, can_choose_leader=True)
    shown = _shown(await _press(event, sent["view"], "Close the run"))
    asks = _shown(await _press(event, shown["view"], "Close it"))
    fake_api.responses["close_run"] = {"error": "Somebody has changed RUN-12 meanwhile. Load the page again to see it"}
    _changes(asked, version=5)

    refused = await _press(event, asks["view"], "Yes, close it")

    assert said(refused)[0].startswith("Somebody has changed RUN-12 meanwhile")
    fake_api.responses["close_run"] = lambda *_: asked.page
    shown = _shown(await _press(event, _shown(refused)["view"], "Close the run"))
    await _press(event, _shown(await _press(event, shown["view"], "Close it"))["view"], "Yes, close it")
    assert [args[2]["version"] for args, _ in fake_api.called("close_run")] == [4, 5]


async def test_what_was_decided_before_the_report_is_said_with_it(manage, event):  # noqa: F811
    """What a dispute decided can be less than what the report gives back, and what somebody said can be of another report."""
    first = {**CLOSING["seats"][0], "gives_back": 50_000, "by_report": 500_000, "why": "A dispute decided it", "objection": "No", "objected_before": True}
    sent = await manage("reported", closing={**CLOSING, "seats": [first, {**CLOSING["seats"][1], "by_report": 0}]}, can_choose_leader=True)

    fields = embed_fields(_shown(await _press(event, sent["view"], "Close the run"))["embed"])

    assert fields["Goes Back"].split("\n") == [
        "**Eva-Draenor** · WOW-0001 · 50,000g of 1,400,000g · A dispute decided it · by the report it is 500,000g",
        "**Leo-Draenor** · WOW-0002 · nothing of 400,000g · did not come",
    ]
    assert fields["Look at This"].startswith("Eva-Draenor did not agree with the report of before: “No”")


async def test_why_it_cannot_be_closed(manage, event):  # noqa: F811
    why = "Ana leads RUN-12 and did not finish it: choose a leader among the ones who did"
    sent = await manage("reported", closing={**CLOSING, "cannot_close": why}, can_choose_leader=True)

    shown = _shown(await _press(event, sent["view"], "Close the run"))

    assert shown["embed"].description == why and "Close it" not in _labels(shown["view"])


async def test_forty_people_fit_in_what_is_read_before_the_close(manage, event):  # noqa: F811
    seats = [{**CLOSING["seats"][1], "seat_id": f"o-{n}", "objection": "x" * 400} for n in range(12)]
    boosters = [{**CLOSING["boosters"][1], "booster_id": f"b-{n}", "name": f"Áccéntúatíon{n}"} for n in range(28)]
    sent = await manage("reported", closing={**CLOSING, "seats": seats, "boosters": boosters}, can_choose_leader=True)

    embed = _shown(await _press(event, sent["view"], "Close the run"))["embed"]

    assert all(len(field.value) <= 1024 for field in embed.fields) and len(embed) <= 6000
    assert "more on the website" in embed_fields(embed)["Each One Earns"]


# ------------------------------------------------------------------------------------- a part of it goes back


def _refund(status="pending", amount=500_000) -> dict:
    return {"status": status, "amount": amount, "sent_at": None, "expires_at": None, "confirmed_at": None}


def test_a_part_of_a_seat_is_given_back_with_the_command_of_every_refund():
    closed = gold(status="completed", total_gold=900_000, gold_paid=1_400_000)

    assert nothing_to_return({**closed, "refund": _refund()}) is None
    assert nothing_to_return({**closed, "refund": _refund("awaiting_confirmation")}) is None
    assert "has confirmed already" in nothing_to_return({**closed, "refund": _refund("refunded")})
    assert nothing_to_return({**closed, "refund": None}).startswith("Nothing of this order goes back.")
    assert embed_fields(ask_to_return({**closed, "refund": _refund()}))["Gold"] == "500,000g"


@pytest.mark.parametrize("refund, says", [
    (_refund(), "Completed · Pending Refund"), (_refund("awaiting_confirmation"), "Completed · Awaiting Confirmation"),
    (_refund("refunded"), "Completed"), (None, "Completed"),
])
def test_a_customer_reads_that_a_part_of_their_seat_goes_back(refund, says):
    assert customer_look({"status": "completed", "total_gold": 900_000, "seat": seat(run_status="completed"), "refund": refund})[1] == says


async def test_gold_that_comes_for_a_seat_that_is_closed_goes_back(fake_bot, fake_api, event):  # noqa: F811
    """It was paid already: an admin who writes it down reads what to do with it."""
    from cogs.admin import AdminCog

    fake_api.responses |= {"get_gold": gold(status="completed", total_gold=400_000, gold_paid=400_000), "create_transaction": {
        "transaction_id": "12345678-1", "order_status": "completed", "gold_paid": 400_007, "total_gold": 400_000, "fully_paid": True, "refund_open": True}}
    made = event(user_id=5)
    made.user.display_name = "Boss"

    await AdminCog.confirm_payment.callback(AdminCog(fake_bot), made, "WOW-0042", 7, "Bank", "Draenor", code="PAY-SEAT01")
    asked_ = made.followup.send.call_args.kwargs
    assert asked_["embed"].title == "Is This Other Gold? WOW-0042"
    await asked_["view"].write.callback(made)

    said_ = made.followup.send.call_args.kwargs["embed"].description
    assert "The run of this seat is over, so this gold goes back." in said_ and "/admin refund" in said_ and "reserved" not in said_
