"""Custom Bootstrap 5 Admin Portal views — 100% real DB-backed metrics (zero mock data)."""

from __future__ import annotations

import json
from datetime import timedelta

from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.db.models.functions import TruncMonth
from django.http import HttpResponseForbidden
from django.shortcuts import redirect, render
from django.utils import timezone

from apps.accounts.models import AuditLog, Role
from apps.activations.models import Activation
from apps.billing.models import Payment, Renewal, RenewalStatus
from apps.billing.services import compute_revenue_metrics, pending_renewals_queryset
from apps.customers.models import Customer
from apps.devices.models import Device, DeviceStatus, DeviceTransfer, TransferStatus
from apps.diagnostics.codes import LIC_ERROR_SPECS
from apps.diagnostics.models import DiagnosticEvent
from apps.licensing.models import License, LicenseStatus
from apps.portal.models import SupportTicket, TicketStatus


def _require_staff(request):
    user = request.user
    if not user.is_authenticated or not user.is_active or user.is_archived:
        return False
    return user.is_internal_staff


def login_view(request):
    error = ""
    if request.user.is_authenticated:
        if request.user.role == Role.CUSTOMER:
            return redirect("portal:home")
        return redirect("dashboard:overview")

    if request.method == "POST":
        email = request.POST.get("email", "").strip().lower()
        password = request.POST.get("password", "")
        user = authenticate(request, email=email, password=password)
        if user and user.is_active and not user.is_archived:
            login(request, user)
            if user.role == Role.CUSTOMER:
                return redirect("portal:home")
            return redirect("dashboard:overview")
        error = "Invalid email address or password."

    return render(request, "dashboard/login.html", {"error": error})


def logout_view(request):
    logout(request)
    return redirect("dashboard:login")


@login_required(login_url="/dashboard/login/")
def overview(request):
    if not _require_staff(request):
        return HttpResponseForbidden("Admin portal access is restricted to Sparkwings staff.")

    now = timezone.now()
    six_months_ago = now - timedelta(days=180)
    revenue = compute_revenue_metrics()

    # Real product distribution (non-archived licenses)
    prod_rows = (
        License.objects.filter(is_archived=False)
        .values("product__name_en")
        .annotate(total=Count("id"))
        .order_by("product__name_en")
    )
    prod_labels = [r["product__name_en"] for r in prod_rows]
    prod_counts = [r["total"] for r in prod_rows]

    # Real status distribution
    status_rows = (
        License.objects.filter(is_archived=False)
        .values("status")
        .annotate(total=Count("id"))
        .order_by("status")
    )
    status_labels = [r["status"].title() for r in status_rows]
    status_counts = [r["total"] for r in status_rows]

    # Real monthly activations trend (last 6 months)
    act_rows = (
        Activation.objects.filter(activated_at__gte=six_months_ago)
        .annotate(month=TruncMonth("activated_at"))
        .values("month")
        .annotate(total=Count("id"))
        .order_by("month")
    )
    trend_labels = [r["month"].strftime("%Y-%m") for r in act_rows if r["month"]]
    trend_counts = [r["total"] for r in act_rows if r["month"]]

    context = {
        "active_nav": "overview",
        "kpis": {
            "customers": Customer.objects.filter(is_archived=False).count(),
            "active_licenses": License.objects.filter(
                is_archived=False, status=LicenseStatus.ACTIVE
            ).count(),
            "expiring_30d": revenue["expiring_within_30_days"],
            "active_devices": Device.objects.filter(status=DeviceStatus.ACTIVE).count(),
            "pending_transfers": DeviceTransfer.objects.filter(status=TransferStatus.PENDING).count(),
            "open_tickets": SupportTicket.objects.filter(
                status__in=(TicketStatus.OPEN, TicketStatus.IN_PROGRESS)
            ).count(),
            "unresolved_diagnostics": DiagnosticEvent.objects.filter(resolved_at__isnull=True).count(),
        },
        "revenue": revenue,
        "expiring_licenses": pending_renewals_queryset()[:8],
        "recent_activations": Activation.objects.select_related("license__customer", "product")[:8],
        "recent_audit": AuditLog.objects.all()[:8],
        "chart_data_json": json.dumps(
            {
                "productLabels": prod_labels,
                "productCounts": prod_counts,
                "statusLabels": status_labels,
                "statusCounts": status_counts,
                "trendLabels": trend_labels,
                "trendCounts": trend_counts,
            }
        ),
    }
    return render(request, "dashboard/overview.html", context)


@login_required(login_url="/dashboard/login/")
def licenses_page(request):
    if not _require_staff(request):
        return HttpResponseForbidden("Admin portal access is restricted to Sparkwings staff.")
    status_filter = request.GET.get("status", "").strip()
    qs = License.objects.select_related("customer", "product", "edition").filter(is_archived=False)
    if status_filter:
        qs = qs.filter(status=status_filter)
    return render(
        request,
        "dashboard/licenses.html",
        {"active_nav": "licenses", "licenses": qs[:100], "status_filter": status_filter},
    )


@login_required(login_url="/dashboard/login/")
def customers_page(request):
    if not _require_staff(request):
        return HttpResponseForbidden("Admin portal access is restricted to Sparkwings staff.")
    q = request.GET.get("q", "").strip()
    qs = Customer.objects.select_related("reseller").filter(is_archived=False)
    if q:
        qs = qs.filter(company_name_en__icontains=q) | qs.filter(email__icontains=q)
    return render(
        request,
        "dashboard/customers.html",
        {"active_nav": "customers", "customers": qs[:100], "q": q},
    )


@login_required(login_url="/dashboard/login/")
def devices_page(request):
    if not _require_staff(request):
        return HttpResponseForbidden("Admin portal access is restricted to Sparkwings staff.")
    return render(
        request,
        "dashboard/devices.html",
        {
            "active_nav": "devices",
            "devices": Device.objects.select_related("customer", "product", "license")[:100],
            "transfers": DeviceTransfer.objects.select_related("license__customer")[:50],
        },
    )


@login_required(login_url="/dashboard/login/")
def billing_page(request):
    if not _require_staff(request):
        return HttpResponseForbidden("Admin portal access is restricted to Sparkwings staff.")
    return render(
        request,
        "dashboard/billing.html",
        {
            "active_nav": "billing",
            "revenue": compute_revenue_metrics(),
            "payments": Payment.objects.select_related("customer", "license")[:50],
            "renewals": Renewal.objects.select_related("license__customer").filter(
                status__in=(RenewalStatus.PENDING, RenewalStatus.APPROVED, RenewalStatus.COMPLETED)
            )[:50],
        },
    )


@login_required(login_url="/dashboard/login/")
def diagnostics_page(request):
    if not _require_staff(request):
        return HttpResponseForbidden("Admin portal access is restricted to Sparkwings staff.")
    return render(
        request,
        "dashboard/diagnostics.html",
        {
            "active_nav": "diagnostics",
            "codes": LIC_ERROR_SPECS,
            "events": DiagnosticEvent.objects.select_related("license")[:100],
        },
    )
