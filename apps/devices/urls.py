from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import views

app_name = "devices"

router = DefaultRouter()
router.register("transfers", views.DeviceTransferViewSet, basename="transfer")
router.register("", views.DeviceViewSet, basename="device")

urlpatterns = [
    path("reinstall-recovery/", views.ReinstallRecoveryView.as_view(), name="reinstall-recovery"),
    path("", include(router.urls)),
]
