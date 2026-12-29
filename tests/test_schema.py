from rest_framework.test import APIClient
from django.test import TestCase


class TestSchema(TestCase):
    def setUp(self):
        self.client = APIClient()

    def test_schema_returns_200_and_paths(self):
        resp = self.client.get("/api/schema/")
        self.assertEqual(resp.status_code, 200)
        data = resp.data
        self.assertIn("paths", data)
        self.assertIsInstance(data["paths"], dict)

    def test_schema_includes_representative_endpoints(self):
        resp = self.client.get("/api/schema/")
        self.assertEqual(resp.status_code, 200)
        paths = resp.data["paths"]
        for path in (
            "/api/v1/auth/login/",
            "/api/v1/businesses/",
            "/api/v1/services/{id}/slots/",
            "/api/v1/appointments/",
            "/api/v1/admin/appointments/",
            "/api/v1/admin/stats/",
        ):
            self.assertIn(path, paths, path)

    def test_schema_security_scheme_jwt_auth(self):
        resp = self.client.get("/api/schema/")
        self.assertEqual(resp.status_code, 200)
        schemes = resp.data["components"]["securitySchemes"]
        self.assertIn("jwtAuth", schemes)

    def test_schema_contains_required_tags(self):
        resp = self.client.get("/api/schema/")
        self.assertEqual(resp.status_code, 200)
        data = resp.data
        operations = []
        tags = set()
        for path_item in data["paths"].values():
            for method, operation in path_item.items():
                if method.lower() not in {
                    "get",
                    "post",
                    "put",
                    "patch",
                    "delete",
                    "head",
                    "options",
                }:
                    continue
                if not isinstance(operation, dict):
                    continue
                operations.append(operation)
                self.assertTrue(
                    "tags" in operation and operation["tags"],
                    "operation missing tag",
                )
                self.assertTrue(operation.get("summary"), "operation missing summary")
                tags.update(operation["tags"])
        required = {
            "Authentication",
            "Business",
            "Service",
            "Scheduling",
            "Availability",
            "Appointment",
            "Admin",
        }
        self.assertTrue(required.issubset(tags))
        self.assertTrue(len(operations) > 0)

    def test_schema_publicly_accessible_without_auth(self):
        resp = self.client.get("/api/schema/")
        self.assertEqual(resp.status_code, 200)

    def test_docs_and_redoc_return_200(self):
        self.assertEqual(self.client.get("/api/docs/").status_code, 200)
        self.assertEqual(self.client.get("/api/redoc/").status_code, 200)
