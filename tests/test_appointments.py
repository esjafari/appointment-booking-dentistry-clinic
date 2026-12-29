import datetime
from concurrent.futures import ThreadPoolExecutor
from unittest import mock

import fakeredis
import redis
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, TransactionTestCase
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework.test import APIClient

from apps.appointments.locks import (
    _lock_key,
    acquire_lock,
    appointment_lock,
    release_lock,
)
from apps.appointments.models import Appointment
from apps.appointments import tasks
from apps.businesses.models import Business
from apps.common.jalali import (
    TEHRAN,
    format_jalali_date,
    iranian_weekday,
    parse_jalali_date,
    to_tehran_date,
)
from apps.common.messages import (
    APPOINTMENT_NOT_FOUND,
    APPOINTMENT_NOT_PENDING,
    APPOINTMENT_SLOT_NOT_AVAILABLE,
    APPOINTMENT_START_IN_PAST,
    CANNOT_CANCEL_APPOINTMENT,
    INVALID_APPOINTMENT_TRANSITION,
    INVALID_JALALI_DATE,
    PAYMENT_DEADLINE_EXPIRED,
    PERMISSION_DENIED,
    SERVICE_NOT_FOUND,
    SLOT_BEING_BOOKED,
)
from apps.scheduling.models import WorkingHour
from apps.services.models import Service

User = get_user_model()


def login(client, email, password="pass12345"):
    resp = client.post(
        "/api/v1/auth/login/",
        {"email": email, "password": password},
        format="json",
    )
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {resp.data['access']}")
    return resp


def setup_working_hours(business, weekday, start="09:00", end="12:00"):
    WorkingHour.objects.create(
        business=business,
        weekday=weekday,
        start_time=datetime.time.fromisoformat(start),
        end_time=datetime.time.fromisoformat(end),
    )


def future_date_with_wh(approved_business):
    future_date = "1406-01-10"
    gregorian = parse_jalali_date(future_date)
    wh_day = iranian_weekday(gregorian)
    setup_working_hours(approved_business, weekday=wh_day, start="09:00", end="12:00")
    return future_date, gregorian


def create_appointment(
    service,
    user,
    start_time,
    status=Appointment.Status.PENDING,
    payment_deadline=None,
    cancel_reason="",
):
    return Appointment.objects.create(
        user=user,
        business=service.business,
        service=service,
        start_time=start_time,
        end_time=start_time + datetime.timedelta(minutes=service.duration_minutes),
        status=status,
        price=service.price,
        duration_minutes=service.duration_minutes,
        payment_deadline=payment_deadline
        or timezone.now() + datetime.timedelta(minutes=15),
        cancel_reason=cancel_reason,
    )


def lock_redis_client():
    return redis.from_url(settings.REDIS_LOCK_URL)


def get_ids(api_client, url="/api/v1/appointments/"):
    resp = api_client.get(url)
    assert resp.status_code == 200
    assert set(resp.data.keys()) == {"count", "next", "previous", "results"}
    return {item["id"] for item in resp.data["results"]}


class _AppointmentBase:
    """Shared setup for appointment tests."""

    def _create_users_and_business(self):
        self.superuser = User.objects.create_superuser(
            email="admin@test.com", password="pass12345", full_name="Admin"
        )
        self.owner = User.objects.create_user(
            email="owner@test.com", password="pass12345", full_name="Owner", role="owner"
        )
        self.other_owner = User.objects.create_user(
            email="owner2@test.com", password="pass12345", full_name="Owner2", role="owner"
        )
        self.customer = User.objects.create_user(
            email="cust@test.com", password="pass12345", full_name="Customer"
        )
        self.other_customer = User.objects.create_user(
            email="cust2@test.com", password="pass12345", full_name="Customer2"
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
            name="Appt Svc",
            description="d",
            duration_minutes=30,
            price=100,
            is_active=True,
        )

    def _start_patches(self):
        self._patches = [
            mock.patch("apps.appointments.tasks.send_booking_confirmation_email.delay"),
            mock.patch("apps.appointments.tasks.send_appointment_reminder.apply_async"),
            mock.patch("apps.appointments.tasks.send_status_change_email.delay"),
        ]
        for p in self._patches:
            p.start()
        self.addCleanup(self._stop_patches)
        self.addCleanup(cache.clear)

    def _stop_patches(self):
        for p in getattr(self, "_patches", []):
            p.stop()


