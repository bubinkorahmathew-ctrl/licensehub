"""Tests for customers, resellers, auto-IDs, soft-archive, tenant isolation, and CSV I/O."""

import io

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.accounts.models import Role, User
from apps.customers.models import Customer, HardDeleteDisabledError, Reseller
from apps.customers.services import export_customers_csv, import_customers_csv, sanitize_csv_cell

pytestmark = pytest.mark.django_db


def test_auto_codes_and_hard_delete_blocked():
    r1 = Reseller.objects.create(company_name_en="Alpha Partners", email="alpha@reseller.test")
    assert r1.code == "SWR-00001"

    c1 = Customer.objects.create(
        company_name_en="Oasis Trading",
        company_name_ar="الواحة للتجارة",
        email="oasis@customer.test",
        vat_number="300000000000003",
        reseller=r1,
    )
    c2 = Customer.objects.create(
        company_name_en="Desert Mart",
        email="desert@customer.test",
    )
    assert c1.customer_code == "SWC-000001"
    assert c2.customer_code == "SWC-000002"

    # Hard deletes blocked everywhere
    with pytest.raises(HardDeleteDisabledError):
        c1.delete()
    with pytest.raises(HardDeleteDisabledError):
        Customer.objects.all().delete()
    with pytest.raises(HardDeleteDisabledError):
        r1.delete()

    # Soft archive works
    c1.archive()
    c1.refresh_from_db()
    assert c1.is_archived is True
    assert c1.archived_at is not None


def test_customer_tenant_isolation_and_api(client, settings):
    settings.ADMIN_MFA_REQUIRED = False
    r1 = Reseller.objects.create(company_name_en="R1", email="r1@test.local")
    r2 = Reseller.objects.create(company_name_en="R2", email="r2@test.local")
    c1 = Customer.objects.create(company_name_en="C1", email="c1@test.local", reseller=r1)
    Customer.objects.create(company_name_en="C2", email="c2@test.local", reseller=r2)

    reseller_user = User.objects.create_user(
        email="ru@test.local", full_name="RU", role=Role.RESELLER, reseller_scope_id=r1.id
    )
    customer_user = User.objects.create_user(
        email="cu@test.local", full_name="CU", role=Role.CUSTOMER, customer_scope_id=c1.id
    )
    admin_user = User.objects.create_user(
        email="adm@test.local", full_name="Admin", role=Role.LICENSE_ADMIN
    )

    # Reseller sees only its own customer
    client.force_login(reseller_user)
    resp = client.get("/api/v2/customers/")
    assert resp.status_code == 200
    assert [row["email"] for row in resp.json()["results"]] == ["c1@test.local"]

    # Customer cannot access admin customer directory API
    client.force_login(customer_user)
    assert client.get("/api/v2/customers/").status_code == 403

    # Admin hard DELETE refused with 405; archive succeeds
    client.force_login(admin_user)
    assert client.delete(f"/api/v2/customers/{c1.id}/").status_code == 405
    assert client.post(f"/api/v2/customers/{c1.id}/archive/").status_code == 200
    assert Customer.objects.get(pk=c1.id).is_archived is True


def test_csv_export_sanitizes_formulas_and_import_dry_run_and_update():
    reseller = Reseller.objects.create(company_name_en="Gulf Partner", email="gp@test.local")
    Customer.objects.create(
        company_name_en="=CMD|' /C calc'!A0",
        company_name_ar="شركة الخليج",
        email="formula@test.local",
        reseller=reseller,
    )
    csv_out = export_customers_csv(Customer.objects.all())
    assert csv_out.startswith("\ufeff")
    assert "'=CMD" in csv_out
    assert sanitize_csv_cell("+1234").startswith("'")

    # Import dry-run rolls back changes
    import_payload = (
        "company_name_en,company_name_ar,email,country,reseller_code,legacy_id\n"
        f"New Co,شركة جديدة,newco@test.local,SA,{reseller.code},leg-100\n"
        "Bad Row,,not-an-email,ZZZ,,\n"
    )
    dry = import_customers_csv(import_payload, dry_run=True)
    assert dry["dry_run"] is True
    assert dry["created"] == 1
    assert len(dry["errors"]) == 1
    assert not Customer.objects.filter(email="newco@test.local").exists()

    # Real import persists valid row and skips invalid row
    live = import_customers_csv(import_payload, dry_run=False)
    assert live["created"] == 1
    assert Customer.objects.filter(email="newco@test.local", legacy_id="leg-100").exists()

    # Re-import with update modifies existing record
    update_payload = "company_name_en,email,country\nNew Co Updated,newco@test.local,AE\n"
    upd = import_customers_csv(update_payload, on_duplicate="update")
    assert upd["updated"] == 1
    assert Customer.objects.get(email="newco@test.local").country == "AE"


def test_csv_import_export_api(client, settings):
    settings.ADMIN_MFA_REQUIRED = False
    sales = User.objects.create_user(email="sales@test.local", full_name="Sales", role=Role.SALES_EXECUTIVE)
    client.force_login(sales)

    upload = SimpleUploadedFile(
        "customers.csv",
        io.BytesIO(b"company_name_en,email,country\nAPI Co,apico@test.local,SA\n").read(),
        content_type="text/csv",
    )
    resp = client.post("/api/v2/customers/import-csv/", {"file": upload})
    assert resp.status_code == 200
    assert resp.json()["created"] == 1

    exp = client.get("/api/v2/customers/export-csv/")
    assert exp.status_code == 200
    assert "text/csv" in exp["Content-Type"]
    assert "apico@test.local" in exp.content.decode("utf-8")
