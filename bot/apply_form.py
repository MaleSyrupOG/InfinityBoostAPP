"""The form to be a booster, an advertiser or both. It is the page of the web, in a message that only whoever uses the command sees: three
choices, the parts of the form, which open one by one, and one button that sends it.

The questions, their order and the words are the ones of frontend/src/utils/applications.ts: tests/test_apply_form.py compares them.
"""
import asyncio
import logging

import discord
from cogs.base import refused, server
from config import Config
from discord import ui
from roll_embed import local_time
from service_prices import REGIONS
from wording import counted

logger = logging.getLogger(__name__)

KINDS = ("booster", "advertiser")
NAMES = {"booster": "a booster", "advertiser": "an advertiser"}
OTHER = {"booster": "advertiser", "advertiser": "booster"}

# What somebody can say that they boost, with the names of the services (CATEGORY_DISPLAY on the web)
SPECIALTIES = {
    "mythic_plus": ("Mythic+", "M+ key boosting"),
    "raid": ("Raids", "Normal/Heroic/Mythic raids"),
    "pvp": ("PvP", "Arena, RBG, Honor"),
    "leveling": ("Leveling", "Character leveling"),
    "achievement": ("Achievements", "Achievement hunting"),
}

# What both need, once, and then the part of each one. By the names of the API
ASKS = {
    "about": ("character_name", "character_realm", "region", "experience_description", "hours_per_week"),
    "booster": ("specialties", "raiderio_url", "warcraftlogs_url"),
    "advertiser": ("languages", "previous_communities", "why_join"),
}
CAN_BE_EMPTY = ("raiderio_url", "warcraftlogs_url", "previous_communities")
CHOSEN = {"region", "specialties"}  # and not written
SHORTEST, LONGEST, LONGEST_COMMUNITIES = 20, 1000, 300
# How long a text is, from the shortest to the longest. The ones of one line do not say the shortest
SIZES = {
    "character_name": (None, 50), "character_realm": (None, 50), "experience_description": (SHORTEST, LONGEST), "hours_per_week": (None, 3),
    "raiderio_url": (None, 300), "warcraftlogs_url": (None, 300), "languages": (None, 200), "previous_communities": (None, LONGEST_COMMUNITIES),
    "why_join": (SHORTEST, LONGEST),
}
STEPS = {
    "booster": ("step_send", "booster_2", "booster_3", "step_gold"), "advertiser": ("step_send", "advertiser_2", "advertiser_3", "step_gold"),
}

