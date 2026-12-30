from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class ActivationsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.activations"
    verbose_name = _("Activations & Offline Engine")
