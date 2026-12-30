"""Tests for immutable AuditLog, secret scrubbing, hash chain, and RBAC access."""

import pytest

from apps.accounts import services
from apps.accounts.models import AuditLog, ImmutableAuditLogError, Role, User

pytestmark = pytest.mark.django_db


def test_audit_log_is_immutable_and_hash_chained():
    actor = User.objects.create_user(
        email="la@sparkwings.co.in", full_name="License Admin", role=Role.LICENSE_ADMIN
    )
    e1 = services.record_audit_event(
        action="license.created",
        actor=actor,
        resource_type="License",
        resource_id="lic-1",
        changes={"activation_key": "SW-TF-PLAINTEXTKEY12345", "edition": "pro"},
        metadata={"Authorization": "Bearer SW-TF-ANOTHERSECRET"},
    )
    e2 = services.record_audit_event(
        action="license.activated",
        actor=actor,
        resource_type="License",
        resource_id="lic-1",
        changes={"note": "Used SW-VF-999900001111"},
    )

    # Sensitive fields scrubbed before persistence
    assert e1.changes["activation_key"] == "[REDACTED]"
    assert e1.changes["edition"] == "pro"
    assert e1.metadata["Authorization"] == "[REDACTED]"
    assert "999900001111" not in e2.changes["note"]

    # Hash chain is valid
    valid, broken_id = services.verify_audit_chain()
    assert valid is True and broken_id is None

    # Mutation & deletion blocked at instance and queryset levels
    e1.action = "tampered"
    with pytest.raises(ImmutableAuditLogError):
        e1.save()
    with pytest.raises(ImmutableAuditLogError):
        e1.delete()
    with pytest.raises(ImmutableAuditLogError):
        AuditLog.objects.all().update(action="tampered")
    with pytest.raises(ImmutableAuditLogError):
        AuditLog.objects.all().delete()


def test_audit_log_api_restricted_to_admin_roles(client, settings):
    settings.ADMIN_MFA_REQUIRED = False
    sales = User.objects.create_user(
        email="sales@sparkwings.co.in", full_name="Sales", role=Role.SALES_EXECUTIVE
    )
    customer = User.objects.create_user(
        email="cust@example.com", full_name="Customer", role=Role.CUSTOMER
    )
    license_admin = User.objects.create_user(
        email="admin@sparkwings.co.in", full_name="Admin", role=Role.LICENSE_ADMIN
    )

    for forbidden in (sales, customer):
        client.force_login(forbidden)
        assert client.get("/api/v2/accounts/audit-logs/").status_code == 403

    client.force_login(license_admin)
    assert client.get("/api/v2/accounts/audit-logs/").status_code == 200
    verify = client.get("/api/v2/accounts/audit-logs/verify-chain/")
    assert verify.status_code == 200
    assert verify.json() == {"valid": True, "broken_record_id": None}
