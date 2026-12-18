"""Number and money helpers for checking totals, taxes and discounts.

Money is rounded half up to 2 decimals, the way most shops show it.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal


def round_half_up(value: float, decimals: int = 2) -> float:
    quantum = Decimal(1).scaleb(-decimals)
    return float(Decimal(str(value)).quantize(quantum, rounding=ROUND_HALF_UP))


def total(values: list[float]) -> float:
    return round_half_up(sum(Decimal(str(v)) for v in values), 10)


def average(values: list[float]) -> float:
    return total(values) / len(values) if values else 0.0


def percentage_of(part: float, whole: float, decimals: int = 2) -> float:
    return 0.0 if whole == 0 else round_half_up(part / whole * 100, decimals)


def apply_discount(price: float, percent: float) -> float:
    return round_half_up(price * (1 - percent / 100))


def add_tax(amount: float, rate_percent: float) -> float:
    return round_half_up(amount * (1 + rate_percent / 100))


def tax_on(amount: float, rate_percent: float) -> float:
    return round_half_up(amount * rate_percent / 100)


def line_total(unit_price: float, quantity: int) -> float:
    return round_half_up(unit_price * quantity)


def simple_interest(principal: float, rate_percent: float, years: float) -> float:
    return round_half_up(principal * rate_percent * years / 100)


def monthly_instalment(principal: float, yearly_rate_percent: float, months: int) -> float:
    """Monthly payment for a loan (EMI), with the yearly rate in percent."""
    rate = yearly_rate_percent / 12 / 100
    if rate == 0:
        return round_half_up(principal / months)
    return round_half_up(principal * rate * (1 + rate) ** months / ((1 + rate) ** months - 1))


def amounts_match(actual: float, expected: float, tolerance: float = 0.005) -> bool:
    """True when two amounts are equal within a tolerance, default half a cent."""
    return abs(actual - expected) <= tolerance


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(value, high))
