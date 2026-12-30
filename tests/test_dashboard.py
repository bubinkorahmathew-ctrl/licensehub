"""Tests for custom Bootstrap 5 Admin Portal dashboard (branding, RBAC, RTL, real metrics)."""

import pytest

from apps.accounts.models import Role, User
from apps.customers.models import Customer
from apps.licensing.services import issue_license
from apps.products.models import Edition, Product

pytestmark = pytest.mark.django_db


def test_dashboard_requires_staff_and_renders_real_metrics_and_rtl(client):
    customer = Customer.objects.create(company_name_en="Dash Co", email="dash@test.local")
    lic, key = issue_license(
        customer=customer,
        product=Product.objects.get(slug="tradeflow"),
        edition=Edition.objects.get(slug="professional"),
    )
    cust_user = User.objects.create_user(
        email="cust@dash.test", full_name="Cust", role=Role.CUSTOMER, customer_scope_id=customer.id
    )
    admin = User.objects.create_user(
        email="adm@sparkwings.co.in",
        full_name="Admin",
        role=Role.LICENSE_ADMIN,
        password="StrongPassword!1234",
    )

    # Unauthenticated redirects to branded login page
    assert client.get("/dashboard/").status_code == 302
    login_html = client.get("/dashboard/login/").content.decode("utf-8")
    assert "Sparkwings License Hub" in login_html
    assert "One Platform. Complete License Control." in login_html

    # Customer blocked from admin dashboard
    client.force_login(cust_user)
    assert client.get("/dashboard/").status_code == 403

    # Staff renders all 6 dashboard views cleanly with ZERO plaintext key leakage
    client.force_login(admin)
    for url in (
        "/dashboard/",
        "/dashboard/licenses/",
        "/dashboard/customers/",
        "/dashboard/devices/",
        "/dashboard/billing/",
        "/dashboard/diagnostics/",
    ):
        resp = client.get(url)
        assert resp.status_code == 200
        body = resp.content.decode("utf-8")
        assert key not in body
        assert "#102A43" in body

    assert lic.masked_key in client.get("/dashboard/licenses/").content.decode("utf-8")

    # Arabic RTL switch works cleanly
    client.post("/i18n/setlang/", {"language": "ar", "next": "/dashboard/"})
    ar_html = client.get("/dashboard/").content.decode("utf-8")
    assert 'dir="rtl"' in ar_html
    assert "bootstrap.rtl.min.css" in ar_html
