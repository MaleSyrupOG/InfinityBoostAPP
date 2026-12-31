"""The one table of the bot: how each status, each stage and each notice is called, its colour and its icon.

The names, the colours and the icons are the ones of the web, frontend/src/utils/status.ts and boostSteps.ts:
tests/test_looks.py compares both sides. A message that shows a status takes it from here.
"""
from typing import NamedTuple

import discord


class Look(NamedTuple):
    name: str
    icon: str
    color: discord.Color


ORDER = {
    "pending": Look("Pending", "⏳", discord.Color.yellow()),
    "confirmed": Look("Confirmed", "✅", discord.Color.blue()),
    "rolling": Look("Rolling", "🎲", discord.Color.purple()),
    "in_progress": Look("In Progress", "🎮", discord.Color.orange()),
    "completed": Look("Completed", "🏆", discord.Color.green()),
    "cancelled": Look("Cancelled", "❌", discord.Color.red()),
}

# The staff reads the names above, and a customer what the status means for them
FOR_CUSTOMERS = {
    "pending": "Pending Payment", "nothing_to_pay": "Pending", "confirmed": "Payment Confirmed", "rolling": "Finding Booster",
    "reserved": "Seat Reserved",  # a seat in the run of a raid, once it is paid
}

# How far a team is. An order that takes nobody has its own status instead
TEAM = {
    "assembling": Look("Assembling", "👥", discord.Color.yellow()),
    "ready": Look("Ready", "👥", discord.Color.blue()),
    "in_progress": ORDER["in_progress"],
    "completed": ORDER["completed"],
}

# How the run of a raid is
RUN = {
    "scheduled": Look("Scheduled", "📅", discord.Color.blue()),
    "in_progress": ORDER["in_progress"],
    "reported": Look("Being Reviewed", "📝", discord.Color.purple()),
    "completed": ORDER["completed"],
    "cancelled": ORDER["cancelled"],
}
# What the button of a seat says: only "open" sells one
RUN_SALES = {"open": "Buy a seat", "closed": "Sales closed", "full": "Full"}
# What everybody reads of a run where most boosters wear one armour. What drops is not said: it does not depend on who goes
RUN_LOOT = "All the {armor} that drops is for the customers"
# A run that takes only one faction says it. One of both says nothing
RUN_FACTION = {"alliance": "Only Alliance", "horde": "Only Horde"}

# How a booster is in a run
SIGNUP = {
    "applied": "Waiting", "accepted": "In the Run", "declined": "Not Chosen", "withdrawn": "Withdrew", "absent": "Did Not Come", "left": "Left",
    "finished": "Finished",
}

# If a booster takes orders now: they say it with /booster available
BOOSTER = {"available": "Available", "unavailable": "Unavailable"}
LEAVE_A_REVIEW = "Leave a Review"  # what a customer says of an order that is done
# What a customer says when they have paid, and what they are asked before it counts
SENT_THE_GOLD, YES_SENT = "I Sent the Gold", "Yes, I Sent It"
ARE_YOU_SURE = "Have you made the trade for order {number} in the game? Say it only if you did."
CUSTOM_ORDER = "Custom Order"  # an order made to measure, when nobody wrote what it is

