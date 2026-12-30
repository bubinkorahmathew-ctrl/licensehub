"""Helper to record redacted LIC-001..LIC-016 diagnostic events."""

from apps.core.middleware import get_correlation_id

from .codes import LIC_ERROR_MAP
from .models import DiagnosticEvent


def record_diagnostic(
    error_code: str,
    *,
    license_obj=None,
    product_slug: str = "",
    device_fingerprint: str = "",
    endpoint: str = "",
    internal_detail: str = "",
    context: dict | None = None,
    correlation_id: str = "",
    http_status: int | None = None,
) -> DiagnosticEvent:
    spec = LIC_ERROR_MAP[error_code]
    return DiagnosticEvent.objects.create(
        error_code=spec.code,
        severity=spec.severity,
        correlation_id=correlation_id or get_correlation_id(),
        license=license_obj,
        product_slug=product_slug or (license_obj.product.slug if license_obj else ""),
        device_prefix=device_fingerprint[:16] if device_fingerprint else "",
        endpoint=endpoint[:120],
        http_status=http_status if http_status is not None else spec.http_status,
        customer_message=spec.customer_message_en,
        internal_detail=internal_detail or spec.internal_hint,
        context=context or {},
    )
