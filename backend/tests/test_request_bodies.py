"""A body in JSON says an id, a date or one of a list of values with a text. A strict model only takes the Python
object, so it refuses every request: "Save as Favorite" and the booster applications never worked."""

from __future__ import annotations

import enum
import typing
import uuid
from datetime import date

import pytest
from fastapi.routing import APIRoute
from pydantic import BaseModel

from app.main import app
from app.models.booster_application import BoosterApplication


def _types(annotation) -> typing.Iterator[type]:
    """The types inside an annotation: those of a list, a union or an optional field."""
    parts = typing.get_args(annotation)
    if parts:
        for part in parts:
            yield from _types(part)
    elif isinstance(annotation, type):
        yield annotation


def _models(annotation) -> typing.Iterator[type[BaseModel]]:
    for found in _types(annotation):
        if issubclass(found, BaseModel):
            yield found
            for field in found.model_fields.values():
                yield from _models(field.annotation)


def test_no_body_refuses_what_json_can_say():
    bodies = {
        model
        for route in app.routes if isinstance(route, APIRoute)
        for body in route.dependant.body_params
        for model in _models(body.field_info.annotation)
    }
    assert len(bodies) > 40  # it does look at them

    refused = sorted(
        f"{model.__name__}.{name}"
        for model in bodies if model.model_config.get("strict")
        for name, field in model.model_fields.items()
        if any(issubclass(found, (uuid.UUID, date, enum.Enum)) for found in _types(field.annotation))
    )
    assert refused == []


APPLICATION = {  # what JoinTeam.tsx and the form of Discord send
    "discord_id": "900000000000000321", "discord_username": "newbooster", "character_name": "Thrall",
    "character_realm": "Illidan", "region": "EU", "experience_description": "Ten years of keys and raids",
    "specialties": ["mythic_plus", "raid"], "hours_per_week": 10, "raiderio_url": "", "warcraftlogs_url": "",
    "payment_preference": "mail",
}


@pytest.mark.parametrize("path", ["/booster-applications", "/bot/booster-applications"])
async def test_somebody_can_apply_to_be_a_booster(path, client, bot_client, db_session):
    sent = await (bot_client if path.startswith("/bot") else client).post(path, json=APPLICATION)

    assert sent.status_code == 200, sent.text
    assert (sent.json()["payment_preference"], sent.json()["status"]) == ("mail", "pending")
    saved = await db_session.get(BoosterApplication, uuid.UUID(sent.json()["id"]))
    assert (saved.discord_id, saved.hours_per_week) == (APPLICATION["discord_id"], 10)


async def test_an_application_with_another_payment_is_refused(client):
    sent = await client.post("/booster-applications", json={**APPLICATION, "payment_preference": "bitcoin"})

    assert sent.status_code == 422
    assert sent.json()["detail"][0]["loc"] == ["body", "payment_preference"]
