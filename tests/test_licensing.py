"""Tests for plans, CSPRNG keys, HMAC-SHA256 digests, immutable snapshots, and Ed25519 keys."""

import base64
import json

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from django.core.exceptions import ValidationError

from apps.accounts.models import AuditLog, Role, User
from apps.customers.models import Customer, Reseller
from apps.licensing import crypto, services
from apps.licensing.models import (
    Currency,
    DurationType,
    ImmutableSnapshotError,
    License,
    LicenseHardDeleteError,
    LicenseStatus,
    Plan,
    SigningKey,
)
from apps.products.models import Edition, Product

pytestmark = pytest.mark.django_db


def _make_customer_and_plan():
    customer = Customer.objects.create(company_name_en="Apex Co", email="apex@test.local")
    product = Product.objects.get(slug="tradeflow")
    edition = Edition.objects.get(slug="professional")
    plan = Plan.objects.create(
        product=product,
        edition=edition,
        code="tf-pro-annual-sar",
        name_en="TradeFlow Pro Annual",
        currency=Currency.SAR,
        price="4999.00",
        duration_type=DurationType.ANNUAL,
        max_installations=2,
        default_limits={"users": 10, "pos": 4, "branches": 2, "warehouses": 3, "companies": 1},
        default_features=["sales", "purchase", "inventory", "pos", "reports", "bill_reading"],
    )
    return customer, product, edition, plan


def test_csprng_key_entropy_prefixes_and_legacy_sw_compatibility():
    key = crypto.generate_activation_key("SW-TF-")
    assert key.startswith("SW-TF-")
    payload_part = key.removeprefix("SW-TF-").replace("-", "")
    # 40 Base32 chars = 200 bits entropy (>= 192 bits)
    assert len(payload_part) == 40
    assert key != crypto.generate_activation_key("SW-TF-")

    customer, product, edition, plan = _make_customer_and_plan()
    lic, plaintext = services.issue_license(customer=customer, product=product, edition=edition, plan=plan)
    assert plaintext.startswith("SW-TF-")
    assert services.lookup_license_by_key(plaintext) == lic
    assert services.lookup_license_by_key(plaintext.lower()) == lic  # normalized lookup
    assert services.lookup_license_by_key("SW-TF-WRONGKEY") is None

    # Plaintext key is NEVER stored in DB or AuditLog
    assert plaintext not in f"{lic.key_lookup_hash}{lic.key_salt}{lic.key_digest}{lic.key_hint}"
    assert not AuditLog.objects.filter(changes__icontains=plaintext).exists()

    # Legacy SW- key migration compatibility
    legacy_key = "SW-LEGACY-1234-5678-ABCD"
    legacy_lic, returned = services.issue_license(
        customer=customer,
        product=product,
        edition=edition,
        explicit_legacy_key=legacy_key,
        legacy_id="v1-lic-42",
    )
    assert returned == legacy_key
    assert legacy_lic.is_legacy_key is True
    assert legacy_lic.key_prefix == "SW-"
    assert services.lookup_license_by_key(legacy_key) == legacy_lic


def test_immutable_snapshot_and_mandatory_compliance_features():
    customer, product, edition, plan = _make_customer_and_plan()
    # Intentionally omit mandatory compliance features ('zatca', 'accounting')
    lic, _key = services.issue_license(
        customer=customer,
        product=product,
        edition=edition,
        plan=plan,
        features_override=["sales"],
    )
    assert "zatca" in lic.entitlements_snapshot["features"]
    assert "accounting" in lic.entitlements_snapshot["features"]
    assert lic.entitlements_snapshot["v1_edition_alias"] == "pro"
    assert lic.entitlements_snapshot["v1_type_alias"] == "annual"
    assert lic.entitlements_snapshot["data_protection_policy"]["preserve_zatca_phase2_on_expiry"] is True

    # Mutating plan retroactively does NOT alter issued license snapshot
    plan.default_limits = {"users": 999}
    plan.save()
    lic.refresh_from_db()
    assert lic.entitlements_snapshot["limits"]["users"] == 10

    # Directly modifying snapshot on an issued license raises ImmutableSnapshotError
    lic.entitlements_snapshot = {**lic.entitlements_snapshot, "limits": {"users": 999}}
    with pytest.raises(ImmutableSnapshotError):
        lic.save()

    # Hard delete blocked
    with pytest.raises(LicenseHardDeleteError):
        lic.delete()


def test_perpetual_plan_and_currency_choices():
    customer = Customer.objects.create(company_name_en="Perp Co", email="perp@test.local")
    product = Product.objects.get(slug="vanflow")
    edition = Edition.objects.get(slug="enterprise")
    for cur in ("SAR", "INR", "USD", "AED"):
        p = Plan.objects.create(
            product=product,
            edition=edition,
            code=f"vf-ent-{cur.lower()}",
            name_en=f"VanFlow Ent {cur}",
            currency=cur,
            price="1000.00",
            duration_type=DurationType.PERPETUAL,
        )
        assert p.duration_days is None
        assert p.v1_type_alias == "perpetual"

    perp_plan = Plan.objects.get(code="vf-ent-usd")
    lic, _k = services.issue_license(customer=customer, product=product, edition=edition, plan=perp_plan)
    assert lic.is_perpetual is True
    assert lic.expires_at is None


