import datetime
from datetime import timedelta
from urllib.parse import urlencode

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, get_user_model, login, logout
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.views import redirect_to_login
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views import View
from django.views.generic import DetailView, FormView, ListView, TemplateView

from rest_framework.exceptions import APIException

from apps.appointments.models import Appointment
from apps.appointments.services import (
    book_appointment,
    cancel_appointment,
    complete_appointment,
    compute_slots,
    confirm_appointment,
    get_appointment_or_404,
    no_show_appointment,
    pay_appointment,
    reject_appointment,
)
from apps.businesses.models import Business
from apps.common.jalali import (
    TEHRAN,
    format_jalali_date,
    format_jalali_date_fa,
    format_jalali_datetime_fa,
    parse_jalali_date,
)
from apps.common.messages import (
    APPOINTMENT_NOT_FOUND,
    APPOINTMENT_SLOT_NOT_AVAILABLE,
    APPOINTMENT_STATUS_LABELS,
    CANNOT_CANCEL_APPOINTMENT,
    EMAIL_ALREADY_EXISTS,
    INVALID_CREDENTIALS,
    LOGOUT_SUCCESS,
    PAYMENT_DEADLINE_EXPIRED,
    PERMISSION_DENIED,
    SERVICE_NOT_FOUND,
    SLOT_BEING_BOOKED,
)
from apps.services.models import Service

from apps.web import texts
from apps.web.forms import BookingConfirmForm, LoginForm, RegisterForm

User = get_user_model()


def get_approved_clinic():
    return Business.objects.filter(status=Business.Status.APPROVED).first()


class HomeView(TemplateView):
    template_name = "web/home.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        clinic = get_approved_clinic()
        context["clinic"] = clinic

        grouped_services = []
        if clinic is not None:
            categories = {}
            for service in (
                Service.objects.filter(business=clinic, is_active=True)
                .select_related("category")
                .order_by("name")
            ):
                category = service.category
                key = category.pk if category is not None else None
                categories.setdefault(key, (category, []))[1].append(service)
            grouped = list(categories.values())
            grouped.sort(key=lambda item: (item[0] is None, getattr(item[0], "name", "")))
            grouped_services = grouped

            working_hours = []
            for working_hour in clinic.working_hours.all().order_by("weekday", "start_time"):
                weekday_names = [
                    "شنبه",
                    "یکشنبه",
                    "دوشنبه",
                    "سه‌شنبه",
                    "چهارشنبه",
                    "پنج‌شنبه",
                    "جمعه",
                ]
                working_hours.append(
                    {
                        "weekday_name": weekday_names[working_hour.weekday],
                        "start": working_hour.start_time,
                        "end": working_hour.end_time,
                    }
                )
            context["working_hours"] = working_hours
        else:
            context["working_hours"] = []

        context["grouped_services"] = grouped_services
        return context