class TestAppointments(TestCase, _AppointmentBase):
    def setUp(self):
        cache.clear()
        self._create_users_and_business()
        self.client = APIClient()
        self._start_patches()

    # ---- booking ----
    def test_booking_valid_slot(self):
        future_date, gregorian = future_date_with_wh(self.approved_business)
        start = datetime.datetime.combine(gregorian, datetime.time(9, 0), tzinfo=TEHRAN)
        start_iso = start.isoformat()
        lock_key = _lock_key(self.service.pk, start.astimezone(datetime.timezone.utc))
        lock_redis_client().delete(lock_key)

        login(self.client, "cust@test.com")
        resp = self.client.post(
            "/api/v1/appointments/",
            {"service": self.service.pk, "start_time": start_iso, "note": "hi"},
            format="json",
        )
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.data["status"], "PENDING")
        created = parse_datetime(resp.data["created_at"])
        deadline = parse_datetime(resp.data["payment_deadline"])
        self.assertIsNotNone(created)
        self.assertIsNotNone(deadline)
        delta = deadline - created
        self.assertLess(abs(delta - datetime.timedelta(minutes=15)), datetime.timedelta(seconds=5))
        self.assertIsNone(lock_redis_client().get(lock_key))

    def test_booking_same_slot_twice(self):
        future_date, gregorian = future_date_with_wh(self.approved_business)
        start = datetime.datetime.combine(gregorian, datetime.time(9, 0), tzinfo=TEHRAN)
        start_iso = start.isoformat()
        lock_key = _lock_key(self.service.pk, start.astimezone(datetime.timezone.utc))
        lock_redis_client().delete(lock_key)

        login(self.client, "cust@test.com")
        resp1 = self.client.post(
            "/api/v1/appointments/",
            {"service": self.service.pk, "start_time": start_iso},
            format="json",
        )
        self.assertEqual(resp1.status_code, 201)
        self.assertIsNone(lock_redis_client().get(lock_key))

        self.client.credentials()
        login(self.client, "cust2@test.com")
        resp2 = self.client.post(
            "/api/v1/appointments/",
            {"service": self.service.pk, "start_time": start_iso},
            format="json",
        )
        self.assertEqual(resp2.status_code, 409)
        self.assertEqual(resp2.data["detail"], SLOT_BEING_BOOKED)
        self.assertIsNone(lock_redis_client().get(lock_key))

    def test_lock_released(self):
        server = fakeredis.FakeServer()
        fake = fakeredis.FakeRedis(server=server)
        start = datetime.datetime(2026, 1, 1, 0, 0, tzinfo=datetime.timezone.utc)

        client, key, token = acquire_lock(1, start, redis_client=fake)
        self.assertIsNotNone(client)
        self.assertIsNotNone(fake.get(key))
        release_lock(client, key, "wrong-token")
        self.assertIsNotNone(fake.get(key))
        release_lock(client, key, token)
        self.assertIsNone(fake.get(key))

        fake.set("lock:appointment:2:2026-01-01T00:00:00+00:00", "x")
        c, k, t = acquire_lock(2, start, redis_client=fake)
        self.assertIsNone(c)

    def test_pay_and_deadline(self):
        future_date, gregorian = future_date_with_wh(self.approved_business)
        start = datetime.datetime.combine(gregorian, datetime.time(9, 0), tzinfo=TEHRAN)
        start_iso = start.isoformat()
        login(self.client, "cust@test.com")
        resp = self.client.post(
            "/api/v1/appointments/",
            {"service": self.service.pk, "start_time": start_iso},
            format="json",
        )
        appt_id = resp.data["id"]
        resp = self.client.post(f"/api/v1/appointments/{appt_id}/pay/", {}, format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["status"], "CONFIRMED")

        resp = self.client.post(f"/api/v1/appointments/{appt_id}/pay/", {}, format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.data["detail"], APPOINTMENT_NOT_PENDING)

        resp = self.client.post(
            "/api/v1/appointments/",
            {
                "service": self.service.pk,
                "start_time": datetime.datetime.combine(
                    gregorian, datetime.time(9, 30), tzinfo=TEHRAN
                ).isoformat(),
            },
            format="json",
        )
        appt_id2 = resp.data["id"]
        a = Appointment.objects.get(pk=appt_id2)
        a.payment_deadline = timezone.now() - datetime.timedelta(minutes=1)
        a.save(update_fields=["payment_deadline"])
        resp = self.client.post(f"/api/v1/appointments/{appt_id2}/pay/", {}, format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.data["detail"], PAYMENT_DEADLINE_EXPIRED)

    def test_cancel_rules(self):
        future_date, gregorian = future_date_with_wh(self.approved_business)
        start = datetime.datetime.combine(gregorian, datetime.time(9, 0), tzinfo=TEHRAN)
        start_iso = start.isoformat()
        login(self.client, "cust@test.com")
        resp = self.client.post(
            "/api/v1/appointments/",
            {"service": self.service.pk, "start_time": start_iso},
            format="json",
        )
        appt_id = resp.data["id"]
        resp = self.client.post(
            f"/api/v1/appointments/{appt_id}/cancel/",
            {"cancel_reason": "busy"},
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["status"], "CANCELLED")

        resp2 = self.client.post(
            "/api/v1/appointments/",
            {
                "service": self.service.pk,
                "start_time": datetime.datetime.combine(
                    gregorian, datetime.time(9, 30), tzinfo=TEHRAN
                ).isoformat(),
            },
            format="json",
        )
        appt_id2 = resp2.data["id"]
        a = Appointment.objects.get(pk=appt_id2)
        a.start_time = timezone.now() - datetime.timedelta(hours=1)
        a.end_time = a.start_time + datetime.timedelta(minutes=30)
        a.save(update_fields=["start_time", "end_time"])
        resp = self.client.post(f"/api/v1/appointments/{appt_id2}/cancel/", {}, format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.data["detail"], CANNOT_CANCEL_APPOINTMENT)

    def test_transitions(self):
        future_date, gregorian = future_date_with_wh(self.approved_business)
        c = APIClient()
        login(c, "cust@test.com")
        start = datetime.datetime.combine(gregorian, datetime.time(9, 0), tzinfo=TEHRAN)
        resp = c.post(
            "/api/v1/appointments/",
            {"service": self.service.pk, "start_time": start.isoformat()},
            format="json",
        )
        appt_id = resp.data["id"]

        login(self.client, "owner@test.com")
        resp = self.client.post(f"/api/v1/appointments/{appt_id}/confirm/", {}, format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["status"], "CONFIRMED")

        resp = self.client.post(f"/api/v1/appointments/{appt_id}/confirm/", {}, format="json")
        self.assertEqual(resp.status_code, 400)

        resp = self.client.post(
            f"/api/v1/appointments/{appt_id}/reject/", {"reason": "no"}, format="json"
        )
        self.assertEqual(resp.status_code, 400)

        resp = self.client.post(f"/api/v1/appointments/{appt_id}/complete/", {}, format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.data["detail"], INVALID_APPOINTMENT_TRANSITION)
        resp = self.client.post(f"/api/v1/appointments/{appt_id}/no-show/", {}, format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.data["detail"], INVALID_APPOINTMENT_TRANSITION)

        past_start = timezone.now() - datetime.timedelta(hours=2)
        past_complete = create_appointment(
            self.service, self.customer, past_start, status=Appointment.Status.CONFIRMED
        )
        resp = self.client.post(
            f"/api/v1/appointments/{past_complete.pk}/complete/", {}, format="json"
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["status"], "COMPLETED")

        resp = self.client.post(
            f"/api/v1/appointments/{past_complete.pk}/complete/", {}, format="json"
        )
        self.assertEqual(resp.status_code, 400)

        past_start2 = timezone.now() - datetime.timedelta(hours=3)
        past_no_show = create_appointment(
            self.service, self.customer, past_start2, status=Appointment.Status.CONFIRMED
        )
        resp = self.client.post(
            f"/api/v1/appointments/{past_no_show.pk}/no-show/", {}, format="json"
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["status"], "NO_SHOW")

        c2 = APIClient()
        login(c2, "cust@test.com")
        start2 = datetime.datetime.combine(gregorian, datetime.time(9, 30), tzinfo=TEHRAN)
        resp = c2.post(
            "/api/v1/appointments/",
            {"service": self.service.pk, "start_time": start2.isoformat()},
            format="json",
        )
        appt_id2 = resp.data["id"]
        login(self.client, "owner@test.com")
        resp = self.client.post(
            f"/api/v1/appointments/{appt_id2}/reject/", {"reason": "no"}, format="json"
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["status"], "REJECTED")

        resp = self.client.post(f"/api/v1/appointments/{appt_id2}/cancel/", {}, format="json")
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.data["detail"], INVALID_APPOINTMENT_TRANSITION)

    def test_list_filters_and_permissions(self):
        future_date, gregorian = future_date_with_wh(self.approved_business)
        start1 = datetime.datetime.combine(gregorian, datetime.time(9, 0), tzinfo=TEHRAN)
        start2 = datetime.datetime.combine(gregorian, datetime.time(9, 30), tzinfo=TEHRAN)

        c = APIClient()
        login(c, "cust@test.com")
        r = c.post(
            "/api/v1/appointments/",
            {"service": self.service.pk, "start_time": start1.isoformat()},
            format="json",
        )
        appt1 = r.data["id"]

        c2 = APIClient()
        login(c2, "cust2@test.com")
        r = c2.post(
            "/api/v1/appointments/",
            {"service": self.service.pk, "start_time": start2.isoformat()},
            format="json",
        )
        appt2 = r.data["id"]

        login(self.client, "owner@test.com")
        resp = self.client.post(f"/api/v1/appointments/{appt2}/cancel/", {}, format="json")
        self.assertEqual(resp.status_code, 200)

        self.assertEqual(get_ids(c), {appt1})
        self.assertEqual(get_ids(c2), {appt2})
        login(self.client, "owner@test.com")
        self.assertEqual(get_ids(self.client), {appt1, appt2})
        admin = APIClient()
        login(admin, "admin@test.com")
        self.assertEqual(get_ids(admin), {appt1, appt2})
        other = APIClient()
        login(other, "owner2@test.com")
        self.assertEqual(get_ids(other), set())

        self.assertEqual(get_ids(admin, "/api/v1/appointments/?status=PENDING"), {appt1})
        self.assertEqual(get_ids(admin, "/api/v1/appointments/?status=CANCELLED"), {appt2})
        self.assertEqual(
            get_ids(admin, f"/api/v1/appointments/?service={self.service.pk}"),
            {appt1, appt2},
        )
        jalali = format_jalali_date(gregorian)
        self.assertEqual(
            get_ids(admin, f"/api/v1/appointments/?date={jalali}"), {appt1, appt2}
        )

        resp = admin.get("/api/v1/appointments/?date=1405-13-40")
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.data["detail"], INVALID_JALALI_DATE)

    def test_detail_permission(self):
        future_date, gregorian = future_date_with_wh(self.approved_business)
        start = datetime.datetime.combine(gregorian, datetime.time(9, 0), tzinfo=TEHRAN)
        c = APIClient()
        login(c, "cust@test.com")
        r = c.post(
            "/api/v1/appointments/",
            {"service": self.service.pk, "start_time": start.isoformat()},
            format="json",
        )
        appt_id = r.data["id"]

        c2 = APIClient()
        login(c2, "cust2@test.com")
        resp = c2.get(f"/api/v1/appointments/{appt_id}/")
        self.assertEqual(resp.status_code, 403)

        login(self.client, "owner@test.com")
        resp = self.client.get(f"/api/v1/appointments/{appt_id}/")
        self.assertEqual(resp.status_code, 200)

        admin = APIClient()
        login(admin, "admin@test.com")
        resp = admin.get(f"/api/v1/appointments/{appt_id}/")
        self.assertEqual(resp.status_code, 200)

        resp = admin.get("/api/v1/appointments/999999/")
        self.assertEqual(resp.status_code, 404)
        self.assertEqual(resp.data["detail"], APPOINTMENT_NOT_FOUND)

    def test_action_permission_denials(self):
        start = timezone.now() + datetime.timedelta(days=2)
        appointment = create_appointment(self.service, self.customer, start)

        c2 = APIClient()
        login(c2, "cust2@test.com")
        resp = c2.post(f"/api/v1/appointments/{appointment.pk}/pay/", {}, format="json")
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(resp.data["detail"], PERMISSION_DENIED)

        o = APIClient()
        login(o, "owner@test.com")
        resp = o.post(f"/api/v1/appointments/{appointment.pk}/pay/", {}, format="json")
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(resp.data["detail"], PERMISSION_DENIED)

        cust = APIClient()
        login(cust, "cust@test.com")
        for action in ("confirm", "reject", "complete", "no-show"):
            resp = cust.post(
                f"/api/v1/appointments/{appointment.pk}/{action}/", {}, format="json"
            )
            self.assertEqual(resp.status_code, 403)
            self.assertEqual(resp.data["detail"], PERMISSION_DENIED)

        other = APIClient()
        login(other, "owner2@test.com")
        for action in ("confirm", "reject", "complete", "no-show", "cancel"):
            resp = other.post(
                f"/api/v1/appointments/{appointment.pk}/{action}/", {}, format="json"
            )
            self.assertEqual(resp.status_code, 403)
            self.assertEqual(resp.data["detail"], PERMISSION_DENIED)

        resp = c2.post(f"/api/v1/appointments/{appointment.pk}/cancel/", {}, format="json")
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(resp.data["detail"], PERMISSION_DENIED)

        admin = APIClient()
        login(admin, "admin@test.com")
        resp = admin.post(
            f"/api/v1/appointments/{appointment.pk}/confirm/", {}, format="json"
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["status"], "CONFIRMED")

    def test_booking_non_bookable_or_past(self):
        future_date, gregorian = future_date_with_wh(self.approved_business)
        start = datetime.datetime.combine(gregorian, datetime.time(13, 0), tzinfo=TEHRAN)
        login(self.client, "cust@test.com")
        resp = self.client.post(
            "/api/v1/appointments/",
            {"service": self.service.pk, "start_time": start.isoformat()},
            format="json",
        )
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.data["detail"], APPOINTMENT_SLOT_NOT_AVAILABLE)

        past_start = datetime.datetime(2020, 1, 1, 9, 0, tzinfo=TEHRAN)
        resp = self.client.post(
            "/api/v1/appointments/",
            {"service": self.service.pk, "start_time": past_start.isoformat()},
            format="json",
        )
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.data["detail"], APPOINTMENT_START_IN_PAST)

    def test_booking_unknown_inactive_service(self):
        future_date, gregorian = future_date_with_wh(self.approved_business)
        start = datetime.datetime.combine(gregorian, datetime.time(9, 0), tzinfo=TEHRAN)
        login(self.client, "cust@test.com")
        resp = self.client.post(
            "/api/v1/appointments/",
            {"service": 99999, "start_time": start.isoformat()},
            format="json",
        )
        self.assertEqual(resp.status_code, 404)
        self.assertEqual(resp.data["detail"], SERVICE_NOT_FOUND)

        self.service.is_active = False
        self.service.save()
        resp = self.client.post(
            "/api/v1/appointments/",
            {"service": self.service.pk, "start_time": start.isoformat()},
            format="json",
        )
        self.assertEqual(resp.status_code, 404)
        self.assertEqual(resp.data["detail"], SERVICE_NOT_FOUND)

        self.service.is_active = True
        self.service.save()
        biz = self.service.business
        biz.status = Business.Status.PENDING
        biz.save()
        resp = self.client.post(
            "/api/v1/appointments/",
            {"service": self.service.pk, "start_time": start.isoformat()},
            format="json",
        )
        self.assertEqual(resp.status_code, 404)
        self.assertEqual(resp.data["detail"], SERVICE_NOT_FOUND)

    def test_lock_context_manager(self):
        server = fakeredis.FakeServer()
        fake = fakeredis.FakeRedis(server=server)
        dt = datetime.datetime(2026, 1, 1, 0, 0, tzinfo=datetime.timezone.utc)
        with appointment_lock(5, dt, redis_client=fake) as lock:
            self.assertTrue(lock.acquired)
            self.assertIsNotNone(fake.get(lock.key))
        self.assertIsNone(fake.get(f"lock:appointment:5:{dt.isoformat()}"))

        fake.set("lock:appointment:6:2026-01-01T00:00:00+00:00", "x")
        with appointment_lock(6, dt, redis_client=fake) as lock:
            self.assertFalse(lock.acquired)

    def test_booking_day_off_and_blocked_time(self):
        future_date, gregorian = future_date_with_wh(self.approved_business)
        from apps.scheduling.models import DayOff, BlockedTime

        login(self.client, "cust@test.com")
        start = datetime.datetime.combine(gregorian, datetime.time(9, 0), tzinfo=TEHRAN)
        start_iso = start.isoformat()

        DayOff.objects.create(business=self.approved_business, date=gregorian)
        resp = self.client.post(
            "/api/v1/appointments/",
            {"service": self.service.pk, "start_time": start_iso},
            format="json",
        )
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.data["detail"], APPOINTMENT_SLOT_NOT_AVAILABLE)

        DayOff.objects.all().delete()

        bs = datetime.datetime.combine(gregorian, datetime.time(9, 0), tzinfo=TEHRAN)
        be = bs + datetime.timedelta(minutes=30)
        BlockedTime.objects.create(business=self.approved_business, start_time=bs, end_time=be)
        resp = self.client.post(
            "/api/v1/appointments/",
            {"service": self.service.pk, "start_time": start_iso},
            format="json",
        )
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.data["detail"], APPOINTMENT_SLOT_NOT_AVAILABLE)

    def test_api_persian_message_offset_and_utc(self):
        future_date, gregorian = future_date_with_wh(self.approved_business)
        resp = self.client.get(f"/api/v1/services/{self.service.pk}/slots/?date=1405-13-40")
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.data["detail"], INVALID_JALALI_DATE)

        login(self.client, "cust@test.com")
        past_start = datetime.datetime(2020, 1, 1, 9, 0, tzinfo=TEHRAN)
        resp = self.client.post(
            "/api/v1/appointments/",
            {"service": self.service.pk, "start_time": past_start.isoformat()},
            format="json",
        )
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(resp.data["detail"], APPOINTMENT_START_IN_PAST)

        start = datetime.datetime.combine(gregorian, datetime.time(9, 0), tzinfo=TEHRAN)
        resp = self.client.post(
            "/api/v1/appointments/",
            {"service": self.service.pk, "start_time": start.isoformat()},
            format="json",
        )
        self.assertEqual(resp.status_code, 201)
        self.assertIn("+03:30", resp.data["start_time"])
        appt = Appointment.objects.get(pk=resp.data["id"])
        self.assertEqual(appt.start_time.utcoffset().total_seconds(), 0)


