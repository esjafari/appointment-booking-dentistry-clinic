import datetime
import unittest.mock as mock
from urllib.parse import unquote

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.test import Client, SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.appointments.models import Appointment
from apps.businesses.models import Business
from apps.common.jalali import (
    TEHRAN,
    format_jalali_date,
    format_jalali_datetime_fa,
)
from apps.common.messages import (
    APPOINTMENT_NOT_PENDING,
    APPOINTMENT_STATUS_LABELS,
    PERMISSION_DENIED,
)
from apps.services.models import Service
from apps.web import texts, views
from apps.web.templatetags.web_filters import status_label

User = get_user_model()


def _tehran_today():
    return timezone.now().astimezone(TEHRAN).date()


def _at(day, hour=10, minute=0):
    return datetime.datetime.combine(day, datetime.time(hour, minute), tzinfo=TEHRAN)


class PanelTestBase(TestCase):
    def setUp(self):
        call_command("seed_clinic")
        self.client = Client()
        self.admin = User.objects.get(email="admin@dentist.local")
        self.owner = User.objects.get(email="dentist@dentist.local")
        self.service = Service.objects.get(name="معاینه و مشاوره")
        self.other_service = Service.objects.get(name="جرم‌گیری و بروساژ")
        self._patches = []
        for target in (
            "apps.appointments.tasks.send_booking_confirmation_email.delay",
            "apps.appointments.tasks.send_appointment_reminder.apply_async",
            "apps.appointments.tasks.send_status_change_email.delay",
        ):
            patcher = mock.patch(target)
            patcher.start()
            self._patches.append(patcher)
        self.addCleanup(self._stop_patches)
        cache.clear()
        self.addCleanup(cache.clear)

    def _stop_patches(self):
        for patcher in self._patches:
            patcher.stop()

    def _create_customer(self, email="customer@test.com", full_name="Customer"):
        return User.objects.create_user(
            email=email,
            password="pass12345",
            full_name=full_name,
            role="customer",
        )

    def _make_appointment(
        self,
        user,
        service,
        start,
        status=Appointment.Status.PENDING,
        cancel_reason="",
    ):
        return Appointment.objects.create(
            user=user,
            business=service.business,
            service=service,
            start_time=start,
            end_time=start + datetime.timedelta(minutes=service.duration_minutes),
            status=status,
            price=service.price,
            duration_minutes=service.duration_minutes,
            payment_deadline=timezone.now() + datetime.timedelta(minutes=15),
            cancel_reason=cancel_reason,
        )


