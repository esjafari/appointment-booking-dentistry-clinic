import datetime

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from apps.appointments.models import Appointment
from apps.businesses.models import Business
from apps.common.jalali import (
    TEHRAN,
    format_jalali_date,
    iranian_weekday,
    parse_jalali_date,
)
from apps.scheduling.models import BlockedTime, DayOff, WorkingHour
from apps.services.models import Service

User = get_user_model()


def setup_working_hours(business, weekday=0, start="09:00", end="12:00"):
    WorkingHour.objects.create(
        business=business,
        weekday=weekday,
        start_time=datetime.time.fromisoformat(start),
        end_time=datetime.time.fromisoformat(end),
    )


class TestSlots(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.owner = User.objects.create_user(
            email="owner@test.com", password="pass12345", full_name="Owner", role="owner"
        )
        self.approved_business = Business.objects.create(
            owner=self.owner,
            name="Approved Biz",
            description="desc",
            address="addr",
            phone="123",
            status=Business.Status.APPROVED,
        )
        self.service = Service.objects.create(
            business=self.approved_business,
            name="Slot Svc",
            description="d",
            duration_minutes=30,
            price=100,
            is_active=True,
        )

    def tearDown(self):
        cache.clear()

    def test_slots_generated_from_working_hours(self):
        future_date = "1406-01-01"
        gregorian = parse_jalali_date(future_date)
        wh_day = iranian_weekday(gregorian)
        setup_working_hours(self.approved_business, weekday=wh_day, start="09:00", end="10:30")
        resp = self.client.get(
            f"/api/v1/services/{self.service.pk}/slots/?date={future_date}"
        )
        self.assertEqual(resp.status_code, 200)
        slots = resp.data["slots"]
        self.assertEqual(len(slots), 3)

    def test_dayoff_returns_empty(self):
        future_date = "1406-01-02"
        gregorian = parse_jalali_date(future_date)
        wh_day = iranian_weekday(gregorian)
        setup_working_hours(self.approved_business, weekday=wh_day, start="09:00", end="12:00")
        DayOff.objects.create(business=self.approved_business, date=gregorian)
        resp = self.client.get(
            f"/api/v1/services/{self.service.pk}/slots/?date={future_date}"
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["slots"], [])

    def test_blocked_time_removes_slots(self):
        future_date = "1406-01-03"
        gregorian = parse_jalali_date(future_date)
        wh_day = iranian_weekday(gregorian)
        setup_working_hours(self.approved_business, weekday=wh_day, start="09:00", end="12:00")
        bs = datetime.datetime.combine(gregorian, datetime.time(9, 30), tzinfo=TEHRAN)
        be = datetime.datetime.combine(gregorian, datetime.time(10, 0), tzinfo=TEHRAN)
        BlockedTime.objects.create(business=self.approved_business, start_time=bs, end_time=be)
        resp = self.client.get(
            f"/api/v1/services/{self.service.pk}/slots/?date={future_date}"
        )
        self.assertEqual(resp.status_code, 200)
        starts = [s["start_time_jalali"].split(" ")[1] for s in resp.data["slots"]]
        self.assertNotIn("09:30", starts)

    def test_active_appointment_removes_slot(self):
        future_date = "1406-01-04"
        gregorian = parse_jalali_date(future_date)
        wh_day = iranian_weekday(gregorian)
        setup_working_hours(self.approved_business, weekday=wh_day, start="09:00", end="12:00")
        from decimal import Decimal

        start = datetime.datetime.combine(gregorian, datetime.time(9, 0), tzinfo=TEHRAN)
        end = start + datetime.timedelta(minutes=30)
        cust = User.objects.create_user(email="c@test.com", password="p", full_name="C")
        Appointment.objects.create(
            user=cust,
            business=self.approved_business,
            service=self.service,
            start_time=start,
            end_time=end,
            status=Appointment.Status.PENDING,
            price=Decimal("100"),
            duration_minutes=30,
            payment_deadline=start,
        )
        resp = self.client.get(
            f"/api/v1/services/{self.service.pk}/slots/?date={future_date}"
        )
        self.assertEqual(resp.status_code, 200)
        starts = [s["start_time_jalali"].split(" ")[1] for s in resp.data["slots"]]
        self.assertNotIn("09:00", starts)

    def test_past_slots_removed(self):
        resp = self.client.get(f"/api/v1/services/{self.service.pk}/slots/?date=1400-01-01")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["slots"], [])

    def test_invalid_jalali_date(self):
        resp = self.client.get(f"/api/v1/services/{self.service.pk}/slots/?date=1405-13-40")
        self.assertEqual(resp.status_code, 400)
        resp2 = self.client.get(f"/api/v1/services/{self.service.pk}/slots/")
        self.assertEqual(resp2.status_code, 400)

    def test_unknown_service_returns_404(self):
        resp = self.client.get("/api/v1/services/99999/slots/?date=1406-01-01")
        self.assertEqual(resp.status_code, 404)

    def test_inactive_service_returns_404(self):
        self.service.is_active = False
        self.service.save()
        resp = self.client.get(
            f"/api/v1/services/{self.service.pk}/slots/?date=1406-01-01"
        )
        self.assertEqual(resp.status_code, 404)

    def test_response_fields_and_offset(self):
        future_date = "1406-01-05"
        gregorian = parse_jalali_date(future_date)
        wh_day = iranian_weekday(gregorian)
        setup_working_hours(self.approved_business, weekday=wh_day, start="09:00", end="09:30")
        resp = self.client.get(
            f"/api/v1/services/{self.service.pk}/slots/?date={future_date}"
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["date"], gregorian.isoformat())
        self.assertEqual(resp.data["date_jalali"], future_date)
        slot = resp.data["slots"][0]
        for field in ("start_time", "end_time", "start_time_jalali", "end_time_jalali"):
            self.assertIn(field, slot)
        self.assertIn("+03:30", slot["start_time"])
        self.assertIn("+03:30", slot["end_time"])

    def test_cache_key_set(self):
        future_date = "1406-01-06"
        gregorian = parse_jalali_date(future_date)
        wh_day = iranian_weekday(gregorian)
        setup_working_hours(self.approved_business, weekday=wh_day, start="09:00", end="09:30")
        resp = self.client.get(
            f"/api/v1/services/{self.service.pk}/slots/?date={future_date}"
        )
        self.assertEqual(resp.status_code, 200)
        self.assertIsNotNone(
            cache.get(f"slots:{self.service.pk}:{gregorian.isoformat()}")
        )

    def test_tehran_weekday_used(self):
        future_date = "1406-01-01"
        gregorian = parse_jalali_date(future_date)
        wh_day = iranian_weekday(gregorian)
        setup_working_hours(self.approved_business, weekday=wh_day, start="09:00", end="09:30")
        resp = self.client.get(
            f"/api/v1/services/{self.service.pk}/slots/?date={future_date}"
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.data["slots"]), 1)
