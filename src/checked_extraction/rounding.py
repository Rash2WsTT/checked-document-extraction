"""How amounts are shown. The value read from the document is never changed.

The rule (set by the owner of this project):
- An amount is shown exactly as printed when it has two decimals or fewer.
- An amount with more than two decimals is shown rounded to two decimals.
- If the customer asks for whole numbers, amounts are shown with no decimals.
- Whenever a shown amount differs from the printed one, both are kept: the
  output lists every such value with its printed form next to its shown form.

Rounding is the ordinary kind: a half goes away from zero (2.345 -> 2.35,
2.5 -> 3, -2.5 -> -3). The checks always use the amounts as printed.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")
ONE = Decimal("1")


def cents(value: Decimal) -> Decimal:
    """A calculated amount, to two decimals."""
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def decimals_of(value: Decimal) -> int:
    """How many decimals the value carries (12.5 -> 1, 12.50 -> 2, 0.0125 -> 4)."""
    exponent = value.as_tuple().exponent
    return -exponent if isinstance(exponent, int) and exponent < 0 else 0


def shown(value: Decimal, decimals: int = 2) -> Decimal:
    """The amount as it is shown: unchanged unless it has more decimals than allowed."""
    if decimals not in (0, 2):
        raise ValueError("decimals must be 2 (the default) or 0 (whole numbers)")
    if decimals_of(value) <= decimals:
        return value
    return value.quantize(CENT if decimals == 2 else ONE, rounding=ROUND_HALF_UP)


def as_printed(value: Decimal) -> str:
    """Text for a printed amount: at least two decimals, and every decimal it has (1,234.50; 0.0125)."""
    return f"{value:,.{max(2, decimals_of(value))}f}"
