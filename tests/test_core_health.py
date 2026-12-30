"""Tests for health probes, correlation ID middleware, and secret scrubbing."""

import logging
import uuid

import pytest

from apps.core.scrubber import SensitiveDataLogFilter, scrub_data, scrub_text

pytestmark = pytest.mark.django_db


def test_health_liveness_and_correlation_id(client):
    response = client.get("/health/")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "licensehub-v2"}
    assert uuid.UUID(response["X-Correlation-ID"])

    custom_cid = str(uuid.uuid4())
    response2 = client.get("/health/", HTTP_X_CORRELATION_ID=custom_cid)
    assert response2["X-Correlation-ID"] == custom_cid


def test_health_readiness_checks_db_and_cache(client):
    response = client.get("/health/ready/")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "checks": {"database": "ok", "cache": "ok"},
    }


def test_scrub_data_and_text_redacts_secrets():
    pem_block = "-----BEGIN PRIVATE KEY-----\nSECRET_KEY_MATERIAL\n-----END PRIVATE KEY-----"
    raw = {
        "authorization": "Bearer SW-TF-1234567890ABCDEF",
        "activation_key": "SW-VF-ABCD1234EFGH5678",
        "password": "SuperSecretPassword!",
        "nested": {
            "totp_secret": "JBSWY3DPEHPK3PXP",
            "note": f"Caller sent Bearer abc.def.ghi and key SW-GP-ZZZZ11112222 and {pem_block}",
            "safe_field": "tradeflow",
        },
        "items": [{"token": "tok_12345"}, {"edition": "pro"}],
    }
    cleaned = scrub_data(raw)
    assert cleaned["authorization"] == "[REDACTED]"
    assert cleaned["activation_key"] == "[REDACTED]"
    assert cleaned["password"] == "[REDACTED]"
    assert cleaned["nested"]["totp_secret"] == "[REDACTED]"
    assert cleaned["nested"]["safe_field"] == "tradeflow"
    assert cleaned["items"][0]["token"] == "[REDACTED]"
    assert cleaned["items"][1]["edition"] == "pro"
    assert "SECRET_KEY_MATERIAL" not in cleaned["nested"]["note"]
    assert "SW-GP-ZZZZ11112222" not in cleaned["nested"]["note"]
    assert "abc.def.ghi" not in cleaned["nested"]["note"]


def test_log_filter_scrubs_record_messages():
    filt = SensitiveDataLogFilter()
    record = logging.LogRecord(
        name="test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="Auth header Bearer SW-KO-1234567890SECRET failed for %s",
        args=("SW-TF-999988887777",),
        exc_info=None,
    )
    assert filt.filter(record) is True
    formatted = record.getMessage()
    assert "1234567890SECRET" not in formatted
    assert "999988887777" not in formatted
    assert "[REDACTED]" in scrub_text("Authorization: Bearer topsecretvalue")
