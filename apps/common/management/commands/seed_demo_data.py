"""Management command to seed realistic Persian demo data."""

import datetime
import random

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.accounts.models import User
from apps.appointments.models import Appointment
from apps.businesses.models import Business
from apps.common.jalali import TEHRAN, iranian_weekday
from apps.scheduling.models import BlockedTime, DayOff, WorkingHour
from apps.services.models import Service


class Command(BaseCommand):
    help = "Seed realistic demo patients, appointments and blocked times."

    def add_arguments(self, parser):
        parser.add_argument("--patients", type=int, default=12)
        parser.add_argument("--appointments", type=int, default=40)
        parser.add_argument("--reset", action="store_true", default=False)

    def handle(self, *args, **options):
        patients_count = options["patients"]
        appointments_count = options["appointments"]
        reset = options["reset"]

        clinic = Business.objects.filter(status=Business.Status.APPROVED).first()
        if clinic is None:
            raise CommandError("Run seed_clinic first to create the clinic and catalog.")
        active_services = list(Service.objects.filter(business=clinic, is_active=True))
        if not active_services:
            raise CommandError("Run seed_clinic first to create the clinic and catalog.")

        if not reset and User.objects.filter(email__startswith="demo.patient").exists():
            self.stdout.write("Demo data already exists. Use --reset to recreate.")
            return

        if reset:
            Appointment.objects.filter(user__email__startswith="demo.patient").delete()
            User.objects.filter(email__startswith="demo.patient", role="customer").delete()
            BlockedTime.objects.filter(business=clinic, reason__startswith="دمو:").delete()

        rng = random.Random(42)
        today = timezone.localdate()
        now = timezone.now()

        # Demo patients.
        first_names = [
            "علی", "رضا", "محمد", "حسین", "امیر", "سجاد", "مهدی", "پارسا",
            "آرش", "کیان", "نیما", "سروش", "پرهام", "آریا", "شایان", "یاسین",
        ]
        last_names = [
            "احمدی", "محمدی", "رضایی", "حسینی", "کریمی", "نوری", "صادقی",
            "جعفری", "مرادی", "کاظمی", "گودرزی", "عباسی", "باقری", "هاشمی",
            "فراهانی", "علوی",
        ]
        for i in range(1, patients_count + 1):
            email = "demo.patient{}@dentist.local".format(i)
            user, _ = User.objects.get_or_create(email=email)
            user.full_name = "{} {}".format(
                rng.choice(first_names), rng.choice(last_names)
            )
            user.phone = "0912{:07d}".format(1000000 + i)
            user.role = "customer"
            user.is_staff = False
            user.is_superuser = False
            user.is_active = True
            user.set_password("Patient@12345")
            user.save()

        # Demo blocked times.
        day_off_dates = set(
            DayOff.objects.filter(business=clinic).values_list("date", flat=True)
        )
        open_dates = []
        for offset in range(1, 8):
            candidate_date = today + datetime.timedelta(days=offset)
            if iranian_weekday(candidate_date) == 6:
                continue
            if candidate_date in day_off_dates:
                continue
            open_dates.append(candidate_date)

        blocked_reasons = ["دمو: جلسه هماهنگی کارکنان", "دمو: سرویس تجهیزات"]
        chosen_dates = rng.sample(open_dates, 2) if len(open_dates) >= 2 else open_dates[:2]
        for reason, blocked_date in zip(blocked_reasons, chosen_dates):
            working_hours = WorkingHour.objects.filter(
                business=clinic, weekday=iranian_weekday(blocked_date)
            )
            if not working_hours.exists():
                continue
            wh = working_hours.first()
            wh_start = datetime.datetime.combine(blocked_date, wh.start_time, tzinfo=TEHRAN)
            wh_end = datetime.datetime.combine(blocked_date, wh.end_time, tzinfo=TEHRAN)
            duration = datetime.timedelta(minutes=60)
            max_start = wh_end - duration
            total_minutes = max(0, int((max_start - wh_start).total_seconds() / 60))
            step = 30
            choices = list(range(0, total_minutes + 1, step))
            if not choices:
                choices = [0]
            start_offset = rng.choice(choices)
            start_time = wh_start + datetime.timedelta(minutes=start_offset)
            end_time = start_time + duration
            BlockedTime.objects.create(
                business=clinic,
                start_time=start_time,
                end_time=end_time,
                reason=reason,
            )

        # Appointments.
        cancel_reasons = ["انصراف بیمار", "تغییر برنامه"]
        reject_reasons = ["عدم تأیید پزشک", "تداخل زمانی"]
        created_count = 0
        attempts = 0
        max_attempts = appointments_count * 100
        while created_count < appointments_count and attempts < max_attempts:
            attempts += 1
            offset = rng.randint(-21, 14)
            appt_date = today + datetime.timedelta(days=offset)
            if iranian_weekday(appt_date) == 6:
                continue
            if appt_date in day_off_dates:
                continue

            service = rng.choice(active_services)

            day_start = datetime.datetime.combine(appt_date, datetime.time.min, tzinfo=TEHRAN)
            day_end = day_start + datetime.timedelta(days=1)

            blocked_qs = BlockedTime.objects.filter(
                business=clinic,
                start_time__lt=day_end,
                end_time__gt=day_start,
            )
            blocked_ranges = [(bt.start_time, bt.end_time) for bt in blocked_qs]

            active_qs = Appointment.objects.filter(
                service=service,
                status__in=[Appointment.Status.PENDING, Appointment.Status.CONFIRMED],
                start_time__gte=day_start,
                start_time__lt=day_end,
            )
            active_appointments = list(active_qs)

            candidates = _candidate_slots(
                service, appt_date, blocked_ranges, active_appointments
            )
            if not candidates:
                continue
            slot_start, slot_end = rng.choice(candidates)

            if slot_start < now:
                status = rng.choices(
                    ["COMPLETED", "NO_SHOW", "CANCELLED"],
                    weights=[70, 15, 15],
                )[0]
            else:
                status = rng.choices(
                    ["CONFIRMED", "PENDING", "CANCELLED", "REJECTED"],
                    weights=[55, 15, 15, 15],
                )[0]

            cancel_reason = ""
            if status == "CANCELLED":
                cancel_reason = rng.choice(cancel_reasons)
            elif status == "REJECTED":
                cancel_reason = rng.choice(reject_reasons)

            if status == "PENDING":
                payment_deadline = timezone.now() + datetime.timedelta(minutes=14)
            else:
                payment_deadline = slot_start

            if slot_start < now:
                reminder_sent_at = slot_start - datetime.timedelta(hours=24)
            else:
                reminder_sent_at = None

            Appointment.objects.create(
                user=User.objects.get(
                    email="demo.patient{}@dentist.local".format(
                        rng.randint(1, patients_count)
                    )
                ),
                business=clinic,
                service=service,
                start_time=slot_start,
                end_time=slot_end,
                status=status,
                price=service.price,
                duration_minutes=service.duration_minutes,
                note="",
                cancel_reason=cancel_reason,
                payment_deadline=payment_deadline,
                reminder_sent_at=reminder_sent_at,
            )
            created_count += 1

        # Update created_at for all appointments.
        for appt in Appointment.objects.order_by("id"):
            appt.created_at = appt.start_time - datetime.timedelta(
                days=rng.randint(1, 4), hours=rng.randint(1, 8)
            )
            appt.save(update_fields=["created_at"])

        # Summary counts by status.
        status_counts = {}
        for appt in Appointment.objects.all():
            status_counts[appt.status] = status_counts.get(appt.status, 0) + 1
        status_line = "Statuses: " + ", ".join(
            "{}={}".format(key, status_counts.get(key, 0))
            for key in ["COMPLETED", "CONFIRMED", "PENDING", "CANCELLED", "REJECTED", "NO_SHOW"]
        )
        self.stdout.write(
            "Seeded demo data: {} patients, {} appointments, 2 blocked times.".format(
                patients_count, created_count
            )
        )
        self.stdout.write(status_line)


def _candidate_slots(service, date, blocked_ranges, active_appointments):
    """Build candidate (start, end) slots for a service on a date."""
    from apps.common.jalali import TEHRAN as _TEHRAN

    clinic = service.business
    duration = datetime.timedelta(minutes=service.duration_minutes)
    weekday = iranian_weekday(date)
    working_hours = WorkingHour.objects.filter(business=clinic, weekday=weekday).order_by(
        "start_time"
    )

    slots = []
    for wh in working_hours:
        wh_start = datetime.datetime.combine(date, wh.start_time, tzinfo=_TEHRAN)
        wh_end = datetime.datetime.combine(date, wh.end_time, tzinfo=_TEHRAN)
        cursor = wh_start
        while cursor + duration <= wh_end:
            slot_start = cursor
            slot_end = cursor + duration
            blocked_overlap = any(
                slot_start < bt_end and bt_start < slot_end
                for bt_start, bt_end in blocked_ranges
            )
            appt_overlap = any(
                slot_start < appt.end_time and appt.start_time < slot_end
                for appt in active_appointments
            )
            if not blocked_overlap and not appt_overlap:
                slots.append((slot_start, slot_end))
            cursor = cursor + duration
    return slots
