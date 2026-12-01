"""Date-range helpers. They avoid __date lookups, which need MySQL time zone tables."""
from datetime import datetime, time, timedelta

from django.utils import timezone


def start_of_day(day):
    return timezone.make_aware(datetime.combine(day, time.min))


def start_of_next_day(day):
    return start_of_day(day + timedelta(days=1))
