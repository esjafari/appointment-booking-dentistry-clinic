from datetime import date, time, timedelta
from decimal import Decimal

from django.db import IntegrityError, models, transaction
from django.db.models import ProtectedError
from django.test import Client, TestCase
from django.utils import timezone

from apps.accounts.models import User
from apps.appointments.models import Appointment
from apps.businesses.models import Business, Category
from apps.scheduling.models import BlockedTime, DayOff, WorkingHour
from apps.services.models import Service


def make_user(email="u@example.com", password="pass12345", full_name="User", role="customer"):
    return User.objects.create_user(email=email, password=password, full_name=full_name, role=role)


def make_business(owner, name="Biz"):
    return Business.objects.create(
        owner=owner,
        name=name,
        description="desc",
        address="addr",
        phone="123",
    )


def make_service(business, name="Svc", duration_minutes=30, price=Decimal("100")):
    return Service.objects.create(
        business=business,
        name=name,
        description="desc",
        duration_minutes=duration_minutes,
        price=price,
    )


class TestModels(TestCase):
    def test_customer_registration_defaults(self):
        user = User.objects.create_user(
            email="c@example.com", password="pass12345", full_name="Customer One"
        )
        reloaded = User.objects.get(pk=user.pk)
        self.assertEqual(reloaded.role, "customer")
        self.assertFalse(reloaded.is_staff)
        self.assertFalse(reloaded.is_superuser)
        self.assertTrue(reloaded.is_active)
        self.assertTrue(reloaded.check_password("pass12345"))

    def test_superuser_creation(self):
        user = User.objects.create_superuser(
            email="a@example.com", password="pass12345", full_name="Admin One"
        )
        reloaded = User.objects.get(pk=user.pk)
        self.assertTrue(reloaded.is_staff)
        self.assertTrue(reloaded.is_superuser)
        self.assertEqual(reloaded.role, "customer")

    def test_duplicate_email(self):
        User.objects.create_user(email="dup@example.com", password="pass12345", full_name="First")
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                User.objects.create_user(
                    email="dup@example.com", password="pass12345", full_name="Second"
                )

    def test_business_defaults_and_owner_protection(self):
        owner = make_user(email="owner@example.com")
        business = Business.objects.create(
            owner=owner,
            name="Biz",
            description="desc",
            address="addr",
            phone="123",
        )
        self.assertEqual(business.status, "pending")
        field_names = [f.name for f in Business._meta.get_fields()]
        self.assertNotIn("kin" + "d", field_names)
        self.assertNotIn("category", field_names)
        with self.assertRaises(ProtectedError):
            owner.delete()

    def test_service_category_relation(self):
        owner = make_user(email="owner_cat@example.com")
        business = make_business(owner)
        category = Category.objects.create(name="Orthodontics")
        service = Service.objects.create(
            business=business,
            category=category,
            name="Braces",
            description="desc",
            duration_minutes=30,
            price=Decimal("100"),
        )
        self.assertEqual(category.services.first(), service)

        field = Service._meta.get_field("category")
        self.assertTrue(field.null)
        self.assertTrue(field.blank)
        self.assertIs(field.remote_field.on_delete, models.SET_NULL)
        self.assertEqual(field.remote_field.related_name, "services")

        category.delete()
        service.refresh_from_db()
        self.assertIsNone(service.category)

    def test_service_constraints(self):
        owner = make_user(email="owner2@example.com")
        business = make_business(owner)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Service.objects.create(
                    business=business,
                    name="S1",
                    description="desc",
                    duration_minutes=0,
                    price=Decimal("10"),
                )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Service.objects.create(
                    business=business,
                    name="S2",
                    description="desc",
                    duration_minutes=10,
                    price=Decimal("-1"),
                )

    def test_workinghour_constraints(self):
        owner = make_user(email="owner3@example.com")
        business = make_business(owner)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                WorkingHour.objects.create(
                    business=business,
                    weekday=1,
                    start_time=time(10, 0),
                    end_time=time(9, 0),
                )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                WorkingHour.objects.create(
                    business=business,
                    weekday=7,
                    start_time=time(9, 0),
                    end_time=time(10, 0),
                )

    def test_dayoff_uniqueness(self):
        owner = make_user(email="owner4@example.com")
        business = make_business(owner)
        DayOff.objects.create(business=business, date=date(2025, 1, 1))
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                DayOff.objects.create(business=business, date=date(2025, 1, 1))

    def test_blockedtime_constraint(self):
        owner = make_user(email="owner5@example.com")
        business = make_business(owner)
        now = timezone.now()
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                BlockedTime.objects.create(
                    business=business,
                    start_time=now,
                    end_time=now,
                )

    def test_appointment_time_check_and_protect(self):
        owner = make_user(email="owner6@example.com")
        business = make_business(owner)
        service = make_service(business)
        user = make_user(email="cust6@example.com")
        now = timezone.now()
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Appointment.objects.create(
                    user=user,
                    business=business,
                    service=service,
                    start_time=now + timedelta(hours=1),
                    end_time=now + timedelta(hours=1),
                    price=Decimal("100"),
                    duration_minutes=30,
                    payment_deadline=now + timedelta(minutes=15),
                )
        appt = Appointment.objects.create(
            user=user,
            business=business,
            service=service,
            start_time=now + timedelta(hours=2),
            end_time=now + timedelta(hours=2, minutes=30),
            price=Decimal("100"),
            duration_minutes=30,
            payment_deadline=now + timedelta(minutes=15),
        )
        with self.assertRaises(ProtectedError):
            service.delete()

    def test_active_appointment_unique_constraint(self):
        owner = make_user(email="owner7@example.com")
        business = make_business(owner)
        service = make_service(business)
        user = make_user(email="cust7@example.com")
        now = timezone.now()
        start = now + timedelta(days=1)
        end = start + timedelta(minutes=30)
        appt1 = Appointment.objects.create(
            user=user,
            business=business,
            service=service,
            start_time=start,
            end_time=end,
            price=Decimal("100"),
            duration_minutes=30,
            payment_deadline=now + timedelta(minutes=15),
            status=Appointment.Status.PENDING,
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Appointment.objects.create(
                    user=user,
                    business=business,
                    service=service,
                    start_time=start,
                    end_time=end,
                    price=Decimal("100"),
                    duration_minutes=30,
                    payment_deadline=now + timedelta(minutes=15),
                    status=Appointment.Status.PENDING,
                )
        appt1.status = Appointment.Status.CANCELLED
        appt1.save()
        appt2 = Appointment.objects.create(
            user=user,
            business=business,
            service=service,
            start_time=start,
            end_time=end,
            price=Decimal("100"),
            duration_minutes=30,
            payment_deadline=now + timedelta(minutes=15),
            status=Appointment.Status.PENDING,
        )
        self.assertIsNotNone(appt2.pk)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Appointment.objects.create(
                    user=user,
                    business=business,
                    service=service,
                    start_time=start,
                    end_time=end,
                    price=Decimal("100"),
                    duration_minutes=30,
                    payment_deadline=now + timedelta(minutes=15),
                    status=Appointment.Status.CONFIRMED,
                )

    def test_admin_registration(self):
        from django.apps import apps
        from django.contrib import admin

        expected = {
            User,
            Category,
            Business,
            Service,
            WorkingHour,
            DayOff,
            BlockedTime,
            Appointment,
        }
        registered = set(admin.site._registry.keys())
        self.assertTrue(expected.issubset(registered))

        superuser = User.objects.create_superuser(
            email="admin@example.com", password="pass12345", full_name="Admin"
        )
        client = Client()
        client.force_login(superuser)
        response = client.get("/admin/accounts/user/add/")
        self.assertEqual(response.status_code, 200)
