from django.urls import path

from . import views

app_name = "dashboard"

urlpatterns = [
    path("login/", views.login_view, name="login"),
    path("two-step/", views.two_step_view, name="two-step"),
    path("logout/", views.logout_view, name="logout"),
    path("licenses/", views.licenses_page, name="licenses"),
    path("licenses/offline/", views.license_offline_upload, name="license-offline"),
    path("licenses/<uuid:pk>/<str:action_name>/", views.license_status_action, name="license-action"),
    path("customers/", views.customers_page, name="customers"),
    path("devices/", views.devices_page, name="devices"),
    path("billing/", views.billing_page, name="billing"),
    path("diagnostics/", views.diagnostics_page, name="diagnostics"),
    path("", views.overview, name="overview"),
]
