from django.conf import settings
from django.test import SimpleTestCase

from apps.common import messages as msg


class TestBrandingMessages(SimpleTestCase):
    def test_schema_title_and_description(self):
        self.assertEqual(
            msg.SCHEMA_TITLE, "دنتيست | سامانه رزرو نوبت کلینیک دندانپزشکی"
        )
        self.assertIn("کلینیک دندانپزشکی دنتيست", msg.SCHEMA_DESCRIPTION)

    def test_no_legacy_wording_in_messages(self):
        for name, value in vars(msg).items():
            if name.startswith("__"):
                continue
            strings = []
            if isinstance(value, str):
                strings = [value]
            elif isinstance(value, dict):
                strings = [item for item in value.values() if isinstance(item, str)]
            for index, text in enumerate(strings):
                with self.subTest(attribute=name, index=index):
                    self.assertNotIn("کسب‌وکار", text)
                    self.assertNotIn("سالن", text)

    def test_clinic_message_values(self):
        self.assertEqual(msg.BUSINESS_NOT_FOUND, "کلینیک پیدا نشد.")
        self.assertEqual(msg.BUSINESS_SUMMARY, "کلینیک")
        self.assertEqual(msg.BUSINESS_DESCRIPTION, "مدیریت کلینیک و دسته‌بندی‌ها.")
        self.assertEqual(msg.SERVICE_DESCRIPTION, "مدیریت خدمات کلینیک.")
        self.assertIn("کلینیک: {business_name}", msg.BOOKING_EMAIL_BODY)
        self.assertIn("کلینیک: {business_name}", msg.STATUS_EMAIL_BODY)
        self.assertIn("کلینیک: {business_name}", msg.REMINDER_EMAIL_BODY)


class TestBrandingConfig(SimpleTestCase):
    def test_compose_project_name_and_ports(self):
        content = (settings.BASE_DIR / "docker-compose.yml").read_text(encoding="utf-8")
        self.assertIn("name: dental-clinic-appointment-booking-system", content)
        self.assertIn('"8001:8000"', content)
        self.assertIn('"5001:80"', content)
        self.assertNotIn('"8000:8000"', content)
        self.assertNotIn('"5000:80"', content)
        self.assertNotIn('"25:25"', content)

    def test_env_example_values(self):
        content = (settings.BASE_DIR / ".env.example").read_text(encoding="utf-8")
        self.assertIn("POSTGRES_DB=dental", content)
        self.assertIn("POSTGRES_USER=dental", content)
        self.assertIn("POSTGRES_PASSWORD=dental_dev_password", content)
        self.assertIn("DEFAULT_FROM_EMAIL=noreply@dentist.local", content)
        self.assertNotIn("appointment_db", content)
        self.assertNotIn("appointment_user", content)
        self.assertNotIn("appointment.local", content)

    def test_settings_defaults_and_email(self):
        self.assertEqual(settings.DEFAULT_FROM_EMAIL, "noreply@dentist.local")
        # Django's test runner replaces NAME with the test database name.
        db_name = settings.DATABASES["default"]["NAME"]
        self.assertEqual(db_name.removeprefix("test_"), "dental")
        self.assertEqual(settings.DATABASES["default"]["USER"], "dental")

    def test_readme_has_no_legacy_wording_or_old_ports(self):
        content = (settings.BASE_DIR / "README.md").read_text(encoding="utf-8")
        self.assertNotIn("کسب‌وکار", content)
        self.assertNotIn("سالن", content)
        self.assertNotIn("localhost:8000", content)
        self.assertNotIn("localhost:5000", content)
        self.assertIn("localhost:8001", content)
        self.assertIn("localhost:5001", content)
        self.assertIn("dental-clinic", content)
