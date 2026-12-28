"""An application to be a booster or an advertiser is answered once: on the web or with the buttons of Discord."""

from __future__ import annotations

import asyncio
import uuid

import pytest
from fastapi import HTTPException
from sqlalchemy import delete, select

from app.models.advertiser_application import AdvertiserApplication
from app.models.booster_application import BoosterApplication
from app.routers import advertiser_applications, booster_applications

pytestmark = pytest.mark.asyncio(loop_scope="session")

WHO = {
    "discord_id": "900000000000100077", "discord_username": "Applicant", "character_name": "Thrall",
    "character_realm": "Illidan", "region": "EU", "status": "pending",
}


@pytest.fixture(params=["booster", "advertiser"])
async def application(request, session_factory):
    """Saved for every connection, so it is deleted after. With the routes that answer it."""
    if request.param == "booster":
        routes, review = booster_applications, booster_applications.BoosterApplicationReview
        saved = BoosterApplication(id=uuid.uuid4(), **{
            **WHO, "status": booster_applications.BoosterApplicationStatus.PENDING,
        }, experience_description="Ten years of keys and raids", specialties=["raid"], hours_per_week=10)
    else:
        routes, review = advertiser_applications, advertiser_applications.AdvertiserApplicationReview
        saved = AdvertiserApplication(
            id=uuid.uuid4(), **WHO, experience_level="some", languages=["English"], availability="10-20",
            why_join="I know a lot of people who buy",
        )
    model, app_id = type(saved), saved.id
    async with session_factory() as session:
        session.add(saved)
        await session.commit()
    try:
        yield model, app_id, routes, review
    finally:
        async with session_factory() as session:
            await session.execute(delete(model).where(model.id == app_id))
            await session.commit()


@pytest.mark.parametrize("where", ["web", "Discord"])
async def test_a_second_answer_waits_for_the_first_one_and_is_refused(where, application, session_factory, admin_user):
    """Two admins at once, one in each place: both were saved, and the applicant heard yes and no."""
    model, app_id, routes, review = application
    approved = (advertiser_applications.AdvertiserApplicationStatus if model is AdvertiserApplication
                else booster_applications.BoosterApplicationStatus).APPROVED
    async with session_factory() as first, session_factory() as second:
        held = await first.scalar(select(model).where(model.id == app_id).with_for_update())
        held.status = approved
        await first.flush()

        no = review(approved=False)
        answer = asyncio.create_task(
            routes.review_application(app_id, no, admin_user, second) if where == "web"
            else routes.review_bot_application(app_id, no, admin_user.discord_id, second, True)
        )
        done, _ = await asyncio.wait({answer}, timeout=1)
        assert not done
        await first.commit()

        with pytest.raises(HTTPException) as refused:
            await asyncio.wait_for(answer, timeout=10)
        assert refused.value.detail == "Application has already been reviewed"
        await second.rollback()
        assert await first.scalar(select(model.status).where(model.id == app_id)) == approved
