from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

User = get_user_model()


class TestAuth(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()
        self.superuser = User.objects.create_superuser(
            email="admin@test.com", password="pass12345", full_name="Admin"
        )
        self.normal_user = User.objects.create_user(
            email="user@test.com", password="pass12345", full_name="User"
        )

    def tearDown(self):
        cache.clear()

    def test_register_success(self):
        resp = self.client.post(
            "/api/v1/auth/register/",
            {"email": "new@test.com", "full_name": "New User", "password": "pass12345"},
            format="json",
        )
        self.assertEqual(resp.status_code, 201)
        user = User.objects.get(email="new@test.com")
        self.assertEqual(user.role, "customer")
        self.assertFalse(user.is_staff)

    def test_duplicate_email(self):
        payload = {"email": "dup@test.com", "full_name": "U", "password": "pass12345"}
        self.client.post("/api/v1/auth/register/", payload, format="json")
        resp = self.client.post("/api/v1/auth/register/", payload, format="json")
        self.assertEqual(resp.status_code, 400)

    def test_register_ignores_role_and_is_staff(self):
        resp = self.client.post(
            "/api/v1/auth/register/",
            {
                "email": "role@test.com",
                "full_name": "Role User",
                "password": "pass12345",
                "role": "owner",
                "is_staff": True,
            },
            format="json",
        )
        self.assertEqual(resp.status_code, 201)
        user = User.objects.get(email="role@test.com")
        self.assertEqual(user.role, "customer")
        self.assertFalse(user.is_staff)

    def test_login_success(self):
        resp = self.client.post(
            "/api/v1/auth/login/",
            {"email": "user@test.com", "password": "pass12345"},
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        self.assertIn("access", resp.data)
        self.assertIn("refresh", resp.data)

    def test_token_refresh(self):
        login_resp = self.client.post(
            "/api/v1/auth/login/",
            {"email": "user@test.com", "password": "pass12345"},
            format="json",
        )
        refresh = login_resp.data["refresh"]
        resp = self.client.post(
            "/api/v1/auth/token/refresh/", {"refresh": refresh}, format="json"
        )
        self.assertEqual(resp.status_code, 200)
        self.assertIn("access", resp.data)

    def test_logout_blacklists_refresh(self):
        login_resp = self.client.post(
            "/api/v1/auth/login/",
            {"email": "user@test.com", "password": "pass12345"},
            format="json",
        )
        refresh = login_resp.data["refresh"]
        access = login_resp.data["access"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
        logout_resp = self.client.post(
            "/api/v1/auth/logout/", {"refresh": refresh}, format="json"
        )
        self.assertEqual(logout_resp.status_code, 200)
        refresh_resp = self.client.post(
            "/api/v1/auth/token/refresh/", {"refresh": refresh}, format="json"
        )
        self.assertEqual(refresh_resp.status_code, 401)

    def test_no_or_invalid_token(self):
        resp = self.client.get("/api/v1/auth/me/")
        self.assertEqual(resp.status_code, 401)
        self.client.credentials(HTTP_AUTHORIZATION="Bearer bogus.token.value")
        resp = self.client.get("/api/v1/auth/me/")
        self.assertEqual(resp.status_code, 401)

    def test_change_password(self):
        login_resp = self.client.post(
            "/api/v1/auth/login/",
            {"email": "user@test.com", "password": "pass12345"},
            format="json",
        )
        access = login_resp.data["access"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
        resp = self.client.post(
            "/api/v1/auth/change-password/",
            {"current_password": "pass12345", "new_password": "newpass12345"},
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        resp = self.client.post(
            "/api/v1/auth/change-password/",
            {"current_password": "wrongpass", "new_password": "anotherpass12345"},
            format="json",
        )
        self.assertEqual(resp.status_code, 400)

    def test_profile_update(self):
        login_resp = self.client.post(
            "/api/v1/auth/login/",
            {"email": "user@test.com", "password": "pass12345"},
            format="json",
        )
        access = login_resp.data["access"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
        resp = self.client.patch(
            "/api/v1/auth/me/",
            {
                "full_name": "Updated Name",
                "phone": "09120000000",
                "email": "changed@test.com",
                "role": "owner",
            },
            format="json",
        )
        self.assertEqual(resp.status_code, 200)
        self.normal_user.refresh_from_db()
        self.assertEqual(self.normal_user.full_name, "Updated Name")
        self.assertEqual(self.normal_user.phone, "09120000000")
        self.assertEqual(self.normal_user.email, "user@test.com")
        self.assertEqual(self.normal_user.role, "customer")

    def test_admin_user_list_and_role_change(self):
        login_resp = self.client.post(
            "/api/v1/auth/login/",
            {"email": "admin@test.com", "password": "pass12345"},
            format="json",
        )
        access = login_resp.data["access"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
        list_resp = self.client.get("/api/v1/admin/users/")
        self.assertEqual(list_resp.status_code, 200)
        role_resp = self.client.patch(
            f"/api/v1/admin/users/{self.normal_user.pk}/role/",
            {"role": "owner"},
            format="json",
        )
        self.assertEqual(role_resp.status_code, 200)
        self.normal_user.refresh_from_db()
        self.assertEqual(self.normal_user.role, "owner")

        nlogin = self.client.post(
            "/api/v1/auth/login/",
            {"email": "user@test.com", "password": "pass12345"},
            format="json",
        )
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {nlogin.data['access']}")
        self.assertEqual(self.client.get("/api/v1/admin/users/").status_code, 403)
        self.assertEqual(
            self.client.patch(
                f"/api/v1/admin/users/{self.normal_user.pk}/role/",
                {"role": "customer"},
                format="json",
            ).status_code,
            403,
        )
