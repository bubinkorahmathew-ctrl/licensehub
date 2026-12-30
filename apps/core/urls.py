from django.urls import path

from . import views

app_name = "core"

urlpatterns = [
    path("", views.liveness, name="liveness"),
    path("ready/", views.readiness, name="readiness"),
]
