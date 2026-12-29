from django.conf import settings
from django.test import SimpleTestCase


class TestSettings(SimpleTestCase):
    def test_time_zone_and_language(self):
        self.assertEqual(settings.TIME_ZONE, "Asia/Tehran")
        self.assertTrue(settings.USE_TZ)
        self.assertEqual(settings.LANGUAGE_CODE, "fa")
        self.assertEqual(settings.CELERY_TIMEZONE, "Asia/Tehran")

    def test_redis_db_separation(self):
        cache_location = settings.CACHES["default"]["LOCATION"]
        self.assertTrue(cache_location.endswith("/2"))
        self.assertTrue(settings.CELERY_BROKER_URL.endswith("/1"))

    def test_app_configuration(self):
        self.assertIn("rest_framework", settings.INSTALLED_APPS)
        self.assertIn(
            "rest_framework_simplejwt.token_blacklist", settings.INSTALLED_APPS
        )
        self.assertIn("django_filters", settings.INSTALLED_APPS)
        self.assertIn("django_celery_beat", settings.INSTALLED_APPS)
        self.assertIn("drf_spectacular", settings.INSTALLED_APPS)
