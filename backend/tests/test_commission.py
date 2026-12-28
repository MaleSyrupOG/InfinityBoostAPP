"""Unit tests for pure commission calculation functions.

Covers story 6.2: Auto-calculate commissions based on tier rate.
Tests: integer division, rounding, edge cases, display formatting. The rates are in test_advertiser_rates.py.
"""

from app.services.commission_service import calculate_commission, format_rate_display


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
        1500: 15_000,   # Bronze 15%
        2000: 20_000,   # Silver 20%
        2500: 25_000,   # Gold 25%
        3000: 30_000,   # Platinum 30%
        3200: 32_000,   # Diamond 32%
    }
    for bp, expected_commission in expected.items():
        assert calculate_commission(gold, bp) == expected_commission


# ---------------------------------------------------------------------------
# format_rate_display()
# ---------------------------------------------------------------------------


def test_format_rate_display_bronze():
    assert format_rate_display(1500) == "15.00%"


def test_format_rate_display_silver():
    assert format_rate_display(2000) == "20.00%"


def test_format_rate_display_gold():
    assert format_rate_display(2500) == "25.00%"


def test_format_rate_display_platinum():
    assert format_rate_display(3000) == "30.00%"


def test_format_rate_display_diamond():
    assert format_rate_display(3200) == "32.00%"
