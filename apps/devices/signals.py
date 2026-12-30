"""Signals keeping Device registry synchronized with Activation bindings."""

from django.db.models.signals import post_save
from django.dispatch import receiver
from django.utils import timezone

from apps.activations.models import Activation, ActivationStatus

from .models import Device, DeviceStatus

_ACTIVATION_TO_DEVICE_STATUS = {
    ActivationStatus.ACTIVE: DeviceStatus.ACTIVE,
    ActivationStatus.RELEASED: DeviceStatus.RELEASED,
    ActivationStatus.DEACTIVATED: DeviceStatus.DEACTIVATED,
    ActivationStatus.REVOKED: DeviceStatus.REVOKED,
}


@receiver(post_save, sender=Activation)
def sync_device_from_activation(sender, instance: Activation, **kwargs):
    now = timezone.now()
    mapped_status = _ACTIVATION_TO_DEVICE_STATUS.get(instance.status, DeviceStatus.ACTIVE)
    device, created = Device.objects.get_or_create(
        license=instance.license,
        device_fingerprint=instance.device_fingerprint,
        installation_id=instance.installation_id,
        defaults={
            "customer": instance.license.customer,
            "product": instance.product,
            "activation": instance,
            "os_info": instance.os_info,
            "app_version": instance.app_version,
            "last_ip": instance.last_ip,
            "status": mapped_status,
            "first_seen_at": instance.activated_at or now,
            "last_seen_at": instance.last_verified_at or instance.activated_at or now,
            "released_at": instance.released_at,
        },
    )
    if not created:
        device.activation = instance
        if instance.os_info:
            device.os_info = instance.os_info
        if instance.app_version:
            device.app_version = instance.app_version
        if instance.last_ip:
            device.last_ip = instance.last_ip
        # Preserve explicit 'transferred' marker if activation was released via transfer
        if not (
            device.status == DeviceStatus.TRANSFERRED and mapped_status == DeviceStatus.RELEASED
        ):
            device.status = mapped_status
        device.last_seen_at = instance.last_verified_at or now
        device.released_at = instance.released_at
        device.save(
            update_fields=[
                "activation",
                "os_info",
                "app_version",
                "last_ip",
                "status",
                "last_seen_at",
                "released_at",
                "updated_at",
            ]
        )
