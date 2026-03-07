"""Commission calculation functions.

calculate_commission() and format_rate_display() are pure functions with no
app imports. get_rate_bp() is a bridge helper that imports from app.models.marketing
to convert tier float rates to integer basis points.
"""


def calculate_commission(gold: int, rate_bp: int) -> int:
    """Calculate commission amount from gold and rate in basis points.

    Example: calculate_commission(10000, 2500) → 2500
    (10000 gold × 25.00% = 2500 gold)

    Floor division ensures the platform retains the rounding benefit.
    """
    return gold * rate_bp // 10000


def get_rate_bp(tier) -> int:
    """Convert a tier's float rate to integer basis points.

    Bridge function until ADVERTISER_TIERS stores bp natively.
    """
    from app.models.marketing import get_advertiser_rate
    return int(get_advertiser_rate(tier) * 10000)


def format_rate_display(rate_bp: int) -> str:
    """Format basis points as a percentage display string.

    Example: format_rate_display(2500) → "25.00%"
    """
    return f"{rate_bp / 100:.2f}%"
