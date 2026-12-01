"""Accounting periods. Pure date logic with no Django imports, so it is easy to test."""
from datetime import date, timedelta

AGEING_BUCKETS = ["0 to 30 days", "31 to 90 days", "91 to 180 days", "181 to 365 days", "Over 365 days"]


def month_bounds(year, month):
    """First and last day of a calendar month."""
    start = date(year, month, 1)
    next_month = date(year + (month == 12), month % 12 + 1, 1)
    return start, next_month - timedelta(days=1)


def fiscal_year_bounds(start_year, start_month):
    """First and last day of the fiscal year that begins in `start_year`.

    With start_month=7 the year 2025 runs from 1 July 2025 to 30 June 2026.
    With start_month=1 it is the calendar year.
    """
    start = date(start_year, start_month, 1)
    return start, date(start_year + 1, start_month, 1) - timedelta(days=1)


def fiscal_year_label(start_year, start_month):
    if start_month == 1:
        return str(start_year)
    return f"{start_year}-{(start_year + 1) % 100:02d}"


def fiscal_year_of(day, start_month):
    """The start year of the fiscal year that contains `day`."""
    return day.year if day.month >= start_month else day.year - 1


def months_in_range(start, end):
    """Yield (first_day, last_day) for each calendar month from start to end."""
    year, month = start.year, start.month
    while date(year, month, 1) <= end:
        yield month_bounds(year, month)
        year, month = year + (month == 12), month % 12 + 1


def age_bucket(days):
    if days <= 30:
        return AGEING_BUCKETS[0]
    if days <= 90:
        return AGEING_BUCKETS[1]
    if days <= 180:
        return AGEING_BUCKETS[2]
    if days <= 365:
        return AGEING_BUCKETS[3]
    return AGEING_BUCKETS[4]
