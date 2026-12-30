from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import IsLicenseAdmin, RequiresAdminMFA
from apps.accounts.services import record_audit_event

from .models import Edition, Feature, Product
from .serializers import (
    DeploymentTypeSerializer,
    EditionSerializer,
    FeatureSerializer,
    ProductSerializer,
    deployment_type_choices,
)


class _CatalogPermissionMixin:
    def get_permissions(self):
        if self.action in ("list", "retrieve"):
            return [IsAuthenticated()]
        return [IsLicenseAdmin(), RequiresAdminMFA()]


class DeploymentTypeListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(DeploymentTypeSerializer(deployment_type_choices(), many=True).data)


class EditionViewSet(_CatalogPermissionMixin, viewsets.ModelViewSet):
    queryset = Edition.objects.all()
    serializer_class = EditionSerializer
    filterset_fields = ["is_active", "v1_edition_alias"]
    search_fields = ["slug", "name_en", "name_ar"]
    ordering_fields = ["sort_order", "slug"]

    def perform_create(self, serializer):
        obj = serializer.save()
        record_audit_event(
            action="products.edition_created",
            actor=self.request.user,
            resource_type="Edition",
            resource_id=str(obj.id),
            changes=serializer.validated_data,
        )

    def perform_update(self, serializer):
        obj = serializer.save()
        record_audit_event(
            action="products.edition_updated",
            actor=self.request.user,
            resource_type="Edition",
            resource_id=str(obj.id),
            changes=serializer.validated_data,
        )


class ProductViewSet(_CatalogPermissionMixin, viewsets.ModelViewSet):
    queryset = Product.objects.prefetch_related("features__editions").all()
    serializer_class = ProductSerializer
    lookup_field = "slug"
    filterset_fields = ["is_active", "is_archived"]
    ordering_fields = ["slug", "name_en", "created_at"]

    def get_queryset(self):
        qs = super().get_queryset()
        if self.request.query_params.get("include_archived") != "true":
            qs = qs.filter(is_archived=False)
        return qs

    def perform_create(self, serializer):
        obj = serializer.save()
        record_audit_event(
            action="products.product_created",
            actor=self.request.user,
            resource_type="Product",
            resource_id=str(obj.id),
            changes={"slug": obj.slug, "key_prefix": obj.key_prefix},
        )

    def perform_update(self, serializer):
        obj = serializer.save()
        record_audit_event(
            action="products.product_updated",
            actor=self.request.user,
            resource_type="Product",
            resource_id=str(obj.id),
            changes={"slug": obj.slug, "is_active": obj.is_active},
        )

    def destroy(self, request, *args, **kwargs):
        return Response(
            {"detail": "Products cannot be hard-deleted. Use POST /archive/ instead."},
            status=405,
        )

    @action(detail=True, methods=["post"])
    def archive(self, request, slug=None):
        product = self.get_object()
        product.archive()
        record_audit_event(
            action="products.product_archived",
            actor=request.user,
            resource_type="Product",
            resource_id=str(product.id),
            changes={"slug": product.slug, "is_archived": True},
        )
        return Response(ProductSerializer(product).data)

    @action(detail=True, methods=["post"])
    def restore(self, request, slug=None):
        product = Product.objects.get(slug=slug)
        product.restore()
        record_audit_event(
            action="products.product_restored",
            actor=request.user,
            resource_type="Product",
            resource_id=str(product.id),
            changes={"slug": product.slug, "is_archived": False},
        )
        return Response(ProductSerializer(product).data)


class FeatureViewSet(_CatalogPermissionMixin, viewsets.ModelViewSet):
    queryset = Feature.objects.select_related("product").prefetch_related("editions").all()
    serializer_class = FeatureSerializer
    filterset_fields = ["product__slug", "is_mandatory_compliance", "is_active"]
    ordering_fields = ["code", "created_at"]

    def perform_create(self, serializer):
        obj = serializer.save()
        record_audit_event(
            action="products.feature_created",
            actor=self.request.user,
            resource_type="Feature",
            resource_id=str(obj.id),
            changes={"product": obj.product.slug, "code": obj.code},
        )

    def perform_update(self, serializer):
        obj = serializer.save()
        record_audit_event(
            action="products.feature_updated",
            actor=self.request.user,
            resource_type="Feature",
            resource_id=str(obj.id),
            changes={"product": obj.product.slug, "code": obj.code},
        )
