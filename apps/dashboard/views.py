"""Custom Bootstrap 5 Admin Portal views — 100% real DB-backed metrics (zero mock data)."""

from __future__ import annotations

import base64
import json
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.db.models.functions import TruncMonth
from django.http import HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from apps.accounts.backends import is_login_locked, login_locked_message
from apps.accounts.models import AuditLog, Role
from apps.accounts.permissions import has_verified_mfa_session, mark_mfa_session_verified
from apps.accounts.services import (
    confirm_mfa_setup,
    pending_mfa_setup,
    record_audit_event,
    verify_mfa_challenge,
)
from apps.activations.models import Activation
from apps.activations.services import ActivationError, process_offline_request
from apps.billing.models import Payment, Renewal, RenewalStatus
from apps.billing.services import compute_revenue_metrics, pending_renewals_queryset
from apps.customers.models import Customer
from apps.devices.models import Device, DeviceStatus, DeviceTransfer, TransferStatus
from apps.diagnostics.codes import LIC_ERROR_SPECS
from apps.diagnostics.models import DiagnosticEvent
from apps.licensing.models import License, LicenseStatus, SigningKey
from apps.licensing.services import issue_license, rotate_license_key, set_license_status
from apps.portal.models import SupportTicket, TicketStatus
from apps.products.models import Edition, Product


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
        if is_login_locked(email):
            return render(request, "dashboard/login.html", {"error": login_locked_message()}, status=429)
        error = "Invalid email address or password."

    return render(request, "dashboard/login.html", {"error": error})


