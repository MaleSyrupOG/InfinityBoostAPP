"""The owner of the website: the account with the Discord ID of OWNER_DISCORD_ID, and nobody else.

It is looked at every time and it is not saved, so it works in an empty database and another ID in the setting is another
owner. Only they give the admins their permissions and change Rates & Rewards, and no other admin can change their account. The ID
of an account is the one that Discord says when somebody signs in or uses a command, and no route changes it.
"""
import logging

from fastapi import HTTPException

from app.config import get_settings
from app.models.user import User
from app.validation import validate_discord_id

logger = logging.getLogger("app")

HOW_TO_NAME_ONE = (
    "so nobody can give permissions to the admins, nor change Rates & Rewards. Write OWNER_DISCORD_ID=<your Discord ID> in .env and run "
    "docker compose up -d (the copy of a client: discord.owner_id in its tenant.yaml, and whitelabel/cli.sh update). "
    "To read yours, turn on Developer Mode in Discord (User Settings > Advanced), right-click your name and choose Copy User ID"
)


def _owner_id() -> str | None:
    try:
        return validate_discord_id(get_settings().owner_discord_id)
    except ValueError:
        return None


def is_owner(discord_id: str | None) -> bool:
    return discord_id is not None and discord_id == _owner_id()


def has_owner() -> bool:
    """Without one the website goes on, and what only they do waits for whoever runs the server to name one."""
    return _owner_id() is not None


def with_admin(discord_id: str | None, roles: list[str] | None) -> list[str]:
    """The roles of somebody. The owner is an admin too, whatever the server says: a role that they lost there, or a wrong
    ADMIN_ROLE_ID, would leave them out of their own website."""
    roles = list(roles or [])
    return [*roles, "admin"] if is_owner(discord_id) and "admin" not in roles else roles


def refuse_to_touch(discord_id: str, by: User, what: str = "This is") -> None:
    """For what changes the account of somebody: their roles, a ban, their tiers or the character that is theirs. `what`: how the reason
    begins, if the account is not the one that the admin named."""
    if is_owner(discord_id) and not is_owner(by.discord_id):
        raise HTTPException(403, f"{what} the account of the owner of the website, and only they can change it")


def say_if_there_is_none() -> None:
    """When the backend starts. What is written there is not repeated: it can be something that was not meant for a log."""
    if not has_owner():
        what = "not a Discord ID" if get_settings().owner_discord_id.strip() else "not set"
        logger.warning("[OWNER] OWNER_DISCORD_ID is %s, %s", what, HOW_TO_NAME_ONE)
