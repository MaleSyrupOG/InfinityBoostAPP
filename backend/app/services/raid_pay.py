"""The gold of a run, seat by seat: what goes back to its customer, and what the boosters earn of what stays. Always in whole gold, and
never more than their part of it.

    price = what the seat costs once it is given back   (Order.booster_pay_base: gold and balance)
    part  = price x boosters_rate_bp // 10000
    extra = part x leader_extra_bp // 10000
    share = (part - extra) // the boosters who finished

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


class GoesBack(NamedTuple):
    gold: int
    why: str  # for its customer. Nothing, if nothing goes back


def goes_back(price: int, item_gold: int, *, came: bool, item: str | None, killed: int, total: int) -> GoesBack:
    """What a customer gets back of their seat, by the report of the run. `item_gold` is what their item added to the price. Who did not
    come, or could not receive the item because of something of theirs, gets nothing."""
    if not came or item == "their_fault":
        return GoesBack(0, "")
    of_item = min(item_gold, price)
    gold, why = 0, []
    if item == "not_given":
        gold += of_item
        why.append("the item did not drop")
    if killed < total:
        gold += (price - of_item) * (total - killed) // total
        why.append(f"{total - killed} of {total} bosses were left")
    said = ", and ".join(why)
    return GoesBack(gold, said[:1].upper() + said[1:])


class Parts(NamedTuple):
    gold: int
    loyalty: int
    affiliate: int


def parts_of(amount: int, *, gold: int, loyalty: int, affiliate: int) -> Parts:
    """With what a part of an order is given back, by what it was paid with: gold first, then the loyalty balance and then the one of an
    affiliate."""
    of_gold = min(amount, gold)
    of_loyalty = min(amount - of_gold, loyalty)
    return Parts(of_gold, of_loyalty, min(amount - of_gold - of_loyalty, affiliate))