class ServiceListView(ListView):
    template_name = "web/services_list.html"
    context_object_name = "services"

    def get_queryset(self):
        clinic = get_approved_clinic()
        if clinic is None:
            return Service.objects.none()
        return Service.objects.filter(business=clinic, is_active=True).select_related(
            "category"
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        clinic = get_approved_clinic()
        context["clinic"] = clinic

        grouped_services = []
        if clinic is not None:
            categories = {}
            for service in context["services"]:
                category = service.category
                key = category.pk if category is not None else None
                categories.setdefault(key, (category, []))[1].append(service)
            grouped = list(categories.values())
            grouped.sort(key=lambda item: (item[0] is None, getattr(item[0], "name", "")))
            grouped_services = grouped
        context["grouped_services"] = grouped_services
        return context


class ServiceDetailView(DetailView):
    template_name = "web/service_detail.html"
    model = Service
    queryset = Service.objects.filter(
        is_active=True, business__status=Business.Status.APPROVED
    )
    context_object_name = "service"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["clinic"] = get_approved_clinic()
        service = self.object

        today = timezone.localdate()
        selected_date = self.request.GET.get("date")

        date_chips = []
        for i in range(7):
            day = today + timedelta(days=i)
            jalali = format_jalali_date(day)
            selected = False
            if selected_date:
                selected = (jalali == selected_date)
            else:
                selected = (i == 0)
            date_chips.append(
                {
                    "date": day,
                    "jalali": jalali,
                    "label": format_jalali_date_fa(day),
                    "selected": selected,
                }
            )
        context["date_chips"] = date_chips
        context["selected_date"] = selected_date

        slots = []
        slot_message = None
        if selected_date:
            try:
                parse_jalali_date(selected_date)
                slots = compute_slots(service, selected_date)
            except Exception:
                slots = []
                slot_message = texts.SLOT_NOT_AVAILABLE
            if not slots and slot_message is None:
                slot_message = texts.EMPTY_NO_SLOTS
        context["slots"] = slots
        context["slot_message"] = slot_message
        return context


def page_not_found(request, exception=None):
    return render(request, "404.html", status=404)


# ---------- Auth ----------


class LoginView(FormView):
    template_name = "web/login.html"
    form_class = LoginForm

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["next"] = self.request.GET.get("next", "")
        return context

    def form_valid(self, form):
        email = form.cleaned_data["email"]
        password = form.cleaned_data["password"]
        user = authenticate(self.request, email=email, password=password)
        if user is None:
            form.add_error(None, INVALID_CREDENTIALS)
            return self.form_invalid(form)

        login(self.request, user)

        next_url = self.request.POST.get("next") or self.request.GET.get("next")
        from django.utils.http import url_has_allowed_host_and_scheme

        if next_url and url_has_allowed_host_and_scheme(
            next_url, allowed_hosts={self.request.get_host()}, require_https=False
        ):
            return redirect(next_url)

        if getattr(user, "is_staff", False) or getattr(user, "role", None) == "owner":
            return redirect("/panel/")
        return redirect("/appointments/")

    def form_invalid(self, form):
        response = super().form_invalid(form)
        return response


class RegisterView(FormView):
    template_name = "web/register.html"
    form_class = RegisterForm

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["next"] = self.request.GET.get("next", "")
        return context

    def form_valid(self, form):
        email = form.cleaned_data["email"]
        if User.objects.filter(email=email).exists():
            form.add_error("email", EMAIL_ALREADY_EXISTS)
            return self.form_invalid(form)

        user = User(
            email=email,
            full_name=form.cleaned_data["full_name"],
            phone=form.cleaned_data.get("phone", "") or "",
            role="customer",
            is_staff=False,
        )
        user.set_password(form.cleaned_data["password1"])
        user.save()

        login(self.request, user)

        next_url = self.request.POST.get("next") or self.request.GET.get("next")
        from django.utils.http import url_has_allowed_host_and_scheme

        if next_url and url_has_allowed_host_and_scheme(
            next_url, allowed_hosts={self.request.get_host()}, require_https=False
        ):
            return redirect(next_url)
        return redirect("/appointments/")


class LogoutView(View):
    http_method_names = ["post"]

    def post(self, request, *args, **kwargs):
        logout(request)
        messages.success(request, LOGOUT_SUCCESS)
        return redirect("/")


# ---------- Booking ----------


class BookingConfirmView(LoginRequiredMixin, View):
    template_name = "web/booking_confirm.html"

    def _get_service(self, service_id):
        return get_object_or_404(
            Service, pk=service_id, is_active=True, business__status=Business.Status.APPROVED
        )

    def _parse_start(self, value):
        if isinstance(value, str):
            value = value.strip().replace(" ", "+")
        dt = parse_datetime(value)
        if dt is None:
            raise ValueError("invalid datetime")
        if timezone.is_naive(dt):
            dt = timezone.make_aware(dt, TEHRAN)
        else:
            dt = dt.astimezone(TEHRAN)
        return dt

    def _render(self, request, service, start_str, note, slot_available, chosen_jalali, slot_message):
        form = BookingConfirmForm(initial={"start": start_str, "note": note})
        context = {
            "service": service,
            "form": form,
            "start": start_str,
            "chosen_jalali": chosen_jalali,
            "slot_available": slot_available,
            "slot_message": slot_message,
        }
        return render(request, self.template_name, context)

    def get(self, request, service_id):
        service = self._get_service(service_id)
        start_str = request.GET.get("start", "")
        slot_available = False
        chosen_jalali = None
        slot_message = None
        note = ""

        if start_str:
            try:
                start_dt = self._parse_start(start_str)
                chosen_jalali = format_jalali_datetime_fa(start_dt)
                jalali_date = format_jalali_date(start_dt)
                slots = compute_slots(service, jalali_date)
                slot_available = any(s["start_time"] == start_dt for s in slots)
                if not slot_available:
                    slot_message = APPOINTMENT_SLOT_NOT_AVAILABLE
            except Exception:
                slot_available = False
                slot_message = APPOINTMENT_SLOT_NOT_AVAILABLE
        else:
            slot_message = APPOINTMENT_SLOT_NOT_AVAILABLE

        return self._render(request, service, start_str, note, slot_available, chosen_jalali, slot_message)

    def post(self, request, service_id):
        service = self._get_service(service_id)
        form = BookingConfirmForm(request.POST)
        if not form.is_valid():
            start_str = request.POST.get("start", "")
            chosen_jalali = None
            try:
                chosen_jalali = format_jalali_datetime_fa(self._parse_start(start_str))
            except Exception:
                chosen_jalali = None
            return self._render(
                request, service, start_str, request.POST.get("note", ""),
                False, chosen_jalali, None,
            )

        start_str = form.cleaned_data["start"]
        note = form.cleaned_data.get("note", "") or ""

        try:
            start_dt = self._parse_start(start_str)
        except Exception:
            messages.error(request, APPOINTMENT_SLOT_NOT_AVAILABLE)
            return self._render(request, service, start_str, note, False, None, APPOINTMENT_SLOT_NOT_AVAILABLE)

        chosen_jalali = format_jalali_datetime_fa(start_dt)

        try:
            appointment = book_appointment(request.user, service, start_dt, note)
        except APIException as exc:
            detail = getattr(exc, "detail", exc)
            msg = str(detail)
            if msg == SLOT_BEING_BOOKED:
                msg = "{} {}".format(APPOINTMENT_SLOT_NOT_AVAILABLE, msg)
            messages.error(request, msg)
            return self._render(request, service, start_str, note, False, chosen_jalali, msg)

        messages.success(request, texts.BOOKING_HEADING)
        return redirect(reverse("web:appointment-detail", args=[appointment.pk]))


# ---------- Appointments ----------


class MyAppointmentsView(LoginRequiredMixin, ListView):
    template_name = "web/appointments_list.html"
    context_object_name = "appointments"
    paginate_by = 10

    def get_queryset(self):
        qs = Appointment.objects.filter(user=self.request.user).select_related("service", "business")
        status = self.request.GET.get("status")
        valid = {choice[0] for choice in Appointment.Status.choices}
        if status in valid:
            qs = qs.filter(status=status)
        return qs.order_by("-start_time")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["status_filter"] = self.request.GET.get("status", "")
        context["status_choices"] = Appointment.Status.choices
        context["empty_message"] = texts.EMPTY_APPOINTMENTS
        return context


class AppointmentDetailView(LoginRequiredMixin, View):
    template_name = "web/appointment_detail.html"

    def get(self, request, pk):
        appointment = get_object_or_404(Appointment, pk=pk)
        user = request.user
        is_owner = appointment.user_id == user.pk
        is_staff_or_owner = bool(user.is_staff) or getattr(user, "role", None) == "owner"
        if not (is_owner or is_staff_or_owner):
            return render(request, "web/403.html", {"message": PERMISSION_DENIED}, status=403)
        return render(request, self.template_name, self._context(request, appointment))

    def _context(self, request, appointment):
        user = request.user
        is_owner = appointment.user_id == user.pk
        is_staff_or_owner = bool(user.is_staff) or getattr(user, "role", None) == "owner"
        now = timezone.now()
        pay_allowed = (
            is_owner
            and appointment.status == Appointment.Status.PENDING
            and appointment.payment_deadline is not None
            and now < appointment.payment_deadline
        )
        cancel_allowed = (
            (is_owner or is_staff_or_owner)
            and appointment.status in (Appointment.Status.PENDING, Appointment.Status.CONFIRMED)
            and appointment.start_time > now
        )
        return {
            "appointment": appointment,
            "status_label": APPOINTMENT_STATUS_LABELS.get(
                appointment.status, appointment.status
            ),
            "is_owner": is_owner,
            "is_staff_or_owner": is_staff_or_owner,
            "pay_allowed": pay_allowed,
            "cancel_allowed": cancel_allowed,
        }


class AppointmentPayView(AppointmentDetailView):
    http_method_names = ["post"]

    def post(self, request, pk):
        appointment = get_object_or_404(Appointment, pk=pk)
        if appointment.user_id != request.user.pk:
            return render(request, "web/403.html", {"message": PERMISSION_DENIED}, status=403)

        try:
            pay_appointment(appointment, request.user)
        except APIException as exc:
            detail = getattr(exc, "detail", exc)
            messages.error(request, str(detail))
            appointment.refresh_from_db()
            return render(request, self.template_name, self._context(request, appointment))

        messages.success(request, "نوبت تایید شد.")
        return redirect(reverse("web:appointment-detail", args=[pk]))


class AppointmentCancelView(AppointmentDetailView):
    http_method_names = ["post"]

    def post(self, request, pk):
        appointment = get_object_or_404(Appointment, pk=pk)
        user = request.user
        if not (
            appointment.user_id == user.pk
            or user.is_staff
            or getattr(user, "role", None) == "owner"
        ):
            return render(request, "web/403.html", {"message": PERMISSION_DENIED}, status=403)

        reason = request.POST.get("reason", "") or ""
        try:
            cancel_appointment(appointment, user, reason)
        except APIException as exc:
            detail = getattr(exc, "detail", exc)
            messages.error(request, str(detail))
            appointment.refresh_from_db()
            return render(request, self.template_name, self._context(request, appointment))

        messages.success(request, "نوبت لغو شد.")
        return redirect(reverse("web:appointment-detail", args=[pk]))


# ---------- Staff panel ----------


def is_staff_or_owner(user):
    return bool(getattr(user, "is_staff", False)) or getattr(user, "role", None) == "owner"


class PanelAccessMixin:
    """Allow only staff users and clinic owners; redirect anonymous users."""

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path(), settings.LOGIN_URL)
        if not is_staff_or_owner(request.user):
            return render(request, "web/403.html", {"message": PERMISSION_DENIED}, status=403)
        return super().dispatch(request, *args, **kwargs)


