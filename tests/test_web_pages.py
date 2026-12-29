import datetime
from pathlib import Path

from django.conf import settings
from django.test import Client, SimpleTestCase, TestCase
from django.core.management import call_command
from django.urls import reverse

from apps.businesses.models import Business
from apps.common.jalali import TEHRAN, format_jalali_date_fa, format_jalali_datetime_fa
from apps.services.models import Service
from apps.web.formatting import format_price, to_persian_digits


class TestWebPages(TestCase):
    def setUp(self):
        call_command("seed_clinic")

    def test_home_returns_200_and_shows_clinic(self):
        clinic = Business.objects.filter(status=Business.Status.APPROVED).first()
        response = self.client.get(reverse("web:home"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, clinic.name)
        self.assertContains(response, "خدمات")
        self.assertContains(response, 'dir="rtl"')
        self.assertContains(response, "Vazirmatn")

    def test_home_empty_state_without_clinic(self):
        Business.objects.all().delete()
        response = self.client.get(reverse("web:home"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response, "در حال حاضر کلینیکی برای نمایش وجود ندارد."
        )

    def test_services_list_returns_200(self):
        response = self.client.get(reverse("web:service-list"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "معاینه و مشاوره")
        self.assertContains(response, "عمومی")

    def test_services_list_empty_state_without_clinic(self):
        Business.objects.all().delete()
        response = self.client.get(reverse("web:service-list"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(
            response, "در حال حاضر خدمتی برای نمایش وجود ندارد."
        )

    def test_service_detail_returns_200(self):
        service = Service.objects.get(name="معاینه و مشاوره")
        response = self.client.get(reverse("web:service-detail", args=[service.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, service.name)
        self.assertContains(response, "۱۵۰٬۰۰۰ تومان")
        self.assertContains(response, "۱۵ دقیقه")

    def test_service_detail_inactive_returns_404(self):
        service = Service.objects.get(name="معاینه و مشاوره")
        service.is_active = False
        service.save()
        response = self.client.get(reverse("web:service-detail", args=[service.pk]))
        self.assertEqual(response.status_code, 404)
        self.assertContains(response, "صفحه پیدا نشد", status_code=404)
        service.is_active = True
        service.save()

    def test_service_detail_missing_returns_404(self):
        response = self.client.get(reverse("web:service-detail", args=[999999]))
        self.assertEqual(response.status_code, 404)

    def test_not_found_page(self):
        response = self.client.get("/this-page-does-not-exist/")
        self.assertEqual(response.status_code, 404)
        self.assertContains(response, "صفحه پیدا نشد", status_code=404)

    def test_context_processor_clinic(self):
        clinic = Business.objects.filter(status=Business.Status.APPROVED).first()
        response = self.client.get(reverse("web:home"))
        self.assertEqual(response.context["clinic"], clinic)

    def test_static_vendor_files_exist(self):
        base = Path(settings.BASE_DIR) / "static" / "vendor"
        self.assertTrue((base / "bootstrap" / "css" / "bootstrap.rtl.min.css").is_file())
        self.assertTrue((base / "bootstrap" / "js" / "bootstrap.bundle.min.js").is_file())
        self.assertTrue((base / "vazirmatn" / "Vazirmatn-Regular.woff2").is_file())
        self.assertTrue((base / "vazirmatn" / "Vazirmatn-Medium.woff2").is_file())
        self.assertTrue((base / "vazirmatn" / "Vazirmatn-Bold.woff2").is_file())


class TestWebFormatting(SimpleTestCase):
    def test_format_jalali_date_fa(self):
        self.assertEqual(
            format_jalali_date_fa(datetime.date(2026, 3, 21)),
            "شنبه ۱ فروردین ۱۴۰۵",
        )

    def test_format_jalali_datetime_fa(self):
        self.assertEqual(
            format_jalali_datetime_fa(datetime.datetime(2026, 3, 21, 9, 30, tzinfo=TEHRAN)),
            "شنبه ۱ فروردین ۱۴۰۵، ۰۹:۳۰",
        )

    def test_format_price(self):
        self.assertEqual(format_price(450000), "۴۵۰٬۰۰۰ تومان")

    def test_to_persian_digits(self):
        self.assertEqual(to_persian_digits(123), "۱۲۳")
