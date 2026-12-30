from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import views

app_name = "billing"

router = DefaultRouter()
router.register("payments", views.PaymentViewSet, basename="payment")
router.register("renewals", views.RenewalViewSet, basename="renewal")

urlpatterns = [
    path("metrics/", views.RevenueMetricsView.as_view(), name="metrics"),
    path("pending-renewals/", views.PendingRenewalsView.as_view(), name="pending-renewals"),
    path("", include(router.urls)),
]
