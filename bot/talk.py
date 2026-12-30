"""How the buttons of a run answer whoever pressed one: only they read it."""
import discord

from validation import as_text

NO_ANSWER = "The server does not answer. Try again, or use the website."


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
