"""Phase 10 tests: zero secrets in repo, legacy V1 migration, keygen command, and V1 contract check."""

import hashlib
import io
import json
import secrets
import subprocess
import time
import uuid

import pytest
from django.core.management import call_command

from apps.accounts.models import AuditLog
from apps.activations.models import Activation
from apps.customers.models import Customer
from apps.licensing.models import License, SigningKey
from apps.licensing.services import lookup_license_by_key

pytestmark = pytest.mark.django_db


def test_no_private_keys_or_env_files_tracked_in_git():
    listed = subprocess.run(
        ["git", "ls-files"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.splitlines()

    forbidden_suffixes = (".env", ".pem", ".key", ".lic", ".vflic")
    for rel_path in listed:
        assert not rel_path.endswith(forbidden_suffixes) or rel_path == ".env.example", rel_path

    # Check source files for accidental embedded PEM private key blocks
    import re

    pem_re = re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----\r?\n[A-Za-z0-9+/=]{20,}")
    for rel_path in listed:
        if rel_path.startswith(("apps/", "config/", "deploy/", "templates/")):
            with open(rel_path, encoding="utf-8", errors="ignore") as fh:
                assert not pem_re.search(fh.read()), f"Private key block found in {rel_path}"


def test_generate_signing_key_never_prints_private_key(tmp_path):
    key_file = tmp_path / "prod_ed25519.pem"
    out = io.StringIO()
    call_command(
        "generate_signing_key",
        kid="sw-ed25519-prod-01",
        output=str(key_file),
        activate=True,
        stdout=out,
    )
    assert key_file.is_file()
    output_text = out.getvalue()
    assert "PRIVATE KEY" not in output_text
    meta = json.loads(output_text)
    assert meta["kid"] == "sw-ed25519-prod-01"
    assert meta["is_active"] is True
    assert len(bytes.fromhex(meta["public_key_hex"])) == 32
    assert SigningKey.objects.filter(kid="sw-ed25519-prod-01", is_active=True).exists()


def test_import_legacy_v1_dry_run_idempotency_and_zero_plaintext_leak(tmp_path, client):
    key_file = tmp_path / "mig_ed25519.pem"
    call_command("generate_signing_key", kid="sw-ed25519-mig-01", output=str(key_file), activate=True)

    legacy_uuid = str(uuid.uuid4())
    legacy_key = "SW-OLDV1-9876-5432-ABCD"
    device_fp = "7" * 64
    jsonl_path = tmp_path / "v1_export.jsonl"
    jsonl_path.write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "kind": "customer",
                        "legacy_id": "cust-77",
                        "company_name_en": "Migrated Trading LLC",
                        "company_name_ar": "شركة التجارة المهاجرة",
                        "email": "migrated@example.com",
                        "country": "SA",
                    }
                ),
                json.dumps(
                    {
                        "kind": "license",
                        "legacy_id": "lic-77",
                        "license_uuid": legacy_uuid,
                        "customer_legacy_id": "cust-77",
                        "product": "tradeflow",
                        "edition": "pro",
                        "type": "annual",
                        "activation_key": legacy_key,
                        "max_installations": 2,
                        "limits": {"users": 8, "pos": 3, "branches": 2, "warehouses": 4},
                        "features": ["sales", "purchase", "inventory", "pos", "reports", "bill_reading"],
                    }
                ),
                json.dumps(
                    {
                        "kind": "activation",
                        "license_uuid": legacy_uuid,
                        "device": device_fp,
                    }
                ),
            ]
        ),
        encoding="utf-8",
    )

    # Dry run rolls back everything
    dry_out = io.StringIO()
    call_command("import_legacy_v1", input=str(jsonl_path), dry_run=True, stdout=dry_out)
    assert json.loads(dry_out.getvalue())["dry_run"] is True
    assert not Customer.objects.filter(legacy_id="cust-77").exists()
    assert not License.objects.filter(pk=legacy_uuid).exists()

    # Live run migrates cleanly without ever printing plaintext SW- key
    live_out = io.StringIO()
    call_command("import_legacy_v1", input=str(jsonl_path), stdout=live_out)
    assert legacy_key not in live_out.getvalue()
    assert json.loads(live_out.getvalue())["licenses"] == 1

    # Re-running is completely idempotent
    second_out = io.StringIO()
    call_command("import_legacy_v1", input=str(jsonl_path), stdout=second_out)
    assert json.loads(second_out.getvalue())["licenses"] == 0
    assert json.loads(second_out.getvalue())["skipped"] == 3

    # Migrated legacy SW- key verifies seamlessly on POST /v1/verify/!
    lic = License.objects.get(pk=legacy_uuid)
    assert lic.is_legacy_key is True
    assert lookup_license_by_key(legacy_key) == lic
    assert Activation.objects.filter(license=lic, device_fingerprint=device_fp).exists()
    assert not AuditLog.objects.filter(changes__icontains=legacy_key).exists()

    resp = client.post(
        "/v1/verify/",
        {
            "product": "tradeflow",
            "device": device_fp,
            "nonce": secrets.token_hex(32),
            "ts": int(time.time()),
        },
        content_type="application/json",
        HTTP_AUTHORIZATION=f"Bearer {legacy_key}",
    )
    assert resp.status_code == 200
    raw = bytes.fromhex(resp.json()["payload"])
    assert len(raw) <= 32_768
    decoded = json.loads(raw)
    assert decoded["license"] == legacy_uuid
    assert decoded["edition"] in {"", "lite", "pro"}
    assert decoded["type"] in {"", "trial", "monthly", "annual", "perpetual"}
    assert "expires" in decoded
    assert {"users", "pos", "branches"} <= set(decoded["limits"].keys())


def test_import_legacy_v1_key_digest_keeps_original_key_working(tmp_path):
    """V1 stored only SHA-256(key), and its keys are case-sensitive."""
    legacy_key = "SW-" + secrets.token_urlsafe(32) + "aB"
    digest = hashlib.sha256(legacy_key.encode()).hexdigest()
    path = tmp_path / "v1.jsonl"
    path.write_text(
        "\n".join(
            json.dumps(record)
            for record in (
                {"kind": "customer", "legacy_id": "c-1", "company_name_en": "Old", "email": "a@b.co"},
                {
                    "kind": "license",
                    "legacy_id": "l-1",
                    "license_uuid": str(uuid.uuid4()),
                    "customer_legacy_id": "c-1",
                    "product": "tradeflow",
                    "type": "trial",
                    "key_sha256": digest,
                },
            )
        ),
        encoding="utf-8",
    )
    call_command("import_legacy_v1", input=str(path), stdout=io.StringIO())

    lic = License.objects.get(legacy_id="l-1")
    assert lookup_license_by_key(legacy_key) == lic
    assert lookup_license_by_key(legacy_key.swapcase()) is None
    assert lookup_license_by_key(digest) is None