PANEL_STATUS_ORDER = [
    Appointment.Status.PENDING,
    Appointment.Status.CONFIRMED,
    Appointment.Status.COMPLETED,
    Appointment.Status.CANCELLED,
    Appointment.Status.REJECTED,
    Appointment.Status.NO_SHOW,
]


class PanelDashboardView(PanelAccessMixin, TemplateView):
    template_name = "web/panel_dashboard.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        clinic = get_approved_clinic()
        context["clinic"] = clinic
        today_appointments = []
        status_counts = []
        today_count = 0
        if clinic is not None:
            today = timezone.now().astimezone(TEHRAN).date()
            day_start = datetime.datetime.combine(today, datetime.time.min, tzinfo=TEHRAN)
            day_end = day_start + timedelta(days=1)
            clinic_appointments = Appointment.objects.filter(business=clinic)
            today_appointments = list(
                clinic_appointments.filter(
                    start_time__gte=day_start, start_time__lt=day_end
                )
                .select_related("user", "service")
                .order_by("start_time")
            )
            today_count = len(today_appointments)
            counts = {
                row["status"]: row["count"]
                for row in clinic_appointments.values("status").annotate(count=Count("pk"))
            }
            for status_value in PANEL_STATUS_ORDER:
                status_counts.append(
                    {
                        "value": status_value,
                        "label": APPOINTMENT_STATUS_LABELS.get(status_value, status_value),
                        "count": counts.get(status_value, 0),
                    }
                )
        context["today_appointments"] = today_appointments
        context["today_count"] = today_count
        context["status_counts"] = status_counts
        context["empty_message"] = texts.EMPTY_PANEL_CLINIC
        context["today_empty_message"] = texts.EMPTY_PANEL_TODAY
        return context


