import datetime

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.appointments.models import Appointment
from apps.businesses.models import Business
from apps.common.jalali import TEHRAN, format_jalali_date, parse_jalali_date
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


class TestAdmin(TestCase):
    def setUp(self):
        # Remove any leftover rows from previous (TransactionTestCase) runs so
        # this test is not affected by committed state.
        Appointment.objects.all().delete()
        User.objects.filter(
            email__in=["admin@test.com", "owner@test.com", "cust@test.com", "cust2@test.com"]
        ).delete()
        self.client = APIClient()
        self.admin_user = User.objects.create_superuser(
            email="admin@test.com", password="pass12345", full_name="Admin"
        )
        self.owner = User.objects.create_user(
            email="owner@test.com", password="pass12345", full_name="Owner", role="owner"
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

    def test_admin_appointments_list_and_permission(self):
        now = timezone.now()
        a1 = Appointment.objects.create(
            user=self.customer,
            business=self.approved_business,
            service=self.service,
            start_time=now + datetime.timedelta(days=1),
            end_time=now + datetime.timedelta(days=1, minutes=30),
            status=Appointment.Status.PENDING,
            price=self.service.price,
            duration_minutes=self.service.duration_minutes,
            payment_deadline=now + datetime.timedelta(minutes=15),
        )
        a2 = Appointment.objects.create(
            user=self.other_customer,
            business=self.approved_business,
            service=self.service,
            start_time=now + datetime.timedelta(days=2),
            end_time=now + datetime.timedelta(days=2, minutes=30),
            status=Appointment.Status.CONFIRMED,
            price=self.service.price,
            duration_minutes=self.service.duration_minutes,
            payment_deadline=now + datetime.timedelta(minutes=15),
        )

        login(self.client, "admin@test.com")
        resp = self.client.get("/api/v1/admin/appointments/")
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(
            set(resp.data.keys()) >= {"count", "next", "previous", "results"}
        )
        ids = [item["id"] for item in resp.data["results"]]
        self.assertEqual(ids, [a2.id, a1.id])
        self.assertEqual(resp.data["count"], 2)

        c2 = APIClient()
        login(c2, "cust@test.com")
        resp2 = c2.get("/api/v1/admin/appointments/")
        self.assertEqual(resp2.status_code, 403)

    def test_admin_appointments_filters(self):
        now = timezone.now()
        a1 = Appointment.objects.create(
            user=self.customer,
            business=self.approved_business,
            service=self.service,
            start_time=now + datetime.timedelta(days=1),
            end_time=now + datetime.timedelta(days=1, minutes=30),
            status=Appointment.Status.PENDING,
            price=self.service.price,
            duration_minutes=self.service.duration_minutes,
            payment_deadline=now + datetime.timedelta(minutes=15),
        )
        a2 = Appointment.objects.create(
            user=self.customer,
            business=self.approved_business,
            service=self.service,
            start_time=now + datetime.timedelta(days=2),
            end_time=now + datetime.timedelta(days=2, minutes=30),
            status=Appointment.Status.CANCELLED,
            price=self.service.price,
            duration_minutes=self.service.duration_minutes,
            payment_deadline=now + datetime.timedelta(minutes=15),
        )

        login(self.client, "admin@test.com")

        resp = self.client.get("/api/v1/admin/appointments/?status=PENDING")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual([x["id"] for x in resp.data["results"]], [a1.id])

        resp = self.client.get(f"/api/v1/admin/appointments/?service={self.service.pk}")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(
            {x["id"] for x in resp.data["results"]}, {a1.id, a2.id}
        )

        day = (now + datetime.timedelta(days=1)).astimezone(TEHRAN).date()
        jalali = format_jalali_date(day)
        resp = self.client.get(f"/api/v1/admin/appointments/?date={jalali}")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual([x["id"] for x in resp.data["results"]], [a1.id])

    def test_admin_stats_counts(self):
        now = timezone.now()
        today = now.astimezone(TEHRAN).date()
        Appointment.objects.create(
            user=self.customer,
            business=self.approved_business,
            service=self.service,
            start_time=datetime.datetime.combine(
                today, datetime.time(12, 0), tzinfo=TEHRAN
            ),
            end_time=datetime.datetime.combine(
                today, datetime.time(12, 30), tzinfo=TEHRAN
            ),
            status=Appointment.Status.PENDING,
            price=self.service.price,
            duration_minutes=self.service.duration_minutes,
            payment_deadline=now + datetime.timedelta(minutes=15),
        )
        Appointment.objects.create(
            user=self.other_customer,
            business=self.approved_business,
            service=self.service,
            start_time=datetime.datetime.combine(
                today, datetime.time(12, 30), tzinfo=TEHRAN
            ),
            end_time=datetime.datetime.combine(
                today, datetime.time(13, 0), tzinfo=TEHRAN
            ),
            status=Appointment.Status.CONFIRMED,
            price=self.service.price,
            duration_minutes=self.service.duration_minutes,
            payment_deadline=now + datetime.timedelta(minutes=15),
        )

        login(self.client, "admin@test.com")
        resp = self.client.get("/api/v1/admin/stats/")
        self.assertEqual(resp.status_code, 200)
        data = resp.data
        self.assertEqual(data["users_count"], 4)
        self.assertEqual(data["businesses_by_status"]["approved"], 1)
        self.assertEqual(data["businesses_by_status"]["pending"], 0)
        self.assertEqual(data["appointments_by_status"]["PENDING"], 1)
        self.assertEqual(data["appointments_by_status"]["CONFIRMED"], 1)
        self.assertEqual(data["appointments_by_status"]["REJECTED"], 0)
        self.assertEqual(data["appointments_by_status"]["CANCELLED"], 0)
        self.assertEqual(data["appointments_by_status"]["COMPLETED"], 0)
        self.assertEqual(data["appointments_by_status"]["NO_SHOW"], 0)
        self.assertEqual(data["appointments_today"], 2)

        c2 = APIClient()
        login(c2, "cust@test.com")
        resp2 = c2.get("/api/v1/admin/stats/")
        self.assertEqual(resp2.status_code, 403)
