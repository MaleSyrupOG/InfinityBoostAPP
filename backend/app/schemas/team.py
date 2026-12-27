"""The team of a service or an order: how many boosters it needs and, if somebody fixed them, which roles.

One rule for both, and for services that come from a file: a team that nobody can fill never starts.
"""
from typing import Annotated

from pydantic import BaseModel, Field, model_validator

from app.models.service import MAX_BOOSTERS
from app.schemas.user import GameRole

# Strict: "2", 2.0 and true are not a number of boosters.
TeamSize = Annotated[int, Field(strict=True, ge=1, le=MAX_BOOSTERS)]
TeamRoles = dict[GameRole, TeamSize]


def check_roles(boosters: int, roles: dict[str, int] | None) -> None:
    """Raise ValueError unless the roles fill every place of a team. Without roles, any combination is valid."""
    if roles is None:
        return
    if boosters == 1:
        raise ValueError("One booster can play any role: only a team can ask for roles")
    if sum(roles.values()) != boosters:
        raise ValueError(
            f"The roles add up to {sum(roles.values())} and the team has {boosters} boosters, the leader included"
        )


class OrderTeam(BaseModel):
    """The team that an administrator gives to an order."""
    required_boosters: TeamSize
    role_template_override: TeamRoles | None = None

    @model_validator(mode='after')
    def validate_roles(self):
        check_roles(self.required_boosters, self.role_template_override)
        return self
