"""Money is always a Decimal with two places. Floats never touch a balance."""

from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal

ZERO = Decimal("0.00")
CENT = Decimal("0.01")


def money(value: Decimal | int | float | str) -> Decimal:
    """Convert to euros, rounded half-up to the cent. A float goes through str so no binary noise leaks in."""
    if isinstance(value, float):
        value = str(value)
    return Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


def euros(amount: Decimal) -> str:
    """Whole euros for a text, with the minus before the sign: -€1,234."""
    return f"{'-' if amount < 0 else ''}€{abs(amount):,.0f}"


def allocate(total: Decimal, weights: list[Decimal]) -> list[Decimal]:
    """Split `total` (not negative) by weight. The parts are never negative and add up to it exactly: everyone is rounded
    down, and the cents that are left go to those who lost most by that."""
    weight_sum = sum(weights, Decimal(0))
    if not weights or weight_sum <= 0:
        return [ZERO for _ in weights]
    exact = [total * w / weight_sum for w in weights]
    parts = [e.quantize(CENT, rounding=ROUND_DOWN) for e in exact]
    left = int((total - sum(parts, ZERO)) / CENT)
    for i in sorted(range(len(parts)), key=lambda i: (parts[i] - exact[i], i))[:left]:
        parts[i] += CENT
    return parts
