"""The roll view counts down to the deadline stored on the order."""
import pytest

from tests.fakes import iso_in


async def test_seconds_left_follows_the_deadline_of_a_solo_order(make_order, make_roll_view):
    view = make_roll_view(make_order(roll_ends_at=iso_in(45)))

    assert 40 < view.seconds_left() <= 45


async def test_seconds_left_falls_back_to_ten_without_a_deadline(make_order, make_roll_view):
    view = make_roll_view(make_order(roll_ends_at=None))

    assert view.seconds_left() == 10


async def test_seconds_left_is_zero_once_the_deadline_passed(make_order, make_roll_view):
    view = make_roll_view(make_order(roll_ends_at=iso_in(-45)))

    assert view.seconds_left() == 0


@pytest.mark.parametrize("required_boosters", [1, 4])
async def test_the_timer_closes_the_round_at_the_deadline(
    make_order, make_roll_view, fake_api, fake_guild, no_sleep, required_boosters,
):
    view = make_roll_view(make_order(required_boosters=required_boosters, roll_ends_at=iso_in(45)))

    view.arm_timer(fake_guild)
    view.arm_timer(fake_guild)  # a second sync must not start a second countdown
    await view.roll_task

    assert view.roll_started is True
    assert len(no_sleep) == 1
    assert 40 < no_sleep[0] <= 45
    assert fake_api.called("end_roll") == [(("WOW-0001",), {})]
