from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import views

app_name = "diagnostics"

router = DefaultRouter()
router.register("events", views.DiagnosticEventViewSet, basename="event")

urlpatterns = [
    path("codes/", views.DiagnosticCodeCatalogView.as_view(), name="codes"),
    path("", include(router.urls)),
]