@never_cache
@login_required(login_url="/dashboard/login/")
def two_step_view(request):
    """Asks for an authenticator code, or sets the authenticator up at the first sign-in."""
    user = request.user
    next_url = request.POST.get("next") or request.GET.get("next") or ""
    if not url_has_allowed_host_and_scheme(
        next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        next_url = "/dashboard/"
    if not user.requires_mfa or (user.mfa_enabled and has_verified_mfa_session(request)):
        return redirect(next_url)

    context = {"next_url": next_url}
    if request.method == "POST":
        code = request.POST.get("code", "")[:20]
        if user.mfa_enabled:
            if verify_mfa_challenge(user, code):
                mark_mfa_session_verified(request, user)
                return redirect(next_url)
            context["error"] = _("That code did not work. After 10 wrong codes, wait 15 minutes.")
        else:
            recovery_codes = confirm_mfa_setup(user, code)
            if recovery_codes:
                mark_mfa_session_verified(request, user)
                context["recovery_codes"] = recovery_codes
                return render(request, "dashboard/two_step.html", context)
            context["error"] = _("That code did not work. Check the time on your phone and try again.")

    if not user.mfa_enabled:
        setup = pending_mfa_setup(user)
        context["setup"] = {
            "secret": setup["secret"],
            "qr_base64": base64.b64encode(setup["qr_svg"].encode()).decode(),
        }
    return render(request, "dashboard/two_step.html", context)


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

    one_time_key = None
    one_time_label = ""
    if request.method == "POST":
        if request.user.role not in (Role.SUPER_ADMIN, Role.LICENSE_ADMIN) and not request.user.is_superuser:
            messages.error(request, "Only Super Admin or License Admin can issue or modify licenses.")
            return redirect("dashboard:licenses")
        customer_id = request.POST.get("customer", "").strip()
        product_slug = request.POST.get("product", "").strip()
        edition_slug = request.POST.get("edition", "").strip()
        is_perpetual = request.POST.get("is_perpetual") == "on"
        duration_raw = request.POST.get("duration_days", "365").strip()
        max_inst_raw = request.POST.get("max_installations", "1").strip()
        lease_raw = request.POST.get("offline_lease_days", "7").strip()
        notes = request.POST.get("notes", "").strip()
        try:
            customer = Customer.objects.active().get(pk=customer_id)
            product = Product.objects.active().get(slug=product_slug)
            edition = Edition.objects.get(slug=edition_slug)
            _lic, plaintext_key = issue_license(
                customer=customer,
                product=product,
                edition=edition,
                actor=request.user,
                is_perpetual=is_perpetual,
                duration_days=None if is_perpetual else max(1, int(duration_raw or 365)),
                max_installations=max(1, int(max_inst_raw or 1)),
                offline_lease_days=max(1, min(365, int(lease_raw or 7))),
                notes=notes,
            )
            one_time_key = plaintext_key
            one_time_label = f"{product.name_en} ({edition.name_en}) — {customer.company_name_en}"
        except (Customer.DoesNotExist, Product.DoesNotExist, Edition.DoesNotExist, ValueError) as exc:
            messages.error(request, f"Could not issue license: {exc}")

    status_filter = request.GET.get("status", "").strip()
    qs = License.objects.select_related("customer", "product", "edition").filter(is_archived=False)
    if status_filter:
        qs = qs.filter(status=status_filter)

    response = render(
        request,
        "dashboard/licenses.html",
        {
            "active_nav": "licenses",
            "licenses": qs[:100],
            "status_filter": status_filter,
            "customers": Customer.objects.active().order_by("company_name_en"),
            "products": Product.objects.active().order_by("name_en"),
            "editions": Edition.objects.filter(is_active=True).order_by("sort_order"),
            "has_signing_key": SigningKey.objects.filter(is_active=True).exists(),
            "one_time_key": one_time_key,
            "one_time_label": one_time_label,
        },
    )
    if one_time_key:
        response["Cache-Control"] = "no-store, private"
        response["Pragma"] = "no-cache"
    return response


@login_required(login_url="/dashboard/login/")
@require_POST
def license_offline_upload(request):
    if not _require_staff(request):
        return HttpResponseForbidden("Admin portal access is restricted to Sparkwings staff.")
    lic_id = request.POST.get("license", "").strip()
    lease_mode = request.POST.get("lease_mode", "7").strip()
    custom_raw = request.POST.get("custom_lease_days", "").strip()
    req_text = request.POST.get("request_json", "").strip()
    uploaded = request.FILES.get("file")

    try:
        lic = License.objects.active().select_related("product", "customer", "edition").get(pk=lic_id)
    except License.DoesNotExist:
        messages.error(request, "Selected license was not found.")
        return redirect("dashboard:licenses")

    req_data = None
    if uploaded:
        if uploaded.size > 100_000:
            messages.error(request, "Offline request file exceeds 100 KB limit.")
            return redirect("dashboard:licenses")
        try:
            req_data = json.loads(uploaded.read().decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            messages.error(request, "Uploaded file is not valid UTF-8 JSON.")
            return redirect("dashboard:licenses")
    elif req_text:
        try:
            req_data = json.loads(req_text)
        except ValueError:
            messages.error(request, "Pasted request text is not valid JSON.")
            return redirect("dashboard:licenses")

    if not req_data:
        messages.error(request, "Upload a request JSON file or paste the request JSON.")
        return redirect("dashboard:licenses")

    try:
        envelope, filename, _log = process_offline_request(
            lic=lic,
            request_data=req_data,
            actor=request.user,
            lease_mode=lease_mode,
            custom_lease_days=int(custom_raw) if custom_raw else None,
        )
    except (ActivationError, ValueError) as exc:
        messages.error(request, str(exc))
        return redirect("dashboard:licenses")

    resp = JsonResponse(envelope, json_dumps_params={"indent": 2})
    resp["Content-Disposition"] = f'attachment; filename="{filename}"'
    resp["Cache-Control"] = "no-store, private"
    return resp


@login_required(login_url="/dashboard/login/")
@require_POST
def license_status_action(request, pk, action_name):
    if not _require_staff(request):
        return HttpResponseForbidden("Admin portal access is restricted to Sparkwings staff.")
    if request.user.role not in (Role.SUPER_ADMIN, Role.LICENSE_ADMIN) and not request.user.is_superuser:
        messages.error(request, "Only Super Admin or License Admin can modify license status.")
        return redirect("dashboard:licenses")

    lic = get_object_or_404(License, pk=pk, is_archived=False)
    if action_name == "suspend":
        set_license_status(lic, LicenseStatus.SUSPENDED, actor=request.user, reason="Dashboard action")
        messages.success(request, f"License {lic.masked_key} suspended.")
    elif action_name == "reactivate":
        set_license_status(lic, LicenseStatus.ACTIVE, actor=request.user, reason="Dashboard action")
        messages.success(request, f"License {lic.masked_key} reactivated.")
    elif action_name == "rotate":
        new_key = rotate_license_key(lic, actor=request.user)
        lic.refresh_from_db()
        response = render(
            request,
            "dashboard/licenses.html",
            {
                "active_nav": "licenses",
                "licenses": License.objects.select_related("customer", "product", "edition")
                .filter(is_archived=False)[:100],
                "status_filter": "",
                "customers": Customer.objects.active().order_by("company_name_en"),
                "products": Product.objects.active().order_by("name_en"),
                "editions": Edition.objects.filter(is_active=True).order_by("sort_order"),
                "has_signing_key": SigningKey.objects.filter(is_active=True).exists(),
                "one_time_key": new_key,
                "one_time_label": f"Rotated key for {lic.customer.company_name_en} ({lic.product.name_en})",
            },
        )
        response["Cache-Control"] = "no-store, private"
        response["Pragma"] = "no-cache"
        return response
    return redirect("dashboard:licenses")


@login_required(login_url="/dashboard/login/")
def customers_page(request):
    if not _require_staff(request):
        return HttpResponseForbidden("Admin portal access is restricted to Sparkwings staff.")

    if request.method == "POST":
        email = request.POST.get("email", "").strip().lower()
        name_en = request.POST.get("company_name_en", "").strip()
        if not email or not name_en:
            messages.error(request, "Company name (EN) and email are required.")
        elif Customer.objects.filter(email=email).exists():
            messages.error(request, f"A customer with email '{email}' already exists.")
        else:
            cust = Customer.objects.create(
                company_name_en=name_en[:200],
                company_name_ar=request.POST.get("company_name_ar", "").strip()[:200],
                contact_name=request.POST.get("contact_name", "").strip()[:150],
                email=email,
                phone=request.POST.get("phone", "").strip()[:32],
                whatsapp=request.POST.get("whatsapp", "").strip()[:32],
                vat_number=request.POST.get("vat_number", "").strip()[:40],
                cr_number=request.POST.get("cr_number", "").strip()[:40],
                country=(request.POST.get("country") or "SA").strip().upper()[:2],
            )
            record_audit_event(
                action="customers.customer_created",
                actor=request.user,
                resource_type="Customer",
                resource_id=str(cust.id),
                changes={"customer_code": cust.customer_code, "company_name_en": cust.company_name_en},
            )
            messages.success(request, f"Customer {cust.customer_code} created.")
            return redirect("dashboard:customers")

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
