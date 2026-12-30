"""What a booster says that they boost: in Settings on the web, and with /booster specialties in Discord.

Their profile shows it, and the recommendation of a booster for an order counts it (services/booster_ranking.py). An admin corrects it
in Users (admin/users.py).
"""
from collections.abc import Callable

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.user import User
from app.routers.bot import verify_bot_key
from app.schemas.user import SpecialtiesUpdate
from app.services.auth import discord_account, get_booster_or_admin, refuse_unless_booster
from app.validation import DiscordId

router = APIRouter(prefix="/booster/specialties", tags=["Boosters"])
bot_router = APIRouter(
    prefix="/bot/boosters/{discord_id}/specialties", tags=["Bot Integration"], dependencies=[Depends(verify_bot_key)],
)


async def _who_uses_it(discord_id: DiscordId, db: AsyncSession = Depends(get_db)) -> User:
    who = await discord_account(db, discord_id)
    refuse_unless_booster(who)
    return who


def _add_route(to: APIRouter, asks: Callable) -> None:
    """The same route for the web and for Discord: only how each one says who asks is different."""

    @to.put("", response_model=SpecialtiesUpdate)
    async def say_specialties(data: SpecialtiesUpdate, who: User = Depends(asks), db: AsyncSession = Depends(get_db)):
        """All that they boost, and not one more. None of them: they do not say it."""
        who.specialties = data.specialties
        await db.commit()
        return {"specialties": who.specialties}


_add_route(router, get_booster_or_admin)
_add_route(bot_router, _who_uses_it)


@bot_router.get("")
async def get_specialties(who: User = Depends(_who_uses_it)) -> dict[str, list[str] | None]:
    """For the menu of the command. None: nobody has asked them yet. The web has it in the account (said_specialties)."""
    return {"specialties": who.said_specialties}
