from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import views

app_name = "portal_api"

router = DefaultRouter()
router.register("licenses", views.PortalLicenseViewSet, basename="portal-license")
router.register("devices", views.PortalDeviceViewSet, basename="portal-device")
router.register("transfers", views.PortalTransferViewSet, basename="portal-transfer")
router.register("renewals", views.PortalRenewalViewSet, basename="portal-renewal")
router.register("tickets", views.PortalTicketViewSet, basename="portal-ticket")
router.register("notifications", views.PortalNotificationListView, basename="portal-notification")

urlpatterns = [
    path("offline-requests/", views.PortalOfflineUploadView.as_view(), name="portal-offline"),
    path("", include(router.urls)),
]
