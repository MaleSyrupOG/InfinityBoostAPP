"""What the customer of an order that its advertiser collects reads in Discord, in the words of the web (PaidToAdvertiser.tsx).

`collected_by` is what the API says of it: who the advertiser is, how much gold of the customer they have (`has`) and until when they
hand it over, since when an admin collects it (`until`), and if somebody can still say that it had been paid to them. None of this has
the commission: that is only for the advertiser (hand_over.py) and for the admins (gold.py).
"""
from datetime import datetime, timezone

import discord

from roll_embed import local_time
from validation import as_text

SAY_IT = "I Had Already Paid"
# For whoever reads a ticket or a status with others: without a name
IT_WAS_PAID = "it was paid, and it starts when an admin has the gold"


def named(name: str) -> str:
    """Somebody, in the middle of a sentence."""
    return as_text(discord.utils.escape_markdown(name))


def is_over(naive_iso: str) -> bool:
    return datetime.fromisoformat(naive_iso).replace(tzinfo=timezone.utc) < datetime.now(timezone.utc)


def collector(about: dict | None) -> dict | None:
    """The advertiser who collects an order now. None: an admin does. `about`: an order or its payment, as the API gives them."""
    who = (about or {}).get("collected_by")
    return who if who and not who["until"] else None


def who_has_it(about: dict | None) -> dict | None:
    """The same, if the gold of the customer is with them."""
    who = (about or {}).get("collected_by")
    return who if who and who["has"] else None


def paid_to(who: dict) -> str:
    """The order waits for the gold that they have already paid."""
    name, before = named(who["name"]), local_time(who["before"])
    if is_over(who["before"]):
        what = f"{name} had until {before} to hand your gold to an admin. Tell us with `/ticket`. Your order starts when an admin has it, and " \
               "you'll be notified."
    else:
        what = f"{name} hands your gold to an admin, and has until {before}. Your order starts then, and you'll be notified. If it has not " \
               "started by then, tell us with `/ticket`."
    return f"{what} You can also cancel it: an admin gives your gold back to you when {name} hands it over."


def comes_back(who: dict) -> str:
    """The order was cancelled, and they had paid it."""
    return (
        f"{named(who['name'])} has your {who['has']:,}g. They hand it to an admin, and an admin gives it back to you in the game, with a code to "
        "confirm that you have it. If it takes more than a day, tell us with `/ticket`."
    )


def add_already_paid(embed: discord.Embed, who: dict | None, *, is_cancelled: bool = False) -> bool:
    """They can have paid the advertiser without saying it, before an admin collected the order or before it was cancelled. Then the
    message needs the button that says it. Returns whether it does."""
    if not who or not who["can_say_paid"]:
        return False
    name = named(who["name"])
    embed.add_field(
        name="Had You Already Paid?", inline=False,
        value=f"Until {local_time(who['until'])} this order was paid to {name}. If you had paid them already, do not pay again: press **{SAY_IT}**."
        if who["until"] and not is_cancelled else f"Had you already paid {name}? Press **{SAY_IT}**.",
    )
    return True


def they_know(answer: dict) -> str | None:
    """After the customer said that they paid. None: they paid an admin. `answer`: shared_api.submit_payment."""
    who = answer.get("collected_by")
    if not who:
        return None
    name = named(who["name"])
    if answer.get("status") == "cancelled":
        return f"✅ {name} knows it. They hand your {who['has']:,}g to an admin, who gives it back to you."
    return f"✅ {name} knows it, and hands your gold to an admin now. Your order starts then."
