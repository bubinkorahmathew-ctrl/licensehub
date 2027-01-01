"""Tests for TradeFlow V1, VanFlow adapter, V2 API, locking, and Offline Activation Engine."""

import base64
import json
import secrets
import time
from datetime import timedelta

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from apps.accounts.models import Role, User
from apps.activations.models import Activation, ActivationStatus, OfflineActivationRequest
from apps.customers.models import Customer
from apps.licensing import crypto
from apps.licensing.models import Currency, DurationType, LicenseStatus, Plan, SigningKey
from apps.licensing.services import activate_signing_key, issue_license, set_license_status
from apps.products.models import Edition, Product

pytestmark = pytest.mark.django_db


def _setup_signing_key(tmp_path):
    priv = Ed25519PrivateKey.generate()
    key_path = tmp_path / "test_ed25519.pem"
    key_path.write_bytes(
        priv.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    sk = SigningKey.objects.create(
        kid="sw-ed25519-test-01",
        public_key_hex=crypto.public_key_hex_from_private(priv),
        private_key_ref=str(key_path),
    )
    activate_signing_key(sk)
    return sk


def _decode_v1(envelope, pub_hex):
    raw = bytes.fromhex(envelope["payload"])
    sig = bytes.fromhex(envelope["signature"])
    assert crypto.verify_ed25519_signature(pub_hex, raw, sig) is True
    return json.loads(raw)


def _decode_vf(envelope, pub_hex):
    assert envelope["format"] == "vanflow-license/1"
    raw = base64.urlsafe_b64decode(envelope["payload"] + "=" * (-len(envelope["payload"]) % 4))
    sig = base64.urlsafe_b64decode(envelope["signature"] + "=" * (-len(envelope["signature"]) % 4))
    assert crypto.verify_ed25519_signature(pub_hex, raw, sig) is True
    return json.loads(raw)


@pytest.mark.parametrize(
    ("terms", "expected_type"),
    [({"duration_days": 30}, None), ({"is_perpetual": True}, "perpetual")],
)
def test_tradeflow_v1_omits_empty_type_for_license_without_plan(client, tmp_path, terms, expected_type):
    """TradeFlow accepts a missing `type` or `edition` but rejects an empty string."""
    sk = _setup_signing_key(tmp_path)
    customer = Customer.objects.create(company_name_en="No Plan Shop", email="noplan@test.local")
    product = Product.objects.get(slug="tradeflow")
    edition = Edition.objects.get(slug="professional")
    _lic, key = issue_license(customer=customer, product=product, edition=edition, **terms)

    for operation in ("activate", "verify"):
        resp = client.post(
            f"/v1/{operation}/",
            {
                "product": "tradeflow",
                "device": "a" * 64,
                "nonce": secrets.token_hex(32),
                "ts": int(time.time()),
            },
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {key}",
        )
        assert resp.status_code == 200
        payload = _decode_v1(resp.json(), sk.public_key_hex)
        assert payload["status"] == "active"
        assert payload["edition"] == "pro"
        assert "expires" in payload
        assert payload.get("type") == expected_type
        assert "" not in (payload.get("type"), payload.get("edition"))


def test_tradeflow_v1_replaces_all_with_every_feature(client, tmp_path):
    """Licenses migrated from V1 may carry "all", which TradeFlow does not recognise."""
    sk = _setup_signing_key(tmp_path)
    customer = Customer.objects.create(company_name_en="All Shop", email="all@test.local")
    product = Product.objects.get(slug="tradeflow")
    product.features.filter(code="barcode").update(is_active=False)
    lic, key = issue_license(
        customer=customer,
        product=product,
        edition=Edition.objects.get(slug="professional"),
        features_override=["all"],
    )

    for operation in ("activate", "verify"):
        resp = client.post(
            f"/v1/{operation}/",
            {
                "product": "tradeflow",
                "device": "a" * 64,
                "nonce": secrets.token_hex(32),
                "ts": int(time.time()),
            },
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {key}",
        )
        assert resp.status_code == 200
        features = _decode_v1(resp.json(), sk.public_key_hex)["features"]
        assert {"sales", "pos", "purchase", "inventory", "bill_reading", "zatca"} <= set(features)
        assert "all" not in features
        assert "barcode" not in features

    lic.refresh_from_db()
    assert "all" in lic.entitlements_snapshot["features"]  # the stored license is unchanged


def test_tradeflow_v1_activate_verify_idempotent_capacity_and_refusals(client, tmp_path):
    sk = _setup_signing_key(tmp_path)
    customer = Customer.objects.create(company_name_en="TF Shop", email="tf@test.local")
    product = Product.objects.get(slug="tradeflow")
    edition = Edition.objects.get(slug="professional")
    plan = Plan.objects.create(
        product=product,
        edition=edition,
        code="tf-pro-1seat",
        name_en="TF Pro 1 Seat",
        currency=Currency.SAR,
        price="1999.00",
        duration_type=DurationType.ANNUAL,
        max_installations=1,
        default_limits={"users": 5, "pos": 2, "branches": 1, "warehouses": 2, "companies": 1},
        default_features=["sales", "purchase", "inventory", "pos", "reports", "barcode", "bill_reading"],
    )
    lic, key = issue_license(customer=customer, product=product, edition=edition, plan=plan)
    device1 = "a" * 64
    device2 = "b" * 64
    auth = {"HTTP_AUTHORIZATION": f"Bearer {key}"}

    # Unknown key -> 401 (NEVER 404!)
    bad_resp = client.post(
        "/v1/activate/",
        {"product": "tradeflow", "device": device1, "nonce": secrets.token_hex(32), "ts": int(time.time())},
        content_type="application/json",
        HTTP_AUTHORIZATION="Bearer SW-TF-DOESNOTEXIST1234",
    )
    assert bad_resp.status_code == 401
    assert bad_resp.json() == {"status": "unregistered"}

    # Activate device 1
    nonce1 = secrets.token_hex(32)
    now_ts = int(time.time())
    r1 = client.post(
        "/v1/activate/",
        {"product": "tradeflow", "device": device1, "nonce": nonce1, "ts": now_ts},
        content_type="application/json",
        **auth,
    )
    assert r1.status_code == 200
    payload1 = _decode_v1(r1.json(), sk.public_key_hex)
    assert payload1["license"] == str(lic.id)
    assert payload1["product"] == "tradeflow"
    assert payload1["edition"] == "pro"
    assert payload1["type"] == "annual"
    assert payload1["device"] == device1
    assert payload1["nonce"] == nonce1
    assert payload1["status"] == "active"
    assert type(payload1["issued"]) is int
    assert type(payload1["expires"]) is int
    assert type(payload1["until"]) is int
    # Offline lease defaults to 7 days (not 24h)
    assert payload1["until"] - payload1["issued"] == 7 * 86_400
    assert "bill_reading" in payload1["features"]
    assert "zatca" in payload1["features"]
    assert {"users", "pos", "branches", "warehouses", "companies"} <= set(payload1["limits"].keys())

    # Replaying exact same nonce is rejected
    replay = client.post(
        "/v1/activate/",
        {"product": "tradeflow", "device": device1, "nonce": nonce1, "ts": now_ts},
        content_type="application/json",
        **auth,
    )
    assert replay.status_code == 409

    # Idempotent reactivation on same device succeeds (still 1 binding)
    r_idem = client.post(
        "/v1/activate/",
        {"product": "tradeflow", "device": device1, "nonce": secrets.token_hex(32), "ts": int(time.time())},
        content_type="application/json",
        **auth,
    )
    assert r_idem.status_code == 200
    assert Activation.objects.filter(license=lic, status=ActivationStatus.ACTIVE).count() == 1

    # Second device exceeds max_installations=1 -> signed 'capacity' refusal
    r_cap = client.post(
        "/v1/activate/",
        {"product": "tradeflow", "device": device2, "nonce": secrets.token_hex(32), "ts": int(time.time())},
        content_type="application/json",
        **auth,
    )
    assert r_cap.status_code == 403
    assert _decode_v1(r_cap.json(), sk.public_key_hex)["status"] == "capacity"

    # Verify on device 1 succeeds
    r_ver = client.post(
        "/v1/verify/",
        {"product": "tradeflow", "device": device1, "nonce": secrets.token_hex(32), "ts": int(time.time())},
        content_type="application/json",
        **auth,
    )
    assert r_ver.status_code == 200
    assert _decode_v1(r_ver.json(), sk.public_key_hex)["status"] == "active"

    # Clock skew > 5 min on online request -> signed 'clock'
    r_clock = client.post(
        "/v1/verify/",
        {
            "product": "tradeflow",
            "device": device1,
            "nonce": secrets.token_hex(32),
            "ts": int(time.time()) - 900,
        },
        content_type="application/json",
        **auth,
    )
    assert r_clock.status_code == 403
    assert _decode_v1(r_clock.json(), sk.public_key_hex)["status"] == "clock"

    # Suspend license -> verify returns signed 'suspended'
    set_license_status(lic, LicenseStatus.SUSPENDED)
    r_susp = client.post(
        "/v1/verify/",
        {"product": "tradeflow", "device": device1, "nonce": secrets.token_hex(32), "ts": int(time.time())},
        content_type="application/json",
        **auth,
    )
    assert r_susp.status_code == 403
    assert _decode_v1(r_susp.json(), sk.public_key_hex)["status"] == "suspended"


def test_perpetual_v1_payload_has_null_expires(client, tmp_path):
    sk = _setup_signing_key(tmp_path)
    customer = Customer.objects.create(company_name_en="Perp TF", email="perptf@test.local")
    product = Product.objects.get(slug="tradeflow")
    edition = Edition.objects.get(slug="lite")
    lic, key = issue_license(
        customer=customer, product=product, edition=edition, is_perpetual=True, offline_lease_days=7
    )
    resp = client.post(
        "/v1/activate/",
        {"product": "tradeflow", "device": "c" * 64, "nonce": secrets.token_hex(32), "ts": int(time.time())},
        content_type="application/json",
        HTTP_AUTHORIZATION=f"Bearer {key}",
    )
    assert resp.status_code == 200
    payload = _decode_v1(resp.json(), sk.public_key_hex)
    assert "expires" in payload and payload["expires"] is None
    assert payload["type"] == "perpetual"
    assert payload["edition"] == "lite"
    assert payload["license"] == str(lic.id)


def test_vanflow_adapter_activate_validate_release(client, tmp_path):
    sk = _setup_signing_key(tmp_path)
    customer = Customer.objects.create(company_name_en="VanFlow Co", email="vf@test.local")
    product = Product.objects.get(slug="vanflow")
    edition = Edition.objects.get(slug="professional")
    lic, key = issue_license(
        customer=customer,
        product=product,
        edition=edition,
        limits_override={"vans": 3, "salesmen": 4, "users": 8, "branches": 2, "companies": 1},
    )
    inst_id = "inst-" + "1" * 32

    act = client.post(
        "/v1/activations",
        {
            "product": "VANFLOW",
            "license_key": key,
            "request": {
                "format": "vanflow-license-request/1",
                "kind": "activation",
                "product": "VANFLOW",
                "installation_id": inst_id,
                "deployment_kind": "installation",
                "app_version": "20.0.1.0.0",
                "nonce": secrets.token_hex(16),
            },
        },
        content_type="application/json",
    )
    assert act.status_code == 200
    vf_payload = _decode_vf(act.json()["license"], sk.public_key_hex)
    assert vf_payload["product"] == "VANFLOW"
    assert vf_payload["installation_id"] == inst_id
    assert vf_payload["limits"]["max_vans"] == 3
    assert vf_payload["limits"]["max_salesmen"] == 4
    assert vf_payload["issued_at"].endswith("Z")

    val = client.post(
        "/v1/validations",
        {"product": "VANFLOW", "license_id": str(lic.id), "installation_id": inst_id},
        content_type="application/json",
    )
    assert val.status_code == 200

    rel = client.post(
        "/v1/releases",
        {"product": "VANFLOW", "license_id": str(lic.id), "installation_id": inst_id},
        content_type="application/json",
    )
    assert rel.status_code == 200
    assert rel.json() == {"released": True, "license_id": str(lic.id)}

    # Validate after release returns 403 released
    val_after = client.post(
        "/v1/validations",
        {"product": "VANFLOW", "license_id": str(lic.id), "installation_id": inst_id},
        content_type="application/json",
    )
    assert val_after.status_code == 403
    assert val_after.json()["error"]["code"] == "released"


def test_offline_activation_engine_legacy_v1_and_v2_and_vanflow(client, tmp_path, settings):
    settings.ADMIN_MFA_REQUIRED = False
    sk = _setup_signing_key(tmp_path)
    support = User.objects.create_user(
        email="sup@sparkwings.co.in", full_name="Support", role=Role.TECHNICAL_SUPPORT
    )
    customer = Customer.objects.create(company_name_en="Airgap Co", email="air@test.local")
    tf = Product.objects.get(slug="tradeflow")
    ed = Edition.objects.get(slug="professional")
    # License expires in only 10 days -> 30-day offline lease MUST cap at 10 days!
    lic, _k = issue_license(
        customer=customer, product=tf, edition=ed, expires_at=timezone.now() + timedelta(days=10)
    )
    client.force_login(support)

    # Legacy V1 file generated 48 hours ago (must NOT be blocked by 5-minute online limit!)
    stale_ts = int(time.time()) - 48 * 3600
    nonce_old = secrets.token_hex(32)
    req_file = SimpleUploadedFile(
        "tradeflow-request.json",
        json.dumps(
            {"product": "tradeflow", "device": "d" * 64, "nonce": nonce_old, "ts": stale_ts}
        ).encode("utf-8"),
        content_type="application/json",
    )
    resp = client.post(
        "/api/v2/activations/offline/",
        {"license": str(lic.id), "lease_mode": "30", "file": req_file},
    )
    assert resp.status_code == 200
    assert ".lic" in resp["Content-Disposition"]
    env = json.loads(resp.content)
    assert env["kid"] == sk.kid
    payload = _decode_v1(env, sk.public_key_hex)
    assert payload["until"] <= payload["expires"]
    assert payload["nonce"] == nonce_old
    assert OfflineActivationRequest.objects.filter(license=lic, status="issued").count() == 1

    # Reusing the same offline nonce is rejected
    dup_file = SimpleUploadedFile(
        "tradeflow-request.json",
        json.dumps(
            {"product": "tradeflow", "device": "d" * 64, "nonce": nonce_old, "ts": stale_ts}
        ).encode("utf-8"),
        content_type="application/json",
    )
    dup_resp = client.post(
        "/api/v2/activations/offline/",
        {"license": str(lic.id), "lease_mode": "7", "file": dup_file},
    )
    assert dup_resp.status_code == 409

    # Way-too-old offline request (30 days old > 168h default window) is rejected
    too_old_file = SimpleUploadedFile(
        "tradeflow-request.json",
        json.dumps(
            {
                "product": "tradeflow",
                "device": "e" * 64,
                "nonce": secrets.token_hex(32),
                "ts": int(time.time()) - 30 * 86_400,
            }
        ).encode("utf-8"),
        content_type="application/json",
    )
    old_resp = client.post(
        "/api/v2/activations/offline/",
        {"license": str(lic.id), "lease_mode": "7", "file": too_old_file},
    )
    assert old_resp.status_code == 400
