"""Tests for encrypted TOTP MFA lifecycle, replay protection, recovery codes, and enforcement."""

import time

import pytest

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