# What a dispute is about
DISPUTE_CATEGORIES = {
    "service_quality": "Service Quality", "wrong_service": "Wrong Service", "communication": "Communication", "timing": "Timing", "payment": "Payment",
    "account_issue": "Account Issue", "behavior": "Behavior", "other": "Other",
}
# A payout, for whoever gets it: the name of its state, its code, and what they say when the amount is wrong
PAYOUT = {
    "pending": "Code Ready", "awaiting_confirmation": "Awaiting Confirmation", "confirmed": "Confirmed", "expired": "Expired", "cancelled": "Cancelled",
}
WAITS_FOR_THEM = Look("Waiting for your answer", "⏳", ORDER["pending"].color)  # an order that a booster won, until they accept or decline it
# What a booster earns with an order
EARNING = {"not_done": "Not done yet", "pending": "Not paid yet", "confirmed": "Paid"}
# What an order gives the advertiser who booked it
COMMISSION = {"not_done": "Not done yet", "waiting": "Waiting to be paid", "paid": "Paid"}
# The gold that goes back to a customer, for them and for the admins. An order that is not cancelled gave back a part of it
REFUND = {
    "pending": "Pending Refund", "awaiting_confirmation": "Awaiting Confirmation", "expired": "Code Expired", "refunded": "Refunded",
    "partly_refunded": "Partly Refunded",
}
# How an order goes with its time limit
TIME_LIMIT = {
    "warning": Look("At Risk", "⏰", discord.Color.yellow()),
    "critical": Look("Almost Late", "⚠️", discord.Color.orange()),
    "breached": Look("Late", "🚨", discord.Color.red()),
}
# Why an order that does not move is one for an admin, by where it is
STUCK = {
    "confirmed": "Its booster has not started it", "in_progress": "Its stage has not changed", "rolling": "Its roll is over, and nobody has it",
}
# How a dispute ended: its name and its colour
DISPUTE_END = {
    "full_refund": ("Full Refund", discord.Color.green()),
    "partial_refund": ("Partial Refund", discord.Color.green()),
    "redo_service": ("Redo Service", discord.Color.blue()),
    "booster_warning": ("Booster Warning", discord.Color.orange()),
    "booster_suspended": ("Booster Suspended", discord.Color.red()),
    "no_action": ("No Action Needed", discord.Color.greyple()),
    "customer_banned": ("Customer Banned", discord.Color.red()),
}
PAYOUT_CODE = "PAY-7K3MQW9X"  # as long as a real one
WRONG_AMOUNT = {
    "button": "Amount Is Wrong", "asks": "What did you get?", "example": "I got 80,000g and the message says 86,000g",
    "thanks": "An admin will look at it. Confirm the payout when the gold is right.",
}

WENT = ("accepted", "finished", "absent", "left")  # who had a spot when it started or since then

# Written in the channel of each run. The web says it before somebody buys a seat
WHO_GETS_WHAT = (
    "An item that two customers want is for the one who paid for it. After that, for the VIPs who wear its armor, and then for the others. "
    "If they are the same, they roll dice."
)

# What a customer reads before they pay a seat, besides who gets what
BEFORE_A_SEAT = (
    "What a boss drops is not guaranteed. If an item that you pay for does not drop, what you paid for it comes back.",
    "If the raid ends early, the part of the bosses that are missing comes back.",
    "You play with your own character.",
    "If your character has killed those bosses this week, it gets no loot from them.",
    "If you are late, what you miss is not given back. If you do not come, nothing is.",
)
NOT_RIGHT = "This is not right"  # under what the report of a run says of each one
CANCEL_SEAT, CANNOT_COME = "Cancel seat", "I can't come (no gold back)"
WAIT_FOR_A_SEAT = "Wait, do not send the gold yet: somebody else says that they paid for the last one."
SALES_ARE_CLOSED = "The sales are closed, so do not send the gold now. If you sent it already, tell an admin in your ticket."

# Where the booster is while the order is in progress
STAGES = {
    "waiting": ("Waiting to Start", "⏳"),
    "preparing": ("Preparing", "⚙️"),
    "in_progress": ("Boosting", "🎮"),  # In Progress is the order
    "final_stage": ("Final Stage", "🏁"),
    "wrapping_up": ("Wrapping Up", "✨"),
    "waiting_completion": ("Waiting for Completion", "🛎️"),
}

