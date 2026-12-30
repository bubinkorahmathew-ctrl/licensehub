from django.urls import path

from . import views

app_name = "accounts"

urlpatterns = [
    path("me/", views.MeView.as_view(), name="me"),
    path("roles/", views.RoleListView.as_view(), name="roles"),
    path("mfa/setup/", views.MFASetupView.as_view(), name="mfa-setup"),
    path("mfa/confirm/", views.MFAConfirmView.as_view(), name="mfa-confirm"),
    path("mfa/verify/", views.MFAVerifyView.as_view(), name="mfa-verify"),
    path("mfa/disable/", views.MFADisableView.as_view(), name="mfa-disable"),
    path("audit-logs/", views.AuditLogListView.as_view(), name="audit-logs"),
    path("audit-logs/verify-chain/", views.AuditLogVerifyChainView.as_view(), name="audit-logs-verify"),
]
