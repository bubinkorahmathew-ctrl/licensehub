from django.urls import path

from . import views

app_name = "activations_v2"

urlpatterns = [
    path("activate/", views.V2ActivateView.as_view(), name="v2-activate"),
    path("verify/", views.V2VerifyView.as_view(), name="v2-verify"),
    path("offline/", views.OfflineActivationView.as_view(), name="v2-offline"),
    path("offline-requests/", views.OfflineRequestLogListView.as_view(), name="v2-offline-requests"),
    path("", views.ActivationListView.as_view(), name="v2-list"),
]