class TestAppointmentsTransaction(TransactionTestCase, _AppointmentBase):
    def setUp(self):
        cache.clear()
        self._create_users_and_business()
        self.client = APIClient()
        self._start_patches()

    def tearDown(self):
        cache.clear()

    def test_concurrency_one_appointment(self):
        future_date, gregorian = future_date_with_wh(self.approved_business)
        start = datetime.datetime.combine(gregorian, datetime.time(9, 0), tzinfo=TEHRAN)
        start_iso = start.isoformat()

        statuses = []
        errors = []

        def book(email):
            try:
                from django.db import connections

                c = APIClient()
                r = c.post(
                    "/api/v1/auth/login/",
                    {"email": email, "password": "pass12345"},
                    format="json",
                )
                c.credentials(HTTP_AUTHORIZATION=f"Bearer {r.data['access']}")
                resp = c.post(
                    "/api/v1/appointments/",
                    {"service": self.service.pk, "start_time": start_iso},
                    format="json",
                )
                statuses.append(resp.status_code)
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as ex:
            futures = [ex.submit(book, "cust@test.com"), ex.submit(book, "cust2@test.com")]
            for future in futures:
                future.result()

        self.assertEqual(errors, [])
        self.assertEqual(sorted(statuses), [201, 409])
        count = Appointment.objects.filter(service=self.service, start_time=start).count()
        self.assertEqual(count, 1)

    def test_slot_cache_invalidated(self):
        future_date, gregorian = future_date_with_wh(self.approved_business)
        resp = self.client.get(f"/api/v1/services/{self.service.pk}/slots/?date={future_date}")
        self.assertIsNotNone(cache.get(f"slots:{self.service.pk}:{gregorian.isoformat()}"))

        login(self.client, "cust@test.com")
        start = datetime.datetime.combine(gregorian, datetime.time(9, 0), tzinfo=TEHRAN)
        resp = self.client.post(
            "/api/v1/appointments/",
            {"service": self.service.pk, "start_time": start.isoformat()},
            format="json",
        )
        self.assertEqual(resp.status_code, 201)
        self.assertIsNone(cache.get(f"slots:{self.service.pk}:{gregorian.isoformat()}"))

    def test_slot_cache_invalidated_on_status_actions(self):
        base_future = timezone.now() + datetime.timedelta(days=3)

        def cache_key_for(appointment):
            return "slots:{}:{}".format(
                self.service.pk, to_tehran_date(appointment.start_time).isoformat()
            )

        cust = APIClient()
        login(cust, "cust@test.com")

        appt = create_appointment(self.service, self.customer, base_future)
        key = cache_key_for(appt)
        cache.set(key, {"slots": []}, 60)
        resp = cust.post(f"/api/v1/appointments/{appt.pk}/pay/", {}, format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertIsNone(cache.get(key))

        appt = create_appointment(
            self.service, self.customer, base_future + datetime.timedelta(hours=2)
        )
        key = cache_key_for(appt)
        cache.set(key, {"slots": []}, 60)
        login(self.client, "owner@test.com")
        resp = self.client.post(f"/api/v1/appointments/{appt.pk}/confirm/", {}, format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertIsNone(cache.get(key))

        appt = create_appointment(
            self.service, self.customer, base_future + datetime.timedelta(hours=4)
        )
        key = cache_key_for(appt)
        cache.set(key, {"slots": []}, 60)
        resp = self.client.post(
            f"/api/v1/appointments/{appt.pk}/reject/", {"reason": "no"}, format="json"
        )
        self.assertEqual(resp.status_code, 200)
        self.assertIsNone(cache.get(key))

        appt = create_appointment(
            self.service,
            self.customer,
            base_future + datetime.timedelta(hours=6),
        )
        key = cache_key_for(appt)
        cache.set(key, {"slots": []}, 60)
        resp = cust.post(
            f"/api/v1/appointments/{appt.pk}/cancel/", {"cancel_reason": "busy"}, format="json"
        )
        self.assertEqual(resp.status_code, 200)
        self.assertIsNone(cache.get(key))

        past = timezone.now() - datetime.timedelta(hours=1)
        appt = create_appointment(
            self.service, self.customer, past, status=Appointment.Status.CONFIRMED
        )
        key = cache_key_for(appt)
        cache.set(key, {"slots": []}, 60)
        login(self.client, "owner@test.com")
        resp = self.client.post(f"/api/v1/appointments/{appt.pk}/complete/", {}, format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertIsNone(cache.get(key))

        past2 = timezone.now() - datetime.timedelta(hours=2)
        appt = create_appointment(
            self.service, self.customer, past2, status=Appointment.Status.CONFIRMED
        )
        key = cache_key_for(appt)
        cache.set(key, {"slots": []}, 60)
        resp = self.client.post(f"/api/v1/appointments/{appt.pk}/no-show/", {}, format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertIsNone(cache.get(key))

    def test_cancel_makes_slot_bookable_again(self):
        future_date, gregorian = future_date_with_wh(self.approved_business)
        start = datetime.datetime.combine(gregorian, datetime.time(9, 0), tzinfo=TEHRAN)
        start_iso = start.isoformat()
        login(self.client, "cust@test.com")

        resp = self.client.post(
            "/api/v1/appointments/",
            {"service": self.service.pk, "start_time": start_iso},
            format="json",
        )
        self.assertEqual(resp.status_code, 201)
        appt_id = resp.data["id"]

        self.client.get(f"/api/v1/services/{self.service.pk}/slots/?date={future_date}")
        key = f"slots:{self.service.pk}:{gregorian.isoformat()}"
        self.assertIsNotNone(cache.get(key))

        resp = self.client.post(
            f"/api/v1/appointments/{appt_id}/cancel/", {"cancel_reason": "busy"}, format="json"
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["status"], "CANCELLED")
        self.assertIsNone(cache.get(key))

        resp = self.client.post(
            "/api/v1/appointments/",
            {"service": self.service.pk, "start_time": start_iso},
            format="json",
        )
        self.assertEqual(resp.status_code, 201)
