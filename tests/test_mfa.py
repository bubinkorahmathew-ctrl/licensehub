"""Tests for encrypted TOTP MFA lifecycle, replay protection, recovery codes, and enforcement."""

import time

import pytest
from django.core.management import call_command

from apps.accounts import services, totp
from apps.accounts.models import MFADevice, Role, User

pytestmark = pytest.mark.django_db


def test_totp_secret_encrypted_at_rest_and_replay_protected(client):
    admin_user = User.objects.create_user(
        email="admin@sparkwings.co.in",
        full_name="Admin User",
        role=Role.LICENSE_ADMIN,
        password="StrongPassword!1234",
    )
    client.force_login(admin_user)

    # Initiate enrollment
    setup_resp = client.post("/api/v2/accounts/mfa/setup/", {"label": "Phone"})
    assert setup_resp.status_code == 200
    secret = setup_resp.json()["secret"]
    assert setup_resp.json()["provisioning_uri"].startswith("otpauth://totp/")
    assert "<svg" in setup_resp.json()["qr_svg"]

    # Plaintext secret must NEVER be stored in DB
    device = MFADevice.objects.get(user=admin_user)
    assert secret not in device.secret_encrypted
    assert totp.decrypt_secret(device.secret_encrypted) == secret

    # Confirm enrollment with live TOTP code
    current_step = int(time.time() // totp.TOTP_PERIOD)
    code = totp.totp_code_for_step(secret, current_step)
    confirm_resp = client.post("/api/v2/accounts/mfa/confirm/", {"code": code})
    assert confirm_resp.status_code == 200
    recovery_codes = confirm_resp.json()["recovery_codes"]
    assert len(recovery_codes) == totp.RECOVERY_CODE_COUNT

    # Recovery codes are hashed at rest
    device.refresh_from_db()
    for raw_code in recovery_codes:
        assert raw_code not in str(device.recovery_code_hashes)

    # Same TOTP step cannot be replayed
    assert services.verify_mfa_challenge(admin_user, code) is False

    # Single-use recovery code works once, then fails on reuse
    rc = recovery_codes[0]
    assert services.verify_mfa_challenge(admin_user, rc) is True
    assert services.verify_mfa_challenge(admin_user, rc) is False


def test_admin_mfa_enforcement_blocks_unverified_session(client):
    admin_user = User.objects.create_user(
        email="secadmin@sparkwings.co.in",
        full_name="Security Admin",
        role=Role.SUPER_ADMIN,
        password="StrongPassword!1234",
    )
    setup = services.initiate_mfa_setup(admin_user)
    step = int(time.time() // totp.TOTP_PERIOD)
    recovery_codes = services.confirm_mfa_setup(admin_user, totp.totp_code_for_step(setup["secret"], step))
    assert recovery_codes

    # New login without MFA verification is blocked on /api/v2/accounts/audit-logs/
    client.force_login(admin_user)
    blocked = client.get("/api/v2/accounts/audit-logs/")
    assert blocked.status_code == 403
    assert blocked.json()["code"] == "mfa_required"

    # Verify with recovery code -> session unlocks
    verify_resp = client.post("/api/v2/accounts/mfa/verify/", {"code": recovery_codes[0]})
    assert verify_resp.status_code == 200
    assert verify_resp.json()["mfa_session_verified"] is True

    allowed = client.get("/api/v2/accounts/audit-logs/")
    assert allowed.status_code == 200


PASSWORD = "StrongPassword!1234"


def _admin(email="pages@sparkwings.co.in"):
    return User.objects.create_user(
        email=email, full_name="Pages Admin", role=Role.SUPER_ADMIN, password=PASSWORD,
        is_staff=True, is_superuser=True,
    )


def _code(secret, offset=0):
    return totp.totp_code_for_step(secret, int(time.time() // totp.TOTP_PERIOD) + offset)


def _enroll(user):
    secret = services.initiate_mfa_setup(user)["secret"]
    return secret, services.confirm_mfa_setup(user, _code(secret))


def _sign_in(client, user):
    return client.post("/dashboard/login/", {"email": user.email, "password": PASSWORD}, follow=True)


def test_first_sign_in_sets_up_two_step_before_any_page_opens(client):
    user = _admin()
    page = _sign_in(client, user)
    assert page.redirect_chain[-1][0].startswith("/dashboard/two-step/")
    assert "no-store" in page["Cache-Control"]
    secret = page.context["setup"]["secret"]
    for url in ("/dashboard/", "/dashboard/licenses/", "/admin/"):
        assert client.get(url).url.startswith("/dashboard/two-step/?next=")
    assert client.post("/dashboard/customers/", {"company_name_en": "X"}).url == "/dashboard/two-step/"

    # A reload or a wrong code keeps the QR code that was already scanned
    assert client.get("/dashboard/two-step/").context["setup"]["secret"] == secret
    wrong = client.post("/dashboard/two-step/", {"code": "abc"})
    assert wrong.context["error"]
    assert wrong.context["setup"]["secret"] == secret

    done = client.post("/dashboard/two-step/", {"code": _code(secret), "next": "/dashboard/licenses/"})
    body = done.content.decode()
    assert all(code in body for code in done.context["recovery_codes"])
    assert 'href="/dashboard/licenses/"' in body
    assert client.get("/dashboard/").status_code == 200
    assert client.get("/admin/").status_code == 200


def test_later_sign_in_asks_for_a_code(client):
    user = _admin()
    secret, recovery_codes = _enroll(user)
    page = _sign_in(client, user)
    assert "setup" not in page.context
    assert secret not in page.content.decode()
    assert client.post("/dashboard/two-step/", {"code": "000-bad"}).context["error"]
    assert client.get("/dashboard/").status_code == 302

    # Arabic-Indic digits work, and the redirect never leaves this site
    arabic = _code(secret, 1).translate(str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩"))
    ok = client.post("/dashboard/two-step/", {"code": arabic, "next": "https://evil.example/"})
    assert ok.url == "/dashboard/"
    assert client.get("/dashboard/").status_code == 200

    client.get("/dashboard/logout/")
    _sign_in(client, user)
    assert client.get("/dashboard/").status_code == 302
    assert client.post("/dashboard/two-step/", {"code": recovery_codes[0]}).status_code == 302
    assert client.get("/dashboard/").status_code == 200


def test_password_alone_cannot_replace_the_authenticator(client):
    user = _admin()
    _enroll(user)
    client.force_login(user)
    before = MFADevice.objects.get(user=user).secret_encrypted
    assert client.post("/api/v2/accounts/mfa/setup/", {"label": "Thief"}).status_code == 403
    client.get("/dashboard/two-step/")
    device = MFADevice.objects.get(user=user)
    assert device.is_confirmed
    assert device.secret_encrypted == before


def test_repeated_wrong_codes_lock_even_a_correct_one():
    user = _admin()
    secret, recovery_codes = _enroll(user)
    for _ in range(services.MFA_MAX_FAILURES):
        assert services.verify_mfa_challenge(user, "wrong") is False
    assert services.verify_mfa_challenge(user, _code(secret, 1)) is False
    assert services.verify_mfa_challenge(user, recovery_codes[0]) is False


def test_reset_mfa_command_lets_a_locked_out_user_set_it_up_again(client):
    user = _admin()
    _enroll(user)
    call_command("reset_mfa", user.email)
    assert not MFADevice.objects.filter(user=user).exists()
    assert _sign_in(client, user).context["setup"]["secret"]
