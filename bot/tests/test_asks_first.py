"""What nobody takes back asks one question first, with the words of the web: only whoever pressed reads it, and nothing is done until they
press its button.

Covers:
- Declining an order that was won, and an invitation to a team
- Rejecting an application: the notes are written first, and the question says who reads them
- The words are the ones of frontend/src/utils/status.ts, which test_looks.py compares
"""
from types import SimpleNamespace

import pytest

import looks
from cogs.recruitment import InvitationButton
from cogs.tickets import AssignmentDecisionView
from tests.fakes import FakeMember
from tests.test_applications import (  # noqa: F401  fixtures
    an_advertiser_from_discord, from_discord, saved, staff_channel,
)
from tests.test_assignment_decision import DECLINED, NUMBER, announced, pending  # noqa: F401  fixtures
from tests.test_schedule import interact  # noqa: F401  a fixture
from tests.test_team_invitations import (  # noqa: F401  fixtures
    GUEST, backend, buttons, cog, guest, message, start, ticket, web,
)


class Press:
    """Somebody presses a button. What they read in private, and the view of the last question."""

    def __init__(self, user, message=None, client=None):
        self.said, self.view, self.taken_off = [], None, False
        self.event = SimpleNamespace(
            user=user, message=message, client=client, response=SimpleNamespace(send_message=self._ask, defer=self._nothing),
            followup=SimpleNamespace(send=self._say), edit_original_response=self._take_off,
        )

    async def _nothing(self, **kwargs):
        return None

    async def _ask(self, content=None, *, view=None, ephemeral=False, **kwargs):
        assert ephemeral, "Only whoever pressed reads it"
        self.said.append(content)
        self.view = view

    async def _say(self, content=None, **kwargs):
        self.said.append(content)

    async def _take_off(self, view):
        self.taken_off = view is None


async def test_an_order_is_declined_when_the_question_is_answered(announced, fake_api, booster_member):  # noqa: F811
    _, dm = await announced()
    fake_api.responses["decline_assignment"] = {"success": True, "order_number": NUMBER, "status": "confirmed"}
    first = Press(booster_member, dm)

    await next(one for one in AssignmentDecisionView(fake_api).children if one.label == "Decline").callback(first.event)

    assert first.said == ["**Decline Order?** It goes back to the other boosters, who can roll for it."]
    assert [one.label for one in first.view.children] == ["Decline Order"]
    assert fake_api.called("decline_assignment") == [] and dm.edits == []
    second = Press(booster_member)
    await first.view.children[0].callback(second.event)
    assert fake_api.called("decline_assignment") == [((NUMBER, "111"), {})]
    assert dm.edits == [{"content": DECLINED, "view": None}] and second.taken_off
    # Once: another press of the same question does nothing
    late = Press(booster_member)
    await first.view.children[0].callback(late.event)
    assert late.said == ["It is done, or on its way. Wait for the answer."] and len(fake_api.called("decline_assignment")) == 1


async def test_a_question_can_be_pressed_again_when_the_api_does_not_answer(announced, fake_api, booster_member):  # noqa: F811
    _, dm = await announced()
    first = Press(booster_member, dm)
    await next(one for one in AssignmentDecisionView(fake_api).children if one.label == "Decline").callback(first.event)

    for _ in range(2):
        again = Press(booster_member)
        await first.view.children[0].callback(again.event)
        assert again.said == ["The server does not answer. Try again, or use the website."] and not again.taken_off
    assert dm.edits == []


async def test_an_invitation_is_declined_when_the_question_is_answered(message, backend, fake_bot, cog, guest, ticket):  # noqa: F811
    backend.answers[f"/bot/assembly/decline/{GUEST}"] = (200, {"order_number": NUMBER, "status": "declined"})
    first = Press(guest, message, fake_bot)

    await InvitationButton("decline", GUEST, "333").callback(first.event)

    assert first.said == ["**Decline Invitation?** Another booster can take your place, and the leader of the team is told."]
    assert [one.label for one in first.view.children] == ["Decline Invitation"]
    assert not [path for _, path, _ in backend.asked if "/decline/" in path] and len(buttons(message)) == 2
    backend.places[1]["status"] = "declined"
    second = Press(guest, None, fake_bot)
    await first.view.children[0].callback(second.event)
    assert second.said == ["You have declined the invitation."] and second.taken_off
    assert message.view is None and message.embed.title == "Declined — Healer"


@pytest.mark.parametrize("notes, says", [
    ("Come back with more keys", "**Reject Application?** Customer is told in Discord, with your notes. This answer cannot be changed, but they can apply again."),
    ("", "**Reject Application?** Customer is told in Discord. This answer cannot be changed, but they can apply again."),
], ids=["with notes", "without"])
@pytest.mark.parametrize("entrance", ["from_discord", "an_advertiser_from_discord"])
async def test_an_application_is_rejected_when_the_question_is_answered(  # noqa: F811
    entrance, notes, says, request, fake_bot, fake_guild, customer_member, saved, staff_channel,  # noqa: F811
):
    await request.getfixturevalue(entrance)()
    (sent,), forms = staff_channel.sent, []
    boss = FakeMember(888, "Boss", role_ids=(40,))

    async def send_modal(form):
        forms.append(form)

    pressed = SimpleNamespace(user=boss, client=fake_bot, guild=fake_guild, message=sent, response=SimpleNamespace(send_modal=send_modal))
    await sent.view.children[1].callback(pressed)
    forms[0].admin_notes._value = notes
    written = Press(boss, sent, fake_bot)
    written.event.guild = fake_guild
    before = len(saved)
    await forms[0].on_submit(written.event)

    assert written.said == [says.replace("Customer", sent.embed.description.split("**")[1])]
    assert [one.label for one in written.view.children] == ["Reject Application"]
    assert len(saved) == before and not sent.deleted and customer_member.dms == []
    second = Press(boss, None, fake_bot)
    second.event.guild = fake_guild
    await written.view.children[0].callback(second.event)
    assert "**rejected**" in second.said[0] and sent.deleted and len(customer_member.dms) == 1


def test_a_question_says_what_happens_and_its_button_too():
    for question in looks.QUESTIONS.values():
        assert question.title == f"{question.yes}?" and question.message.endswith(".")
