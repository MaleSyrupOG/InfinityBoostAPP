"""Applying to be a booster, an advertiser or both: one form, on the web and in Discord. The staff answers each one in its own routes."""
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.middleware import rate_limit_submissions, verify_bot_key
from app.models.user import User
from app.schemas.application import ApplicationForm, ApplicationStates, DiscordApplicationForm, SentApplications
from app.services import applications
from app.services.auth import TO_APPLY, get_current_user, refuse_outside_the_server

router = APIRouter(tags=["Applications"])


@router.post("/applications", response_model=SentApplications)
async def send_application(
    data: ApplicationForm,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    _rl=Depends(rate_limit_submissions),
):
    """Apply. It is of the account that sends it, whatever else it says: a yes gives a role."""
    await db.commit()  # it only read: Discord can take seconds, and needs no connection
    await refuse_outside_the_server(user.discord_id, TO_APPLY)
    sent = await applications.apply(db, user.discord_id, user.discord_username, data)
    await applications.tell_the_staff(sent)
    return sent


@router.get("/applications/mine", response_model=ApplicationStates)
async def my_applications(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """How each one is, for whoever asks: which ones they can send."""
    return await applications.states_of(db, user.discord_id)


@router.post("/bot/applications", dependencies=[Depends(verify_bot_key)])
async def send_discord_application(data: DiscordApplicationForm, db: AsyncSession = Depends(get_db)):
    """The same from Discord. The bot shows the staff what this answers."""
    sent = await applications.apply(db, data.discord_id, data.discord_username, data)
    return {kind: applications.for_discord(kind, one) for kind, one in sent.items()}


@router.get("/bot/applications/of/{discord_id}", response_model=ApplicationStates, dependencies=[Depends(verify_bot_key)])
async def applications_of(discord_id: str, db: AsyncSession = Depends(get_db)):
    """How the ones of somebody are, for whoever applies in Discord."""
    return await applications.states_of(db, discord_id)
