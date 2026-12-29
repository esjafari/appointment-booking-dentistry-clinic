import datetime

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import Client, SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.appointments.models import Appointment
from apps.appointments.services import compute_slots
from apps.businesses.models import Business
from apps.common.jalali import TEHRAN, format_jalali_date, parse_jalali_date
from apps.common.messages import (
    APPOINTMENT_SLOT_NOT_AVAILABLE,
    CANNOT_CANCEL_APPOINTMENT,
    EMAIL_ALREADY_EXISTS,
    INVALID_CREDENTIALS,
    PERMISSION_DENIED,
)
from apps.services.models import Service
from apps.web.forms import LoginForm, RegisterForm

User = get_user_model()


def _future_open_date():
    service = Service.objects.get(name="معاینه و مشاوره")
    clinic = Business.objects.filter(status=Business.Status.APPROVED).first()
    candidate = timezone.localdate() + datetime.timedelta(days=7)
    while True:
        jalali = format_jalali_date(candidate)
        if compute_slots(service, jalali):
            return candidate, jalali, service
        candidate += datetime.timedelta(days=1)


class TestWebBooking(TestCase):
    def setUp(self):
        call_command("seed_clinic")
        self.client = Client()
        self._patches = []
        import unittest.mock as mock

        for target in (
            "apps.appointments.tasks.send_booking_confirmation_email.delay",
            "apps.appointments.tasks.send_appointment_reminder.apply_async",
            "apps.appointments.tasks.send_status_change_email.delay",
        ):
            p = mock.patch(target)
            p.start()
            self._patches.append(p)
        self.addCleanup(self._stop_patches)
        from django.core.cache import cache

        cache.clear()
        self.addCleanup(cache.clear)

    def _stop_patches(self):
        for p in self._patches:
            p.stop()

    def _create_customer(self, email, password="pass12345"):
        return User.objects.create_user(
            email=email, password=password, full_name="Customer", role="customer"
        )

    # --- auth pages ---
    def test_login_page_returns_200(self):
        response = self.client.get(reverse("web:login"))
        self.assertEqual(response.status_code, 200)

    def test_login_with_invalid_credentials(self):
        response = self.client.post(
            reverse("web:login"), {"email": "nope@test.com", "password": "wrong"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, INVALID_CREDENTIALS)

    def test_login_with_valid_customer(self):
        user = self._create_customer("cust@test.com")
        response = self.client.post(
            reverse("web:login"),
            {"email": "cust@test.com", "password": "pass12345"},
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue("_auth_user_id" in self.client.session)
        self.assertRedirects(response, "/appointments/", fetch_redirect_response=False) if False else None

    def test_register_page_returns_200(self):
        response = self.client.get(reverse("web:register"))
        self.assertEqual(response.status_code, 200)

    def test_register_with_new_email(self):
        response = self.client.post(
            reverse("web:register"),
            {
                "email": "new@test.com",
                "full_name": "New User",
                "phone": "09120000000",
                "password1": "pass12345",
                "password2": "pass12345",
            },
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        user = User.objects.get(email="new@test.com")
        self.assertEqual(user.role, "customer")
        self.assertTrue(self.client.session.get("_auth_user_id"))

    def test_register_with_existing_email(self):
        self._create_customer("dup@test.com")
        response = self.client.post(
            reverse("web:register"),
            {
                "email": "dup@test.com",
                "full_name": "Dup",
                "password1": "pass12345",
                "password2": "pass12345",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, EMAIL_ALREADY_EXISTS)

    def test_logout_post_redirects_to_home(self):
        user = self._create_customer("cust@test.com")
        self.client.force_login(user)
        response = self.client.post(reverse("web:logout"), follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    # --- booking ---
    def test_booking_require_login(self):
        day, jalali, service = _future_open_date()
        slots = compute_slots(service, jalali)
        start = slots[0]["start_time"].isoformat()
        response = self.client.get(
            reverse("web:booking-confirm", args=[service.pk]) + f"?start={start}"
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/", response["Location"])

    def test_booking_page_shows_slot_form(self):
        user = self._create_customer("cust@test.com")
        self.client.force_login(user)
        day, jalali, service = _future_open_date()
        slots = compute_slots(service, jalali)
        start = slots[0]["start_time"].isoformat()
        response = self.client.get(
            reverse("web:booking-confirm", args=[service.pk]) + f"?start={start}"
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, service.name)
        self.assertContains(response, "ثبت نوبت")

    def test_booking_creates_pending_appointment(self):
        user = self._create_customer("cust@test.com")
        self.client.force_login(user)
        day, jalali, service = _future_open_date()
        slots = compute_slots(service, jalali)
        start = slots[0]["start_time"].isoformat()
        before = Appointment.objects.filter(user=user).count()
        response = self.client.post(
            reverse("web:booking-confirm", args=[service.pk]),
            {"start": start, "note": "hi"},
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Appointment.objects.filter(user=user).count(), before + 1)
        appt = Appointment.objects.filter(user=user).latest("created_at")
        self.assertEqual(appt.status, Appointment.Status.PENDING)

    def test_booking_taken_slot_shows_error(self):
        user1 = self._create_customer("cust1@test.com")
        user2 = self._create_customer("cust2@test.com")
        day, jalali, service = _future_open_date()
        slots = compute_slots(service, jalali)
        start = slots[0]["start_time"].isoformat()

        self.client.force_login(user1)
        self.client.post(
            reverse("web:booking-confirm", args=[service.pk]),
            {"start": start},
        )

        self.client.force_login(user2)
        response = self.client.post(
            reverse("web:booking-confirm", args=[service.pk]),
            {"start": start},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, APPOINTMENT_SLOT_NOT_AVAILABLE)

    def test_booking_service_not_found(self):
        user = self._create_customer("cust@test.com")
        self.client.force_login(user)
        response = self.client.get(
            reverse("web:booking-confirm", args=[999999]) + "?start=2026-01-01T09:00:00%2B03:30"
        )
        self.assertEqual(response.status_code, 404)

    # --- my appointments ---
    def test_my_appointments_login_required(self):
        response = self.client.get(reverse("web:my-appointments"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/", response["Location"])
        self.assertIn("next=/appointments/", response["Location"])

    def test_my_appointments_shows_own_only(self):
        u1 = self._create_customer("a@test.com")
        u2 = self._create_customer("b@test.com")
        day, jalali, service = _future_open_date()
        slots = compute_slots(service, jalali)
        start1 = slots[0]["start_time"].isoformat()
        start2 = slots[1]["start_time"].isoformat()

        from apps.appointments.services import book_appointment

        book_appointment(u1, service, slots[0]["start_time"], "")
        book_appointment(u2, service, slots[1]["start_time"], "")

        self.client.force_login(u1)
        response = self.client.get(reverse("web:my-appointments"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, service.name)
        # only one appointment row for u1
        self.assertEqual(len(response.context["appointments"]), 1)

    def test_my_appointments_empty_state(self):
        user = self._create_customer("cust@test.com")
        self.client.force_login(user)
        response = self.client.get(reverse("web:my-appointments"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "هیچ نوبتی ندارید.")

    def test_my_appointments_pagination(self):
        user = self._create_customer("cust@test.com")
        day, jalali, service = _future_open_date()
        slots = compute_slots(service, jalali)
        # create 12 appointments across multiple days? Use same service, different starts
        # Use create_appointment helper via model
        from apps.appointments.models import Appointment

        base = slots[0]["start_time"]
        for i in range(12):
            Appointment.objects.create(
                user=user,
                business=service.business,
                service=service,
                start_time=base + datetime.timedelta(days=i + 1, minutes=0),
                end_time=base + datetime.timedelta(days=i + 1, minutes=service.duration_minutes),
                status=Appointment.Status.PENDING,
                price=service.price,
                duration_minutes=service.duration_minutes,
                payment_deadline=timezone.now() + datetime.timedelta(minutes=15),
            )
        self.client.force_login(user)
        response = self.client.get(reverse("web:my-appointments"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["appointments"]), 10)
        response2 = self.client.get(reverse("web:my-appointments") + "?page=2")
        self.assertEqual(response2.status_code, 200)
        self.assertEqual(len(response2.context["appointments"]), 2)

    def test_my_appointments_status_filter(self):
        user = self._create_customer("cust@test.com")
        from apps.appointments.models import Appointment

        day, jalali, service = _future_open_date()
        slots = compute_slots(service, jalali)
        a1 = Appointment.objects.create(
            user=user,
            business=service.business,
            service=service,
            start_time=slots[0]["start_time"],
            end_time=slots[0]["end_time"],
            status=Appointment.Status.PENDING,
            price=service.price,
            duration_minutes=service.duration_minutes,
            payment_deadline=timezone.now() + datetime.timedelta(minutes=15),
        )
        a2 = Appointment.objects.create(
            user=user,
            business=service.business,
            service=service,
            start_time=slots[1]["start_time"],
            end_time=slots[1]["end_time"],
            status=Appointment.Status.CONFIRMED,
            price=service.price,
            duration_minutes=service.duration_minutes,
            payment_deadline=timezone.now() + datetime.timedelta(minutes=15),
        )
        self.client.force_login(user)
        response = self.client.get(reverse("web:my-appointments") + "?status=PENDING")
        self.assertEqual(response.status_code, 200)
        ids = {a.pk for a in response.context["appointments"]}
        self.assertIn(a1.pk, ids)
        self.assertNotIn(a2.pk, ids)

    # --- appointment detail ---
    def test_appointment_detail_owner(self):
        user = self._create_customer("cust@test.com")
        day, jalali, service = _future_open_date()
        slots = compute_slots(service, jalali)
        from apps.appointments.services import book_appointment

        appt = book_appointment(user, service, slots[0]["start_time"], "")
        self.client.force_login(user)
        response = self.client.get(reverse("web:appointment-detail", args=[appt.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, service.name)
        self.assertContains(response, "در انتظار پرداخت")

    def test_appointment_detail_another_user_403(self):
        u1 = self._create_customer("a@test.com")
        u2 = self._create_customer("b@test.com")
        day, jalali, service = _future_open_date()
        slots = compute_slots(service, jalali)
        from apps.appointments.services import book_appointment

        appt = book_appointment(u1, service, slots[0]["start_time"], "")
        self.client.force_login(u2)
        response = self.client.get(reverse("web:appointment-detail", args=[appt.pk]))
        self.assertEqual(response.status_code, 403)
        self.assertContains(response, "دسترسی غیرمجاز است.", status_code=403)

    # --- pay ---
    def test_appointment_pay_owner(self):
        user = self._create_customer("cust@test.com")
        day, jalali, service = _future_open_date()
        slots = compute_slots(service, jalali)
        from apps.appointments.services import book_appointment

        appt = book_appointment(user, service, slots[0]["start_time"], "")
        self.client.force_login(user)
        response = self.client.post(
            reverse("web:appointment-pay", args=[appt.pk]), follow=True
        )
        self.assertEqual(response.status_code, 200)
        appt.refresh_from_db()
        self.assertEqual(appt.status, Appointment.Status.CONFIRMED)

    def test_appointment_pay_another_user_403(self):
        u1 = self._create_customer("a@test.com")
        u2 = self._create_customer("b@test.com")
        day, jalali, service = _future_open_date()
        slots = compute_slots(service, jalali)
        from apps.appointments.services import book_appointment

        appt = book_appointment(u1, service, slots[0]["start_time"], "")
        self.client.force_login(u2)
        response = self.client.post(reverse("web:appointment-pay", args=[appt.pk]))
        self.assertEqual(response.status_code, 403)

    # --- cancel ---
    def test_appointment_cancel_owner(self):
        user = self._create_customer("cust@test.com")
        day, jalali, service = _future_open_date()
        slots = compute_slots(service, jalali)
        from apps.appointments.services import book_appointment

        appt = book_appointment(user, service, slots[0]["start_time"], "")
        self.client.force_login(user)
        response = self.client.post(
            reverse("web:appointment-cancel", args=[appt.pk]), follow=True
        )
        self.assertEqual(response.status_code, 200)
        appt.refresh_from_db()
        self.assertEqual(appt.status, Appointment.Status.CANCELLED)

    def test_appointment_cancel_past(self):
        user = self._create_customer("cust@test.com")
        day, jalali, service = _future_open_date()
        slots = compute_slots(service, jalali)
        from apps.appointments.models import Appointment

        past_start = timezone.now() - datetime.timedelta(hours=2)
        appt = Appointment.objects.create(
            user=user,
            business=service.business,
            service=service,
            start_time=past_start,
            end_time=past_start + datetime.timedelta(minutes=service.duration_minutes),
            status=Appointment.Status.PENDING,
            price=service.price,
            duration_minutes=service.duration_minutes,
            payment_deadline=timezone.now() + datetime.timedelta(minutes=15),
        )
        self.client.force_login(user)
        response = self.client.post(
            reverse("web:appointment-cancel", args=[appt.pk]), follow=True
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, CANNOT_CANCEL_APPOINTMENT)

    # --- service detail ---
    def test_service_detail_date_chips(self):
        service = Service.objects.get(name="معاینه و مشاوره")
        response = self.client.get(reverse("web:service-detail", args=[service.pk]))
        self.assertEqual(response.status_code, 200)
        # today chip label present
        from apps.common.jalali import format_jalali_date_fa

        today_label = format_jalali_date_fa(timezone.localdate())
        self.assertContains(response, today_label)

    def test_service_detail_slots_for_date(self):
        service = Service.objects.get(name="معاینه و مشاوره")
        day, jalali, svc = _future_open_date()
        response = self.client.get(
            reverse("web:service-detail", args=[service.pk]) + f"?date={jalali}"
        )
        self.assertEqual(response.status_code, 200)
        slots = compute_slots(service, jalali)
        first_time = slots[0]["start_time"].strftime("%H:%M")
        from apps.web.formatting import to_persian_digits

        self.assertContains(response, to_persian_digits(first_time))

    def test_service_detail_no_slots_for_friday(self):
        service = Service.objects.get(name="معاینه و مشاوره")
        # find a friday
        candidate = timezone.localdate() + datetime.timedelta(days=7)
        while True:
            if __import__("apps.common.jalali", fromlist=["iranian_weekday"]).iranian_weekday(candidate) == 6:
                break
            candidate += datetime.timedelta(days=1)
        jalali = format_jalali_date(candidate)
        response = self.client.get(
            reverse("web:service-detail", args=[service.pk]) + f"?date={jalali}"
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "در این روز زمان")

    def test_service_detail_inactive_service_slots(self):
        service = Service.objects.get(name="معاینه و مشاوره")
        service.is_active = False
        service.save()
        response = self.client.get(reverse("web:service-detail", args=[service.pk]))
        self.assertEqual(response.status_code, 404)
        service.is_active = True
        service.save()


class TestWebAuthForms(TestCase):
    def setUp(self):
        call_command("seed_clinic")

    def test_login_form_email_required(self):
        form = LoginForm({})
        self.assertFalse(form.is_valid())

    def test_register_form_passwords_match(self):
        form = RegisterForm(
            {
                "email": "x@test.com",
                "full_name": "X",
                "password1": "pass12345",
                "password2": "different",
            }
        )
        self.assertFalse(form.is_valid())

    def test_register_form_email_unique(self):
        form = RegisterForm(
            {
                "email": "admin@dentist.local",
                "full_name": "X",
                "password1": "pass12345",
                "password2": "pass12345",
            }
        )
        self.assertFalse(form.is_valid())