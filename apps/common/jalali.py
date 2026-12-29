"""Persian (Jalali) calendar helpers.

All conversion between Jalali and Gregorian lives here. No other module
may import ``jdatetime`` directly.
"""

import datetime
import re
from zoneinfo import ZoneInfo

import jdatetime

TEHRAN = ZoneInfo("Asia/Tehran")

_ASCII_DATE_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")


def parse_jalali_date(value):
    """Parse a Jalali ``YYYY-MM-DD`` string (ASCII digits only) to a Gregorian date."""
    if not isinstance(value, str):
        raise ValueError("Jalali date must be a string.")
    if not _ASCII_DATE_RE.match(value):
        raise ValueError("Invalid Jalali date format.")
    year_str, month_str, day_str = value.split("-")
    year = int(year_str)
    month = int(month_str)
    day = int(day_str)
    jalali_date = jdatetime.date(year, month, day)
    return jalali_date.togregorian()


def format_jalali_date(value):
    """Format a Gregorian ``date`` or ``datetime`` as a Jalali ``YYYY-MM-DD`` string."""
    if isinstance(value, datetime.datetime):
        value = value.date()
    jalali_date = jdatetime.date.fromgregorian(date=value)
    return jalali_date.strftime("%Y-%m-%d")


def format_jalali_datetime(value):
    """Format an aware datetime as a Jalali ``YYYY-MM-DD HH:MM`` string in Tehran time."""
    local = value.astimezone(TEHRAN)
    jalali_dt = jdatetime.datetime.fromgregorian(
        year=local.year,
        month=local.month,
        day=local.day,
        hour=local.hour,
        minute=local.minute,
    )
    return jalali_dt.strftime("%Y-%m-%d %H:%M")


def to_tehran_date(value):
    """Return the Tehran-local date of an aware datetime."""
    return value.astimezone(TEHRAN).date()


def iranian_weekday(value):
    """Return Iranian weekday (0=Saturday .. 6=Friday) for a date or aware datetime."""
    if isinstance(value, datetime.datetime):
        value = value.astimezone(TEHRAN).date()
    return (value.weekday() + 2) % 7


PERSIAN_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
PERSIAN_WEEKDAYS = ["شنبه", "یکشنبه", "دوشنبه", "سه‌شنبه", "چهارشنبه", "پنج‌شنبه", "جمعه"]
PERSIAN_MONTHS = ["فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور", "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند"]


def to_persian_digits(value):
    return str(value).translate(PERSIAN_DIGITS)


def format_jalali_date_fa(value):
    """Format a Gregorian date or aware datetime as a Persian Jalali date string."""
    if isinstance(value, datetime.datetime):
        local = value.astimezone(TEHRAN)
        gregorian_date = local.date()
    else:
        gregorian_date = value
    jalali_date = jdatetime.date.fromgregorian(date=gregorian_date)
    weekday_index = iranian_weekday(gregorian_date)
    weekday_name = PERSIAN_WEEKDAYS[weekday_index]
    month_name = PERSIAN_MONTHS[jalali_date.month - 1]
    day_fa = to_persian_digits(jalali_date.day)
    year_fa = to_persian_digits(jalali_date.year)
    return f"{weekday_name} {day_fa} {month_name} {year_fa}"


def format_jalali_datetime_fa(value):
    """Format an aware datetime as a Persian Jalali date and Tehran time."""
    local = value.astimezone(TEHRAN)
    date_part = format_jalali_date_fa(local)
    time_fa = to_persian_digits(local.strftime("%H:%M"))
    return f"{date_part}، {time_fa}"


# Compatibility aliases.
jalali_to_gregorian = parse_jalali_date
gregorian_to_jalali = format_jalali_date