def test_signing_key_rotation_and_envelopes(tmp_path):
    # Generate two throwaway Ed25519 keys ONLY inside tmp_path for testing
    priv1 = Ed25519PrivateKey.generate()
    priv2 = Ed25519PrivateKey.generate()
    p1 = tmp_path / "k1.pem"
    p1.write_bytes(
        priv1.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
    )

    # Reserved VanFlow prefix rejected
    with pytest.raises(ValidationError):
        SigningKey.objects.create(
            kid="dev-mock-bad",
            public_key_hex=crypto.public_key_hex_from_private(priv1),
            private_key_ref=str(p1),
        )

    sk1 = SigningKey.objects.create(
        kid="sw-ed25519-2026-01",
        public_key_hex=crypto.public_key_hex_from_private(priv1),
        private_key_ref=str(p1),
    )
    sk2 = SigningKey.objects.create(
        kid="sw-ed25519-2027-01",
        public_key_hex=crypto.public_key_hex_from_private(priv2),
        private_key_ref="env:NONEXISTENT_TEST_VAR",
    )
    services.activate_signing_key(sk1)
    assert services.get_active_signing_key().kid == "sw-ed25519-2026-01"

    services.activate_signing_key(sk2)
    sk1.refresh_from_db()
    assert sk1.is_active is False and sk1.retired_at is not None
    assert services.get_active_signing_key().kid == "sw-ed25519-2027-01"

    # Verify V1 hex envelope signature
    loaded = crypto.load_ed25519_private_key(str(p1))
    sample = {"product": "tradeflow", "status": "active", "expires": None}
    env_v1 = crypto.sign_v1_envelope(sample, loaded, kid=sk1.kid)
    raw = bytes.fromhex(env_v1["payload"])
    sig = bytes.fromhex(env_v1["signature"])
    assert json.loads(raw) == sample
    assert crypto.verify_ed25519_signature(sk1.public_key_hex, raw, sig) is True

    # Verify VanFlow base64url envelope signature
    env_vf = crypto.sign_vanflow_envelope(sample, loaded, kid=sk1.kid)
    assert env_vf["format"] == "vanflow-license/1"
    vf_raw = base64.urlsafe_b64decode(env_vf["payload"] + "=" * (-len(env_vf["payload"]) % 4))
    vf_sig = base64.urlsafe_b64decode(env_vf["signature"] + "=" * (-len(env_vf["signature"]) % 4))
    assert crypto.verify_ed25519_signature(sk1.public_key_hex, vf_raw, vf_sig) is True

    # Public trust export exposes ONLY public keys
    exported = services.export_trusted_public_keys()
    assert sk1.public_key_hex in exported["keys"]
    assert "private" not in json.dumps(exported).lower()


def test_license_api_show_once_key_rotation_lifecycle_and_isolation(client, settings):
    settings.ADMIN_MFA_REQUIRED = False
    r1 = Reseller.objects.create(company_name_en="R1", email="r1@test.local")
    r2 = Reseller.objects.create(company_name_en="R2", email="r2@test.local")
    c1 = Customer.objects.create(company_name_en="C1", email="c1@test.local", reseller=r1)
    c2 = Customer.objects.create(company_name_en="C2", email="c2@test.local", reseller=r2)

    admin = User.objects.create_user(email="adm@test.local", full_name="Admin", role=Role.LICENSE_ADMIN)
    reseller_user = User.objects.create_user(
        email="ru@test.local", full_name="RU", role=Role.RESELLER, reseller_scope_id=r1.id
    )

    client.force_login(admin)
    issue_resp = client.post(
        "/api/v2/licensing/licenses/",
        {"customer": str(c1.id), "product": "tradeflow", "edition": "professional", "duration_days": 365},
        content_type="application/json",
    )
    assert issue_resp.status_code == 201
    assert "no-store" in issue_resp["Cache-Control"]
    plaintext_once = issue_resp.json()["activation_key"]
    lic_id = issue_resp.json()["id"]
    assert plaintext_once.startswith("SW-TF-")

    # Subsequent GET NEVER returns activation_key or hashes/salts
    detail_resp = client.get(f"/api/v2/licensing/licenses/{lic_id}/")
    assert detail_resp.status_code == 200
    body = detail_resp.json()
    assert "activation_key" not in body
    assert "key_digest" not in body
    assert "key_salt" not in body
    assert "key_lookup_hash" not in body
    assert plaintext_once not in json.dumps(body)

    # Rotate key invalidates old key and returns new plaintext once
    rot_resp = client.post(f"/api/v2/licensing/licenses/{lic_id}/rotate-key/")
    assert rot_resp.status_code == 200
    new_key = rot_resp.json()["activation_key"]
    assert new_key != plaintext_once
    assert services.lookup_license_by_key(plaintext_once) is None
    assert services.lookup_license_by_key(new_key) is not None

    # Suspend, extend, reactivate
    assert client.post(f"/api/v2/licensing/licenses/{lic_id}/suspend/").json()["status"] == (
        LicenseStatus.SUSPENDED
    )
    assert client.post(
        f"/api/v2/licensing/licenses/{lic_id}/extend/",
        {"add_days": 30},
        content_type="application/json",
    ).status_code == 200
    assert client.post(f"/api/v2/licensing/licenses/{lic_id}/reactivate/").json()["status"] == (
        LicenseStatus.ACTIVE
    )

    # Issue license for c2 and verify reseller_user only sees c1's license
    client.post(
        "/api/v2/licensing/licenses/",
        {"customer": str(c2.id), "product": "vanflow", "edition": "lite"},
        content_type="application/json",
    )
    client.force_login(reseller_user)
    listed = client.get("/api/v2/licensing/licenses/").json()["results"]
    assert len(listed) == 1
    assert listed[0]["id"] == lic_id
    assert License.objects.count() == 2
