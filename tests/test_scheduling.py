from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, TransactionTestCase
from rest_framework.test import APIClient

from apps.businesses.models import Business
from apps.services.models import Service
from apps.scheduling.models import BlockedTime, DayOff, WorkingHour

User = get_user_model()


def login(client, email, password="pass12345"):
    resp = client.post(
        "/api/v1/auth/login/",
        {"email": email, "password": password},
        format="json",
    )
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {resp.data['access']}")
    return resp


class TestScheduling(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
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
        self.approved_business = Business.objects.create(
            owner=self.owner,
            name="Approved Biz",
            description="desc",
            address="addr",
            phone="123",
            status=Business.Status.APPROVED,
        )

    def tearDown(self):
        cache.clear()

    def test_working_hours_put_get_replace(self):
        login(self.client, "owner@test.com")
        payload = {
            "working_hours": [
                {"weekday": 0, "start_time": "09:00", "end_time": "12:00"},
                {"weekday": 0, "start_time": "13:00", "end_time": "17:00"},
            ]
        }
        resp = self.client.put(
            f"/api/v1/businesses/{self.approved_business.pk}/working-hours/",
            payload,
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.data["working_hours"]), 2)

        resp = self.client.get(
            f"/api/v1/businesses/{self.approved_business.pk}/working-hours/"
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.data["working_hours"]), 2)

        payload2 = {
            "working_hours": [
                {"weekday": 1, "start_time": "10:00", "end_time": "11:00"}
            ]
        }
        resp = self.client.put(
            f"/api/v1/businesses/{self.approved_business.pk}/working-hours/",
            payload2,
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        resp = self.client.get(
            f"/api/v1/businesses/{self.approved_business.pk}/working-hours/"
        )
        self.assertEqual(len(resp.data["working_hours"]), 1)
        self.assertEqual(resp.data["working_hours"][0]["weekday"], 1)

    def test_working_hours_overlap(self):
        login(self.client, "owner@test.com")
        payload = {
            "working_hours": [
                {"weekday": 0, "start_time": "09:00", "end_time": "12:00"},
                {"weekday": 0, "start_time": "11:00", "end_time": "13:00"},
            ]
        }
        resp = self.client.put(
            f"/api/v1/businesses/{self.approved_business.pk}/working-hours/",
            payload,
            format="json",
        )
        self.assertEqual(resp.status_code, 400)

    def test_working_hours_invalid_range(self):
        login(self.client, "owner@test.com")
        payload = {
            "working_hours": [
                {"weekday": 0, "start_time": "12:00", "end_time": "09:00"}
            ]
        }
        resp = self.client.put(
            f"/api/v1/businesses/{self.approved_business.pk}/working-hours/",
            payload,
            format="json",
        )
        self.assertEqual(resp.status_code, 400)

    def test_working_hours_object_level(self):
        resp = self.client.get(
            f"/api/v1/businesses/{self.approved_business.pk}/working-hours/"
        )
        self.assertEqual(resp.status_code, 200)

        login(self.client, "owner2@test.com")
        resp = self.client.put(
            f"/api/v1/businesses/{self.approved_business.pk}/working-hours/",
            {"working_hours": []},
            format="json",
        )
        self.assertIn(resp.status_code, (403, 404))

        self.client.credentials()
        login(self.client, "cust@test.com")
        resp = self.client.put(
            f"/api/v1/businesses/{self.approved_business.pk}/working-hours/",
            {"working_hours": []},
            format="json",
        )
        self.assertEqual(resp.status_code, 403)

    def test_dayoff_create_get_duplicate_delete_invalid(self):
        login(self.client, "owner@test.com")
        resp = self.client.post(
            f"/api/v1/businesses/{self.approved_business.pk}/days-off/",
            {"date": "1405-10-01", "reason": "holiday"},
            format="json",
        )
        self.assertEqual(resp.status_code, 201)
        self.assertIn("date_jalali", resp.data)
        dayoff_id = resp.data["id"]

        resp = self.client.get(
            f"/api/v1/businesses/{self.approved_business.pk}/days-off/"
        )
        self.assertEqual(resp.status_code, 200)
        items = (
            resp.data["results"]
            if isinstance(resp.data, dict) and "results" in resp.data
            else resp.data
        )
        self.assertTrue(any(d["id"] == dayoff_id for d in items))

        resp = self.client.post(
            f"/api/v1/businesses/{self.approved_business.pk}/days-off/",
            {"date": "1405-10-01"},
            format="json",
        )
        self.assertEqual(resp.status_code, 400)

        resp = self.client.post(
            f"/api/v1/businesses/{self.approved_business.pk}/days-off/",
            {"date": "1405-13-40"},
            format="json",
        )
        self.assertEqual(resp.status_code, 400)

        resp = self.client.delete(f"/api/v1/days-off/{dayoff_id}/")
        self.assertEqual(resp.status_code, 204)

        resp = self.client.delete(f"/api/v1/days-off/{dayoff_id}/")
        self.assertEqual(resp.status_code, 404)

    def test_blocked_time_create_delete_invalid(self):
        login(self.client, "owner@test.com")
        resp = self.client.post(
            f"/api/v1/businesses/{self.approved_business.pk}/blocked-times/",
            {
                "start_time": "2026-03-21T12:00:00+03:30",
                "end_time": "2026-03-21T13:00:00+03:30",
                "reason": "lunch",
            },
            format="json",
        )
        self.assertEqual(resp.status_code, 201)
        bt_id = resp.data["id"]

        resp = self.client.post(
            f"/api/v1/businesses/{self.approved_business.pk}/blocked-times/",
            {
                "start_time": "2026-03-21T13:00:00+03:30",
                "end_time": "2026-03-21T12:00:00+03:30",
            },
            format="json",
        )
        self.assertEqual(resp.status_code, 400)

        resp = self.client.delete(f"/api/v1/blocked-times/{bt_id}/")
        self.assertEqual(resp.status_code, 204)

        resp = self.client.delete(f"/api/v1/blocked-times/{bt_id}/")
        self.assertEqual(resp.status_code, 404)


class TestSchedulingCache(TransactionTestCase):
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

    def tearDown(self):
        cache.clear()

    def test_cache_invalidation(self):
        service = Service.objects.create(
            business=self.approved_business,
            name="Cache Svc",
            description="d",
            duration_minutes=30,
            price=100,
            is_active=True,
        )
        cache.set(f"slots:{service.pk}:1", "x")
        login(self.client, "owner@test.com")
        payload = {"working_hours": []}
        resp = self.client.put(
            f"/api/v1/businesses/{self.approved_business.pk}/working-hours/",
            payload,
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        self.assertIsNone(cache.get(f"slots:{service.pk}:1"))
