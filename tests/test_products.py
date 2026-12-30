"""Tests for pre-seeded product catalog, editions, V1 aliases, and RBAC."""

import pytest

from apps.accounts.models import Role, User
from apps.products.models import DeploymentType, Edition, Feature, Product

pytestmark = pytest.mark.django_db


def test_pre_seeded_products_and_editions():
    slugs = set(Product.objects.values_list("slug", flat=True))
    assert slugs == {"tradeflow", "vanflow", "gymflow", "knockout"}

    prefixes = dict(Product.objects.values_list("slug", "key_prefix"))
    assert prefixes == {
        "tradeflow": "SW-TF-",
        "vanflow": "SW-VF-",
        "gymflow": "SW-GP-",
        "knockout": "SW-KO-",
    }

    editions = dict(Edition.objects.values_list("slug", "v1_edition_alias"))
    assert set(editions.keys()) == {
        "trial",
        "lite",
        "basic",
        "standard",
        "professional",
        "enterprise",
        "custom",
    }
    assert editions["lite"] == "lite"
    assert editions["professional"] == "pro"
    assert editions["enterprise"] == "pro"
    assert editions["standard"] == ""

    # TradeFlow Pro bill_reading feature & mandatory ZATCA compliance flag
    bill_reading = Feature.objects.get(product__slug="tradeflow", code="bill_reading")
    assert "professional" in bill_reading.editions.values_list("slug", flat=True)
    assert "lite" not in bill_reading.editions.values_list("slug", flat=True)

    zatca = Feature.objects.get(product__slug="tradeflow", code="zatca")
    assert zatca.is_mandatory_compliance is True

    # VanFlow compliance flags
    assert Feature.objects.get(product__slug="vanflow", code="zatca_phase2").is_mandatory_compliance is True


def test_product_catalog_api_rbac_and_soft_archive(client, settings):
    settings.ADMIN_MFA_REQUIRED = False
    customer = User.objects.create_user(email="c@test.local", full_name="Cust", role=Role.CUSTOMER)
    admin = User.objects.create_user(email="a@test.local", full_name="Admin", role=Role.LICENSE_ADMIN)

    client.force_login(customer)
    assert client.get("/api/v2/products/").status_code == 200
    assert len(client.get("/api/v2/products/deployment-types/").json()) == len(DeploymentType.choices)
    assert client.post("/api/v2/products/tradeflow/archive/").status_code == 403

    client.force_login(admin)
    # Hard delete disabled on API
    assert client.delete("/api/v2/products/tradeflow/").status_code == 405
    # Archive & restore work
    assert client.post("/api/v2/products/knockout/archive/").status_code == 200
    assert Product.objects.get(slug="knockout").is_archived is True
    assert client.post("/api/v2/products/knockout/restore/").status_code == 200
    assert Product.objects.get(slug="knockout").is_archived is False
