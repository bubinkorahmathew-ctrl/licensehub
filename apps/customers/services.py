"""CSV import/export services with formula-injection protection and dry-run validation."""

from __future__ import annotations

import csv
import io
from typing import Iterable

from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction

from apps.accounts.services import record_audit_event

from .models import Customer, Reseller

CSV_COLUMNS = [
    "customer_code",
    "company_name_en",
    "company_name_ar",
    "contact_name",
    "email",
    "phone",
    "whatsapp",
    "vat_number",
    "cr_number",
    "city",
    "country",
    "reseller_code",
    "legacy_id",
    "notes",
    "is_archived",
]

IMPORT_COLUMNS = [c for c in CSV_COLUMNS if c not in ("customer_code", "is_archived")]

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def sanitize_csv_cell(value) -> str:
    """Neutralizes spreadsheet formula injection (CWE-1236)."""
    text = "" if value is None else str(value)
    if text.startswith(_FORMULA_PREFIXES):
        return "'" + text
    return text


def export_customers_csv(queryset: Iterable[Customer]) -> str:
    """Exports scoped customers to UTF-8-with-BOM CSV (safe for Excel EN/AR)."""
    buffer = io.StringIO()
    buffer.write("\ufeff")  # UTF-8 BOM for Arabic Excel rendering
    writer = csv.writer(buffer)
    writer.writerow(CSV_COLUMNS)
    for c in queryset:
        writer.writerow(
            [
                sanitize_csv_cell(c.customer_code),
                sanitize_csv_cell(c.company_name_en),
                sanitize_csv_cell(c.company_name_ar),
                sanitize_csv_cell(c.contact_name),
                sanitize_csv_cell(c.email),
                sanitize_csv_cell(c.phone),
                sanitize_csv_cell(c.whatsapp),
                sanitize_csv_cell(c.vat_number),
                sanitize_csv_cell(c.cr_number),
                sanitize_csv_cell(c.city),
                sanitize_csv_cell(c.country),
                sanitize_csv_cell(c.reseller.code if c.reseller_id else ""),
                sanitize_csv_cell(c.legacy_id or ""),
                sanitize_csv_cell(c.notes),
                "true" if c.is_archived else "false",
            ]
        )
    return buffer.getvalue()


def import_customers_csv(
    csv_text: str,
    *,
    actor=None,
    dry_run: bool = False,
    on_duplicate: str = "skip",
    default_reseller: Reseller | None = None,
) -> dict:
    """Imports customers from CSV with per-row validation, dry-run, and duplicate handling.

    `on_duplicate`: "skip" (default) or "update".
    """
    if on_duplicate not in ("skip", "update"):
        raise ValueError("on_duplicate must be 'skip' or 'update'.")

    cleaned_text = csv_text.lstrip("\ufeff")
    reader = csv.DictReader(io.StringIO(cleaned_text))
    if not reader.fieldnames:
        raise ValueError("CSV file is empty or missing a header row.")

    headers = {h.strip() for h in reader.fieldnames if h}
    required = {"company_name_en", "email"}
    missing = required - headers
    if missing:
        raise ValueError(f"CSV missing required columns: {sorted(missing)}")

    created_count = 0
    updated_count = 0
    skipped_count = 0
    errors: list[dict] = []
    reseller_cache: dict[str, Reseller | None] = {}

    def resolve_reseller(code: str) -> Reseller | None:
        if not code:
            return default_reseller
        if code not in reseller_cache:
            reseller_cache[code] = Reseller.objects.filter(code=code, is_archived=False).first()
        return reseller_cache[code]

    with transaction.atomic():
        for row_num, raw_row in enumerate(reader, start=2):
            row = {(k or "").strip(): (v or "").strip() for k, v in raw_row.items()}
            email = row.get("email", "").lower()
            company_name_en = row.get("company_name_en", "")
            row_errors = []

            if not company_name_en:
                row_errors.append("company_name_en is required.")
            if not email:
                row_errors.append("email is required.")
            else:
                try:
                    validate_email(email)
                except ValidationError:
                    row_errors.append(f"Invalid email address: {email}")

            country = (row.get("country") or "SA").upper()
            if len(country) != 2:
                row_errors.append(f"country must be a 2-letter ISO code, got: {country}")

            reseller_code = row.get("reseller_code", "")
            reseller = default_reseller
            if reseller_code:
                reseller = resolve_reseller(reseller_code)
                if reseller is None:
                    row_errors.append(f"Unknown or archived reseller_code: {reseller_code}")

            if row_errors:
                errors.append({"row": row_num, "email": email, "errors": row_errors})
                continue

            legacy_id = row.get("legacy_id") or None
            existing = Customer.objects.filter(email=email).first()
            if not existing and legacy_id:
                existing = Customer.objects.filter(legacy_id=legacy_id).first()

            fields = {
                "company_name_en": company_name_en[:200],
                "company_name_ar": row.get("company_name_ar", "")[:200],
                "contact_name": row.get("contact_name", "")[:150],
                "email": email,
                "phone": row.get("phone", "")[:32],
                "whatsapp": row.get("whatsapp", "")[:32],
                "vat_number": row.get("vat_number", "")[:40],
                "cr_number": row.get("cr_number", "")[:40],
                "city": row.get("city", "")[:100],
                "country": country,
                "reseller": reseller,
                "notes": row.get("notes", ""),
                "legacy_id": legacy_id,
            }

            if existing:
                if on_duplicate == "skip":
                    skipped_count += 1
                    continue
                for attr, val in fields.items():
                    if attr == "legacy_id" and val is None:
                        continue
                    setattr(existing, attr, val)
                existing.save()
                updated_count += 1
            else:
                Customer.objects.create(**fields)
                created_count += 1

        if dry_run:
            transaction.set_rollback(True)

    summary = {
        "dry_run": dry_run,
        "created": created_count,
        "updated": updated_count,
        "skipped": skipped_count,
        "errors": errors,
    }
    if not dry_run:
        record_audit_event(
            action="customers.csv_imported",
            actor=actor,
            resource_type="Customer",
            metadata={
                "created": created_count,
                "updated": updated_count,
                "skipped": skipped_count,
                "error_count": len(errors),
                "on_duplicate": on_duplicate,
            },
        )
    return summary
