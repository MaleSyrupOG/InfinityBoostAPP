"""/profile, /referral and /apply-referral: the tier, the figures and the rule of the reward come from the API."""
from types import SimpleNamespace

import aiohttp
import discord
import pytest

from cogs.orders import OrdersCog
from cogs.utilities import UtilitiesCog
from shared_api import SharedAPIClient
from tests.fakes import FakeMember, FakeReply, embed_fields

USER = "/bot/users/222"
RULE = "7.5% of the first order that they make themselves, for each of you, up to 30,000g"
HOW = "It counts the gold paid for that order."
LINK = "https://boost.test/?ref=ANASCODE"
OFF = "There is no reward for bringing a friend now. Whoever used a code before still gets what they were promised."
PROFILE = {
    "total_orders": 9, "completed_orders": 7, "orders_that_count": 7, "total_gold_spent": 90_000_000, "tier": "Moon", "color": "#C0C0C0", "discount": 4,
    "next_tier": "Gold", "orders_left": 8, "progress": 20.0, "what_counts": "Orders of 10,000g or more count",
}


@pytest.fixture
def use(fake_bot):
    """Run a command of a customer. Tells the messages that only they see."""
    async def run(command, answer, *args):
        said, fake_bot.asked = [], []

        def verb(name):
            def request(url, json=None, **kwargs):
                fake_bot.asked.append((name, url, json))
                if answer is None:
                    raise aiohttp.ClientConnectionError("no route")
                return FakeReply(*answer)
            return request

        async def defer(**kwargs):
            assert kwargs["ephemeral"]

        async def send(content=None, **kwargs):
            assert kwargs["ephemeral"]
            said.append(content or kwargs["embed"])

        session = SimpleNamespace(get=verb("get"), post=verb("post"))
        fake_bot.api_client = SimpleNamespace(session=session)
        fake_bot.shared_api = SharedAPIClient(fake_bot)
        await command.callback(OrdersCog(fake_bot), SimpleNamespace(
            user=SimpleNamespace(
                id=222, name="leo", display_name="Leo", avatar=SimpleNamespace(url="https://cdn.test/leo.png"),
                display_avatar=SimpleNamespace(url="https://cdn.test/a.png"),
            ), response=SimpleNamespace(defer=defer), followup=SimpleNamespace(send=send),
        ), *args)
        message, = said
        return message
    return run


WHO = {"discord_username": "leo", "discord_avatar": "https://cdn.test/leo.png"}


# ------------------------------------------------------------------------------------------------- /profile


async def test_the_profile_shows_the_tier_of_the_web(use, fake_bot):
    """It worked out one of its own from the gold: 90,000,000g was Diamond, with 15%."""
    shown = await use(OrdersCog.view_profile, (200, PROFILE))

    assert fake_bot.asked == [("get", f"{USER}/profile", None)]
    fields = embed_fields(shown)
    assert (fields["Loyalty Tier"], fields["Current Discount"]) == ("Moon", "4%")
    assert (fields["Total Orders"], fields["Completed"], fields["Gold of Completed Orders"]) == ("9", "7", "90,000,000g")
    assert fields["Next Tier"] == "8 more completed orders to the Gold tier. Orders of 10,000g or more count" and fields["Progress"] == "`██░░░░░░░░` 20%"
    assert shown.color == discord.Color.from_rgb(192, 192, 192)
    assert "Diamond" not in str(shown.to_dict()) and "15%" not in str(shown.to_dict())


@pytest.mark.parametrize("changes, following", [
    ({"orders_left": 1}, "1 more completed order to the Gold tier. Orders of 10,000g or more count"), ({"next_tier": None, "orders_left": None, "progress": 100.0}, None),
    ({"completed_orders": 12}, "8 more completed orders to the Gold tier. Orders of 10,000g or more count. You have 7 of them"),
    ({"orders_that_count": 0, "orders_left": 15}, "15 more completed orders to the Gold tier. Orders of 10,000g or more count. You have none of them"),
], ids=["the last order", "the highest", "with some that do not count", "and none that does"])
async def test_the_profile_says_what_is_left(changes, following, use):
    fields = embed_fields(await use(OrdersCog.view_profile, (200, {**PROFILE, **changes})))

    assert fields.get("Next Tier") == following and ("Progress" in fields) is (following is not None)


async def test_a_profile_that_cannot_be_read_says_so(use):
    assert await use(OrdersCog.view_profile, (500, {})) == "The server does not answer. Try again, or use the website."


# ------------------------------------------------------------------------------------------------ /referral


def _code(**changes) -> dict:
    return {
        "referral_code": "ANASCODE", "link": LINK, "reward": RULE, "how_it_works": HOW, "total_referrals": 2,
        "total_reward": 30_000, "referrals": [], "used": None, "can_use_code": True, **changes,
    }


