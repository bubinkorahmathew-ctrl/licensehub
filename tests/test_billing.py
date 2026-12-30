"""Tests for billing payments, renewal workflows, and real DB-backed MRR/ARR metrics."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.billing.models import Payment, PaymentMethod, PaymentStatus, Renewal, RenewalStatus
from apps.billing.services import complete_renewal, compute_revenue_metrics, mark_payment_paid
from apps.customers.models import Customer
from apps.licensing.models import Currency, DurationType, Plan
from apps.licensing.services import issue_license
from apps.products.models import Edition, Product

pytestmark = pytest.mark.django_db


def test_real_mrr_arr_metrics_and_renewal_completion(client, settings):
    settings.ADMIN_MFA_REQUIRED = False
    acct = User.objects.create_user(
        email="acct@sparkwings.co.in", full_name="Accounts", role=Role.ACCOUNTS_EXECUTIVE
    )
    customer = Customer.objects.create(company_name_en="Metric Co", email="metric@test.local")
    tf = Product.objects.get(slug="tradeflow")
    ed = Edition.objects.get(slug="professional")

    annual_sar = Plan.objects.create(
        product=tf,
        edition=ed,
        code="tf-annual-1200",
        name_en="TF Annual 1200 SAR",
        currency=Currency.SAR,
        price=Decimal("1200.00"),
        duration_type=DurationType.ANNUAL,
    )
    monthly_usd = Plan.objects.create(
        product=tf,
        edition=ed,
        code="tf-monthly-100",
        name_en="TF Monthly 100 USD",
        currency=Currency.USD,
        price=Decimal("100.00"),
        duration_type=DurationType.MONTHLY,
    )
    perp_inr = Plan.objects.create(
        product=tf,
        edition=ed,
        code="tf-perp-inr",
        name_en="TF Perpetual INR",
        currency=Currency.INR,
        price=Decimal("50000.00"),
        duration_type=DurationType.PERPETUAL,
    )

    lic_annual, _ = issue_license(
        customer=customer,
        product=tf,
        edition=ed,
        plan=annual_sar,
        expires_at=timezone.now() + timedelta(days=15),
    )
    issue_license(customer=customer, product=tf, edition=ed, plan=monthly_usd)
    issue_license(customer=customer, product=tf, edition=ed, plan=perp_inr)

    # Record a paid bank transfer
    pay = Payment.objects.create(
        customer=customer,
        license=lic_annual,
        plan=annual_sar,
        amount=Decimal("1200.00"),
        currency=Currency.SAR,
        method=PaymentMethod.BANK_TRANSFER,
        recorded_by=acct,
    )
    assert pay.receipt_number.startswith("SWP-")
    mark_payment_paid(pay, actor=acct, reference_number="WIRE-12345")

    metrics = compute_revenue_metrics()
    assert metrics["mrr_by_currency"]["SAR"] == "100.00"
    assert metrics["arr_by_currency"]["SAR"] == "1200.00"
    assert metrics["mrr_by_currency"]["USD"] == "100.00"
    assert metrics["arr_by_currency"]["USD"] == "1200.00"
    assert metrics["collected_this_month_by_currency"]["SAR"] == "1200.00"
    assert metrics["active_recurring_licenses"] == 2
    assert metrics["perpetual_licenses"] == 1
    assert metrics["expiring_within_30_days"] == 2  # 15-day annual + 30-day monthly

    # Complete renewal extends license & marks linked payment paid
    pending_pay = Payment.objects.create(
        customer=customer,
        license=lic_annual,
        plan=annual_sar,
        amount=Decimal("1200.00"),
        currency=Currency.SAR,
        method=PaymentMethod.CASH,
    )
    ren = Renewal.objects.create(license=lic_annual, plan=annual_sar, payment=pending_pay, duration_days=365)
    old_exp = lic_annual.expires_at
    done = complete_renewal(ren, actor=acct)
    assert done.status == RenewalStatus.COMPLETED
    lic_annual.refresh_from_db()
    pending_pay.refresh_from_db()
    assert lic_annual.expires_at > old_exp + timedelta(days=360)
    assert pending_pay.status == PaymentStatus.PAID

    # API access & pending renewals check
    client.force_login(acct)
    assert client.get("/api/v2/billing/metrics/").status_code == 200
    assert client.get("/api/v2/billing/pending-renewals/").status_code == 200