WORDS = {
    "title": "Join Our Team",
    "intro": "Earn gold with us: boost, find customers, or do the two.",
    "question": "How do you want to earn?",

    "booster": "Booster",
    "booster_does": "You complete the orders of the customers.",
    "advertiser": "Advertiser",
    "advertiser_does": "You find customers in the game. You do not have to boost.",
    "both": "Both",
    "both_does": "One form for the two. Each one is answered on its own.",

    "earn": "What You Earn",
    "booster_earns": "{rate} of the price of every order that you complete. A team shares it.",
    "advertiser_earns": "{rate} of the gold paid for each order that you book, once it is completed.",
    "for_your_tier": "for your tier, and a smaller one pays you the same rate",
    "keeps_its_rate": "An order keeps the rate of the day that it was booked.",
    "some": "A part",

    "steps": "How It Works",
    "step_send": "Send your application. An admin answers it, and you read the answer in Discord.",
    "booster_2": "Roll for the orders that you want.",
    "booster_3": "Complete the order in the game, and say how it goes.",
    "advertiser_2": "Find customers in the game. They have to join our Discord server.",
    "advertiser_3": "Book their orders, on the website or with /book-order in Discord.",
    "step_gold": "An admin sends you the gold in the game, and you confirm it with its code.",

    "questions": "Questions",
    "hours_question": "Do I have to be online at set hours?",
    "hours_answer": "No. There are no hours and no minimum.",
    "booster_question": "Do I boost alone?",
    "booster_answer": "Some orders are for one booster. Others are for a team, with a leader who invites the rest.",
    "advertiser_question": "Which orders count?",
    "advertiser_answer": "For your commission, every order that you book. The ones that a customer makes do not count.",

    "about_part": "About You",
    "booster_part": "As a Booster",
    "advertiser_part": "As an Advertiser",
    "character_name": "Main Character",
    "character_realm": "Realm",
    "region": "Region",
    "experience_description": "Experience",
    "experience_description_hint": "Your keys, raids and ratings, and what you have boosted or sold before. 20 characters or more.",
    "hours_per_week": "Hours a Week",
    "hours_per_week_hint": "A number from 1 to 168.",
    "specialties": "Specialties",
    "specialties_hint": "All that you boost.",
    "raiderio_url": "Raider.io",
    "raiderio_url_hint": "The link of your character. It can be empty.",
    "warcraftlogs_url": "Warcraftlogs",
    "warcraftlogs_url_hint": "The link of your character. It can be empty.",
    "languages": "Languages",
    "languages_hint": "With commas: English, Spanish.",
    "previous_communities": "Communities",
    "previous_communities_hint": "The ones that you have worked with before. It can be empty.",
    "why_join": "Why You Want to Join",
    "why_join_hint": "20 characters or more.",

    "unread": "We couldn't load your applications.",
    "left": "Still to choose: {names}",
    "send": "Submit Application",
    "send_both": "Submit Both Applications",
    "failed": "Failed to submit application. Please try again.",

    "sent": "Application Submitted!",
    "sent_both": "Applications Submitted!",
    "next": "What happens next?",
    "next_1": "An admin answers your application.",
    "next_1_both": "An admin answers each application on its own.",
    "next_2": "You read the answer in a private message in Discord.",
    "next_3": "If it is a yes, you get the role, and the message says how to start.",

    "outside": "Join our Discord server first",
    "outside_text": "The staff answers you there, and your role is of the server.",
    "outside_link": "Join Discord Server",
    "outside_button": "I have joined it",
    "outside_still": "Discord does not have you in it yet. It can take a minute.",
    "waiting": "Your {kind} application waits for an answer",
    "waiting_text": "You sent it on {day}. An admin answers it, and you read the answer in a private message in Discord.",
    "refused": "Your last {kind} application was not approved",
    "refused_text": "It was answered on {day}. You can apply again now.",
    "has_role": "You are {a_kind} already",
    "has_role_text": "Your orders and your gold are in your dashboard.",
    "booster_dashboard": "Open Booster Dashboard",
    "advertiser_dashboard": "Open Advertiser Dashboard",
    "other": "You can still apply to be {a_kind}.",
    "other_button": "Apply as {a_kind}",
    "only": "So that application is not sent. Do you want to apply only as {a_kind}?",
    "only_button": "Apply only as {a_kind}",
}


def say(word: str, kind: str | None = None, **about: str) -> str:
    """One of them, with what it is about."""
    return WORDS[word].format(kind=kind, a_kind=NAMES.get(kind), **about)


def _numbered(*words: str) -> str:
    return "\n".join(f"{n}. {WORDS[word]}" for n, word in enumerate(words, 1))


async def _is_in_the_server(bot: discord.Client, user_id: int) -> bool:
    """Only if Discord says that they are not, nobody applies: the staff answers there. In an outage it is not known."""
    guild = server(bot)
    if guild is None or guild.get_member(user_id):
        return True
    try:
        await guild.fetch_member(user_id)
    except discord.NotFound:
        return False
    except Exception as e:  # a lost connection is not an error of Discord's own
        logger.warning("[Applications] Discord did not say if %s is in the server: %s", user_id, e)
    return True


