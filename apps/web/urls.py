from django.urls import path

from apps.web import views

app_name = "web"

urlpatterns = [
    path("", views.HomeView.as_view(), name="home"),
    path("services/", views.ServiceListView.as_view(), name="service-list"),
    path("services/<int:pk>/", views.ServiceDetailView.as_view(), name="service-detail"),
    path("login/", views.LoginView.as_view(), name="login"),
    path("register/", views.RegisterView.as_view(), name="register"),
    path("logout/", views.LogoutView.as_view(), name="logout"),
    path("book/<int:service_id>/", views.BookingConfirmView.as_view(), name="booking-confirm"),
    path("appointments/", views.MyAppointmentsView.as_view(), name="my-appointments"),
    path("appointments/<int:pk>/", views.AppointmentDetailView.as_view(), name="appointment-detail"),
    path("appointments/<int:pk>/pay/", views.AppointmentPayView.as_view(), name="appointment-pay"),
    path("appointments/<int:pk>/cancel/", views.AppointmentCancelView.as_view(), name="appointment-cancel"),
    path("panel/", views.PanelDashboardView.as_view(), name="panel-dashboard"),
    path("panel/appointments/", views.PanelAppointmentsView.as_view(), name="panel-appointments"),
    path(
        "panel/appointments/<int:pk>/",
        views.PanelAppointmentDetailView.as_view(),
        name="panel-appointment-detail",
    ),
    path(
        "panel/appointments/<int:pk>/<str:action>/",
        views.PanelAppointmentActionView.as_view(),
        name="panel-appointment-action",
    ),
    path("panel/services/", views.PanelServicesView.as_view(), name="panel-services"),
]