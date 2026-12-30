import datetime
import logging
from unittest import mock

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.appointments import tasks
from apps.appointments.models import Appointment
from apps.businesses.models import Business
from apps.common.jalali import TEHRAN, iranian_weekday, parse_jalali_date, to_tehran_date
from apps.common.messages import (
    APPOINTMENT_STATUS_LABELS,
    BOOKING_EMAIL_SUBJECT,
    PAYMENT_DEADLINE_CANCELLED_REASON,
    REMINDER_EMAIL_SUBJECT,
    STATUS_EMAIL_SUBJECT,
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


def make_appointment(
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


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class TestTasks(TestCase):
    def setUp(self):
        cache.clear()
        mail.outbox = []
        self.client = APIClient()
        self.owner = User.objects.create_user(
            email="owner@test.com", password="pass12345", full_name="Owner", role="owner"
        )
        self.customer = User.objects.create_user(
            email="cust@test.com", password="pass12345", full_name="Customer"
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

    def tearDown(self):
        cache.clear()
        mail.outbox = []

    def test_booking_confirmation_email_task(self):
        start = timezone.now() + datetime.timedelta(days=3)
        appointment = make_appointment(self.service, self.customer, start)

        tasks.send_booking_confirmation_email.apply(args=[appointment.pk])
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.to, [self.customer.email])
        self.assertEqual(message.subject, BOOKING_EMAIL_SUBJECT)
        self.assertIn(self.service.name, message.body)
        self.assertIn(self.approved_business.name, message.body)
        self.assertIn(self.customer.full_name, message.body)
        self.assertIn(str(appointment.pk), message.body)

        with self.assertLogs("apps.appointments.tasks", level="WARNING") as cm:
            tasks.send_booking_confirmation_email.apply(args=[999999])
        self.assertEqual(len(mail.outbox), 1)
        self.assertFalse(
            [r for r in cm.records if r.levelno >= logging.ERROR]
        )
        self.assertTrue(any(r.levelno == logging.WARNING for r in cm.records))

    def test_status_change_email_task(self):
        start = timezone.now() + datetime.timedelta(days=3)
        appointment = make_appointment(
            self.service,
            self.customer,
            start,
            status=Appointment.Status.CANCELLED,
            cancel_reason="busy",
        )
        tasks.send_status_change_email.apply(args=[appointment.pk])
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.to, [self.customer.email])
        self.assertEqual(message.subject, STATUS_EMAIL_SUBJECT)
        self.assertIn(APPOINTMENT_STATUS_LABELS["CANCELLED"], message.body)
        self.assertIn("busy", message.body)
        self.assertIn(self.service.name, message.body)
        self.assertIn(self.approved_business.name, message.body)

        mail.outbox = []
        rejected = make_appointment(
            self.service,
            self.customer,
            start + datetime.timedelta(hours=1),
            status=Appointment.Status.REJECTED,
            cancel_reason="not available",
        )
        tasks.send_status_change_email.apply(args=[rejected.pk])
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn(APPOINTMENT_STATUS_LABELS["REJECTED"], mail.outbox[0].body)
        self.assertIn("not available", mail.outbox[0].body)

        tasks.send_status_change_email.apply(args=[999999])
        self.assertEqual(len(mail.outbox), 1)

    def test_email_task_retry_settings(self):
        for task_name in (
            "send_booking_confirmation_email",
            "send_status_change_email",
            "send_appointment_reminder",
        ):
            with self.subTest(task_name=task_name):
                task = getattr(tasks, task_name)
                self.assertEqual(task.max_retries, 3)
                self.assertTrue(task.retry_backoff)
                self.assertIn(Exception, task.autoretry_for)
                self.assertTrue(hasattr(task, "_orig_run"))

    def test_email_task_failure_logs_and_raises(self):
        start = timezone.now() + datetime.timedelta(days=3)
        appointment = make_appointment(self.service, self.customer, start)

        with self.assertLogs("apps.appointments.tasks", level="ERROR") as cm:
            with mock.patch(
                "apps.appointments.tasks.send_mail",
                side_effect=RuntimeError("smtp down"),
            ):
                with self.assertRaises(Exception):
                    tasks.send_booking_confirmation_email.apply(
                        args=[appointment.pk], throw=True
                    )
        self.assertTrue(
            any(
                "Failed to send booking confirmation email" in r.message
                for r in cm.records
            )
        )
        self.assertEqual(mail.outbox, [])

    def test_booking_api_succeeds_when_email_scheduling_fails(self):
        future_date, gregorian = future_date_with_wh(self.approved_business)
        start = datetime.datetime.combine(gregorian, datetime.time(9, 0), tzinfo=TEHRAN)
        login(self.client, "cust@test.com")

        with self.assertLogs("apps.appointments.services", level="ERROR") as cm:
            with mock.patch(
                "apps.appointments.tasks.send_booking_confirmation_email.delay",
                side_effect=RuntimeError("broker down"),
            ), mock.patch(
                "apps.appointments.tasks.send_appointment_reminder.apply_async",
                side_effect=RuntimeError("broker down"),
            ):
                with self.captureOnCommitCallbacks(execute=True):
                    resp = self.client.post(
                        "/api/v1/appointments/",
                        {"service": self.service.pk, "start_time": start.isoformat()},
                        format="json",
                    )
        self.assertEqual(resp.status_code, 201)
        self.assertTrue(Appointment.objects.filter(pk=resp.data["id"]).exists())
        self.assertTrue(
            any(
                "Failed to schedule appointment email task" in r.message
                for r in cm.records
            )
        )

        def failing_delay(*args, **kwargs):
            tasks.send_booking_confirmation_email.apply(args=list(args), throw=True)

        start2 = datetime.datetime.combine(gregorian, datetime.time(9, 30), tzinfo=TEHRAN)
        with mock.patch(
            "apps.appointments.tasks.send_mail",
            side_effect=RuntimeError("smtp down"),
        ), mock.patch(
            "apps.appointments.tasks.send_booking_confirmation_email.delay",
            side_effect=failing_delay,
        ), mock.patch(
            "apps.appointments.tasks.send_appointment_reminder.apply_async"
        ):
            with self.captureOnCommitCallbacks(execute=True):
                resp = self.client.post(
                    "/api/v1/appointments/",
                    {"service": self.service.pk, "start_time": start2.isoformat()},
                    format="json",
                )
        self.assertEqual(resp.status_code, 201)
        self.assertTrue(Appointment.objects.filter(pk=resp.data["id"]).exists())

    def test_status_email_scheduled_on_actions(self):
        base = timezone.now() + datetime.timedelta(days=4)

        def check_action(action, api_client, email, appointment):
            login(api_client, email)
            with mock.patch(
                "apps.appointments.tasks.send_status_change_email.delay"
            ) as mock_delay:
                with self.captureOnCommitCallbacks(execute=True):
                    resp = api_client.post(
                        f"/api/v1/appointments/{appointment.pk}/{action}/",
                        {},
                        format="json",
                    )
            self.assertEqual(resp.status_code, 200, (action, resp.data))
            mock_delay.assert_called_once_with(appointment.pk)

        customer_client = APIClient()
        owner_client = APIClient()

        pay_appt = make_appointment(self.service, self.customer, base)
        check_action("pay", customer_client, "cust@test.com", pay_appt)

        confirm_appt = make_appointment(
            self.service, self.customer, base + datetime.timedelta(hours=1)
        )
        check_action("confirm", owner_client, "owner@test.com", confirm_appt)

        reject_appt = make_appointment(
            self.service, self.customer, base + datetime.timedelta(hours=2)
        )
        check_action("reject", owner_client, "owner@test.com", reject_appt)

        cancel_appt = make_appointment(
            self.service,
            self.customer,
            base + datetime.timedelta(hours=3),
            status=Appointment.Status.CONFIRMED,
        )
        check_action("cancel", customer_client, "cust@test.com", cancel_appt)

    def test_reminder_task_sends_once(self):
        start = timezone.now() + datetime.timedelta(days=2)
        appointment = make_appointment(self.service, self.customer, start)

        tasks.send_appointment_reminder.apply(args=[appointment.pk])
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.to, [self.customer.email])
        self.assertEqual(message.subject, REMINDER_EMAIL_SUBJECT)
        self.assertIn(self.service.name, message.body)
        self.assertIn(self.approved_business.name, message.body)
        appointment.refresh_from_db()
        self.assertIsNotNone(appointment.reminder_sent_at)

        tasks.send_appointment_reminder.apply(args=[appointment.pk])
        self.assertEqual(len(mail.outbox), 1)

        tasks.send_appointment_reminder.apply(args=[999999])
        self.assertEqual(len(mail.outbox), 1)

    def test_reminder_task_skips_inactive_statuses(self):
        for status in ("CANCELLED", "REJECTED", "COMPLETED", "NO_SHOW"):
            with self.subTest(status=status):
                start = timezone.now() + datetime.timedelta(days=2)
                appointment = make_appointment(
                    self.service, self.customer, start, status=status
                )

                tasks.send_appointment_reminder.apply(args=[appointment.pk])
                self.assertEqual(mail.outbox, [])
                appointment.refresh_from_db()
                self.assertIsNone(appointment.reminder_sent_at)

    def test_reminder_task_failed_send_does_not_set_timestamp(self):
        start = timezone.now() + datetime.timedelta(days=2)
        appointment = make_appointment(self.service, self.customer, start)

        with self.assertLogs("apps.appointments.tasks", level="ERROR") as cm:
            with mock.patch(
                "apps.appointments.tasks.send_mail",
                side_effect=RuntimeError("smtp down"),
            ):
                with self.assertRaises(Exception):
                    tasks.send_appointment_reminder.apply(
                        args=[appointment.pk], throw=True
                    )
        appointment.refresh_from_db()
        self.assertIsNone(appointment.reminder_sent_at)
        self.assertEqual(mail.outbox, [])
        self.assertTrue(
            any("Failed to send reminder email" in r.message for r in cm.records)
        )

    def test_reminder_scheduling_on_booking(self):
        future_date, gregorian = future_date_with_wh(self.approved_business)
        start = datetime.datetime.combine(gregorian, datetime.time(9, 0), tzinfo=TEHRAN)
        login(self.client, "cust@test.com")

        with mock.patch(
            "apps.appointments.tasks.send_booking_confirmation_email.delay"
        ) as mock_confirmation, mock.patch(
            "apps.appointments.tasks.send_appointment_reminder.apply_async"
        ) as mock_reminder:
            with self.captureOnCommitCallbacks(execute=True):
                resp = self.client.post(
                    "/api/v1/appointments/",
                    {"service": self.service.pk, "start_time": start.isoformat()},
                    format="json",
                )
        self.assertEqual(resp.status_code, 201)
        appointment_id = resp.data["id"]
        mock_confirmation.assert_called_once_with(appointment_id)
        mock_reminder.assert_called_once()
        _, kwargs = mock_reminder.call_args
        self.assertEqual(kwargs["args"], [appointment_id])
        self.assertEqual(kwargs["eta"], start - datetime.timedelta(hours=24))

    def test_booking_tasks_scheduled_after_commit(self):
        future_date, gregorian = future_date_with_wh(self.approved_business)
        start = datetime.datetime.combine(gregorian, datetime.time(9, 0), tzinfo=TEHRAN)
        login(self.client, "cust@test.com")

        with mock.patch(
            "apps.appointments.tasks.send_booking_confirmation_email.delay"
        ) as mock_confirmation, mock.patch(
            "apps.appointments.tasks.send_appointment_reminder.apply_async"
        ) as mock_reminder:
            with self.captureOnCommitCallbacks(execute=False) as callbacks:
                resp = self.client.post(
                    "/api/v1/appointments/",
                    {"service": self.service.pk, "start_time": start.isoformat()},
                    format="json",
                )
            self.assertEqual(resp.status_code, 201)
            self.assertEqual(mock_confirmation.call_count, 0)
            self.assertEqual(mock_reminder.call_count, 0)
            self.assertTrue(len(callbacks) > 0)
            for callback in callbacks:
                callback()
            mock_confirmation.assert_called_once_with(resp.data["id"])
            mock_reminder.assert_called_once()

    def test_reminder_not_scheduled_within_24_hours(self):
        now_tehran = timezone.now().astimezone(TEHRAN)
        start = now_tehran + datetime.timedelta(minutes=30)
        minutes_to_add = (30 - start.minute % 30) % 30
        start = (start + datetime.timedelta(minutes=minutes_to_add)).replace(
            second=0, microsecond=0
        )
        if start.time() > datetime.time(23, 0):
            next_day = (start + datetime.timedelta(days=1)).date()
            start = datetime.datetime.combine(next_day, datetime.time(0, 0), tzinfo=TEHRAN)

        weekday = iranian_weekday(start.date())
        WorkingHour.objects.create(
            business=self.approved_business,
            weekday=weekday,
            start_time=datetime.time(0, 0),
            end_time=datetime.time(23, 59),
        )

        login(self.client, "cust@test.com")
        with mock.patch(
            "apps.appointments.tasks.send_booking_confirmation_email.delay"
        ) as mock_confirmation, mock.patch(
            "apps.appointments.tasks.send_appointment_reminder.apply_async"
        ) as mock_reminder:
            with self.captureOnCommitCallbacks(execute=True):
                resp = self.client.post(
                    "/api/v1/appointments/",
                    {"service": self.service.pk, "start_time": start.isoformat()},
                    format="json",
                )
        self.assertEqual(resp.status_code, 201, resp.data)
        mock_confirmation.assert_called_once_with(resp.data["id"])
        mock_reminder.assert_not_called()

    def test_cancel_unpaid_appointment(self):
        now = timezone.now()
        expired_deadline = now - datetime.timedelta(minutes=5)
        future_deadline = now + datetime.timedelta(minutes=10)
        base = now + datetime.timedelta(days=2)

        expired_pending = make_appointment(
            self.service,
            self.customer,
            base,
            status=Appointment.Status.PENDING,
            payment_deadline=expired_deadline,
        )
        confirmed_expired = make_appointment(
            self.service,
            self.customer,
            base + datetime.timedelta(hours=1),
            status=Appointment.Status.CONFIRMED,
            payment_deadline=expired_deadline,
        )
        pending_future = make_appointment(
            self.service,
            self.customer,
            base + datetime.timedelta(hours=2),
            status=Appointment.Status.PENDING,
            payment_deadline=future_deadline,
        )
        rejected_expired = make_appointment(
            self.service,
            self.customer,
            base + datetime.timedelta(hours=3),
            status=Appointment.Status.REJECTED,
            payment_deadline=expired_deadline,
        )
        completed_expired = make_appointment(
            self.service,
            self.customer,
            base + datetime.timedelta(hours=4),
            status=Appointment.Status.COMPLETED,
            payment_deadline=expired_deadline,
        )

        cache_key = "slots:{}:{}".format(
            self.service.pk, to_tehran_date(expired_pending.start_time).isoformat()
        )
        cache.set(cache_key, {"slots": []}, 60)
        self.assertIsNotNone(cache.get(cache_key))

        with mock.patch(
            "apps.appointments.tasks.send_status_change_email.delay"
        ) as mock_delay:
            with self.captureOnCommitCallbacks(execute=True):
                cancelled = tasks.cancel_unpaid_appointment()
            self.assertEqual(cancelled, 1)
            mock_delay.assert_called_once_with(expired_pending.pk)

            expired_pending.refresh_from_db()
            self.assertEqual(expired_pending.status, Appointment.Status.CANCELLED)
            self.assertEqual(
                expired_pending.cancel_reason, PAYMENT_DEADLINE_CANCELLED_REASON
            )
            self.assertIsNone(cache.get(cache_key))

            confirmed_expired.refresh_from_db()
            pending_future.refresh_from_db()
            rejected_expired.refresh_from_db()
            completed_expired.refresh_from_db()
            self.assertEqual(confirmed_expired.status, Appointment.Status.CONFIRMED)
            self.assertEqual(pending_future.status, Appointment.Status.PENDING)
            self.assertEqual(rejected_expired.status, Appointment.Status.REJECTED)
            self.assertEqual(rejected_expired.cancel_reason, "")
            self.assertEqual(completed_expired.status, Appointment.Status.COMPLETED)

            with self.captureOnCommitCallbacks(execute=True):
                cancelled_again = tasks.cancel_unpaid_appointment()
            self.assertEqual(cancelled_again, 0)
            mock_delay.assert_called_once_with(expired_pending.pk)

    def test_beat_schedule_exists(self):
        from django_celery_beat.models import PeriodicTask
        from django.apps import apps as django_apps

        # Ensure the schedule exists even if an earlier TransactionTestCase
        # run flushed the migration-seeded rows (idempotent, mirrors migration).
        if not PeriodicTask.objects.filter(
            task="apps.appointments.tasks.cancel_unpaid_appointment"
        ).exists():
            import importlib.util
            import os

            spec = importlib.util.spec_from_file_location(
                "beat_migration",
                os.path.join("apps", "appointments", "migrations", "0002_beat_schedule.py"),
            )
            beat_mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(beat_mod)
            beat_mod.create_beat_schedule(django_apps, None)

        task = PeriodicTask.objects.get(
            task="apps.appointments.tasks.cancel_unpaid_appointment"
        )
        self.assertEqual(task.name, "Cancel unpaid appointments")
        self.assertTrue(task.enabled)
        self.assertEqual(task.interval.every, 1)
        self.assertEqual(task.interval.period, "minutes")

    def test_flush_expired_tokens_beat_schedule_exists(self):
        from django_celery_beat.models import PeriodicTask

        task = PeriodicTask.objects.get(
            task="apps.accounts.tasks.flush_expired_tokens"
        )
        self.assertEqual(task.name, "Flush expired tokens")
        self.assertTrue(task.enabled)
        self.assertEqual(task.interval.every, 1)
        self.assertEqual(task.interval.period, "days")

    def test_flush_expired_tokens_task_deletes_expired_rows(self):
        from rest_framework_simplejwt.token_blacklist.models import (
            BlacklistedToken,
            OutstandingToken,
        )

        from apps.accounts import tasks as account_tasks

        now = timezone.now()
        expired = OutstandingToken.objects.create(
            jti="expired-jti",
            token="expired-token",
            expires_at=now - datetime.timedelta(hours=1),
        )
        BlacklistedToken.objects.create(token=expired)
        active = OutstandingToken.objects.create(
            jti="active-jti",
            token="active-token",
            expires_at=now + datetime.timedelta(hours=1),
        )

        account_tasks.flush_expired_tokens()

        self.assertFalse(OutstandingToken.objects.filter(pk=expired.pk).exists())
        self.assertFalse(
            BlacklistedToken.objects.filter(token_id=expired.pk).exists()
        )
        self.assertTrue(OutstandingToken.objects.filter(pk=active.pk).exists())