class PartModal(ui.Modal):
    """A part of the form, with what they had written in it."""

    def __init__(self, page: "ApplyView", part: str) -> None:
        super().__init__(title=WORDS[f"{part}_part"])
        self.page, self.part = page, part
        for name in ASKS[part]:
            label = ui.Label(text=WORDS[name], description=WORDS.get(f"{name}_hint"), component=self._box(name, page.written.get(name)))
            setattr(self, name, label)
            self.add_item(label)

    @staticmethod
    def _box(name: str, written) -> ui.Select | ui.TextInput:
        if name == "region":  # nothing is chosen before: whoever does not look at it would be saved in the wrong one
            return ui.Select(placeholder="Choose one", options=[
                discord.SelectOption(label=region.upper(), value=region.upper(), default=region.upper() == written) for region in REGIONS
            ])
        if name == "specialties":
            return ui.Select(placeholder="Choose all that you boost", max_values=len(SPECIALTIES), options=[
                discord.SelectOption(label=label, value=value, description=about, default=value in (written or ()))
                for value, (label, about) in SPECIALTIES.items()
            ])
        shortest, longest = SIZES[name]
        return ui.TextInput(
            style=discord.TextStyle.paragraph if shortest else discord.TextStyle.short, required=name not in CAN_BE_EMPTY,
            min_length=shortest, max_length=longest, default=written or None,
        )

    async def on_submit(self, interaction: discord.Interaction) -> None:
        said = {}
        for name in ASKS[self.part]:
            box = getattr(self, name).component
            said[name] = (box.values if name == "specialties" else box.values[0] if box.values else None) if isinstance(box, ui.Select) else box.value.strip()
        hours = said.get("hours_per_week")
        is_wrong = hours is not None and not (hours.isascii() and hours.isdigit() and 1 <= int(hours) <= 168)
        if is_wrong:
            said["hours_per_week"] = None
        self.page.written |= said
        await self.page.show(interaction)
        if is_wrong:
            await interaction.followup.send(f"{WORDS['hours_per_week']}: {WORDS['hours_per_week_hint'].lower()}", ephemeral=True)


