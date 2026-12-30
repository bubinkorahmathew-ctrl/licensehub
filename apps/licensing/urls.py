from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import views

app_name = "licensing"

router = DefaultRouter()
router.register("signing-keys", views.SigningKeyViewSet, basename="signing-key")
router.register("plans", views.PlanViewSet, basename="plan")
router.register("licenses", views.LicenseViewSet, basename="license")

urlpatterns = [
    path("trusted-keys/", views.TrustedKeysPublicView.as_view(), name="trusted-keys"),
    path("", include(router.urls)),
]
