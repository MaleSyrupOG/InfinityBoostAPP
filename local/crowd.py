"""The invented people that a new demo has besides the profiles that somebody can choose, so that a raid run can be full: seven customers and
sixteen boosters. With Local Customer and the four local boosters, they are the eight and the twenty of the example of the design.

The seed makes them (seed.py), demo.py lets a check sign in as any of them, and bot_check.py plays a whole run with all of them. It imports
nothing: the bot reads it too.
"""
from typing import NamedTuple


class Person(NamedTuple):
    discord_id: str
    name: str
    character: str
    realm: str
    character_class: str
    spec: str = ""  # a customer says only their class


CUSTOMERS = {f"customer{n}": Person(f"9000000000000001{n:02}", *who) for n, who in enumerate((
    ("Quique", "Ñandúcórreve", "Argent Dawn", "warrior"),
    ("Rosa", "Rosalía", "Draenor", "priest"),
    ("Samuel", "Tormentasáez", "Silvermoon", "shaman"),
    ("Teresa", "Tèrésia", "Twisting Nether", "mage"),
    ("Ulises", "Ülísses", "Draenor", "hunter"),
    ("Vera", "Verânica", "Argent Dawn", "druid"),
    ("Wanda", "Wándawild", "Kazzak", "warlock"),
), 2)}

# What the four local boosters play when they go in it
LOCAL_BOOSTERS = {
    "booster": Person("900000000000000002", "Local Booster", "Cruzada", "Draenor", "paladin", "protection"),
    "booster2": Person("900000000000000005", "Local Booster 2", "Osogarra", "Draenor", "druid", "guardian"),
    "booster3": Person("900000000000000006", "Local Booster 3", "Salvadora", "Silvermoon", "priest", "holy"),
    "booster4": Person("900000000000000007", "Local Booster 4", "Mareaclara", "Kazzak", "shaman", "restoration"),
}
BOOSTERS = {f"booster{n}": Person(f"9000000000000002{n:02}", *who) for n, who in enumerate((
    ("Adela", "Nieblaserena", "Argent Dawn", "monk", "mistweaver"),
    ("Boris", "Escamabronce", "Draenor", "evoker", "preservation"),
    ("Carmen", "Dagadoble", "Kazzak", "rogue", "outlaw"),
    ("Dimas", "Furiaroja", "Draenor", "warrior", "fury"),
    ("Elsa", "Hojahelada", "Silvermoon", "death_knight", "frost"),
    ("Fermin", "Ojovil", "Twisting Nether", "demon_hunter", "havoc"),
    ("Greta", "Justiciera", "Argent Dawn", "paladin", "retribution"),
    ("Hugo", "Rayoférreo", "Kazzak", "shaman", "enhancement"),
    ("Ines", "Áccéntúatíon", "Argent Dawn", "mage", "fire"),
    ("Jonas", "Escarcháda", "Draenor", "mage", "frost"),
    ("Kira", "Llamavíl", "Kazzak", "warlock", "destruction"),
    ("Lazaro", "Flechazo", "Silvermoon", "hunter", "marksmanship"),
    ("Marta", "Sombrávida", "Draenor", "priest", "shadow"),
    ("Nestor", "Plumalunar", "Twisting Nether", "druid", "balance"),
    ("Olga", "Alasdébrasa", "Argent Dawn", "evoker", "devastation"),
    ("Pablo", "Truenovivo", "Kazzak", "shaman", "elemental"),
), 5)}
# These have linked their character, so that the addon can mail them their gold. One of them is paid in another one. The four local boosters
# have none: it is linked in Discord or in the game, and a demo has neither, so they are paid by hand in Booster Payouts. bot_check.py links
# theirs and takes them away
PAID_IN = {"booster6": ("Bancodeboris", "Draenor")}

# RUN-1 of a new demo is half full, so that each profile has something to do in it: who is in, who waits for an answer with what they said, who
# has a seat and what they bought, and who says that they paid
IN_THE_EXAMPLE = ("booster5", "booster7", "booster8", "booster9", "booster12", "booster13", "booster15", "booster16", "booster17", "booster19", "booster20")
WAIT_IN_THE_EXAMPLE = {"booster6": "I can play Devastation too", "booster10": "", "booster14": "I come from another raid, ten minutes late at most"}
SEATS_OF_THE_EXAMPLE = {"customer2": ("VIP", "Trinket of the last boss"), "customer3": ("Shared loot", None), "customer4": ("Shared loot", None)}
PAID_IN_THE_EXAMPLE = {"customer5": ("Shared loot", None)}

# Local Booster, who leads it, plays Horde, and so do all but these. So the run has somebody whom its leader may not be able to invite: one who
# goes, one who waits and one with a seat
ALLIANCE = ("booster9", "booster10", "customer3", "customer7")


def faction_of(key: str) -> str:
    return "alliance" if key in ALLIANCE else "horde"
