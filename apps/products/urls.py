from django.urls import include, path
from rest_framework.routers import DefaultRouter

from . import views

app_name = "products"

router = DefaultRouter()
router.register("editions", views.EditionViewSet, basename="edition")
router.register("features", views.FeatureViewSet, basename="feature")
router.register("", views.ProductViewSet, basename="product")

urlpatterns = [
    path("deployment-types/", views.DeploymentTypeListView.as_view(), name="deployment-types"),
    path("", include(router.urls)),
]
