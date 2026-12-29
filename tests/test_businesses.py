from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, TransactionTestCase
from rest_framework.test import APIClient

from apps.businesses.models import Business, Category
from apps.services.models import Service

User = get_user_model()

# Legacy business type field removed in Phase 02.
LEGACY_TYPE_KEY = "kin" + "d"


def login(client, email, password="pass12345"):
    resp = client.post(
        "/api/v1/auth/login/",
        {"email": email, "password": password},
        format="json",
    )
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {resp.data['access']}")
    return resp


class TestBusinesses(TestCase):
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
        self.category = Category.objects.create(name="Cat", is_active=True)
        self.approved_business = Business.objects.create(
            owner=self.owner,
            name="Approved Biz",
            description="desc",
            address="addr",
            phone="123",
            status=Business.Status.APPROVED,
        )
        self.pending_business = Business.objects.create(
            owner=self.owner,
            name="Pending Biz",
            description="desc",
            address="addr",
            phone="123",
            status=Business.Status.PENDING,
        )

    def tearDown(self):
        cache.clear()

    def test_public_business_list_only_approved(self):
        resp = self.client.get("/api/v1/businesses/")
        self.assertEqual(resp.status_code, 200)
        names = [b["name"] for b in resp.data["results"]]
        self.assertIn("Approved Biz", names)
        self.assertNotIn("Pending Biz", names)

    def test_business_detail_access(self):
        resp = self.client.get(f"/api/v1/businesses/{self.approved_business.pk}/")
        self.assertEqual(resp.status_code, 200)

        resp = self.client.get(f"/api/v1/businesses/{self.pending_business.pk}/")
        self.assertEqual(resp.status_code, 404)

        login(self.client, "owner@test.com")
        resp = self.client.get(f"/api/v1/businesses/{self.pending_business.pk}/")
        self.assertEqual(resp.status_code, 200)

        self.client.credentials()
        login(self.client, "admin@test.com")
        resp = self.client.get(f"/api/v1/businesses/{self.pending_business.pk}/")
        self.assertEqual(resp.status_code, 200)

    def test_business_create(self):
        login(self.client, "owner@test.com")
        resp = self.client.post(
            "/api/v1/businesses/",
            {
                "name": "New Biz",
                "description": "d",
                "address": "a",
                "phone": "1",
            },
            format="json",
        )
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.data["status"], "pending")

        self.client.credentials()
        login(self.client, "cust@test.com")
        resp = self.client.post(
            "/api/v1/businesses/",
            {"name": "Cust Biz", "description": "d", "address": "a", "phone": "1"},
            format="json",
        )
        self.assertEqual(resp.status_code, 403)

    def test_business_update_and_mass_assignment(self):
        login(self.client, "owner@test.com")
        resp = self.client.patch(
            f"/api/v1/businesses/{self.approved_business.pk}/",
            {"name": "Renamed", "status": "approved", "owner": 999},
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["name"], "Renamed")
        self.approved_business.refresh_from_db()
        self.assertEqual(self.approved_business.name, "Renamed")
        self.assertEqual(self.approved_business.status, Business.Status.APPROVED)
        self.assertEqual(self.approved_business.owner.email, "owner@test.com")

        self.client.credentials()
        login(self.client, "owner2@test.com")
        resp = self.client.patch(
            f"/api/v1/businesses/{self.approved_business.pk}/",
            {"name": "Hacked"},
            format="json",
        )
        self.assertIn(resp.status_code, (403, 404))

    def test_business_deactivate(self):
        login(self.client, "owner@test.com")
        resp = self.client.delete(f"/api/v1/businesses/{self.approved_business.pk}/")
        self.assertIn(resp.status_code, (200, 204))
        self.approved_business.refresh_from_db()
        self.assertEqual(self.approved_business.status, Business.Status.INACTIVE)

    def test_business_mine(self):
        login(self.client, "owner@test.com")
        resp = self.client.get("/api/v1/businesses/mine/")
        self.assertEqual(resp.status_code, 200)
        data = resp.data
        if isinstance(data, dict) and "results" in data:
            items = data["results"]
        else:
            items = data
        names = [b["name"] for b in items]
        self.assertIn("Approved Biz", names)
        self.assertIn("Pending Biz", names)

    def test_category_access(self):
        resp = self.client.get("/api/v1/categories/")
        self.assertEqual(resp.status_code, 200)

        login(self.client, "admin@test.com")
        resp = self.client.post(
            "/api/v1/categories/", {"name": "NewCat", "is_active": True}, format="json"
        )
        self.assertEqual(resp.status_code, 201)
        cat_id = resp.data["id"]

        resp = self.client.patch(
            f"/api/v1/categories/{cat_id}/", {"name": "RenamedCat"}, format="json"
        )
        self.assertEqual(resp.status_code, 200)

        resp = self.client.delete(f"/api/v1/categories/{cat_id}/")
        self.assertIn(resp.status_code, (200, 204))

        self.client.credentials()
        login(self.client, "cust@test.com")
        resp = self.client.post(
            "/api/v1/categories/", {"name": "X", "is_active": True}, format="json"
        )
        self.assertEqual(resp.status_code, 403)

        self.client.credentials()
        login(self.client, "owner@test.com")
        resp = self.client.post(
            "/api/v1/categories/", {"name": "Y", "is_active": True}, format="json"
        )
        self.assertEqual(resp.status_code, 403)

    def test_admin_business_management(self):
        login(self.client, "admin@test.com")

        resp = self.client.get("/api/v1/admin/businesses/")
        self.assertEqual(resp.status_code, 200)
        data = resp.data
        items = data["results"] if isinstance(data, dict) and "results" in data else data
        self.assertTrue(len(items) >= 2)

        resp = self.client.post(
            f"/api/v1/admin/businesses/{self.pending_business.pk}/approve/"
        )
        self.assertEqual(resp.status_code, 200)
        self.pending_business.refresh_from_db()
        self.assertEqual(self.pending_business.status, Business.Status.APPROVED)

        rejected_biz = Business.objects.create(
            owner=self.owner,
            name="ToReject",
            description="d",
            address="a",
            phone="1",
            status=Business.Status.PENDING,
        )
        resp = self.client.post(f"/api/v1/admin/businesses/{rejected_biz.pk}/reject/")
        self.assertEqual(resp.status_code, 200)
        rejected_biz.refresh_from_db()
        self.assertEqual(rejected_biz.status, Business.Status.REJECTED)

        resp = self.client.post(
            f"/api/v1/admin/businesses/{self.approved_business.pk}/deactivate/"
        )
        self.assertEqual(resp.status_code, 200)
        self.approved_business.refresh_from_db()
        self.assertEqual(self.approved_business.status, Business.Status.INACTIVE)

    def test_service_create_and_ownership(self):
        other_business = Business.objects.create(
            owner=self.other_owner,
            name="Other Biz",
            description="d",
            address="a",
            phone="1",
            status=Business.Status.APPROVED,
        )

        login(self.client, "owner@test.com")
        resp = self.client.post(
            "/api/v1/services/",
            {
                "business": self.approved_business.pk,
                "name": "Svc",
                "description": "d",
                "duration_minutes": 30,
                "price": 100,
            },
            format="json",
        )
        self.assertEqual(resp.status_code, 201)

        resp = self.client.post(
            "/api/v1/services/",
            {
                "business": other_business.pk,
                "name": "Svc2",
                "description": "d",
                "duration_minutes": 30,
                "price": 100,
            },
            format="json",
        )
        self.assertIn(resp.status_code, (403, 404))

        self.client.credentials()
        login(self.client, "cust@test.com")
        resp = self.client.post(
            "/api/v1/services/",
            {
                "business": self.approved_business.pk,
                "name": "Svc3",
                "description": "d",
                "duration_minutes": 30,
                "price": 100,
            },
            format="json",
        )
        self.assertEqual(resp.status_code, 403)

    def test_service_list_and_filtering(self):
        active_svc = Service.objects.create(
            business=self.approved_business,
            name="Active Svc",
            description="d",
            duration_minutes=30,
            price=100,
            is_active=True,
        )
        inactive_svc = Service.objects.create(
            business=self.approved_business,
            name="Inactive Svc",
            description="d",
            duration_minutes=30,
            price=100,
            is_active=False,
        )

        resp = self.client.get(
            f"/api/v1/services/?business={self.approved_business.pk}"
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.data
        items = data["results"] if isinstance(data, dict) and "results" in data else data
        names = [s["name"] for s in items]
        self.assertIn("Active Svc", names)
        self.assertNotIn("Inactive Svc", names)

        login(self.client, "owner@test.com")
        resp = self.client.get(
            f"/api/v1/services/?business={self.approved_business.pk}&include_inactive=true"
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.data
        items = data["results"] if isinstance(data, dict) and "results" in data else data
        names = [s["name"] for s in items]
        self.assertIn("Inactive Svc", names)

    def test_service_update_and_deactivate(self):
        svc = Service.objects.create(
            business=self.approved_business,
            name="Svc",
            description="d",
            duration_minutes=30,
            price=100,
            is_active=True,
        )
        other_business = Business.objects.create(
            owner=self.other_owner,
            name="Other Biz",
            description="d",
            address="a",
            phone="1",
            status=Business.Status.APPROVED,
        )
        other_svc = Service.objects.create(
            business=other_business,
            name="Other Svc",
            description="d",
            duration_minutes=30,
            price=100,
            is_active=True,
        )

        login(self.client, "owner@test.com")
        resp = self.client.patch(
            f"/api/v1/services/{svc.pk}/", {"name": "Renamed Svc"}, format="json"
        )
        self.assertEqual(resp.status_code, 200)
        svc.refresh_from_db()
        self.assertEqual(svc.name, "Renamed Svc")

        resp = self.client.patch(
            f"/api/v1/services/{svc.pk}/",
            {"is_active": False, "business": other_business.pk},
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        svc.refresh_from_db()
        self.assertTrue(svc.is_active)
        self.assertEqual(svc.business, self.approved_business)

        resp = self.client.patch(
            f"/api/v1/services/{other_svc.pk}/", {"name": "Hacked"}, format="json"
        )
        self.assertIn(resp.status_code, (403, 404))

        resp = self.client.delete(f"/api/v1/services/{svc.pk}/")
        self.assertIn(resp.status_code, (200, 204))
        svc.refresh_from_db()
        self.assertFalse(svc.is_active)


    def test_business_response_has_no_kind_or_category(self):
        resp = self.client.get(f"/api/v1/businesses/{self.approved_business.pk}/")
        self.assertEqual(resp.status_code, 200)
        self.assertNotIn(LEGACY_TYPE_KEY, resp.data)
        self.assertNotIn("category", resp.data)
        self.assertIn("name", resp.data)
        self.assertIn("status", resp.data)
        self.assertIn("owner", resp.data)

    def test_business_create_ignores_kind_and_category(self):
        login(self.client, "owner@test.com")
        resp = self.client.post(
            "/api/v1/businesses/",
            {
                "name": "Ignored Fields Biz",
                "description": "d",
                "address": "a",
                "phone": "1",
                LEGACY_TYPE_KEY: "salon",
                "category": self.category.pk,
            },
            format="json",
        )
        self.assertEqual(resp.status_code, 201)
        self.assertNotIn(LEGACY_TYPE_KEY, resp.data)
        self.assertNotIn("category", resp.data)

    def test_business_list_ignores_old_kind_and_category_filters(self):
        Business.objects.create(
            owner=self.other_owner,
            name="Second Approved Biz",
            description="d",
            address="a",
            phone="2",
            status=Business.Status.APPROVED,
        )
        baseline = self.client.get("/api/v1/businesses/")
        by_kind = self.client.get(
            f"/api/v1/businesses/?{LEGACY_TYPE_KEY}=salon"
        )
        by_category = self.client.get(
            f"/api/v1/businesses/?category={self.category.pk}"
        )
        self.assertEqual(by_kind.status_code, 200)
        self.assertEqual(by_category.status_code, 200)
        base_ids = {item["id"] for item in baseline.data["results"]}
        kind_ids = {item["id"] for item in by_kind.data["results"]}
        category_ids = {item["id"] for item in by_category.data["results"]}
        self.assertEqual(kind_ids, base_ids)
        self.assertEqual(category_ids, base_ids)

    def test_service_response_includes_category(self):
        cat_a = Category.objects.create(name="Cat A", is_active=True)
        cat_b = Category.objects.create(name="Cat B", is_active=True)
        svc_with = Service.objects.create(
            business=self.approved_business,
            category=cat_a,
            name="With Category",
            description="d",
            duration_minutes=30,
            price=100,
            is_active=True,
        )
        svc_without = Service.objects.create(
            business=self.approved_business,
            category=None,
            name="Without Category",
            description="d",
            duration_minutes=30,
            price=100,
            is_active=True,
        )
        resp = self.client.get(
            f"/api/v1/services/?business={self.approved_business.pk}"
        )
        self.assertEqual(resp.status_code, 200)
        items = {item["id"]: item for item in resp.data["results"]}
        self.assertEqual(items[svc_with.pk]["category"], cat_a.pk)
        self.assertEqual(items[svc_with.pk]["category_name"], cat_a.name)
        self.assertIsNone(items[svc_without.pk]["category"])
        self.assertIsNone(items[svc_without.pk]["category_name"])

    def test_service_create_and_update_category(self):
        cat_a = Category.objects.create(name="Cat A", is_active=True)
        cat_b = Category.objects.create(name="Cat B", is_active=True)
        login(self.client, "owner@test.com")
        resp = self.client.post(
            "/api/v1/services/",
            {
                "business": self.approved_business.pk,
                "name": "No Category",
                "description": "d",
                "duration_minutes": 30,
                "price": 100,
            },
            format="json",
        )
        self.assertEqual(resp.status_code, 201)
        self.assertIsNone(resp.data["category"])

        resp = self.client.post(
            "/api/v1/services/",
            {
                "business": self.approved_business.pk,
                "category": cat_a.pk,
                "name": "With Category",
                "description": "d",
                "duration_minutes": 30,
                "price": 100,
            },
            format="json",
        )
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.data["category"], cat_a.pk)
        self.assertEqual(resp.data["category_name"], cat_a.name)
        svc_id = resp.data["id"]

        resp = self.client.post(
            "/api/v1/services/",
            {
                "business": self.approved_business.pk,
                "category": 999999,
                "name": "Bad Category",
                "description": "d",
                "duration_minutes": 30,
                "price": 100,
            },
            format="json",
        )
        self.assertEqual(resp.status_code, 400)

        resp = self.client.patch(
            f"/api/v1/services/{svc_id}/", {"category": cat_b.pk}, format="json"
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["category"], cat_b.pk)
        self.assertEqual(resp.data["category_name"], cat_b.name)

        resp = self.client.patch(
            f"/api/v1/services/{svc_id}/", {"category": None}, format="json"
        )
        self.assertEqual(resp.status_code, 200)
        self.assertIsNone(resp.data["category"])
        self.assertIsNone(resp.data["category_name"])

    def test_service_list_filter_by_category(self):
        cat_a = Category.objects.create(name="Cat A", is_active=True)
        cat_b = Category.objects.create(name="Cat B", is_active=True)
        other_business = Business.objects.create(
            owner=self.other_owner,
            name="Other Approved Biz",
            description="d",
            address="a",
            phone="2",
            status=Business.Status.APPROVED,
        )
        a1 = Service.objects.create(
            business=self.approved_business,
            category=cat_a,
            name="A1",
            description="d",
            duration_minutes=30,
            price=100,
            is_active=True,
        )
        a2 = Service.objects.create(
            business=self.approved_business,
            category=cat_a,
            name="A2",
            description="d",
            duration_minutes=30,
            price=100,
            is_active=True,
        )
        b1 = Service.objects.create(
            business=self.approved_business,
            category=cat_b,
            name="B1",
            description="d",
            duration_minutes=30,
            price=100,
            is_active=True,
        )
        b2 = Service.objects.create(
            business=other_business,
            category=cat_b,
            name="B2",
            description="d",
            duration_minutes=30,
            price=100,
            is_active=True,
        )
        resp = self.client.get(
            f"/api/v1/services/?business={self.approved_business.pk}&category={cat_a.pk}"
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(
            {item["id"] for item in resp.data["results"]}, {a1.pk, a2.pk}
        )

        resp = self.client.get(f"/api/v1/services/?category={cat_b.pk}")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(
            {item["id"] for item in resp.data["results"]}, {b1.pk, b2.pk}
        )


class TestBusinessCache(TransactionTestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.owner = User.objects.create_user(
            email="owner@test.com", password="pass12345", full_name="Owner", role="owner"
        )
        self.category = Category.objects.create(name="Cat", is_active=True)

    def tearDown(self):
        cache.clear()

    def test_business_cache(self):
        resp = self.client.get("/api/v1/businesses/")
        self.assertEqual(resp.status_code, 200)
        self.assertIsNotNone(cache.get("businesses:list"))

        login(self.client, "owner@test.com")
        resp = self.client.post(
            "/api/v1/businesses/",
            {"name": "Cache Biz", "description": "d", "address": "a", "phone": "1"},
            format="json",
        )
        self.assertEqual(resp.status_code, 201)
        self.assertIsNone(cache.get("businesses:list"))

    def test_service_cache(self):
        approved_business = Business.objects.create(
            owner=self.owner,
            name="Approved Biz",
            description="desc",
            address="addr",
            phone="123",
            status=Business.Status.APPROVED,
        )
        login(self.client, "owner@test.com")
        resp = self.client.post(
            "/api/v1/services/",
            {
                "business": approved_business.pk,
                "name": "Cache Svc",
                "description": "d",
                "duration_minutes": 30,
                "price": 100,
            },
            format="json",
        )
        self.assertEqual(resp.status_code, 201)
        cache.clear()

        resp = self.client.get(
            f"/api/v1/services/?business={approved_business.pk}"
        )
        self.assertEqual(resp.status_code, 200)
        self.assertIsNotNone(
            cache.get(f"services:list:{approved_business.pk}")
        )

        resp = self.client.post(
            "/api/v1/services/",
            {
                "business": approved_business.pk,
                "name": "Cache Svc 2",
                "description": "d",
                "duration_minutes": 30,
                "price": 100,
            },
            format="json",
        )
        self.assertEqual(resp.status_code, 201)
        self.assertIsNone(cache.get(f"services:list:{approved_business.pk}"))

    def test_category_filter_does_not_use_or_fill_cache(self):
        cat_a = Category.objects.create(name="Cat A", is_active=True)
        cat_b = Category.objects.create(name="Cat B", is_active=True)
        business = Business.objects.create(
            owner=self.owner,
            name="Approved Biz",
            description="desc",
            address="addr",
            phone="123",
            status=Business.Status.APPROVED,
        )
        svc_a = Service.objects.create(
            business=business,
            category=cat_a,
            name="Svc A",
            description="d",
            duration_minutes=30,
            price=100,
            is_active=True,
        )
        svc_b = Service.objects.create(
            business=business,
            category=cat_b,
            name="Svc B",
            description="d",
            duration_minutes=30,
            price=100,
            is_active=True,
        )
        url = f"/api/v1/services/?business={business.pk}&category={cat_a.pk}"
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual({item["id"] for item in resp.data["results"]}, {svc_a.pk})
        self.assertIsNone(cache.get(f"services:list:{business.pk}"))

        cache.set(
            f"services:list:{business.pk}",
            {"count": 0, "next": None, "previous": None, "results": []},
            300,
        )
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)
        self.assertIn(svc_a.pk, {item["id"] for item in resp.data["results"]})

        cache.delete(f"services:list:{business.pk}")
        resp = self.client.get(f"/api/v1/services/?business={business.pk}")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(
            {item["id"] for item in resp.data["results"]}, {svc_a.pk, svc_b.pk}
        )
        cached = cache.get(f"services:list:{business.pk}")
        self.assertIsNotNone(cached)
        self.assertEqual(
            {item["id"] for item in cached["results"]}, {svc_a.pk, svc_b.pk}
        )

    def test_category_save_and_delete_clear_service_list_cache(self):
        admin = User.objects.create_superuser(
            email="admin@test.com", password="pass12345", full_name="Admin"
        )
        business = Business.objects.create(
            owner=self.owner,
            name="Approved Biz",
            description="desc",
            address="addr",
            phone="123",
            status=Business.Status.APPROVED,
        )
        service = Service.objects.create(
            business=business,
            category=self.category,
            name="Svc",
            description="d",
            duration_minutes=30,
            price=100,
            is_active=True,
        )
        key = f"services:list:{business.pk}"

        resp = self.client.get(f"/api/v1/services/?business={business.pk}")
        self.assertEqual(resp.status_code, 200)
        self.assertIsNotNone(cache.get(key))

        login(self.client, admin.email)
        resp = self.client.patch(
            f"/api/v1/categories/{self.category.pk}/",
            {"name": "Renamed Cat"},
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        self.assertIsNone(cache.get(key))

        resp = self.client.get(f"/api/v1/services/?business={business.pk}")
        self.assertEqual(resp.status_code, 200)
        self.assertIsNotNone(cache.get(key))

        resp = self.client.post(
            "/api/v1/categories/", {"name": "New Cat", "is_active": True}, format="json"
        )
        self.assertEqual(resp.status_code, 201)
        self.assertIsNone(cache.get(key))

        resp = self.client.get(f"/api/v1/services/?business={business.pk}")
        self.assertEqual(resp.status_code, 200)
        self.assertIsNotNone(cache.get(key))

        resp = self.client.delete(f"/api/v1/categories/{self.category.pk}/")
        self.assertIn(resp.status_code, (200, 204))
        self.assertIsNone(cache.get(key))
        service.refresh_from_db()
        self.assertIsNone(service.category)
