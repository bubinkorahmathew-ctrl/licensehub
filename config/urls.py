"""Root URL configuration for Sparkwings License Hub 2.0."""

from django.conf import settings
from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from apps.accounts.admin import restrict_admin_site
from apps.accounts.backends import LimitedAdminAuthenticationForm

restrict_admin_site(admin.site)
admin.site.login_form = LimitedAdminAuthenticationForm

admin.site.site_header = f"{settings.BRANDING['APP_NAME']} — Technical Administration"
admin.site.site_title = settings.BRANDING["APP_NAME"]
admin.site.index_title = "Restricted Superuser Console"

urlpatterns = [
    path("", RedirectView.as_view(pattern_name="dashboard:overview", permanent=False)),
    path("health/", include("apps.core.urls")),
    path("i18n/", include("django.conf.urls.i18n")),
    path("v1/", include("apps.activations.urls_v1")),
    path("dashboard/", include("apps.dashboard.urls")),
    path("portal/", include("apps.portal.urls")),
    path("api/v2/accounts/", include("apps.accounts.urls")),
    path("api/v2/products/", include("apps.products.urls")),
    path("api/v2/customers/", include("apps.customers.urls")),
    path("api/v2/licensing/", include("apps.licensing.urls")),
    path("api/v2/activations/", include("apps.activations.urls_v2")),
    path("api/v2/devices/", include("apps.devices.urls")),
    path("api/v2/billing/", include("apps.billing.urls")),
    path("api/v2/notifications/", include("apps.notifications.urls")),
    path("api/v2/diagnostics/", include("apps.diagnostics.urls")),
    path("api/v2/portal/", include("apps.portal.urls_api")),
    path("api/v2/schema/", SpectacularAPIView.as_view(), name="api-v2-schema"),
    path("api/v2/docs/", SpectacularSwaggerView.as_view(url_name="api-v2-schema"), name="api-v2-docs"),
    path("admin/", admin.site.urls),
]
