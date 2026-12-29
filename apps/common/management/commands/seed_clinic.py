"""Management command to seed the fixed Dentist clinic and its catalog."""

import datetime

from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.accounts.models import User
from apps.businesses.models import Business, Category
from apps.common.jalali import iranian_weekday
from apps.scheduling.models import DayOff, WorkingHour
from apps.services.models import Service


class Command(BaseCommand):
    help = "Seed the fixed Dentist clinic, catalog, working hours and day-offs."

    def handle(self, *args, **options):
        # Admin user.
        admin_user, _ = User.objects.get_or_create(email="admin@dentist.local")
        admin_user.full_name = "مدیر سامانه"
        admin_user.role = User.Role.OWNER
        admin_user.is_staff = True
        admin_user.is_superuser = True
        admin_user.is_active = True
        admin_user.set_password("Admin@12345")
        admin_user.save()

        # Clinic manager (dentist).
        dentist, _ = User.objects.get_or_create(email="dentist@dentist.local")
        dentist.full_name = "دکتر سارا محمدی"
        dentist.role = User.Role.OWNER
        dentist.phone = "09120000001"
        dentist.is_staff = False
        dentist.is_superuser = False
        dentist.is_active = True
        dentist.set_password("Dentist@12345")
        dentist.save()

        # Single clinic row.
        clinic, _ = Business.objects.get_or_create(
            name="کلینیک دندانپزشکی دنتيست", defaults={"owner": dentist}
        )
        clinic.description = (
            "کلینیک دندانپزشکی دنتيست با کادر متخصص و تجهیزات مدرن، "
            "خدمات عمومی، ترمیمی، زیبایی، ارتودنسی، ایمپلنت و دندانپزشکی "
            "کودکان را ارائه می‌دهد."
        )
        clinic.address = "تهران، خیابان ولیعصر، کوچه بهار، پلاک ۱۲، طبقه دوم"
        clinic.phone = "021-91000000"
        clinic.status = Business.Status.APPROVED
        clinic.owner = dentist
        clinic.save()

        # Categories.
        category_names = [
            "عمومی",
            "ترمیمی",
            "زیبایی",
            "ارتودنسی",
            "ایمپلنت",
            "کودکان",
        ]
        categories = {}
        for name in category_names:
            category, _ = Category.objects.get_or_create(name=name)
            category.is_active = True
            category.save()
            categories[name] = category

        # Services: (category, name, duration, price, description).
        services = [
            ("عمومی", "معاینه و مشاوره", 15, 150000,
             "معاینه عمومی دندان‌ها و مشاوره درمانی توسط دندانپزشک."),
            ("عمومی", "جرم‌گیری و بروساژ", 30, 450000,
             "پاکسازی جرم و پلاک دندانی و براق‌سازی سطح دندان‌ها."),
            ("عمومی", "فلوراید تراپی", 20, 300000,
             "استفاده از فلوراید برای تقویت مینای دندان و پیشگیری از پوسیدگی."),
            ("ترمیمی", "ترمیم کامپوزیت", 45, 900000,
             "ترمیم دندان‌های آسیب‌دیده با مواد کامپوزیت همرنگ دندان."),
            ("ترمیمی", "عصب‌کشی دندان", 60, 1800000,
             "درمان ریشه دندان برای رفع عفونت و حفظ دندان."),
            ("ترمیمی", "کشیدن دندان", 30, 700000,
             "کشیدن دندان آسیب‌دیده یا غیرقابل ترمیم با بی‌حسی موضعی."),
            ("ترمیمی", "روکش دندان", 60, 3500000,
             "پوشش دندان با روکش برای بازسازی شکل و عملکرد آن."),
            ("زیبایی", "بلیچینگ دندان", 45, 2500000,
             "سفید کردن دندان‌ها برای بهبود ظاهر لبخند."),
            ("زیبایی", "کامپوزیت ونیر", 60, 4000000,
             "پوشش نازک کامپوزیت روی دندان برای اصلاح رنگ و شکل."),
            ("زیبایی", "لمینت سرامیکی", 90, 6000000,
             "نصب پوسته سرامیکی روی دندان برای زیبایی و دوام بالا."),
            ("ارتودنسی", "مشاوره ارتودنسی", 30, 500000,
             "ارزیابی وضعیت دندان‌ها و طرح درمان ارتودنسی."),
            ("ارتودنسی", "نصب براکت ارتودنسی", 60, 5000000,
             "نصب براکت‌ها برای اصلاح ناهنجاری‌های دندانی."),
            ("ایمپلنت", "مشاوره ایمپلنت", 30, 500000,
             "بررسی شرایط بیمار برای کاشت دندان و طرح درمان."),
            ("ایمپلنت", "جراحی ایمپلنت", 90, 12000000,
             "کاشت پایه تیتانیومی در فک برای جایگزینی دندان از دست رفته."),
            ("کودکان", "معاینه دندانپزشکی کودکان", 20, 200000,
             "معاینه و ارزیابی سلامت دهان و دندان کودکان."),
            ("کودکان", "فیشورسیلانت", 30, 600000,
             "پوشش شیارهای دندان کودک برای پیشگیری از پوسیدگی."),
        ]

        for category_name, service_name, duration, price, description in services:
            service, _ = Service.objects.get_or_create(
                business=clinic,
                name=service_name,
                defaults={
                    "duration_minutes": duration,
                    "price": price,
                    "description": description,
                    "category": categories[category_name],
                    "is_active": True,
                },
            )
            service.category = categories[category_name]
            service.description = description
            service.duration_minutes = duration
            service.price = price
            service.is_active = True
            service.save()

        # Working hours: replace on each run.
        WorkingHour.objects.filter(business=clinic).delete()
        for weekday in (0, 1, 2, 3, 4):
            WorkingHour.objects.create(
                business=clinic,
                weekday=weekday,
                start_time=datetime.time(9, 0),
                end_time=datetime.time(18, 0),
            )
        WorkingHour.objects.create(
            business=clinic,
            weekday=5,
            start_time=datetime.time(9, 0),
            end_time=datetime.time(13, 0),
        )

        # Two upcoming day-offs (next non-Friday days starting tomorrow).
        today = timezone.localdate()
        day_off_dates = []
        candidate = today + datetime.timedelta(days=1)
        while len(day_off_dates) < 2:
            if iranian_weekday(candidate) != 6:
                day_off_dates.append(candidate)
            candidate += datetime.timedelta(days=1)

        reasons = ["تعطیلی رسمی", "جلسه آموزشی کارکنان"]
        for date_value, reason in zip(day_off_dates, reasons):
            day_off, _ = DayOff.objects.get_or_create(
                business=clinic, date=date_value
            )
            day_off.reason = reason
            day_off.save()

        self.stdout.write(
            "Seeded clinic: 1 business, 6 categories, 16 services, 6 working "
            "hours, 2 day-offs."
        )
