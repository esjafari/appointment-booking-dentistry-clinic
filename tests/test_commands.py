import datetime
from datetime import timedelta

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.utils import timezone

from apps.appointments.services import compute_slots
from apps.businesses.models import Business, Category
from apps.common.jalali import (
    format_jalali_date,
    iranian_weekday,
)
from apps.services.models import Service
from apps.appointments.models import Appointment
from apps.scheduling.models import BlockedTime, DayOff, WorkingHour

from django.contrib.auth import get_user_model

User = get_user_model()

SERVICE_NAMES = {
    "معاینه و مشاوره",
    "جرم‌گیری و بروساژ",
    "فلوراید تراپی",
    "ترمیم کامپوزیت",
    "عصب‌کشی دندان",
    "کشیدن دندان",
    "روکش دندان",
    "بلیچینگ دندان",
    "کامپوزیت ونیر",
    "لمینت سرامیکی",
    "مشاوره ارتودنسی",
    "نصب براکت ارتودنسی",
    "مشاوره ایمپلنت",
    "جراحی ایمپلنت",
    "معاینه دندانپزشکی کودکان",
    "فیشورسیلانت",
}


class TestSeedClinic(TestCase):
    def setUp(self):
        call_command("seed_clinic")

    def test_seed_clinic_creates_expected_counts(self):
        # Reset by re-seeding is not needed; counts are checked after setUp seed.
        self.assertEqual(User.objects.count(), 2)
        self.assertEqual(Business.objects.count(), 1)
        self.assertEqual(Category.objects.count(), 6)
        self.assertEqual(Service.objects.count(), 16)
        self.assertEqual(WorkingHour.objects.count(), 6)
        self.assertEqual(DayOff.objects.count(), 2)

    def test_seed_clinic_is_idempotent(self):
        call_command("seed_clinic")
        self.assertEqual(User.objects.count(), 2)
        self.assertEqual(Business.objects.count(), 1)
        self.assertEqual(Category.objects.count(), 6)
        self.assertEqual(Service.objects.count(), 16)
        self.assertEqual(WorkingHour.objects.count(), 6)
        self.assertEqual(DayOff.objects.count(), 2)

    def test_seed_clinic_admin_account(self):
        admin = User.objects.get(email="admin@dentist.local")
        self.assertTrue(admin.check_password("Admin@12345"))
        self.assertTrue(admin.is_staff)
        self.assertTrue(admin.is_superuser)
        self.assertEqual(admin.role, "owner")
        self.assertEqual(admin.full_name, "مدیر سامانه")

    def test_seed_clinic_dentist_account_and_clinic_ownership(self):
        dentist = User.objects.get(email="dentist@dentist.local")
        self.assertTrue(dentist.check_password("Dentist@12345"))
        self.assertEqual(dentist.role, "owner")
        self.assertEqual(dentist.phone, "09120000001")
        self.assertEqual(dentist.full_name, "دکتر سارا محمدی")
        clinic = Business.objects.get()
        self.assertEqual(clinic.owner, dentist)
        self.assertEqual(clinic.status, "approved")

    def test_seed_clinic_clinic_profile(self):
        clinic = Business.objects.get()
        self.assertEqual(clinic.name, "کلینیک دندانپزشکی دنتيست")
        self.assertEqual(
            clinic.description,
            "کلینیک دندانپزشکی دنتيست با کادر متخصص و تجهیزات مدرن، خدمات عمومی، ترمیمی، زیبایی، ارتودنسی، ایمپلنت و دندانپزشکی کودکان را ارائه می‌دهد.",
        )
        self.assertEqual(clinic.address, "تهران، خیابان ولیعصر، کوچه بهار، پلاک ۱۲، طبقه دوم")
        self.assertEqual(clinic.phone, "021-91000000")
        self.assertEqual(clinic.status, Business.Status.APPROVED)

    def test_seed_clinic_categories(self):
        names = set(Category.objects.values_list("name", flat=True))
        self.assertEqual(
            names, {"عمومی", "ترمیمی", "زیبایی", "ارتودنسی", "ایمپلنت", "کودکان"}
        )
        self.assertTrue(all(c.is_active for c in Category.objects.all()))

    def test_seed_clinic_services(self):
        services = Service.objects.all()
        self.assertEqual(services.count(), 16)
        self.assertTrue(all(s.is_active for s in services))
        self.assertTrue(all(s.description for s in services))
        self.assertEqual({s.name for s in services}, SERVICE_NAMES)
        svc = Service.objects.get(name="معاینه و مشاوره")
        self.assertEqual(svc.duration_minutes, 15)
        self.assertEqual(svc.price, 150000)
        svc2 = Service.objects.get(name="لمینت سرامیکی")
        self.assertEqual(svc2.duration_minutes, 90)
        self.assertEqual(svc2.price, 6000000)

    def test_seed_clinic_working_hours(self):
        clinic = Business.objects.get()
        whs = WorkingHour.objects.filter(business=clinic)
        self.assertEqual(whs.count(), 6)
        for wd in range(0, 5):
            row = whs.get(weekday=wd)
            self.assertEqual(row.start_time, datetime.time(9, 0))
            self.assertEqual(row.end_time, datetime.time(18, 0))
        row5 = whs.get(weekday=5)
        self.assertEqual(row5.start_time, datetime.time(9, 0))
        self.assertEqual(row5.end_time, datetime.time(13, 0))
        self.assertFalse(whs.filter(weekday=6).exists())

    def test_seed_clinic_day_offs(self):
        clinic = Business.objects.get()
        day_offs = DayOff.objects.filter(business=clinic)
        self.assertEqual(day_offs.count(), 2)
        today = timezone.localdate()
        expected = []
        candidate = today + timedelta(days=1)
        while len(expected) < 2:
            if iranian_weekday(candidate) != 6:
                expected.append(candidate)
            candidate += timedelta(days=1)
        self.assertEqual({d.date for d in day_offs}, set(expected))
        self.assertEqual(
            {d.reason for d in day_offs},
            {"تعطیلی رسمی", "جلسه آموزشی کارکنان"},
        )

    def test_seed_clinic_slots_open_day_and_friday(self):
        service = Service.objects.filter(is_active=True).first()
        # Find a future open day (weekday 0) far enough to avoid day-offs.
        today = timezone.localdate()
        open_day = None
        friday = None
        candidate = today + timedelta(days=30)
        while open_day is None or friday is None:
            if open_day is None and iranian_weekday(candidate) == 0:
                open_day = candidate
            if friday is None and iranian_weekday(candidate) == 6:
                friday = candidate
            candidate += timedelta(days=1)
        open_jalali = format_jalali_date(open_day)
        friday_jalali = format_jalali_date(friday)
        self.assertTrue(len(compute_slots(service, open_jalali)) > 0)
        self.assertEqual(compute_slots(service, friday_jalali), [])


