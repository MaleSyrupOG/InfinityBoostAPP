"""The code that somebody pastes in the addon, in a message of Discord."""
from io import BytesIO

import discord

FIELD = 1024  # what Discord takes in a field. With more, it refuses the whole message
WHICH = "Order number(s) or raid run, comma-separated (e.g., WOW-0001,WOW-0002 or RUN-12)"  # what each export asks for


def add_import_text(embed: discord.Embed, encoded: str, filename: str) -> dict:
    """The code to import, in the message or in a file if a field does not take it. Returns what to send with it."""
    text = f"```\n{encoded}\n```"
    fits = len(text) <= FIELD
    embed.add_field(name="Code", value=text if fits else "It is too long for a message: it is in the file.", inline=False)
    return {} if fits else {"file": discord.File(BytesIO(encoded.encode()), filename=filename)}


def add_code(embed: discord.Embed, command: str, encoded: str, filename: str, region: str | None = None) -> dict:
    """The same, with what is done with it. `region`: the one where its names are, which the addon does not know."""
    where = f"in the game, in {region.upper()}" if region else "in the game"
    embed.add_field(name="What to Do", value=f"1. Copy this code.\n2. Type `{command}` {where}.\n3. Paste it there and press Import.", inline=False)
    return add_import_text(embed, encoded, filename)
