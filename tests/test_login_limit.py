"""Wrong password attempts are limited on both sign-in pages."""

import pytest
from django.core.cache import cache

from apps.accounts.backends import LOGIN_MAX_FAILURES_PER_ACCOUNT, LOGIN_MAX_FAILURES_PER_ADDRESS
from apps.accounts.models import AuditLog, User

pytestmark = pytest.mark.django_db

EMAIL = "owner@sparkwings.co.in"
PASSWORD = "StrongPassword!1234"
DASHBOARD = ("/dashboard/login/", "email")
ADMIN = ("/admin/login/", "username")


@pytest.fixture(autouse=True)
def _owner():
    cache.clear()
    User.objects.create_superuser(email=EMAIL, password=PASSWORD, full_name="Owner")
    yield
    cache.clear()


def _sign_in(client, page=DASHBOARD, *, email=EMAIL, password="wrong", ip="203.0.113.5"):
    url, field = page
    return client.post(url, {field: email, "password": password}, HTTP_X_FORWARDED_FOR=ip)


@pytest.mark.parametrize("page", [DASHBOARD, ADMIN])
def test_correct_password_is_refused_after_too_many_wrong_ones(client, page):
    for _ in range(LOGIN_MAX_FAILURES_PER_ACCOUNT - 1):
        assert "Too many wrong attempts" not in _sign_in(client, page).content.decode()
    assert "Too many wrong attempts" in _sign_in(client, page).content.decode()

    # The lock holds on both pages, in any letter case, even with the right password.
    for other in (DASHBOARD, ADMIN):
        resp = _sign_in(client, other, email=EMAIL.upper(), password=PASSWORD)
        assert resp.status_code in (200, 429)
        assert "Too many wrong attempts" in resp.content.decode()
    assert "_auth_user_id" not in client.session
    assert AuditLog.objects.filter(action="accounts.login_locked").count() == 1

    # A stranger cannot lock the owner out: another address still signs in.
    assert _sign_in(client, page, password=PASSWORD, ip="198.51.100.7").status_code == 302


def test_lock_ends_and_success_clears_the_count(client):
    for _ in range(LOGIN_MAX_FAILURES_PER_ACCOUNT):
        _sign_in(client)
    assert _sign_in(client, password=PASSWORD).status_code == 429
    cache.clear()  # what the 15-minute expiry does

    for _ in range(3):
        for _ in range(LOGIN_MAX_FAILURES_PER_ACCOUNT - 1):
            _sign_in(client)
        assert _sign_in(client, password=PASSWORD).status_code == 302
        client.logout()


def test_one_address_cannot_try_many_accounts(client):
    for number in range(LOGIN_MAX_FAILURES_PER_ADDRESS):
        _sign_in(client, email=f"user{number}@test.local")
    assert _sign_in(client, password=PASSWORD).status_code == 429
    assert _sign_in(client, password=PASSWORD, ip="198.51.100.7").status_code == 302