class TestSeedDemoData(TestCase):
    def test_seed_demo_data_requires_seed_clinic(self):
        with self.assertRaises(CommandError) as ctx:
            call_command("seed_demo_data")
        self.assertIn("seed_clinic", str(ctx.exception))

    def test_seed_demo_data_creates_expected_counts(self):
        call_command("seed_clinic")
        call_command("seed_demo_data")
        self.assertEqual(User.objects.count(), 14)
        demo_patients = User.objects.filter(email__startswith="demo.patient")
        self.assertEqual(demo_patients.count(), 12)
        self.assertEqual(Appointment.objects.count(), 40)
        self.assertEqual(BlockedTime.objects.count(), 2)

    def test_seed_demo_data_patients(self):
        call_command("seed_clinic")
        call_command("seed_demo_data")
        for i in range(1, 13):
            user = User.objects.get(email="demo.patient{}@dentist.local".format(i))
            self.assertEqual(user.role, "customer")
            self.assertTrue(user.phone.startswith("0912"))
            self.assertEqual(len(user.phone), 11)
            self.assertTrue(user.check_password("Patient@12345"))
            self.assertTrue(bool(user.full_name))
        self.assertEqual(
            User.objects.filter(email__startswith="demo.patient").count(), 12
        )

    def test_seed_demo_data_idempotent_without_reset(self):
        call_command("seed_clinic")
        call_command("seed_demo_data")
        call_command("seed_demo_data")
        self.assertEqual(User.objects.count(), 14)
        self.assertEqual(Appointment.objects.count(), 40)
        self.assertEqual(BlockedTime.objects.count(), 2)

    def test_seed_demo_data_reset(self):
        call_command("seed_clinic")
        call_command("seed_demo_data")
        call_command("seed_demo_data", reset=True)
        self.assertEqual(User.objects.count(), 14)
        self.assertEqual(Appointment.objects.count(), 40)
        self.assertEqual(BlockedTime.objects.count(), 2)

    def test_seed_demo_data_appointments_valid(self):
        call_command("seed_clinic")
        call_command("seed_demo_data")
        clinic = Business.objects.get(status="approved")
        for appt in Appointment.objects.all():
            self.assertTrue(appt.service.is_active)
            self.assertEqual(appt.business.status, "approved")
            self.assertEqual(appt.price, appt.service.price)
            self.assertEqual(appt.duration_minutes, appt.service.duration_minutes)
            self.assertEqual(
                appt.end_time, appt.start_time + datetime.timedelta(minutes=appt.duration_minutes)
            )
            self.assertIn(
                appt.status,
                ["PENDING", "CONFIRMED", "CANCELLED", "REJECTED", "COMPLETED", "NO_SHOW"],
            )
        # No overlapping active appointments for same service.
        active = Appointment.objects.filter(status__in=["PENDING", "CONFIRMED"])
        seen = []
        for a in active:
            for b in active:
                if a.pk < b.pk and a.service_id == b.service_id:
                    overlap = a.start_time < b.end_time and b.start_time < a.end_time
                    self.assertFalse(overlap)

    def test_seed_demo_data_statuses_by_date(self):
        call_command("seed_clinic")
        call_command("seed_demo_data")
        for appt in Appointment.objects.all():
            if appt.start_time < timezone.now():
                self.assertIn(appt.status, ["COMPLETED", "NO_SHOW", "CANCELLED"])
                self.assertIsNotNone(appt.reminder_sent_at)
            else:
                self.assertIn(appt.status, ["CONFIRMED", "PENDING", "CANCELLED", "REJECTED"])
        for appt in Appointment.objects.filter(status="PENDING"):
            self.assertIsNotNone(appt.payment_deadline)

    def test_seed_demo_data_blocked_times(self):
        call_command("seed_clinic")
        call_command("seed_demo_data")
        self.assertEqual(BlockedTime.objects.count(), 2)
        reasons = {bt.reason for bt in BlockedTime.objects.all()}
        self.assertEqual(
            reasons,
            {"دمو: جلسه هماهنگی کارکنان", "دمو: سرویس تجهیزات"},
        )
        for bt in BlockedTime.objects.all():
            self.assertTrue(bt.reason.startswith("دمو:"))

    def test_seed_demo_data_options(self):
        call_command("seed_clinic")
        call_command("seed_demo_data", patients=5, appointments=10)
        self.assertEqual(
            User.objects.filter(email__startswith="demo.patient").count(), 5
        )
        self.assertEqual(Appointment.objects.count(), 10)

    def test_seed_demo_data_deterministic(self):
        call_command("seed_clinic")
        call_command("seed_demo_data")
        first = sorted(
            (a.service_id, a.start_time) for a in Appointment.objects.all()
        )
        call_command("seed_demo_data", reset=True)
        second = sorted(
            (a.service_id, a.start_time) for a in Appointment.objects.all()
        )
        self.assertEqual(first, second)
