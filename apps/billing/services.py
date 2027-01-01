"""Billing services: payments, renewal completion, and real DB-backed MRR/ARR calculations."""

from __future__ import annotations

from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from apps.accounts.services import record_audit_event
from apps.licensing.models import DurationType, License, LicenseStatus
from apps.licensing.services import extend_license

from .models import Payment, PaymentStatus, Renewal, RenewalStatus

TWO_PLACES = Decimal("0.01")


def _monthly_equivalent(price: Decimal, duration_type: str, duration_days: int | None) -> Decimal:
    """Converts a recurring plan price to its exact monthly equivalent (0 for perpetual/trial)."""
    if duration_type in (DurationType.PERPETUAL, DurationType.TRIAL) or not duration_days:
        return Decimal("0.00")
    if duration_type == DurationType.MONTHLY:
        return price
    if duration_type == DurationType.QUARTERLY:
        return price / Decimal("3")
    if duration_type == DurationType.ANNUAL:
        return price / Decimal("12")
    # Multi-year / custom: normalize by 30.4375 days per month
    months = Decimal(duration_days) / Decimal("30.4375")
    return price / months if months > 0 else Decimal("0.00")


@transaction.atomic
def mark_payment_paid(payment: Payment, *, actor=None, reference_number: str = "") -> Payment:
    locked = Payment.objects.select_for_update().get(pk=payment.pk)
    if locked.status == PaymentStatus.PAID:
        return locked
    locked.status = PaymentStatus.PAID
    locked.paid_at = timezone.now()
    if reference_number:
        locked.reference_number = reference_number[:120]
    locked.save(update_fields=["status", "paid_at", "reference_number", "updated_at"])
    record_audit_event(
        action="billing.payment_paid",
        actor=actor,
        resource_type="Payment",
        resource_id=str(locked.id),
        changes={"receipt": locked.receipt_number, "currency": locked.currency, "amount": str(locked.amount)},
    )
    return locked


@transaction.atomic
def complete_renewal(renewal: Renewal, *, actor=None) -> Renewal:
    """Atomically extends license expiry and marks renewal (+ linked payment) completed."""
    locked = (
        # PostgreSQL cannot lock the nullable `payment` join.
        Renewal.objects.select_for_update(of=("self", "license"))
        .select_related("license", "payment")
        .get(pk=renewal.pk)
    )
    if locked.status == RenewalStatus.COMPLETED:
        return locked

    locked.previous_expires_at = locked.license.expires_at
    updated_lic = extend_license(locked.license, add_days=locked.duration_days, actor=actor)
    locked.new_expires_at = updated_lic.expires_at
    locked.status = RenewalStatus.COMPLETED
    locked.completed_by = actor if (actor and actor.is_authenticated) else None
    locked.completed_at = timezone.now()
    locked.save(
        update_fields=[
            "previous_expires_at",
            "new_expires_at",
            "status",
            "completed_by",
            "completed_at",
            "updated_at",
        ]
    )

    if locked.payment and locked.payment.status == PaymentStatus.PENDING:
        mark_payment_paid(locked.payment, actor=actor)

    record_audit_event(
        action="billing.renewal_completed",
        actor=actor,
        resource_type="Renewal",
        resource_id=str(locked.id),
        changes={
            "license_id": str(locked.license_id),
            "duration_days": locked.duration_days,
            "new_expires_at": locked.new_expires_at.isoformat() if locked.new_expires_at else None,
        },
    )
    return locked


def compute_revenue_metrics() -> dict:
    """Computes strictly real DB-backed MRR, ARR, collections, and renewal pipeline metrics."""
    now = timezone.now()
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    in_30d = now + timedelta(days=30)

    active_licenses = License.objects.select_related("plan").filter(
        is_archived=False,
        status=LicenseStatus.ACTIVE,
    )

    mrr_by_currency: dict[str, Decimal] = {}
    recurring_count = 0
    perpetual_count = 0
    expiring_30d = 0

    for lic in active_licenses.iterator():
        if lic.expires_at is None:
            perpetual_count += 1
        elif lic.expires_at <= now:
            continue
        elif lic.expires_at <= in_30d:
            expiring_30d += 1

        if lic.plan and lic.plan.price > 0:
            monthly = _monthly_equivalent(lic.plan.price, lic.plan.duration_type, lic.plan.duration_days)
            if monthly > 0:
                recurring_count += 1
                cur = lic.plan.currency
                mrr_by_currency[cur] = mrr_by_currency.get(cur, Decimal("0.00")) + monthly

    mrr_out = {
        cur: str(val.quantize(TWO_PLACES, rounding=ROUND_HALF_UP))
        for cur, val in sorted(mrr_by_currency.items())
    }
    arr_out = {
        cur: str((val * Decimal("12")).quantize(TWO_PLACES, rounding=ROUND_HALF_UP))
        for cur, val in sorted(mrr_by_currency.items())
    }

    collected_rows = (
        Payment.objects.filter(status=PaymentStatus.PAID, paid_at__gte=month_start)
        .values("currency")
        .annotate(total=Sum("amount"))
    )
    collected_this_month = {
        row["currency"]: str(Decimal(row["total"]).quantize(TWO_PLACES))
        for row in collected_rows
    }

    pending_renewals_count = Renewal.objects.filter(
        status__in=(RenewalStatus.PENDING, RenewalStatus.APPROVED)
    ).count()

    return {
        "as_of": now.isoformat(),
        "mrr_by_currency": mrr_out,
        "arr_by_currency": arr_out,
        "collected_this_month_by_currency": collected_this_month,
        "active_recurring_licenses": recurring_count,
        "perpetual_licenses": perpetual_count,
        "expiring_within_30_days": expiring_30d,
        "pending_renewals_count": pending_renewals_count,
    }


def pending_renewals_queryset():
    """Licenses expiring within the next 30 days (real DB records)."""
    now = timezone.now()
    return License.objects.select_related("customer", "product", "edition", "plan").filter(
        is_archived=False,
        status=LicenseStatus.ACTIVE,
        expires_at__isnull=False,
        expires_at__gte=now,
        expires_at__lte=now + timedelta(days=30),
    ).order_by("expires_at")
