"""Management command for idempotent, zero-plaintext migration from legacy V1 JSONL exports."""

import json
import re
import uuid
from datetime import datetime
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.activations.models import Activation, ActivationSource, ActivationStatus
from apps.customers.models import Customer
from apps.licensing import crypto
from apps.licensing.models import License, LicenseStatus
from apps.licensing.services import build_entitlements_snapshot
from apps.products.models import Edition, Product


def _parse_dt(val):
    if not val:
        return None
    if isinstance(val, (int, float)):
        return datetime.fromtimestamp(val, tz=timezone.utc)
    return datetime.fromisoformat(str(val).replace("Z", "+00:00"))


class Command(BaseCommand):
    help = "Idempotently imports legacy V1 customers, licenses (SW- keys hashed in-memory), and activations."

    def add_arguments(self, parser):
        parser.add_argument("--input", required=True, help="Path to read-only JSONL export file.")
        parser.add_argument("--dry-run", action="store_true", help="Validate and roll back all DB changes.")

    def handle(self, *args, **options):
        input_path = Path(options["input"])
        dry_run = options["dry_run"]
        if not input_path.is_file():
            raise CommandError(f"Export file not found: {input_path}")

        counts = {"customers": 0, "licenses": 0, "activations": 0, "skipped": 0}
        with transaction.atomic():
            for line_no, raw_line in enumerate(input_path.read_text(encoding="utf-8").splitlines(), start=1):
                line = raw_line.strip()
                if not line:
                    continue
                try:
                    record = json.loads(line)
                except ValueError as exc:
                    raise CommandError(f"Invalid JSON on line {line_no}: {exc}") from exc

                kind = record.get("kind")
                if kind == "customer":
                    legacy_id = str(record["legacy_id"])
                    email = str(record["email"]).strip().lower()
                    _cust, created = Customer.objects.update_or_create(
                        legacy_id=legacy_id,
                        defaults={
                            "company_name_en": record["company_name_en"],
                            "company_name_ar": record.get("company_name_ar", ""),
                            "contact_name": record.get("contact_name", ""),
                            "email": email,
                            "phone": record.get("phone", ""),
                            "whatsapp": record.get("whatsapp", ""),
                            "vat_number": record.get("vat_number", ""),
                            "cr_number": record.get("cr_number", ""),
                            "country": (record.get("country") or "SA").upper()[:2],
                        },
                    )
                    counts["customers" if created else "skipped"] += 1

                elif kind == "license":
                    legacy_id = str(record["legacy_id"])
                    lic_uuid = uuid.UUID(str(record["license_uuid"]))
                    if License.objects.filter(pk=lic_uuid).exists() or License.objects.filter(
                        legacy_id=legacy_id
                    ).exists():
                        counts["skipped"] += 1
                        continue

                    customer = Customer.objects.get(legacy_id=str(record["customer_legacy_id"]))
                    product = Product.objects.get(slug=str(record["product"]).lower())
                    ed_slug = str(record.get("edition") or "professional").lower()
                    if ed_slug == "pro":
                        ed_slug = "professional"
                    edition = Edition.objects.get(slug=ed_slug)

                    if "key_sha256" in record:
                        # V1 never stored the key, only SHA-256(key): keep that digest as it is.
                        lookup_hash = salted_digest = str(record["key_sha256"])
                        if not re.fullmatch(r"[0-9a-f]{64}", lookup_hash):
                            raise CommandError(f"Invalid key_sha256 on line {line_no}.")
                        hint, salt = "V1", crypto.LEGACY_SHA256_SALT
                    else:
                        # Hash plaintext legacy key immediately in memory — NEVER write/print plaintext!
                        raw_key = str(record["activation_key"])
                        hint, lookup_hash, salt, salted_digest = crypto.generate_key_hashes(raw_key)
                        del raw_key

                    snapshot = build_entitlements_snapshot(
                        product=product,
                        edition=edition,
                        limits_override=record.get("limits"),
                        features_override=record.get("features"),
                        duration_type=str(record.get("type") or "annual"),
                    )
                    License.objects.create(
                        id=lic_uuid,
                        customer=customer,
                        product=product,
                        edition=edition,
                        key_prefix="SW-",
                        key_hint=hint,
                        key_lookup_hash=lookup_hash,
                        key_salt=salt,
                        key_digest=salted_digest,
                        is_legacy_key=True,
                        entitlements_snapshot=snapshot,
                        status=record.get("status") or LicenseStatus.ACTIVE,
                        issued_at=_parse_dt(record.get("issued_at")) or timezone.now(),
                        valid_from=_parse_dt(record.get("valid_from")) or timezone.now(),
                        expires_at=_parse_dt(record.get("expires_at")),
                        max_installations=int(record.get("max_installations", 1)),
                        offline_lease_days=int(record.get("offline_lease_days", 7)),
                        legacy_id=legacy_id,
                    )
                    counts["licenses"] += 1

                elif kind == "activation":
                    lic = License.objects.get(pk=uuid.UUID(str(record["license_uuid"])))
                    fp = str(record["device"]).strip()
                    inst_id = str(record.get("installation_id", "")).strip()
                    _act, created = Activation.objects.update_or_create(
                        license=lic,
                        device_fingerprint=fp,
                        installation_id=inst_id,
                        defaults={
                            "product": lic.product,
                            "status": record.get("status") or ActivationStatus.ACTIVE,
                            "source": ActivationSource.ONLINE_V1,
                            "activated_at": _parse_dt(record.get("activated_at")) or timezone.now(),
                            "last_verified_at": _parse_dt(record.get("last_verified_at")) or timezone.now(),
                        },
                    )
                    counts["activations" if created else "skipped"] += 1

                else:
                    raise CommandError(f"Unknown record kind '{kind}' on line {line_no}.")

            if dry_run:
                transaction.set_rollback(True)

        self.stdout.write(json.dumps({"dry_run": dry_run, **counts}))
