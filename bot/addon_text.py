"""The text that somebody pastes in the addon, in a message of Discord."""
from io import BytesIO

import discord

FIELD = 1024  # what Discord takes in a field. With more, it refuses the whole message
WHICH = "Order number(s) or raid run, comma-separated (e.g., WOW-0001,WOW-0002 or RUN-12)"  # what each export asks for


def add_import_text(embed: discord.Embed, name: str, encoded: str, filename: str) -> dict:
    """The text to import, in the message or in a file if a field does not take it. Returns what to send with it."""
    text = f"```\n{encoded}\n```"
    fits = len(text) <= FIELD
    embed.add_field(
        name=name, value=text if fits else "String too long for message — see attached file.", inline=False,
    )
    return {} if fits else {"file": discord.File(BytesIO(encoded.encode()), filename=filename)}