async def test_the_code_is_shown_with_the_rule_of_the_api(use, fake_bot):
    shown = await use(OrdersCog.get_referral_code, (200, _code()))

    assert fake_bot.asked == [("post", f"{USER}/referral", WHO)]
    fields = embed_fields(shown)
    assert "ANASCODE" in fields["Your Code"] and RULE in fields["How It Works"] and HOW in fields["How It Works"]
    # The link is the easy way: whoever opens it has nothing to write.
    assert fields["Your Link"] == LINK and "with your link" in fields["How It Works"]
    assert "`/apply-referral ANASCODE`" in fields["How It Works"]
    # The API says which order counts: it can be another one than their first.
    assert f"3. The reward: **{RULE}**" in fields["How It Works"]
    assert fields["Your Friends"] == "2, and you got 30,000g for them"
    assert "50,000" not in str(shown.to_dict())
    # The words of the card of the web (frontend/src/components/customer/FriendRewardCard.tsx)
    assert fields["Do You Bring Many Players?"] == (
        "The [affiliate program](https://app.test/affiliate) is a separate one: you earn a commission on the orders that your customers make themselves, as balance for "
        "your own. Its code only works before their first order too."
    )


THEIRS = "10% of the first order that they make themselves, for each of you, up to 50,000g"
OLD = "10% of their first order for each of you, up to 50,000g, also if an advertiser books it"


async def test_what_was_promised_can_be_read_again(use):
    """Each code keeps the numbers of its day, and /apply-referral cannot be used again to read them."""
    friends = [{"username": f"friend_{n}", "promise": THEIRS, "claimed": n == 1, "reward": 900 if n == 1 else 0} for n in range(8)]
    promise = "2% of the first order that you make yourself, for each of you, up to 900g"
    mine = {"promise": promise, "claimed": False, "reward": 0}
    fields = embed_fields(await use(OrdersCog.get_referral_code, (200, _code(
        reward=None, link=None, how_it_works=OFF, total_referrals=8, total_reward=900, referrals=friends, used=mine,
    ))))

    assert fields["The Code You Used"] == f"Waiting for your order: {promise}"
    count, title, *waiting = fields["Your Friends"].split("\n")
    assert (count, title) == ("8, and you got 900g for them", "Waiting for their order:")
    assert waiting == [*(f"friend\\_{n}: {THEIRS}" for n in (0, 2, 3, 4, 5)), "and 2 more"]

    paid = await use(OrdersCog.get_referral_code, (200, _code(used={**mine, "claimed": True, "reward": 850}, referrals=friends[1:2])))
    assert embed_fields(paid)["The Code You Used"] == "It gave you 850g"
    assert embed_fields(paid)["Your Friends"] == "2, and you got 30,000g for them"


async def test_the_longest_names_fit(use):
    friends = [{"username": "_" * 32, "promise": OLD, "claimed": False, "reward": 0}] * 9
    shown = await use(OrdersCog.get_referral_code, (200, _code(referrals=friends)))

    assert len(embed_fields(shown)["Your Friends"]) <= 1024


async def test_while_it_is_off_it_promises_nothing(use):
    shown = await use(OrdersCog.get_referral_code, (200, _code(reward=None, link=None, how_it_works=OFF, total_referrals=0)))

    fields = embed_fields(shown)
    assert fields == {"How It Works": OFF}  # and no code, nor link: nobody can use them now


async def test_whoever_uses_a_code_reads_what_they_were_promised(use, fake_bot):
    mine = "7.5% of the first order that you make yourself, for each of you, up to 30,000g"
    shown = await use(OrdersCog.apply_referral_code, (200, {"success": True, "reward": mine, "how_it_works": HOW}), "anascode")

    assert fake_bot.asked == [("post", f"{USER}/referral/apply", {**WHO, "code": "anascode"})]
    assert embed_fields(shown) == {"Your Reward": f"{mine}\n{HOW}"}


@pytest.mark.parametrize("status, reason", [
    (400, "This code is not valid. Check it with whoever gave it to you"), (403, "Your account has been suspended"),
])
@pytest.mark.parametrize("command, args", [(OrdersCog.get_referral_code, ()), (OrdersCog.apply_referral_code, ("X",))])
async def test_a_refusal_is_read_as_it_comes(command, args, status, reason, use):
    assert await use(command, (status, {"detail": reason}), *args) == reason
    assert "try again" in (await use(command, None, *args)).lower()


# ------------------------------------------------------------------------------------ the message of welcome


@pytest.mark.parametrize("reward", [RULE, None])
async def test_the_welcome_reads_the_rule_too(reward, fake_bot, fake_guild, monkeypatch):
    monkeypatch.setattr(discord.ext.tasks.Loop, "start", lambda self, *args, **kwargs: None)
    config = {"friend_reward": reward, "advertiser_rates": []}
    fake_bot.api_client = SimpleNamespace(session=SimpleNamespace(get=lambda url, **kwargs: FakeReply(200, config)))
    fake_bot.shared_api = SharedAPIClient(fake_bot)
    fake_guild.icon, new = None, FakeMember(5, "New")
    new.guild = fake_guild

    await UtilitiesCog(fake_bot).on_member_join(new)

    text = embed_fields(new.dms[0]["embed"])["What You Get"]
    assert ("/referral" in text) is (reward is not None) and "50,000" not in text
    if reward:
        assert reward in text
