"""An application to be a booster, an advertiser or both: how each one is, and sending them, for the web and for Discord.

Each one is a row of its own, which the staff answers on its own (routers/booster_applications.py and advertiser_applications.py). Here they
are sent: the two of one form are saved together, or none is.
"""
import asyncio
from functools import partial

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.advertiser_application import AdvertiserApplication, AdvertiserApplicationStatus
from app.models.booster_application import BoosterApplication, BoosterApplicationStatus
from app.models.user import User
from app.owner import refuse_to_touch
from app.schemas.advertiser_application import AdvertiserApplicationResponse
from app.schemas.application import AdvertiserPart, ApplicationForm, BoosterPart
from app.schemas.booster_application import BoosterApplicationResponse, OtherApplication
from app.services.auth import ACCOUNT_IS_SUSPENDED, has_role
from app.services.bot_webhook import tell_bot

Application = BoosterApplication | AdvertiserApplication

MODELS = {"booster": BoosterApplication, "advertiser": AdvertiserApplication}
STATUSES = {"booster": BoosterApplicationStatus, "advertiser": AdvertiserApplicationStatus}
RESPONSES = {"booster": BoosterApplicationResponse, "advertiser": AdvertiserApplicationResponse}
NAMES = {"booster": "a booster", "advertiser": "an advertiser"}
OTHER = {"booster": "advertiser", "advertiser": "booster"}
PARTS = {"booster": BoosterPart, "advertiser": AdvertiserPart}  # what only one of them asks. Each one is a field of the form
BOTH_ASK = ApplicationForm.model_fields.keys() - PARTS.keys()


async def account_of(db: AsyncSession, discord_id: str) -> User | None:
    """The account of whoever applies, if they have one. Nobody else sends or answers one of theirs until this is saved: the two of one form reach
    the staff together, and each answer writes all the roles."""
    # Not the row: in Discord they can apply without an account
    await db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(f"the applications of {discord_id}", 0))))
    # The session can hold it from before the wait
    return await db.scalar(select(User).where(User.discord_id == discord_id).execution_options(populate_existing=True))


async def who_is_approved(db: AsyncSession, discord_id: str, admin: User) -> User | None:
    """The account that gets the role, before anything of the answer is written. Whoever was suspended after they applied gets none: their
    application waits, or is rejected."""
    refuse_to_touch(discord_id, admin)
    user = await account_of(db, discord_id)
    if user and user.is_banned:
        raise HTTPException(status_code=409, detail=f"{ACCOUNT_IS_SUSPENDED}, so they cannot be approved. You can reject the application.")
    return user


async def states_of(db: AsyncSession, discord_id: str) -> dict[str, dict]:
    """How each application of somebody is, as they read it before they send one (schemas/application.py)."""
    user = await db.scalar(select(User).where(User.discord_id == discord_id))
    said = {}
    for kind, model in MODELS.items():
        status, waits = STATUSES[kind], [STATUSES[kind].PENDING, STATUSES[kind].REVIEWING]
        last = await db.scalar(
            select(model).where(model.discord_id == discord_id).order_by(model.status.in_(waits).desc(), model.created_at.desc()).limit(1)
        )
        if user and has_role(user, kind):  # somebody can have given it to them while it waited
            said[kind] = {"state": "has_role"}
        elif last and last.status in waits:
            said[kind] = {"state": "waiting", "applied_at": last.created_at}
        elif last and last.status == status.REJECTED:
            said[kind] = {"state": "refused", "applied_at": last.created_at, "answered_at": last.reviewed_at}
        else:  # also if it was approved, and they lost the role
            said[kind] = {"state": "open"}
    return said


def _why_not(states: dict[str, dict], asked: list[str]) -> str | None:
    """Why these cannot be sent, if one of them cannot."""
    reasons = {
        "waiting": "Your {kind} application waits for an answer already", "has_role": "You are {name} already",
    }
    refused = {
        kind: reasons[states[kind]["state"]].format(kind=kind, name=NAMES[kind]) for kind in asked if states[kind]["state"] in reasons
    }
    if not refused:
        return None
    if len(refused) == len(asked):
        return ". ".join(refused.values())
    (kind, reason), = refused.items()
    return f"{reason}. Nothing was sent: you can still apply only as {NAMES[OTHER[kind]]}"


async def apply(db: AsyncSession, discord_id: str, discord_username: str, form: ApplicationForm) -> dict[str, Application]:
    """Save the ones that the form asks for: all of them, or none."""
    # The web and Discord can send one at the same moment: the second one waits here, and finds the first
    user = await account_of(db, discord_id)
    if user and user.is_banned:  # no session stops them in Discord
        raise HTTPException(status_code=403, detail="Your account has been suspended")
    asked = [kind for kind in MODELS if getattr(form, kind)]
    if why_not := _why_not(await states_of(db, discord_id), asked):
        raise HTTPException(status_code=400, detail=why_not)

    both_ask = form.model_dump(include=BOTH_ASK)
    sent = {
        kind: MODELS[kind](discord_id=discord_id, discord_username=discord_username, **both_ask, **getattr(form, kind).model_dump())
        for kind in asked
    }
    db.add_all(sent.values())
    await db.commit()
    for one in sent.values():
        await db.refresh(one)
    return sent


def for_discord(kind: str, application: Application) -> dict:
    """What the staff reads there: all that was sent, and when."""
    said = {"discord_id", "discord_username", "created_at", *BOTH_ASK, *PARTS[kind].model_fields}
    return {"application_id": str(application.id), **RESPONSES[kind].model_validate(application).model_dump(mode="json", include=said)}


async def tell_the_staff(sent: dict[str, Application]) -> None:
    """If Discord is out, the bot finds each one later: it has no message."""
    tell = {"booster": partial(tell_bot, "new-application"), "advertiser": partial(tell_bot, "new-advertiser-application")}
    await asyncio.gather(*(tell[kind](for_discord(kind, one)) for kind, one in sent.items()))


async def for_the_staff(db: AsyncSession, kind: str, applications: list[Application]) -> list:
    """Each one with who answered it, and with the last one of the other kind of the same person, if they asked for both."""
    model = MODELS[OTHER[kind]]
    found = await db.execute(
        select(model.discord_id, model.id, model.status)
        .where(model.discord_id.in_({one.discord_id for one in applications})).order_by(model.created_at)
    )
    last = {discord_id: OtherApplication(id=app_id, status=status) for discord_id, app_id, status in found}
    answered = await db.execute(select(User.id, User.discord_username).where(User.id.in_({one.reviewed_by for one in applications if one.reviewed_by})))
    names = dict(answered.tuples().all())
    return [
        RESPONSES[kind].model_validate(one).model_copy(update={"other": last.get(one.discord_id), "reviewed_by_name": names.get(one.reviewed_by)})
        for one in applications
    ]
