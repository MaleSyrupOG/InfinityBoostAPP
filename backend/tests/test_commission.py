"""Unit tests for pure commission calculation functions.

Covers story 6.2: Auto-calculate commissions based on tier rate.
Tests: integer division, rounding, edge cases, rate helpers, display formatting.
"""

from app.services.commission_service import calculate_commission, get_rate_bp, format_rate_display
from app.models.marketing import AdvertiserTier


# ---------------------------------------------------------------------------
# calculate_commission()
# ---------------------------------------------------------------------------


def test_commission_basic():
    """10000 gold × 2500 bp (25%) = 2500 gold."""
    assert calculate_commission(10000, 2500) == 2500


def test_commission_floor_division():
    """Floor division retains rounding benefit for platform."""
    # 10001 * 2500 // 10000 = 2500 (not 2500.25)
    assert calculate_commission(10001, 2500) == 2500


def test_commission_zero_gold():
    """Zero gold produces zero commission."""
    assert calculate_commission(0, 3000) == 0


def test_commission_zero_rate():
    """Zero rate produces zero commission."""
    assert calculate_commission(50000, 0) == 0


def test_commission_large_amount():
    """Large gold amounts produce correct integer result."""
    # 1,000,000 * 3500 // 10000 = 350,000
    assert calculate_commission(1_000_000, 3500) == 350_000


def test_commission_all_tiers():
    """Verify commission for 100,000 gold across all tier rates."""
    gold = 100_000
    expected = {
        2500: 25_000,   # Bronze 25%
        3000: 30_000,   # Silver 30%
        3500: 35_000,   # Gold 35%
        3800: 38_000,   # Platinum 38%
        4000: 40_000,   # Diamond 40%
    }
    for bp, expected_commission in expected.items():
        assert calculate_commission(gold, bp) == expected_commission


# ---------------------------------------------------------------------------
# get_rate_bp()
# ---------------------------------------------------------------------------


def test_get_rate_bp_bronze():
    assert get_rate_bp(AdvertiserTier.BRONZE) == 2500


def test_get_rate_bp_silver():
    assert get_rate_bp(AdvertiserTier.SILVER) == 3000


def test_get_rate_bp_gold():
    assert get_rate_bp(AdvertiserTier.GOLD) == 3500


def test_get_rate_bp_platinum():
    assert get_rate_bp(AdvertiserTier.PLATINUM) == 3800


def test_get_rate_bp_diamond():
    assert get_rate_bp(AdvertiserTier.DIAMOND) == 4000


# ---------------------------------------------------------------------------
# format_rate_display()
# ---------------------------------------------------------------------------


def test_format_rate_display_bronze():
    assert format_rate_display(2500) == "25.00%"


def test_format_rate_display_silver():
    assert format_rate_display(3000) == "30.00%"


def test_format_rate_display_gold():
    assert format_rate_display(3500) == "35.00%"


def test_format_rate_display_platinum():
    assert format_rate_display(3800) == "38.00%"


def test_format_rate_display_diamond():
    assert format_rate_display(4000) == "40.00%"