class ApplyView(ui.View):
    """The page of the form. `states` is how each application is (GET /bot/applications/of), and `earns` what each one earns now."""

    def __init__(self, bot: discord.Client, user: discord.abc.User, choice: str, *, states: dict, earns: dict[str, str], is_inside: bool) -> None:
        super().__init__(timeout=3600)  # since the last press. Each one lets the message change again, and the texts are long
        self.bot, self.user, self.choice, self.states, self.earns, self.is_inside = bot, user, choice, states, earns, is_inside
        self.written: dict = {}  # it stays when they change the choice
        self.is_sending = False
        self._draw()

    @property
    def kinds(self) -> tuple[str, ...]:
        return KINDS if self.choice == "both" else (self.choice,)

    def _can_be_sent(self, kind: str) -> bool:
        return self.states[kind]["state"] in ("open", "refused")

    @property
    def _blocked(self) -> list[str]:
        return [kind for kind in self.kinds if not self._can_be_sent(kind)]

    @property
    def _instead(self) -> str | None:
        """What they can ask for in place of what they have chosen."""
        return next(filter(self._can_be_sent, KINDS if self.choice == "both" else (OTHER[self.choice],)), None)

    def _is_written(self, part: str) -> bool:
        return all(self.written.get(name) for name in ASKS[part] if name not in CAN_BE_EMPTY)

    # ------------------------------------------------------------------------------------------- what is read

    def embed(self) -> discord.Embed:
        choices = "\n".join(f"**{WORDS[one]}**: {WORDS[f'{one}_does']}" for one in (*KINDS, "both"))
        embed = discord.Embed(title=WORDS["title"], description=f"{WORDS['intro']}\n\n{WORDS['question']}\n{choices}", color=discord.Color.gold())
        if not self.is_inside:
            embed.add_field(name=WORDS["outside"], value=f"{WORDS['outside_text']}\n[{WORDS['outside_link']}]({Config.DISCORD_INVITE_URL})", inline=False)
        elif self._blocked:
            self._say_why_not(embed)
        else:
            self._say_what_it_is(embed)
        return embed

    def _say_why_not(self, embed: discord.Embed) -> None:
        for kind in self._blocked:
            state = self.states[kind]
            if state["state"] == "has_role":
                title, text = "has_role", f"{WORDS['has_role_text']}\n[{WORDS[f'{kind}_dashboard']}]({Config.FRONTEND_URL}/{kind})"
            else:
                title, text = "waiting", say("waiting_text", day=local_time(state["applied_at"], "D"))
            if self._instead and kind == self._blocked[-1]:
                text += "\n\n" + say("only" if self.choice == "both" else "other", self._instead)
            embed.add_field(name=say(title, kind), value=text, inline=False)

    def _say_what_it_is(self, embed: discord.Embed) -> None:
        for kind in self.kinds:
            if self.states[kind]["state"] == "refused":
                at = self.states[kind]["answered_at"] or self.states[kind]["applied_at"]
                embed.add_field(name=say("refused", kind), value=say("refused_text", day=local_time(at, "D")), inline=False)

        def of_each(what: dict[str, str]) -> str:  # with the two, each one says whose it is
            return "\n\n".join(f"**{WORDS[kind]}**\n{what[kind]}" if len(self.kinds) > 1 else what[kind] for kind in self.kinds)
        embed.add_field(name=WORDS["earn"], value=of_each(self.earns), inline=False)
        embed.add_field(name=WORDS["steps"], value=of_each({kind: _numbered(*steps) for kind, steps in STEPS.items()}), inline=False)
        for part in ("about", *self.kinds):
            embed.add_field(name=WORDS[f"{part}_part"], value=self._summary(part), inline=False)
        missing = {part: {name for name in ASKS[part] if name not in CAN_BE_EMPTY and not self.written.get(name)} for part in ("about", *self.kinds)}
        left = []
        if to_choose := [WORDS[name] for part, names in missing.items() for name in ASKS[part] if name in names & CHOSEN]:
            left.append(say("left", names=", ".join(to_choose)))
        # On the web the browser says which text is missing. Here it is behind a button, which has the name of its part
        if to_write := [WORDS[f"{part}_part"] for part, names in missing.items() if names - CHOSEN]:
            left.append(f"Still to write: {', '.join(to_write)}")
        if left:
            embed.set_footer(text="\n".join(left))

    def _summary(self, part: str) -> str:
        """What they wrote in a part, in a line, or what it asks."""
        if not self._is_written(part):
            return ", ".join(WORDS[name] for name in ASKS[part])
        said = self.written
        line = {
            "about": lambda: f"{said['character_name']}-{said['character_realm']} · {said['region']} · {counted(int(said['hours_per_week']), 'hour')} a week",
            "booster": lambda: ", ".join(SPECIALTIES[one][0] for one in said["specialties"]), "advertiser": lambda: said["languages"],
        }[part]()
        return f"✅ {discord.utils.escape_markdown(line)}"[:1024]

    # ------------------------------------------------------------------------------------------- what is pressed

    def _draw(self) -> None:
        self.clear_items()

        def add(label: str, press, *, row: int, style=discord.ButtonStyle.secondary, disabled: bool = False) -> None:
            button = ui.Button(label=label, style=style, row=row, disabled=disabled)
            button.callback = press
            self.add_item(button)
        primary, secondary = discord.ButtonStyle.primary, discord.ButtonStyle.secondary
        for choice in (*KINDS, "both"):
            add(WORDS[choice], self._choose(choice), row=0, style=primary if choice == self.choice else secondary)
        if not self.is_inside:
            add(WORDS["outside_button"], self._look_again, row=1, style=primary)
        elif self._blocked:
            if self._instead:
                word = "only_button" if self.choice == "both" else "other_button"
                add(say(word, self._instead), self._choose(self._instead), row=1, style=primary)
        else:
            parts = ("about", *self.kinds)
            for part in parts:
                add(WORDS[f"{part}_part"], self._open(part), row=1)
            add(
                WORDS["send_both" if self.choice == "both" else "send"], self._send, row=2, style=discord.ButtonStyle.success,
                disabled=not all(map(self._is_written, parts)),
            )

    async def show(self, interaction: discord.Interaction) -> None:
        page = self
        if self.is_finished():  # its time went by while they wrote in a part, and nobody listens to its buttons
            page = ApplyView(self.bot, self.user, self.choice, states=self.states, earns=self.earns, is_inside=self.is_inside)
            page.written = self.written
        page._draw()
        await interaction.response.edit_message(embed=page.embed(), view=page)

    def _choose(self, choice: str):
        async def press(interaction: discord.Interaction) -> None:
            self.choice = choice
            await self.show(interaction)
        return press

    def _open(self, part: str):
        async def press(interaction: discord.Interaction) -> None:
            await interaction.response.send_modal(PartModal(self, part))
        return press

    async def _look_again(self, interaction: discord.Interaction) -> None:
        self.is_inside = await _is_in_the_server(self.bot, self.user.id)
        await self.show(interaction)
        if not self.is_inside:
            await interaction.followup.send(WORDS["outside_still"], ephemeral=True)

    async def _send(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer()
        if self.is_sending:  # two presses can come before the message changes
            return
        self.is_sending, kinds = True, self.kinds
        said = {name: self.written[name] for name in ASKS["about"]}
        parts = {kind: {name: self.written.get(name) or None for name in ASKS[kind]} if kind in kinds else None for kind in KINDS}
        if parts["advertiser"]:
            parts["advertiser"]["languages"] = [one.strip() for one in self.written["languages"].split(",") if one.strip()]
        sent = await self.bot.applications_api.send_applications({
            **said, "hours_per_week": int(said["hours_per_week"]), **parts, "discord_id": str(self.user.id), "discord_username": self.user.name,
        })
        if await refused(interaction, sent, WORDS["failed"]):
            self.is_sending = False
            # One of them can have been sent from the web meanwhile
            self.states = await self.bot.applications_api.applications_of(self.user.id) or self.states
            self._draw()
            await interaction.edit_original_response(embed=self.embed(), view=self)
            return
        self.stop()
        both = len(kinds) > 1
        embed = discord.Embed(title=WORDS["sent_both" if both else "sent"], color=discord.Color.green())
        embed.add_field(name=WORDS["next"], value=_numbered("next_1_both" if both else "next_1", "next_2", "next_3"), inline=False)
        await interaction.edit_original_response(embed=embed, view=None)
        for kind in kinds:
            await self._tell_staff(interaction, sent[kind], advertiser=kind == "advertiser")

    async def _tell_staff(self, interaction: discord.Interaction, application: dict, *, advertiser: bool) -> None:
        """It is saved by then: if this fails, the next round shows it."""
        cog, guild = self.bot.get_cog("ApplicationsCog"), server(self.bot)
        if not cog or not guild:
            return
        try:
            await cog.show(guild, application, advertiser=advertiser, face=interaction.user.display_avatar.url)
        except Exception as e:
            logger.error("[Applications] Could not show %s to the staff: %s", application["application_id"], e)


async def open_form(interaction: discord.Interaction, bot: discord.Client, choice: str) -> None:
    """What the two commands open, each one with its choice made."""
    await interaction.response.defer(ephemeral=True)  # Discord waits three seconds, and the API can take more
    states, share, tiers, is_inside = await asyncio.gather(
        bot.applications_api.applications_of(interaction.user.id), bot.shared_api.get_booster_rate(soon=True), bot.shared_api.get_advertiser_rates(),
        _is_in_the_server(bot, interaction.user.id),
    )
    if await refused(interaction, states, f"{WORDS['unread']} Please try again later."):
        return
    earns = {
        "booster": say("booster_earns", rate=share or WORDS["some"]),
        "advertiser": say("advertiser_earns", rate=WORDS["some"]) + (f"\n{tiers}. {WORDS['keeps_its_rate']}" if tiers else ""),
    }
    page = ApplyView(bot, interaction.user, choice, states=states, earns=earns, is_inside=is_inside)
    await interaction.followup.send(embed=page.embed(), view=page, ephemeral=True)