class TestWebPanelAccess(PanelTestBase):
    def setUp(self):
        super().setUp()
        self.customer = self._create_customer()
        self.target = self._make_appointment(
            self.customer, self.service, _at(_tehran_today() + datetime.timedelta(days=3))
        )

    def test_panel_dashboard_redirects_anonymous_to_login(self):
        response = self.client.get(reverse("web:panel-dashboard"))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], "/login/?next=/panel/")

    def test_panel_dashboard_customer_403(self):
        self.client.force_login(self.customer)
        response = self.client.get(reverse("web:panel-dashboard"))
        self.assertEqual(response.status_code, 403)
        self.assertContains(response, PERMISSION_DENIED, status_code=403)

    def test_panel_dashboard_staff_or_owner_200(self):
        for user in (self.admin, self.owner):
            self.client.force_login(user)
            response = self.client.get(reverse("web:panel-dashboard"))
            self.assertEqual(response.status_code, 200)
            self.assertContains(response, "کلینیک دندانپزشکی دنتيست")
            self.assertContains(response, "نوبت‌های امروز")

    def test_panel_appointments_redirects_anonymous_to_login(self):
        response = self.client.get(reverse("web:panel-appointments"))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], "/login/?next=/panel/appointments/")

    def test_panel_appointments_customer_403(self):
        self.client.force_login(self.customer)
        response = self.client.get(reverse("web:panel-appointments"))
        self.assertEqual(response.status_code, 403)

    def test_panel_appointments_staff_or_owner_200(self):
        for user in (self.admin, self.owner):
            self.client.force_login(user)
            response = self.client.get(reverse("web:panel-appointments"))
            self.assertEqual(response.status_code, 200)

    def test_panel_appointment_detail_anonymous_redirects_to_login(self):
        url = reverse("web:panel-appointment-detail", args=[self.target.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response["Location"].startswith("/login/"))
        self.assertIn(url, unquote(response["Location"]))

    def test_panel_appointment_detail_customer_403(self):
        self.client.force_login(self.customer)
        response = self.client.get(
            reverse("web:panel-appointment-detail", args=[self.target.pk])
        )
        self.assertEqual(response.status_code, 403)

    def test_panel_appointment_detail_staff_or_owner_200(self):
        self.client.force_login(self.owner)
        response = self.client.get(
            reverse("web:panel-appointment-detail", args=[self.target.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.service.name)
        self.assertContains(response, self.customer.full_name)
        self.assertContains(response, self.customer.email)

    def test_panel_services_redirects_anonymous_to_login(self):
        response = self.client.get(reverse("web:panel-services"))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], "/login/?next=/panel/services/")

    def test_panel_services_customer_403(self):
        self.client.force_login(self.customer)
        response = self.client.get(reverse("web:panel-services"))
        self.assertEqual(response.status_code, 403)

    def test_panel_services_staff_or_owner_200(self):
        for user in (self.admin, self.owner):
            self.client.force_login(user)
            response = self.client.get(reverse("web:panel-services"))
            self.assertEqual(response.status_code, 200)


class TestWebPanelDashboard(PanelTestBase):
    def test_dashboard_shows_today_appointments(self):
        customer = self._create_customer(full_name="Today Patient")
        start = _at(_tehran_today(), hour=10)
        self._make_appointment(customer, self.service, start, Appointment.Status.CONFIRMED)
        self.client.force_login(self.owner)
        response = self.client.get(reverse("web:panel-dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.service.name)
        self.assertContains(response, format_jalali_datetime_fa(start))

    def test_dashboard_status_counts(self):
        customer = self._create_customer()
        day = _tehran_today() + datetime.timedelta(days=2)
        self._make_appointment(customer, self.service, _at(day, hour=9), Appointment.Status.PENDING)
        self._make_appointment(
            customer, self.other_service, _at(day, hour=10), Appointment.Status.CONFIRMED
        )
        self.client.force_login(self.owner)
        response = self.client.get(reverse("web:panel-dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, APPOINTMENT_STATUS_LABELS["PENDING"])
        self.assertContains(response, APPOINTMENT_STATUS_LABELS["CONFIRMED"])
        counts = {item["value"]: item["count"] for item in response.context["status_counts"]}
        self.assertEqual(counts["PENDING"], 1)
        self.assertEqual(counts["CONFIRMED"], 1)

    def test_dashboard_empty_for_no_clinic(self):
        Business.objects.all().delete()
        self.client.force_login(self.owner)
        response = self.client.get(reverse("web:panel-dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, texts.EMPTY_PANEL_CLINIC)


class TestWebPanelAppointments(PanelTestBase):
    def setUp(self):
        super().setUp()
        self.customer = self._create_customer(full_name="Panel Patient", email="panel@test.com")
        self.client.force_login(self.owner)

    def test_appointments_list_pagination(self):
        day = _tehran_today() - datetime.timedelta(days=30)
        for i in range(25):
            start = _at(day + datetime.timedelta(days=i), hour=9)
            self._make_appointment(
                self.customer, self.service, start, Appointment.Status.CANCELLED
            )
        response = self.client.get(reverse("web:panel-appointments"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["appointments"]), 20)
        self.assertContains(response, "page=2")
        response2 = self.client.get(reverse("web:panel-appointments") + "?page=2")
        self.assertEqual(response2.status_code, 200)
        self.assertEqual(len(response2.context["appointments"]), 5)

    def test_appointments_list_status_filter(self):
        day = _tehran_today() + datetime.timedelta(days=2)
        self._make_appointment(self.customer, self.service, _at(day, hour=9), Appointment.Status.PENDING)
        self._make_appointment(
            self.customer, self.other_service, _at(day, hour=10), Appointment.Status.CANCELLED
        )
        response = self.client.get(reverse("web:panel-appointments") + "?status=PENDING")
        self.assertEqual(response.status_code, 200)
        results = list(response.context["appointments"])
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].status, Appointment.Status.PENDING)

    def test_appointments_list_date_filter(self):
        today = _tehran_today()
        today_appt = self._make_appointment(
            self.customer, self.service, _at(today, hour=9), Appointment.Status.CANCELLED
        )
        tomorrow_appt = self._make_appointment(
            self.customer,
            self.other_service,
            _at(today + datetime.timedelta(days=1), hour=9),
            Appointment.Status.CANCELLED,
        )
        jalali = format_jalali_date(today)
        response = self.client.get(
            reverse("web:panel-appointments") + "?date=" + jalali
        )
        self.assertEqual(response.status_code, 200)
        ids = {appt.pk for appt in response.context["appointments"]}
        self.assertIn(today_appt.pk, ids)
        self.assertNotIn(tomorrow_appt.pk, ids)

    def test_appointments_list_date_filter_invalid_returns_empty(self):
        self._make_appointment(
            self.customer, self.service, _at(_tehran_today(), hour=9), Appointment.Status.CANCELLED
        )
        response = self.client.get(reverse("web:panel-appointments") + "?date=not-a-date")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["appointments"]), 0)
        self.assertContains(response, texts.EMPTY_PANEL_APPOINTMENTS)

    def test_appointments_list_service_filter(self):
        day = _tehran_today() + datetime.timedelta(days=2)
        target = self._make_appointment(
            self.customer, self.service, _at(day, hour=9), Appointment.Status.CANCELLED
        )
        other = self._make_appointment(
            self.customer, self.other_service, _at(day, hour=10), Appointment.Status.CANCELLED
        )
        response = self.client.get(
            reverse("web:panel-appointments") + "?service=%s" % self.service.pk
        )
        self.assertEqual(response.status_code, 200)
        ids = {appt.pk for appt in response.context["appointments"]}
        self.assertIn(target.pk, ids)
        self.assertNotIn(other.pk, ids)

    def test_appointments_list_service_filter_invalid_id(self):
        self._make_appointment(
            self.customer, self.service, _at(_tehran_today(), hour=9), Appointment.Status.CANCELLED
        )
        response = self.client.get(reverse("web:panel-appointments") + "?service=999999")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.context["appointments"]), 0)

    def test_appointments_list_patient_search(self):
        other_customer = self._create_customer(
            email="findme@test.com", full_name="Searchable Patient"
        )
        day = _tehran_today() + datetime.timedelta(days=2)
        match = self._make_appointment(
            other_customer, self.service, _at(day, hour=9), Appointment.Status.CANCELLED
        )
        self._make_appointment(
            self.customer, self.other_service, _at(day, hour=10), Appointment.Status.CANCELLED
        )
        response = self.client.get(reverse("web:panel-appointments") + "?q=Searchable")
        self.assertEqual(response.status_code, 200)
        ids = {appt.pk for appt in response.context["appointments"]}
        self.assertEqual(ids, {match.pk})

        response_email = self.client.get(reverse("web:panel-appointments") + "?q=findme")
        ids_email = {appt.pk for appt in response_email.context["appointments"]}
        self.assertEqual(ids_email, {match.pk})

    def test_appointments_list_empty_state(self):
        self._make_appointment(
            self.customer, self.service, _at(_tehran_today(), hour=9), Appointment.Status.CANCELLED
        )
        response = self.client.get(reverse("web:panel-appointments") + "?q=zzzznomatch")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, texts.EMPTY_PANEL_APPOINTMENTS)


