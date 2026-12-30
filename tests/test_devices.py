"""Tests for device registry sync, release/transfer freeing seats, TradeFlow JSON, and recovery."""

import json
import secrets
import time

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.accounts.models import Role, User
from apps.activations.models import Activation, ActivationStatus
from apps.customers.models import Customer
from apps.devices.models import Device, DeviceStatus, DeviceTransfer, TransferStatus, TransferType
from apps.licensing import crypto
from apps.licensing.models import SigningKey
from apps.licensing.services import activate_signing_key, issue_license
from apps.products.models import Edition, Product

pytestmark = pytest.mark.django_db


def _setup_signing_key(tmp_path):
    priv = Ed25519PrivateKey.generate()
    key_path = tmp_path / "dev_ed25519.pem"
    key_path.write_bytes(
        priv.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    sk = SigningKey.objects.create(
        kid="sw-ed25519-dev-01",
        public_key_hex=crypto.public_key_hex_from_private(priv),
        private_key_ref=str(key_path),
    )
    activate_signing_key(sk)
    return sk


def test_device_sync_release_frees_seat_for_new_activation(client, tmp_path, settings):
    settings.ADMIN_MFA_REQUIRED = False
    _setup_signing_key(tmp_path)
    support = User.objects.create_user(
        email="sup@sparkwings.co.in", full_name="Support", role=Role.TECHNICAL_SUPPORT
    )
    customer = Customer.objects.create(company_name_en="Shop One", email="shop1@test.local")
    lic, key = issue_license(
        customer=customer,
        product=Product.objects.get(slug="tradeflow"),
        edition=Edition.objects.get(slug="professional"),
        max_installations=1,
    )
    d1, d2 = "1" * 64, "2" * 64
    auth = {"HTTP_AUTHORIZATION": f"Bearer {key}"}

    # Activate device 1 -> Device record auto-synced via post_save signal
    assert client.post(
        "/v1/activate/",
        {"product": "tradeflow", "device": d1, "nonce": secrets.token_hex(32), "ts": int(time.time())},
        content_type="application/json",
        **auth,
    ).status_code == 200
    dev = Device.objects.get(license=lic, device_fingerprint=d1)
    assert dev.status == DeviceStatus.ACTIVE

    # Device 2 blocked by capacity
    assert client.post(
        "/v1/activate/",
        {"product": "tradeflow", "device": d2, "nonce": secrets.token_hex(32), "ts": int(time.time())},
        content_type="application/json",
        **auth,
    ).status_code == 403

    # Support releases device 1 via API
    client.force_login(support)
    rel_resp = client.post(f"/api/v2/devices/{dev.id}/release/", {"reason": "PC replaced"})
    assert rel_resp.status_code == 200
    assert rel_resp.json()["status"] == DeviceStatus.RELEASED
    assert Activation.objects.get(license=lic, device_fingerprint=d1).status == ActivationStatus.RELEASED

    # Now device 2 can activate cleanly!
    assert client.post(
        "/v1/activate/",
        {"product": "tradeflow", "device": d2, "nonce": secrets.token_hex(32), "ts": int(time.time())},
        content_type="application/json",
        **auth,
    ).status_code == 200
    assert Device.objects.filter(license=lic, status=DeviceStatus.ACTIVE).count() == 1


def test_tradeflow_transfer_file_import_and_approval_and_reinstall_recovery(client, tmp_path, settings):
    settings.ADMIN_MFA_REQUIRED = False
    _setup_signing_key(tmp_path)
    support = User.objects.create_user(
        email="sup2@sparkwings.co.in", full_name="Support 2", role=Role.TECHNICAL_SUPPORT
    )
    customer = Customer.objects.create(company_name_en="Move Co", email="move@test.local")
    lic, key = issue_license(
        customer=customer,
        product=Product.objects.get(slug="tradeflow"),
        edition=Edition.objects.get(slug="lite"),
        max_installations=1,
    )
    old_fp, new_fp = "a" * 64, "b" * 64
    client.post(
        "/v1/activate/",
        {"product": "tradeflow", "device": old_fp, "nonce": secrets.token_hex(32), "ts": int(time.time())},
        content_type="application/json",
        HTTP_AUTHORIZATION=f"Bearer {key}",
    )

    client.force_login(support)
    tf_transfer = {
        "request": "device-transfer",
        "product": "tradeflow",
        "license": str(lic.id),
        "old_device": old_fp,
        "new_device": new_fp,
        "ts": int(time.time()),
    }
    upload = SimpleUploadedFile(
        "tradeflow-transfer.json",
        json.dumps(tf_transfer).encode("utf-8"),
        content_type="application/json",
    )
    imp = client.post("/api/v2/devices/transfers/import-tradeflow/", {"file": upload})
    assert imp.status_code == 201
    transfer_id = imp.json()["id"]
    assert imp.json()["status"] == TransferStatus.PENDING

    app_resp = client.post(f"/api/v2/devices/transfers/{transfer_id}/approve/")
    assert app_resp.status_code == 200
    assert app_resp.json()["status"] == TransferStatus.COMPLETED
    assert Device.objects.get(license=lic, device_fingerprint=old_fp).status == DeviceStatus.TRANSFERRED

    # Reinstall recovery flow
    rec = client.post(
        "/api/v2/devices/reinstall-recovery/",
        {
            "license": str(lic.id),
            "old_fingerprint": old_fp,
            "new_fingerprint": "c" * 64,
            "reason": "OS disk crash",
        },
        content_type="application/json",
    )
    assert rec.status_code == 201
    assert rec.json()["transfer_type"] == TransferType.REINSTALL_RECOVERY
    assert DeviceTransfer.objects.filter(license=lic, status=TransferStatus.COMPLETED).count() == 2