class PanelAppointmentsView(PanelAccessMixin, ListView):
    template_name = "web/panel_appointments.html"
    context_object_name = "appointments"
    paginate_by = 20

    def get_queryset(self):
        clinic = get_approved_clinic()
        if clinic is None:
            return Appointment.objects.none()
        qs = (
            Appointment.objects.filter(business=clinic)
            .select_related("user", "service")
            .order_by("-start_time", "-pk")
        )
        params = self.request.GET

        status_value = params.get("status")
        valid_statuses = {choice[0] for choice in Appointment.Status.choices}
        if status_value in valid_statuses:
            qs = qs.filter(status=status_value)

        date_value = params.get("date")
        if date_value:
            try:
                gregorian_date = parse_jalali_date(date_value)
            except Exception:
                return qs.none()
            day_start = datetime.datetime.combine(
                gregorian_date, datetime.time.min, tzinfo=TEHRAN
            )
            qs = qs.filter(
                start_time__gte=day_start, start_time__lt=day_start + timedelta(days=1)
            )

        service_value = params.get("service")
        if service_value:
            try:
                service_id = int(service_value)
            except (TypeError, ValueError):
                return qs.none()
            if not Service.objects.filter(pk=service_id, business=clinic).exists():
                return qs.none()
            qs = qs.filter(service_id=service_id)

        query_value = (params.get("q") or "").strip()
        if query_value:
            qs = qs.filter(
                Q(user__full_name__icontains=query_value)
                | Q(user__email__icontains=query_value)
            )
        return qs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        clinic = get_approved_clinic()
        context["clinic"] = clinic
        context["status_choices"] = Appointment.Status.choices
        if clinic is not None:
            context["services"] = Service.objects.filter(business=clinic).order_by("name")
        else:
            context["services"] = Service.objects.none()
        params = self.request.GET
        context["status_filter"] = params.get("status", "")
        context["date_filter"] = params.get("date", "")
        context["service_filter"] = params.get("service", "")
        context["query"] = params.get("q", "")
        context["filters_query"] = urlencode(
            {key: value for key, value in params.items() if key != "page" and value}
        )
        context["empty_message"] = texts.EMPTY_PANEL_APPOINTMENTS
        return context


