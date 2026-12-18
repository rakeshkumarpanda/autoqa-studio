"""Date helpers for test data and for checking dates shown in the app.

Formats use Python codes: %d day, %m month, %Y year, %b Jan, %B January, %a Mon, %H:%M:%S time.
"""

from __future__ import annotations

import calendar
from datetime import date, datetime, timedelta


def today() -> date:
    return date.today()


def format_date(value: date, pattern: str = "%d/%m/%Y") -> str:
    return value.strftime(pattern)


def parse_date(text: str, pattern: str = "%d/%m/%Y") -> date:
    """Reads a date and fails with a clear message when it is not valid, for example 31/02/2024."""
    try:
        return datetime.strptime(text.strip(), pattern).date()
    except ValueError as error:
        raise ValueError(f'"{text}" is not a valid date for pattern {pattern}') from error


def add_days(value: date, days: int) -> date:
    return value + timedelta(days=days)


def add_months(value: date, months: int) -> date:
    month_index = value.month - 1 + months
    year = value.year + month_index // 12
    month = month_index % 12 + 1
    return date(year, month, min(value.day, calendar.monthrange(year, month)[1]))


def add_years(value: date, years: int) -> date:
    return add_months(value, years * 12)


def days_between(start: date, end: date) -> int:
    return (end - start).days


def days_in_month(value: date) -> int:
    return calendar.monthrange(value.year, value.month)[1]


def start_of_month(value: date) -> date:
    return value.replace(day=1)


def end_of_month(value: date) -> date:
    return value.replace(day=days_in_month(value))


def is_weekend(value: date) -> bool:
    return value.weekday() >= 5


def is_leap_year(year: int) -> bool:
    return calendar.isleap(year)


def add_business_days(value: date, days: int) -> date:
    """Adds working days, skipping Saturday and Sunday."""
    step = 1 if days >= 0 else -1
    left = abs(days)
    current = value
    while left:
        current += timedelta(days=step)
        if not is_weekend(current):
            left -= 1
    return current


def age_on(birth_date: date, on_date: date | None = None) -> int:
    on_date = on_date or today()
    before_birthday = (on_date.month, on_date.day) < (birth_date.month, birth_date.day)
    return on_date.year - birth_date.year - (1 if before_birthday else 0)


def birth_date_for_age(age: int) -> date:
    """A date of birth for someone who is the given age today."""
    return add_years(today(), -age)


def timestamp() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")
