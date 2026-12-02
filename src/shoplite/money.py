from decimal import Decimal, ROUND_HALF_UP


def to_cents(dollars: float) -> int:
    """Converts a stored dollar amount to exact whole cents."""
    return int((Decimal(str(dollars)) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
