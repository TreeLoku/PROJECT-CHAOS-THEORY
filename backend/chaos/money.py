"""Money is always a Decimal with two places. Floats never touch a balance."""

from decimal import ROUND_HALF_UP, Decimal

ZERO = Decimal("0.00")
CENT = Decimal("0.01")


def money(value: Decimal | int | float | str) -> Decimal:
    """Convert to NCR, rounded half-up to the cent. A float goes through str so no binary noise leaks in."""
    if isinstance(value, float):
        value = str(value)
    return Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


def allocate(total: Decimal, weights: list[Decimal]) -> list[Decimal]:
    """Split `total` by weight so the parts add up to it exactly (largest share absorbs rounding)."""
    weight_sum = sum(weights, Decimal(0))
    if not weights or weight_sum <= 0:
        return [ZERO for _ in weights]
    parts = [money(total * w / weight_sum) for w in weights]
    parts[max(range(len(weights)), key=lambda i: weights[i])] += total - sum(parts, ZERO)
    return parts
