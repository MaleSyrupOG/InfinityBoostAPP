"""The gold of a run, seat by seat: what goes back, with what it is given back, and what each booster and the leader earn.

Covers:
- The three nights of the example of the design, to the last coin
- What goes back when an item did not drop and when bosses were left, and when nothing does
- A part goes back in gold first, then to the loyalty balance and then to the affiliate one
- With thousands of prices, discounts, returns and crews at random, nobody gets more than the part of the boosters
"""

from __future__ import annotations

import random

import pytest

from app.services.raid_pay import goes_back, parts_of, share_of

VIP, SHARED, WITH_ITEM = (1_200_000, 0), (400_000, 0), (600_000, 200_000)
EIGHT = [VIP] * 2 + [SHARED] * 5 + [WITH_ITEM]


@pytest.mark.parametrize("item, killed, finish, back, share, leader, platform", [
    ("given", 8, 20, 0, 154_375, 316_875, 1_750_000),
    ("not_given", 8, 19, 200_000, 156_000, 312_000, 1_680_000),
    ("given", 6, 20, 1_200_000, 117_321, 240_821, 1_330_080),
], ids=["all went well", "no item and a booster less", "six of eight bosses"])
def test_the_three_nights_of_the_example(item, killed, finish, back, share, leader, platform):
    returned = [
        goes_back(price, plus, came=True, item=item if plus else None, killed=killed, total=8).gold for price, plus in EIGHT
    ]
    left = [price - gone for (price, _), gone in zip(EIGHT, returned)]
    each = [share_of(price, rate_bp=6500, extra_bp=500, boosters=finish) for price in left]

    assert sum(returned) == back
    assert (sum(one.share for one in each), sum(one.leader for one in each)) == (share, leader)
    assert sum(left) - share * (finish - 1) - leader == platform


@pytest.mark.parametrize("came, item, killed, gold, why", [
    (True, "given", 8, 0, ""),
    (True, "not_given", 8, 190_000, "The item did not drop"),
    (True, "given", 6, 85_500, "2 of 8 bosses were left"),
    (True, "not_given", 6, 275_500, "The item did not drop, and 2 of 8 bosses were left"),
    (True, "not_given", 0, 532_000, "The item did not drop, and 8 of 8 bosses were left"),
    (True, "their_fault", 6, 0, ""),
    (False, "not_given", 0, 0, ""),
], ids=["all", "no item", "bosses", "both", "none", "their fault", "did not come"])
def test_what_goes_back_of_a_seat(came, item, killed, gold, why):
    """532,000 with its discount, and 190,000 of them are of the item."""
    assert goes_back(532_000, 190_000, came=came, item=item, killed=killed, total=8) == (gold, why)


def test_an_item_gives_back_no_more_than_what_was_paid():
    """An admin can have agreed another price before it was paid, and what the item added was written before."""
    assert goes_back(150_000, 200_000, came=True, item="not_given", killed=4, total=8).gold == 150_000


@pytest.mark.parametrize("amount, parts", [
    (0, (0, 0, 0)), (200_000, (200_000, 0, 0)), (500_000, (500_000, 0, 0)), (520_000, (500_000, 20_000, 0)),
    (532_000, (500_000, 32_000, 0)), (540_000, (500_000, 32_000, 8_000)), (550_000, (500_000, 32_000, 18_000)),
])
def test_with_what_a_part_is_given_back(amount, parts):
    assert parts_of(amount, gold=500_000, loyalty=32_000, affiliate=18_000) == parts


def test_the_boosters_never_get_more_than_their_part():
    by_chance = random.Random(20261230)
    for _ in range(5_000):
        finish, rate, extra = by_chance.randint(1, 40), by_chance.randint(0, 10_000), by_chance.randint(0, 10_000)
        total = by_chance.randint(1, 30)
        killed, paid, earned, leads = by_chance.randint(0, total), 0, 0, 0
        for _ in range(by_chance.randint(1, 12)):
            gold, loyalty, affiliate = (by_chance.choice([0, by_chance.randint(1, 10 ** by_chance.randint(1, 9))]) for _ in range(3))
            price = gold + loyalty + affiliate
            back = goes_back(
                price, by_chance.randint(0, price), came=by_chance.random() > 0.1, killed=killed, total=total,
                item=by_chance.choice([None, "given", "not_given", "their_fault"]),
            ).gold
            if by_chance.random() < 0.3:  # an admin writes another amount
                back = by_chance.randint(0, price)
            parts = parts_of(back, gold=gold, loyalty=loyalty, affiliate=affiliate)
            assert 0 <= back <= price and sum(parts) == back
            assert parts.gold <= gold and parts.loyalty <= loyalty and parts.affiliate <= affiliate
            left = price - back
            one = share_of(left, rate_bp=rate, extra_bp=extra, boosters=finish)
            all_of_them, part = one.share * (finish - 1) + one.leader, left * rate // 10_000
            assert 0 <= one.share <= one.leader and part - finish < all_of_them <= part  # and less than one coin of each is left over
            paid, earned, leads = paid + left, earned + one.share, leads + one.leader
        assert earned * (finish - 1) + leads <= paid * rate // 10_000