class TestWebPanelAppointmentDetail(PanelTestBase):
    def setUp(self):
        super().setUp()
        self.customer = self._create_customer()
        self.client.force_login(self.owner)

    def test_detail_shows_valid_actions_for_pending(self):
        future = _at(_tehran_today() + datetime.timedelta(days=3))
        appt = self._make_appointment(
            self.customer, self.service, future, Appointment.Status.PENDING
        )
        response = self.client.get(reverse("web:panel-appointment-detail", args=[appt.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "تایید نوبت")
        self.assertContains(response, "رد نوبت")
        self.assertNotContains(response, "تکمیل نوبت")
        self.assertNotContains(response, "خصم نوبت")

    def test_detail_shows_valid_actions_for_confirmed(self):
        past = timezone.now() - datetime.timedelta(hours=2)
        appt = self._make_appointment(
            self.customer, self.service, past, Appointment.Status.CONFIRMED
        )
        response = self.client.get(reverse("web:panel-appointment-detail", args=[appt.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "تکمیل نوبت")
        self.assertContains(response, "خصم نوبت")
        self.assertNotContains(response, "تایید نوبت")
        self.assertNotContains(response, "رد نوبت")

    def test_detail_shows_no_actions_when_none_valid(self):
        past = timezone.now() - datetime.timedelta(hours=3)
        appt = self._make_appointment(
            self.customer, self.service, past, Appointment.Status.COMPLETED
        )
        response = self.client.get(reverse("web:panel-appointment-detail", args=[appt.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "هیچ عملی مجاز برای وضعیت فعلی وجود ندارد.")

    def test_detail_missing_appointment_404(self):
        response = self.client.get(
            reverse("web:panel-appointment-detail", args=[999999])
        )
        self.assertEqual(response.status_code, 404)


class TestWebPanelAppointmentAction(PanelTestBase):
    def setUp(self):
        super().setUp()
        self.customer = self._create_customer()
        self.client.force_login(self.owner)
        self.future = _at(_tehran_today() + datetime.timedelta(days=3))

    def _url(self, appt, action):
        return reverse("web:panel-appointment-action", args=[appt.pk, action])

    def test_action_confirm_pending(self):
        appt = self._make_appointment(
            self.customer, self.service, self.future, Appointment.Status.PENDING
        )
        response = self.client.post(self._url(appt, "confirm"))
        self.assertRedirects(
            response, reverse("web:panel-appointment-detail", args=[appt.pk])
        )
        appt.refresh_from_db()
        self.assertEqual(appt.status, Appointment.Status.CONFIRMED)

    def test_action_reject_pending(self):
        appt = self._make_appointment(
            self.customer, self.service, self.future, Appointment.Status.PENDING
        )
        response = self.client.post(
            self._url(appt, "reject"), {"reason": "No doctor available"}
        )
        self.assertEqual(response.status_code, 302)
        appt.refresh_from_db()
        self.assertEqual(appt.status, Appointment.Status.REJECTED)
        self.assertEqual(appt.cancel_reason, "No doctor available")

    def test_action_complete_confirmed_past(self):
        past = timezone.now() - datetime.timedelta(hours=2)
        appt = self._make_appointment(
            self.customer, self.service, past, Appointment.Status.CONFIRMED
        )
        response = self.client.post(self._url(appt, "complete"))
        self.assertEqual(response.status_code, 302)
        appt.refresh_from_db()
        self.assertEqual(appt.status, Appointment.Status.COMPLETED)

    def test_action_no_show_confirmed_past(self):
        past = timezone.now() - datetime.timedelta(hours=2)
        appt = self._make_appointment(
            self.customer, self.service, past, Appointment.Status.CONFIRMED
        )
        response = self.client.post(self._url(appt, "no-show"))
        self.assertEqual(response.status_code, 302)
        appt.refresh_from_db()
        self.assertEqual(appt.status, Appointment.Status.NO_SHOW)

    def test_action_cancel_pending_future(self):
        appt = self._make_appointment(
            self.customer, self.service, self.future, Appointment.Status.PENDING
        )
        response = self.client.post(
            self._url(appt, "cancel"), {"reason": "Patient request"}
        )
        self.assertEqual(response.status_code, 302)
        appt.refresh_from_db()
        self.assertEqual(appt.status, Appointment.Status.CANCELLED)
        self.assertEqual(appt.cancel_reason, "Patient request")

    def test_action_unknown_action_404_or_403(self):
        appt = self._make_appointment(
            self.customer, self.service, self.future, Appointment.Status.PENDING
        )
        response = self.client.post(self._url(appt, "bogus"))
        self.assertIn(response.status_code, (403, 404))
        self.assertNotContains(
            response, "Traceback", status_code=response.status_code
        )

    def test_action_not_staff_or_owner_403(self):
        appt = self._make_appointment(
            self.customer, self.service, self.future, Appointment.Status.PENDING
        )
        self.client.force_login(self.customer)
        response = self.client.post(self._url(appt, "confirm"))
        self.assertEqual(response.status_code, 403)
        appt.refresh_from_db()
        self.assertEqual(appt.status, Appointment.Status.PENDING)

    def test_action_invalid_transition_message(self):
        appt = self._make_appointment(
            self.customer, self.service, self.future, Appointment.Status.CONFIRMED
        )
        response = self.client.post(self._url(appt, "confirm"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, APPOINTMENT_NOT_PENDING)
        appt.refresh_from_db()
        self.assertEqual(appt.status, Appointment.Status.CONFIRMED)

    def test_action_payment_deadline_expired_on_pay_is_not_in_panel(self):
        appt = self._make_appointment(
            self.customer, self.service, self.future, Appointment.Status.PENDING
        )
        response = self.client.get(reverse("web:panel-appointment-detail", args=[appt.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(
            response, reverse("web:appointment-pay", args=[appt.pk])
        )


class TestWebPanelServices(PanelTestBase):
    def test_services_list_shows_services_grouped_by_category(self):
        self.client.force_login(self.owner)
        response = self.client.get(reverse("web:panel-services"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "خدمات کلینیک")
        self.assertContains(response, "معاینه و مشاوره")
        self.assertContains(response, "جرم‌گیری و بروساژ")
        self.assertContains(response, "عمومی")

    def test_services_list_empty_for_no_clinic(self):
        Business.objects.all().delete()
        self.client.force_login(self.owner)
        response = self.client.get(reverse("web:panel-services"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, texts.EMPTY_PANEL_SERVICES)


class TestWebPanelTexts(SimpleTestCase):
    def test_panel_dashboard_heading_exists_in_texts(self):
        self.assertTrue(hasattr(texts, "PANEL_DASHBOARD_HEADING"))
        self.assertEqual(texts.PANEL_DASHBOARD_HEADING, "پنل کلینیک")

    def test_panel_status_labels_reused_from_messages(self):
        self.assertIs(views.APPOINTMENT_STATUS_LABELS, APPOINTMENT_STATUS_LABELS)
        for value in Appointment.Status.values:
            self.assertEqual(status_label(value), APPOINTMENT_STATUS_LABELS[value])
