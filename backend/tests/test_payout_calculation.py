"""Unit tests for calculate_payout_per_booster() and estimate_payout_per_booster() — pure function, no DB required."""
import pytest

from app.services.assembly_service import calculate_payout_per_booster, estimate_payout_per_booster


class TestPayoutCalculation:
    """Tests for integer-only payout calculation with basis-point rates."""

    def test_single_booster_payout(self):
        """100,000 gold at 6500bp (65%) = 65,000 payout."""
        assert calculate_payout_per_booster(100000, 1, 6500) == 65000

    def test_multi_booster_equal_split(self):
        """100,000 gold, 2 boosters at 6500bp = 32,500 each."""
        assert calculate_payout_per_booster(100000, 2, 6500) == 32500

    def test_multi_booster_remainder_to_platform(self):
        """10,001 gold, 2 boosters — verify remainder kept by platform.

        10001 * 6500 // 10000 = 6500 (integer division)
        6500 // 2 = 3250 (platform keeps 0 remainder here)
        """
        result = calculate_payout_per_booster(10001, 2, 6500)
        assert result == 3250
        # Platform retains: 10001*6500//10000 - 3250*2 = 6500 - 6500 = 0
        total_earned = 10001 * 6500 // 10000
        assert total_earned - result * 2 == 0

    def test_odd_remainder_to_platform(self):
        """Verify odd remainder is retained by platform.

        10003 * 6500 // 10000 = 6501
        6501 // 2 = 3250 (platform keeps 1 gold)
        """
        result = calculate_payout_per_booster(10003, 2, 6500)
        assert result == 3250
        total_earned = 10003 * 6500 // 10000
        assert total_earned - result * 2 == 1

    def test_zero_gold_raises(self):
        """0 gold must raise ValueError."""
        with pytest.raises(ValueError, match="total_gold must be positive"):
            calculate_payout_per_booster(0, 1, 6500)

    def test_negative_gold_raises(self):
        """-100 gold must raise ValueError."""
        with pytest.raises(ValueError, match="total_gold must be positive"):
            calculate_payout_per_booster(-100, 1, 6500)

    def test_zero_boosters_raises(self):
        """0 boosters must raise ValueError."""
        with pytest.raises(ValueError, match="num_boosters must be positive"):
            calculate_payout_per_booster(1000, 0, 6500)

    def test_zero_rate_raises(self):
        """0 bp rate must raise ValueError."""
        with pytest.raises(ValueError, match="rate_bp must be positive"):
            calculate_payout_per_booster(1000, 1, 0)

    def test_small_gold_zero_payout_raises(self):
        """1 gold at 6500bp = 0 payout — must raise ValueError.

        1 * 6500 // 10000 = 0 → too small to pay out.
        """
        with pytest.raises(ValueError, match="Computed payout is zero"):
            calculate_payout_per_booster(1, 1, 6500)

    def test_integer_only_no_float(self):
        """Large values produce correct integer result with no float precision loss.

        99999 * 6500 // 10000 // 3 = 649993 // 3 = 216664
        """
        result = calculate_payout_per_booster(99999, 3, 6500)
        expected = 99999 * 6500 // 10000 // 3
        assert result == expected
        assert isinstance(result, int)

    def test_custom_rate(self):
        """10,000 gold at 7000bp (70%) = 7,000."""
        assert calculate_payout_per_booster(10000, 1, 7000) == 7000

    def test_full_rate(self):
        """10,000 gold at 10000bp (100%) = 10,000."""
        assert calculate_payout_per_booster(10000, 1, 10000) == 10000


class TestEstimatePayoutPerBooster:
    """Tests for the non-raising display/preview payout estimate."""

    def test_normal_calculation_matches_strict(self):
        """Normal inputs produce the same result as calculate_payout_per_booster."""
        assert estimate_payout_per_booster(100000, 2, 6500) == 32500
        assert estimate_payout_per_booster(100000, 1, 6500) == 65000

    def test_zero_gold_returns_zero(self):
        """0 gold returns 0 instead of raising ValueError."""
        assert estimate_payout_per_booster(0, 1, 6500) == 0

    def test_negative_gold_returns_zero(self):
        """-100 gold returns 0 instead of raising ValueError."""
        assert estimate_payout_per_booster(-100, 1, 6500) == 0

    def test_zero_boosters_returns_zero(self):
        """0 boosters returns 0 instead of raising ValueError."""
        assert estimate_payout_per_booster(1000, 0, 6500) == 0

    def test_zero_rate_returns_zero(self):
        """0 bp rate returns 0 instead of raising ValueError."""
        assert estimate_payout_per_booster(1000, 1, 0) == 0

    def test_small_gold_zero_payout_returns_zero(self):
        """1 gold at 6500bp = 0 payout — returns 0 instead of raising."""
        assert estimate_payout_per_booster(1, 1, 6500) == 0