# The private messages of the backend that are not a change of the status of an order: `status` in send_discord_notification
NOTICES = {
    "price_set": ("💰", discord.Color.gold()),
    "payment_received": ("💰", discord.Color.green()),
    "payment_rejected": ("⚠️", discord.Color.red()),
    "no_ticket": ("⚠️", discord.Color.red()),
    "booster_assigned": ("👤", discord.Color.teal()),
    "assigned": ("🎯", discord.Color.teal()),
    "reassigned": ("🔁", discord.Color.greyple()),
    "progress_update": ("📊", discord.Color.blue()),
    "milestone_achieved": ("🏅", discord.Color.gold()),
    "referral_reward": ("🎁", discord.Color.gold()),
    "payout_started": ("💰", discord.Color.gold()),
    "payout_confirmed": ("✅", discord.Color.green()),
    "payout_cancelled": ("❌", discord.Color.red()),
    "receivers_changed": ("⚠️", discord.Color.gold()),
    # The gold that an advertiser collects of their customer
    "can_collect": ("💰", discord.Color.gold()),
    "cannot_collect": ("⚠️", discord.Color.red()),
    "collect_moved": ("🔁", discord.Color.gold()),
    "with_advertiser": ("🤝", discord.Color.gold()),
    "hand_over": ("📦", discord.Color.gold()),
    "hand_over_received": ("✅", discord.Color.green()),
    "hand_over_problem": ("⚠️", discord.Color.red()),
    "owes_gold": ("⚠️", discord.Color.gold()),
    # The run of a raid, for who boosts in it (raid_notices.py in the backend)
    "run_leader": ("👑", discord.Color.gold()),
    "run_in": ("⚔️", discord.Color.green()),
    "run_out": ("↩️", discord.Color.greyple()),
    "run_changed": ("🔁", discord.Color.blue()),
    "run_moved": ("📅", discord.Color.gold()),
    "run_soon": ("⏰", discord.Color.gold()),
    "run_late": ("⚠️", discord.Color.red()),
    "run_report": ("📝", discord.Color.purple()),
    # The same, for a customer with a seat in it
    "seat_reserved": ("🎟️", discord.Color.green()),
    "seat_wait": ("✋", discord.Color.gold()),
    "seat_free": ("💰", discord.Color.green()),
    "seat_last_call": ("⏳", discord.Color.gold()),
    "seat_soon": ("⏰", discord.Color.gold()),
    "seat_report": ("📝", discord.Color.purple()),
    # What the bot writes by itself
    "order_made": ("📦", discord.Color.green()),
    "roll_open": ("🎲", discord.Color.gold()),
    "roll_won": ("🎲", discord.Color.green()),
    "roll_closed": ("🎲", discord.Color.light_grey()),
    "roll_expired": ("⏰", discord.Color.orange()),
    "roll_back": ("↩️", discord.Color.orange()),
    "team_invitation": ("👥", discord.Color.gold()),
    "team_late": ("⏰", discord.Color.orange()),
    "review": ("⭐", discord.Color.gold()),
    "warning": ("⚠️", discord.Color.orange()),
    "stuck": ("⚠️", discord.Color.orange()),
    "payout_waits": ("⏳", discord.Color.yellow()),
    "payout_wrong": ("⚠️", discord.Color.red()),
    "dispute_resolved": ("⚖️", discord.Color.greyple()),  # its messages have the colour of how it ended
    "application_approved": ("✅", discord.Color.green()),
    "application_rejected": ("❌", discord.Color.red()),
    "character_verified": ("✅", discord.Color.green()),
}


def of(status: str) -> Look:
    """How an order in this status looks. One that the bot does not know stays readable."""
    return ORDER.get(status) or TEAM.get(status) or Look(status.replace("_", " ").title(), "•", discord.Color.greyple())


def nothing_to_pay(order: dict) -> bool:
    """It is not paid, and there is nothing to pay yet: it costs 0g, or it waits for its price. The web has this rule too."""
    return order["status"] == "pending" and not order["total_gold"]


def for_customer(order: dict) -> str:
    """The name of how an order is, for its customer and for the advertiser who booked it."""
    return FOR_CUSTOMERS.get("nothing_to_pay" if nothing_to_pay(order) else order["status"], of(order["status"]).name)


def of_notice(status: str | None) -> tuple[str, discord.Color]:
    """The icon and the colour of a private message of the backend."""
    look = ORDER.get(status)
    return (look.icon, look.color) if look else NOTICES.get(status, ("🔔", discord.Color.blue()))


def heading(status: str, title: str) -> dict:
    """The title of a message with the icon and the colour of what it is about: discord.Embed(**heading("price_set", "Price Set"))."""
    icon, color = of_notice(status)
    return {"title": f"{icon} {title}", "color": color}


class Question(NamedTuple):
    """What is asked once before something that nobody takes back: what happens and who hears it. gold.ask_if_sure shows it."""
    title: str
    message: str
    yes: str


QUESTIONS = {
    "declineOrder": Question("Decline Order?", "It goes back to the other boosters, who can roll for it.", "Decline Order"),
    "declineInvitation": Question(
        "Decline Invitation?", "Another booster can take your place, and the leader of the team is told.", "Decline Invitation"),
    # The notes are written before it is asked: `notes` is WITH_NOTES, or nothing
    "reject": Question(
        "Reject Application?", "{name} is told in Discord{notes}. This answer cannot be changed, but they can apply again.", "Reject Application"),
}
WITH_NOTES = ", with your notes"