def _panel_valid_actions(appointment):
    now = timezone.now()
    is_pending = appointment.status == Appointment.Status.PENDING
    is_confirmed = appointment.status == Appointment.Status.CONFIRMED
    is_future = appointment.start_time > now
    is_past = appointment.start_time <= now
    return {
        "confirm": is_pending,
        "reject": is_pending,
        "complete": is_confirmed and is_past,
        "no_show": is_confirmed and is_past,
        "cancel": (is_pending or is_confirmed) and is_future,
    }


def _panel_appointment_context(appointment, reason=""):
    actions = _panel_valid_actions(appointment)
    return {
        "appointment": appointment,
        "status_label": APPOINTMENT_STATUS_LABELS.get(
            appointment.status, appointment.status
        ),
        "actions": actions,
        "has_actions": any(actions.values()),
        "no_valid_action_message": texts.PANEL_NO_VALID_ACTION,
        "reason": reason,
    }


class PanelAppointmentDetailView(PanelAccessMixin, View):
    template_name = "web/panel_appointment_detail.html"

    def get(self, request, pk):
        try:
            appointment = get_appointment_or_404(pk)
        except APIException:
            raise Http404
        return render(request, self.template_name, _panel_appointment_context(appointment))


class PanelAppointmentActionView(PanelAccessMixin, View):
    http_method_names = ["post"]
    template_name = "web/panel_appointment_detail.html"

    def post(self, request, pk, action):
        handlers = {
            "confirm": lambda appt, user, reason: confirm_appointment(appt, user),
            "reject": lambda appt, user, reason: reject_appointment(appt, user, reason),
            "complete": lambda appt, user, reason: complete_appointment(appt, user),
            "no-show": lambda appt, user, reason: no_show_appointment(appt, user),
            "cancel": lambda appt, user, reason: cancel_appointment(appt, user, reason),
        }
        handler = handlers.get(action)
        if handler is None:
            raise Http404
        try:
            appointment = get_appointment_or_404(pk)
        except APIException:
            raise Http404

        reason = (request.POST.get("reason") or "").strip()
        try:
            handler(appointment, request.user, reason)
        except APIException as exc:
            messages.error(request, str(getattr(exc, "detail", exc)))
            appointment.refresh_from_db()
            return render(
                request,
                self.template_name,
                _panel_appointment_context(appointment, reason),
            )

        messages.success(request, texts.PANEL_ACTION_SUCCESS)
        return redirect(reverse("web:panel-appointment-detail", args=[pk]))


class PanelServicesView(PanelAccessMixin, TemplateView):
    template_name = "web/panel_services.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        clinic = get_approved_clinic()
        context["clinic"] = clinic
        grouped_services = []
        if clinic is not None:
            categories = {}
            for service in (
                Service.objects.filter(business=clinic)
                .select_related("category")
                .order_by("name")
            ):
                category = service.category
                key = category.pk if category is not None else None
                categories.setdefault(key, (category, []))[1].append(service)
            grouped = list(categories.values())
            grouped.sort(key=lambda item: (item[0] is None, getattr(item[0], "name", "")))
            grouped_services = grouped
        context["grouped_services"] = grouped_services
        context["empty_message"] = texts.EMPTY_PANEL_SERVICES
        return context