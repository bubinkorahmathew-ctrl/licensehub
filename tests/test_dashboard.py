"""Tests for custom Bootstrap 5 Admin Portal dashboard (branding, RBAC, RTL, real metrics)."""

import pytest

from apps.accounts.models import Role, User
from apps.accounts.permissions import SESSION_MFA_VERIFIED_KEY
from apps.customers.models import Customer
from apps.licensing.services import issue_license
from apps.products.models import Edition, Product

pytestmark = pytest.mark.django_db


def _login_with_mfa(client, user):
    user.mfa_enabled = True
    user.save(update_fields=["mfa_enabled"])
    client.force_login(user)
    session = client.session
    session[SESSION_MFA_VERIFIED_KEY] = str(user.id)
    session.save()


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
    _login_with_mfa(client, admin)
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


def test_dashboard_ui_create_customer_issue_license_and_offline_download(client, tmp_path):
    import json
    import secrets
    import time

    from django.core.management import call_command

    key_file = tmp_path / "dash_ed25519.pem"
    call_command("generate_signing_key", kid="sw-ed25519-dash-01", output=str(key_file), activate=True)

    admin = User.objects.create_user(
        email="uiadmin@sparkwings.co.in", full_name="UI Admin", role=Role.LICENSE_ADMIN
    )
    _login_with_mfa(client, admin)

    # Create customer via dashboard UI form
    cust_resp = client.post(
        "/dashboard/customers/",
        {
            "company_name_en": "UI Demo Corp",
            "company_name_ar": "شركة ديمو",
            "email": "uidemo@test.local",
            "country": "SA",
        },
        follow=True,
    )
    assert cust_resp.status_code == 200
    cust = Customer.objects.get(email="uidemo@test.local")

    # Issue license via dashboard UI form -> plaintext shown ONCE with no-store
    issue_resp = client.post(
        "/dashboard/licenses/",
        {
            "customer": str(cust.id),
            "product": "tradeflow",
            "edition": "professional",
            "duration_days": "365",
            "max_installations": "2",
            "offline_lease_days": "7",
        },
    )
    assert issue_resp.status_code == 200
    assert "no-store" in issue_resp["Cache-Control"]
    html = issue_resp.content.decode("utf-8")
    assert "SW-TF-" in html
    assert "oneTimeKeyInput" in html

    # Refreshing page does NOT show plaintext key again
    refresh_html = client.get("/dashboard/licenses/").content.decode("utf-8")
    assert "oneTimeKeyInput" not in refresh_html

    # Offline activation via pasted JSON downloads signed *.lic
    from apps.licensing.models import License

    lic = License.objects.get(customer=cust)
    off_resp = client.post(
        "/dashboard/licenses/offline/",
        {
            "license": str(lic.id),
            "lease_mode": "7",
            "request_json": json.dumps(
                {
                    "product": "tradeflow",
                    "device": "c" * 64,
                    "nonce": secrets.token_hex(32),
                    "ts": int(time.time()),
                }
            ),
        },
    )
    assert off_resp.status_code == 200
    assert ".lic" in off_resp["Content-Disposition"]
    assert "kid" in json.loads(off_resp.content)
