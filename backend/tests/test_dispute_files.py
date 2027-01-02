"""The files of a dispute: how many it takes, how many can go at once, and what is written about each one."""

from __future__ import annotations

import asyncio
import uuid
from pathlib import Path

import pytest
from sqlalchemy import delete, func, select
from starlette.datastructures import UploadFile

from app.models.customer_experience import OrderScreenshot
from app.models.operations import Dispute, DisputeCategory, DisputeEvidence, DisputeStatus
from app.models.order import Order
from app.services import operations_service
from app.services.operations_service import MAX_EVIDENCE
from app.services.screenshots import MAX_SCREENSHOTS
from tests.conftest import make_token
from tests.test_disputes import VALID_PNG, _create_order_in_db
from tests.test_team_recovery import apart  # noqa: F401  a fixture

pytestmark = pytest.mark.asyncio(loop_scope="session")

SAVED_IN = Path("/app/uploads/disputes")
PICTURE = {"file": ("a.png", VALID_PNG, "image/png")}


def _with_files(order: Order, how_many: int, by: uuid.UUID) -> Dispute:
    return Dispute(
        order_id=order.id, customer_id=order.customer_id, category=DisputeCategory.OTHER, status=DisputeStatus.OPEN, subject="Many", description="Files",
        evidence=[DisputeEvidence(uploaded_by=by, file_url=f"/uploads/disputes/{number}.png", file_type="image") for number in range(how_many)],
    )


async def test_a_dispute_takes_twenty_files(customer_client, db_session, customer_user, test_service):
    """The one that is too many is not saved, not even in the folder. In another dispute there is room."""
    order, another = [await _create_order_in_db(db_session, customer_user.id, test_service.id) for _ in range(2)]
    dispute, empty = _with_files(order, MAX_EVIDENCE - 1, customer_user.id), _with_files(another, 0, customer_user.id)
    db_session.add_all([dispute, empty])
    await db_session.commit()
    path = f"/operations/disputes/{dispute.id}/evidence"

    assert (await customer_client.post(path, files=PICTURE)).status_code == 200
    before = set(SAVED_IN.iterdir())
    refused = await customer_client.post(path, files=PICTURE)

    assert MAX_EVIDENCE == 20
    assert (refused.status_code, refused.json()["detail"]) == (400, "Maximum 20 files per dispute")
    assert set(SAVED_IN.iterdir()) == before
    assert await db_session.scalar(select(func.count()).where(DisputeEvidence.dispute_id == dispute.id)) == 20
    assert (await customer_client.post(f"/operations/disputes/{empty.id}/evidence", files=PICTURE)).status_code == 200


async def test_with_no_room_the_file_is_not_even_read(customer_client, booster_client, bot_client, db_session, customer_user, booster_user, test_service, monkeypatch):
    """Reading a picture is work for the only process of the API, so what can be said before it is said before. The same with the ones of an order."""
    order = await _create_order_in_db(db_session, customer_user.id, test_service.id, booster_id=booster_user.id)
    dispute = _with_files(order, MAX_EVIDENCE, customer_user.id)
    db_session.add_all([dispute, *(
        OrderScreenshot(order_id=order.id, booster_id=booster_user.id, image_url=f"/uploads/screenshots/{number}.png") for number in range(MAX_SCREENSHOTS)
    )])
    await db_session.commit()
    read = []

    async def reads(self, size=-1):
        read.append(self.filename)
        return b""
    monkeypatch.setattr(UploadFile, "read", reads)

    refused = [
        await customer_client.post(f"/operations/disputes/{dispute.id}/evidence", files=PICTURE),
        await booster_client.post(f"/orders/{order.id}/screenshots", files=PICTURE),
        await bot_client.post(f"/bot/orders/{order.order_number}/progress/picture", files=PICTURE, data={
            "booster_discord_id": booster_user.discord_id, "message": "Half way",
        }),
    ]

    assert [(one.status_code, one.json()["detail"]) for one in refused] == [
        (400, "Maximum 20 files per dispute"), *[(400, "Maximum 20 screenshots per order")] * 2,
    ]
    assert read == []


async def test_the_files_of_a_minute_are_more_than_the_ones_of_a_dispute(customer_client):
    """All that somebody has can go at once, and the one that is too many still gets to who says so."""
    path = f"/operations/disputes/{uuid.uuid4()}/evidence"

    answers = [(await customer_client.post(path, files=PICTURE)).status_code for _ in range(32)]

    assert answers == [404] * 30 + [429] * 2


async def test_what_is_written_about_a_file_is_in_the_dispute(customer_client, db_session, customer_user, test_service):
    """As the form of the web sends it, next to the file."""
    dispute = _with_files(await _create_order_in_db(db_session, customer_user.id, test_service.id), 0, customer_user.id)
    db_session.add(dispute)
    await db_session.commit()
    path = f"/operations/disputes/{dispute.id}"

    for said in ({"description": "The last boss, at 2%"}, None):
        assert (await customer_client.post(f"{path}/evidence", files=PICTURE, data=said)).status_code == 200
    refused = await customer_client.post(f"{path}/evidence", files=PICTURE, data={"description": "a" * 501})

    db_session.expire(dispute)
    assert [one["description"] for one in (await customer_client.get(path)).json()["evidence"]] == ["The last boss, at 2%", None]
    assert refused.status_code == 422


async def test_two_files_at_once_are_not_both_the_last_one(apart, session_factory, monkeypatch):  # noqa: F811
    order_id, (lead, mate), web = apart
    count = operations_service.count_evidence

    async def slowly(*args):
        """Time enough for the other one to count too, if nothing stops it."""
        counted = await count(*args)
        await asyncio.sleep(0.3)
        return counted
    monkeypatch.setattr(operations_service, "count_evidence", slowly)
    async with session_factory() as session:
        dispute = _with_files(await session.get(Order, order_id), MAX_EVIDENCE - 1, lead.id)
        session.add(dispute)
        await session.commit()
    try:
        answers = await asyncio.gather(*(web.post(
            f"/operations/disputes/{dispute.id}/evidence", files=PICTURE, headers={"Authorization": f"Bearer {make_token(user.discord_id)}"},
        ) for user in (lead, mate)))

        assert sorted(answer.status_code for answer in answers) == [200, 400], [answer.text for answer in answers]
        async with session_factory() as session:
            assert await session.scalar(select(func.count()).where(DisputeEvidence.dispute_id == dispute.id)) == MAX_EVIDENCE
    finally:
        async with session_factory() as session:
            await session.execute(delete(DisputeEvidence).where(DisputeEvidence.dispute_id == dispute.id))
            await session.execute(delete(Dispute).where(Dispute.id == dispute.id))
            await session.commit()
