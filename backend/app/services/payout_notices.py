"""What whoever gets a payout hears once its gold was sent, a booster and an advertiser in one way."""
import logging
from datetime import datetime

from fastapi import BackgroundTasks
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.advertiser_payment import AdvertiserPayment
from app.models.booster_payment import BoosterPayment
from app.models.notification import NotificationType
from app.models.user import User
from app.services.booster_payouts import away_from, characters_of, names_of, payout_order_ids, regions_of, what_it_pays
from app.services.bot_webhook import tell_bot
from app.services.notification_service import in_the_bell

logger = logging.getLogger(__name__)

NEW_CODE = " Its code had run out, so it has a new one, and no other works. A mail can take an hour to arrive."


def for_the_tickets(numbers: list[str]) -> dict:
    """What the bot hears of the orders of a payout. While the app is updated, the one of the version before goes on for a moment: `team_orders` tells
    it which tickets only get the button, and it is all of them. The next version can leave it out."""
    return {"order_numbers": numbers, "team_orders": numbers}


async def who_has_the_gold(
    db: AsyncSession, payment: BoosterPayment | AdvertiserPayment, who: User, went_out: datetime | None = None,
) -> str | None:
    """The character that got this payout, if it is known. Not one that they chose after its gold went out, nor one in another region than its
    orders, where no gold gets: an admin gave it to another one. `went_out`: when, if it was not when it was marked as sent."""
    character = (await characters_of(db, [who])).get(who.discord_id)
    if not character or not character.gets_gold or character.updated_at > (went_out or payment.sent_at):
        return None
    ids = payout_order_ids(payment)
    return None if away_from(character, ids, await regions_of(db, ids)) else f"{character.payout_name}-{character.payout_realm}"


async def tell_payout_sent(
    db: AsyncSession, payment: BoosterPayment | AdvertiserPayment, who: User, tasks: BackgroundTasks, *, webhook: str, page: tuple[str, str],
    has_new_code: bool = False, went_out: datetime | None = None, instead: str = "", in_a_ticket: str = "", **more,
) -> None:
    """After the commit: the gold was sent, or its receipt has another code. They hear how much, to which character and how they confirm it.

    The code says that the gold arrived, so in Discord it is only in their private messages, and behind the button that the ticket of an order has for
    them alone. The bell says where it is, also in which ticket (`in_a_ticket`). `webhook`: what the bot hears. `page`: where they confirm it, and its
    name. `went_out`: see who_has_the_gold. `instead`: of which payouts that they knew of. `more` is only for the bot.

    It is saved already, so what cannot be read is left out, and they get their code.
    """
    title, amount, code, (url, name) = "New Payout Code" if has_new_code else "Payout Sent", payment.amount, payment.payment_code, page
    to, numbers = None, []
    try:
        async with db.begin_nested():  # what fails in it does not stop the notice of the bell
            to = await who_has_the_gold(db, payment, who, went_out)
            numbers = what_it_pays(sorted((await names_of(db, payout_order_ids(payment))).values()))
    except Exception:
        logger.warning("Could not read what a payout pays, or to which character", exc_info=True)
    how = f"{instead}.{NEW_CODE if has_new_code else ''}"
    tasks.add_task(tell_bot, webhook, {
        "title": title, "says": f"The gold of your payout has been sent{how}", "amount": amount, "payment_code": code, "character": to,
        **for_the_tickets(numbers), **more,
    })
    await in_the_bell(
        db, who, NotificationType.PAYMENT_RECEIVED, title,
        f"Your payout of {amount:,}g was sent{f' to {to}' if to else ''}{how} Once you have the gold, confirm it in {name} with the code. It is in "
        f"your private messages in Discord{in_a_ticket}.", url=url,
    )
