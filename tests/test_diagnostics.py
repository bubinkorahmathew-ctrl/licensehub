"""Tests for LIC-001 through LIC-016 error codes and redacted diagnostic console."""

import pytest

from apps.accounts.models import Role, User
from apps.diagnostics.codes import LIC_ERROR_SPECS
from apps.diagnostics.services import record_diagnostic

pytestmark = pytest.mark.django_db


def test_all_sixteen_lic_codes_and_redacted_diagnostics(client, settings):
    settings.ADMIN_MFA_REQUIRED = False
    assert [s.code for s in LIC_ERROR_SPECS] == [f"LIC-{i:03d}" for i in range(1, 17)]

    ev = record_diagnostic(
        "LIC-007",
        endpoint="/v1/activate/",
        device_fingerprint="a" * 64,
        internal_detail="Caller used Bearer SW-TF-SUPERSECRETKEY1234",
        context={"activation_key": "SW-TF-HIDDENKEY9999"},
        correlation_id="corr-test-123",
    )
    assert "SUPERSECRETKEY1234" not in ev.internal_detail
    assert ev.context["activation_key"] == "[REDACTED]"

    customer = User.objects.create_user(email="c@test.local", full_name="Cust", role=Role.CUSTOMER)
    support = User.objects.create_user(
        email="sup@sparkwings.co.in", full_name="Support", role=Role.TECHNICAL_SUPPORT
    )

    client.force_login(customer)
    assert client.get("/api/v2/diagnostics/codes/").status_code == 403
    assert client.get("/api/v2/diagnostics/events/").status_code == 403

    client.force_login(support)
    codes_resp = client.get("/api/v2/diagnostics/codes/")
    assert codes_resp.status_code == 200
    assert len(codes_resp.json()) == 16

    filtered = client.get("/api/v2/diagnostics/events/?correlation_id=corr-test-123")
    assert filtered.status_code == 200
    assert len(filtered.json()["results"]) == 1

    res = client.post(f"/api/v2/diagnostics/events/{ev.id}/resolve/", {"note": "Seat released"})
    assert res.status_code == 200
    assert res.json()["resolution_note"] == "Seat released"
