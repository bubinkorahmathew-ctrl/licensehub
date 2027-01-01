"""Tests for isolated Customer Self-Service Portal (/portal/ & /api/v2/portal/)."""

import json
import secrets
import time

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.accounts.models import Role, User
from apps.customers.models import Customer
from apps.licensing import crypto
from apps.licensing.models import SigningKey
from apps.licensing.services import activate_signing_key, issue_license
from apps.products.models import Edition, Product

pytestmark = pytest.mark.django_db


def _setup_sk(tmp_path):
    priv = Ed25519PrivateKey.generate()
    p = tmp_path / "pk.pem"
    p.write_bytes(
        priv.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
    )
    sk = SigningKey.objects.create(
        kid="sw-ed25519-portal-01",
        public_key_hex=crypto.public_key_hex_from_private(priv),
        private_key_ref=str(p),
    )
    activate_signing_key(sk)
    return sk


def test_portal_strict_customer_isolation_and_self_service(client, tmp_path):
    _setup_sk(tmp_path)
    c1 = Customer.objects.create(company_name_en="Portal One", email="p1@test.local")
    c2 = Customer.objects.create(company_name_en="Portal Two", email="p2@test.local")
    tf = Product.objects.get(slug="tradeflow")
    pro = Edition.objects.get(slug="professional")
    lic1, key1 = issue_license(customer=c1, product=tf, edition=pro)
    lic2, _ = issue_license(customer=c2, product=tf, edition=pro)

    u1 = User.objects.create_user(
        email="u1@p1.test", full_name="U1", role=Role.CUSTOMER, customer_scope_id=c1.id
    )
    staff = User.objects.create_user(email="staff@test.local", full_name="Staff", role=Role.SALES_EXECUTIVE)

    # Signed-out visitors reach a login page that exists
    signed_out = client.get("/portal/", follow=True)
    assert signed_out.status_code == 200
    assert signed_out.redirect_chain[0][0].startswith("/dashboard/login/")

    # Staff without customer role blocked from /portal/
    client.force_login(staff)
    assert client.get("/portal/").status_code == 403
    assert client.get("/api/v2/portal/licenses/").status_code == 403

    # Customer 1 sees ONLY lic1 (never lic2, never plaintext key!)
    client.force_login(u1)
    html = client.get("/portal/")
    assert html.status_code == 200
    assert "Portal One" in html.content.decode("utf-8")
    assert key1 not in html.content.decode("utf-8")

    lics = client.get("/api/v2/portal/licenses/").json()["results"]
    assert [row["id"] for row in lics] == [str(lic1.id)]
    assert client.get(f"/api/v2/portal/licenses/{lic2.id}/").status_code == 404

    # Certificate metadata endpoint safe (no private key / activation key)
    cert = client.get(f"/api/v2/portal/licenses/{lic1.id}/certificate/")
    assert cert.status_code == 200
    assert key1 not in cert.content.decode("utf-8")
    assert "trusted_public_keys" in cert.json()

    # Offline request upload for own license works; for other customer's license -> 404
    req_file = SimpleUploadedFile(
        "req.json",
        json.dumps(
            {
                "product": "tradeflow",
                "device": "f" * 64,
                "nonce": secrets.token_hex(32),
                "ts": int(time.time()),
            }
        ).encode("utf-8"),
        content_type="application/json",
    )
    assert client.post(
        "/api/v2/portal/offline-requests/", {"license": str(lic1.id), "file": req_file}
    ).status_code == 200
    assert client.post(
        "/api/v2/portal/offline-requests/", {"license": str(lic2.id), "file": req_file}
    ).status_code == 404

    # Transfer, renewal, and support ticket creation
    assert client.post(
        "/api/v2/portal/transfers/",
        {"license": str(lic1.id), "new_fingerprint": "9" * 64, "reason": "Upgrading PC"},
    ).status_code == 201
    assert client.post(
        "/api/v2/portal/renewals/", {"license": str(lic1.id), "duration_days": 365}
    ).status_code == 201
    t = client.post(
        "/api/v2/portal/tickets/",
        {"license": str(lic1.id), "category": "technical", "subject": "Need help", "message": "Hello"},
    )
    assert t.status_code == 201
    assert t.json()["ticket_number"].startswith("SWT-")
