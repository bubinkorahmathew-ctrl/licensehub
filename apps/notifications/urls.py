from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import views

app_name = "notifications"

router = DefaultRouter()
router.register("templates", views.NotificationTemplateViewSet, basename="template")
router.register("logs", views.NotificationLogViewSet, basename="log")

urlpatterns = [
    path("trigger-reminders/", views.TriggerExpiryRemindersView.as_view(), name="trigger-reminders"),
    path("", include(router.urls)),
]
