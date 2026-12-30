"""Backward-compatible V1 and VanFlow client activation routes."""

from django.urls import path

from . import views

app_name = "activations_v1"

urlpatterns = [
    # TradeFlow ERP legacy V1 routes (trailing slash — zero redirects!)
    path("activate/", views.V1ActivateView.as_view(), name="v1-activate"),
    path("verify/", views.V1VerifyView.as_view(), name="v1-verify"),
    # VanFlow ERP contract routes (no trailing slash — exact match!)
    path("activations", views.VanFlowActivateView.as_view(), name="vanflow-activate"),
    path("validations", views.VanFlowValidateView.as_view(), name="vanflow-validate"),
    path("releases", views.VanFlowReleaseView.as_view(), name="vanflow-release"),
]
