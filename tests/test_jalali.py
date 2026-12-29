import datetime

from django.test import SimpleTestCase

from apps.common.jalali import (
    TEHRAN,
    format_jalali_date,
    format_jalali_datetime,
    gregorian_to_jalali,
    iranian_weekday,
    jalali_to_gregorian,
    parse_jalali_date,
    to_tehran_date,
)


class TestJalali(SimpleTestCase):
    def test_roundtrip_normal(self):
        gregorian = parse_jalali_date("1405-10-01")
        self.assertEqual(format_jalali_date(gregorian), "1405-10-01")
        self.assertEqual(jalali_to_gregorian("1405-10-01"), gregorian)
        self.assertEqual(gregorian_to_jalali(gregorian), "1405-10-01")

    def test_nowruz_boundary(self):
        last_day = parse_jalali_date("1404-12-29")
        next_day = last_day + datetime.timedelta(days=1)
        self.assertEqual(format_jalali_date(next_day), "1405-01-01")

    def test_leap_year_1403(self):
        gregorian = parse_jalali_date("1403-12-30")
        self.assertEqual(format_jalali_date(gregorian), "1403-12-30")

    def test_invalid_dates(self):
        for value in ("1405-13-40", "1404-12-30"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    parse_jalali_date(value)
        with self.assertRaises(ValueError):
            parse_jalali_date("1405-10-01-")
        with self.assertRaises(ValueError):
            parse_jalali_date("۱۴۰۵-۱۰-۰۱")

    def test_iranian_weekday_and_tehran_day(self):
        date_value = datetime.date(2026, 3, 21)
        self.assertEqual(
            iranian_weekday(date_value), (date_value.weekday() + 2) % 7
        )

        from zoneinfo import ZoneInfo

        utc = ZoneInfo("UTC")
        late = datetime.datetime(2026, 3, 20, 22, 0, tzinfo=utc)
        self.assertEqual(to_tehran_date(late), datetime.date(2026, 3, 21))
        self.assertEqual(
            iranian_weekday(late),
            (datetime.date(2026, 3, 21).weekday() + 2) % 7,
        )

    def test_format_jalali_datetime(self):
        dt = datetime.datetime(2026, 3, 21, 9, 30, tzinfo=TEHRAN)
        self.assertEqual(format_jalali_datetime(dt), "1405-01-01 09:30")
