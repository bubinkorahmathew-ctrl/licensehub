"""Tests for custom User, 7 RBAC roles, tenant isolation, and restricted Django Admin."""

import os
import subprocess
import sys
import uuid

import pytest
from django.test import RequestFactory

from apps.accounts.admin import _superuser_only_has_permission
from apps.accounts.models import Role, User
from apps.accounts.permissions import scope_queryset_for_user

pytestmark = pytest.mark.django_db


def test_exact_seven_rbac_roles_exist():
    expected = {
        "super_admin",
        "license_admin",
        "sales_executive",
        "accounts_executive",
        "technical_support",
        "reseller",
        "customer",
    }
    assert {code for code, _label in Role.choices} == expected


def test_user_creation_email_normalization_and_soft_archive():
    user = User.objects.create_user(
        email="  Alice@Sparkwings.CO.IN ",
        full_name="Alice Example",
        full_name_ar="أليس",
        role=Role.LICENSE_ADMIN,
        password="StrongPassword!1234",
    )
    assert user.email == "alice@sparkwings.co.in"
    assert user.requires_mfa is True
    assert user.is_internal_staff is True

    user.archive()
    user.refresh_from_db()
    assert user.is_archived is True
    assert user.is_active is False
    assert user.archived_at is not None
    assert user not in User.objects.active()
    assert user in User.objects.archived()


def test_tenant_isolation_helper_strictly_scopes_reseller_and_customer():
    reseller_a = uuid.uuid4()
    reseller_b = uuid.uuid4()
    customer_a = uuid.uuid4()
    customer_b = uuid.uuid4()

    u_staff = User.objects.create_user(email="staff@test.local", full_name="Staff", role=Role.SALES_EXECUTIVE)
    u_reseller_a = User.objects.create_user(
        email="ra@test.local", full_name="RA", role=Role.RESELLER, reseller_scope_id=reseller_a
    )
    u_reseller_unscoped = User.objects.create_user(
        email="ru@test.local", full_name="RU", role=Role.RESELLER
    )
    u_customer_a = User.objects.create_user(
        email="ca@test.local", full_name="CA", role=Role.CUSTOMER, customer_scope_id=customer_a
    )
    User.objects.create_user(
        email="cb@test.local",
        full_name="CB",
        role=Role.CUSTOMER,
        reseller_scope_id=reseller_b,
        customer_scope_id=customer_b,
    )
    User.objects.create_user(
        email="ca_under_ra@test.local",
        full_name="CA RA",
        role=Role.CUSTOMER,
        reseller_scope_id=reseller_a,
        customer_scope_id=customer_a,
    )

    all_users = User.objects.all()
    assert scope_queryset_for_user(
        all_users, u_staff, reseller_field="reseller_scope_id", customer_field="customer_scope_id"
    ).count() == all_users.count()

    ra_qs = scope_queryset_for_user(
        all_users, u_reseller_a, reseller_field="reseller_scope_id", customer_field="customer_scope_id"
    )
    assert set(ra_qs.values_list("email", flat=True)) == {"ra@test.local", "ca_under_ra@test.local"}

    # Missing scope fails closed
    ru_qs = scope_queryset_for_user(
        all_users, u_reseller_unscoped, reseller_field="reseller_scope_id", customer_field="customer_scope_id"
    )
    assert ru_qs.count() == 0

    ca_qs = scope_queryset_for_user(
        all_users, u_customer_a, reseller_field="reseller_scope_id", customer_field="customer_scope_id"
    )
    assert set(ca_qs.values_list("email", flat=True)) == {"ca@test.local", "ca_under_ra@test.local"}


def test_django_admin_restricted_to_superusers():
    rf = RequestFactory()
    super_user = User.objects.create_superuser(
        email="root@sparkwings.co.in", full_name="Root", password="StrongPassword!1234"
    )
    staff_license_admin = User.objects.create_user(
        email="la@sparkwings.co.in",
        full_name="License Admin",
        role=Role.LICENSE_ADMIN,
        is_staff=True,
        password="StrongPassword!1234",
    )
    customer = User.objects.create_user(
        email="cust@example.com", full_name="Customer", role=Role.CUSTOMER, password="StrongPassword!1234"
    )

    for user, expected in [(super_user, True), (staff_license_admin, False), (customer, False)]:
        req = rf.get("/admin/")
        req.user = user
        assert _superuser_only_has_permission(req) is expected


def test_role_list_endpoint_requires_auth(client):
    assert client.get("/api/v2/accounts/roles/").status_code == 403
    user = User.objects.create_user(email="u@test.local", full_name="U", role=Role.SALES_EXECUTIVE)
    client.force_login(user)
    resp = client.get("/api/v2/accounts/roles/")
    assert resp.status_code == 200
    assert len(resp.json()) == 7


def test_prod_settings_fail_fast_without_secrets():
    clean_env = os.environ.copy()
    clean_env.update(
        {
            "DJANGO_SECRET_KEY": "CHANGE_ME",
            "LICENSE_KEY_HMAC_SECRET": "",
            "MFA_ENCRYPTION_KEY": "",
        }
    )
    result = subprocess.run(
        [sys.executable, "-c", "import config.settings.prod"],
        check=False,
        env=clean_env,
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    assert "ImproperlyConfigured" in result.stderr
