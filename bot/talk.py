"""What the bot says when it cannot do something, and how the buttons of a run answer whoever pressed one: only they read it."""
import discord

from validation import as_text

# After it, or before it, what was not saved where it matters. If it can be saved and only the answer was lost, the message says that and where to look (may_be_done)
NO_ANSWER = "The server does not answer. Try again, or use the website."
STARTING = "The bot is starting. Try again in a minute."


def may_be_done(what: str, where: str) -> str:
    """For what changes an order, when only its answer was lost: "The server does not answer, so your order may be cancelled already. ..."."""
    return f"The server does not answer, so {what} already. See {where} before you try again."


async def say(interaction: discord.Interaction, text: str | None = None, **what) -> None:
    await interaction.followup.send(**({"content": text} if text else {}), **what, ephemeral=True)


async def refused_by_the_api(interaction: discord.Interaction, answer: dict | None) -> bool:
    """The API did not do it: whoever pressed reads why."""
    if answer and "error" not in answer:
        return False
    await say(interaction, answer["error"] if answer else NO_ANSWER)
    return True


def name_of(page: dict) -> str:
    return as_text(page["run"]["name"])
