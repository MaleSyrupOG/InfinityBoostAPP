"""What the boosters of a run earn of each seat. Always in whole gold, and never more than their part of it.

    part  = price x boosters_rate_bp // 10000
    extra = part x leader_extra_bp // 10000
    share = (part - extra) // boosters

Each booster gets a share of every seat, and the leader the extra too. What does not divide stays with the platform, as in an order.
"""
from typing import NamedTuple


class Share(NamedTuple):
    share: int  # of each booster
    leader: int  # of who leads: a share and the extra


def share_of(price: int, *, rate_bp: int, extra_bp: int, boosters: int) -> Share:
    """`price`: what the boosters are paid on, also what the customer paid with balance (Order.booster_pay_base)."""
    part = price * rate_bp // 10_000
    extra = part * extra_bp // 10_000
    share = (part - extra) // boosters
    return Share(share, share + extra)
