"""Cryptographic primitives: CSPRNG keys, salted HMAC-SHA256 digests, and Ed25519 signing."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from django.conf import settings

# key_salt marker for licenses migrated from V1, which kept only SHA-256(key), never the key itself.
LEGACY_SHA256_SALT = "v1-sha256"

KEY_ENTROPY_BYTES = 25  # 200 bits (>=192 bits required); encodes cleanly to 40 Base32 chars


def _hmac_pepper() -> bytes:
    pepper = getattr(settings, "LICENSE_KEY_HMAC_SECRET", "") or ""
    if not pepper:
        raise ValueError("LICENSE_KEY_HMAC_SECRET is not configured.")
    return pepper.encode("utf-8")


def normalize_activation_key(raw_key: str) -> str:
    """Canonical normalization preserving legacy SW- and new SW-XX- key formats."""
    return raw_key.strip().upper()


def generate_activation_key(prefix: str) -> str:
    """Generates a cryptographically secure activation key (>=200 bits entropy)."""
    normalized_prefix = prefix.strip().upper()
    if not normalized_prefix.endswith("-"):
        normalized_prefix += "-"
    raw = secrets.token_bytes(KEY_ENTROPY_BYTES)
    encoded = base64.b32encode(raw).decode("ascii").rstrip("=")
    groups = [encoded[i : i + 5] for i in range(0, len(encoded), 5)]
    return f"{normalized_prefix}{'-'.join(groups)}"


def compute_key_lookup_hash(raw_key: str) -> str:
    """Deterministic HMAC-SHA256 hash using server pepper for indexed DB lookup."""
    normalized = normalize_activation_key(raw_key)
    return hmac.new(_hmac_pepper(), normalized.encode("utf-8"), hashlib.sha256).hexdigest()


def compute_key_salted_digest(raw_key: str, salt: str) -> str:
    """Salted HMAC-SHA256 digest stored at rest and verified in constant time."""
    normalized = normalize_activation_key(raw_key)
    derived_key = hmac.new(_hmac_pepper(), salt.encode("utf-8"), hashlib.sha256).digest()
    return hmac.new(derived_key, normalized.encode("utf-8"), hashlib.sha256).hexdigest()


def generate_key_hashes(raw_key: str) -> tuple[str, str, str, str]:
    """Returns (key_hint, lookup_hash, salt, salted_digest) for storage at rest."""
    normalized = normalize_activation_key(raw_key)
    clean_alnum = normalized.replace("-", "")
    hint = clean_alnum[-4:] if len(clean_alnum) >= 4 else normalized[-4:]
    salt = secrets.token_hex(16)
    lookup_hash = compute_key_lookup_hash(normalized)
    salted_digest = compute_key_salted_digest(normalized, salt)
    return hint, lookup_hash, salt, salted_digest


def compute_legacy_v1_digest(raw_key: str) -> str:
    """V1's stored digest. V1 keys are case-sensitive, so they must not be upper-cased."""
    return hashlib.sha256(raw_key.strip().encode("utf-8")).hexdigest()


def verify_key_digest(raw_key: str, salt: str, expected_digest: str) -> bool:
    """Constant-time verification against stored salted HMAC-SHA256 digest."""
    actual = compute_key_salted_digest(raw_key, salt)
    return hmac.compare_digest(actual, expected_digest)


def b64url_no_pad(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def load_ed25519_private_key(ref: str) -> Ed25519PrivateKey:
    """Loads an Ed25519 private key from a file path or `env:VAR_NAME` reference.

    Private keys are never persisted in the database or source tree.
    """
    if not ref:
        raise ValueError("SigningKey private_key_ref is empty.")
    if ref.startswith("env:"):
        env_name = ref.removeprefix("env:").strip()
        pem_text = os.environ.get(env_name, "")
        if not pem_text:
            raise ValueError(f"Environment variable '{env_name}' is not set.")
        pem_bytes = pem_text.replace("\\n", "\n").encode("utf-8")
    else:
        path = Path(ref)
        if not path.is_file():
            raise FileNotFoundError(f"Signing key file not found: {path}")
        pem_bytes = path.read_bytes()

    key = serialization.load_pem_private_key(pem_bytes, password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("Configured signing key is not an Ed25519 private key.")
    return key


def public_key_hex_from_private(private_key: Ed25519PrivateKey) -> str:
    return private_key.public_key().public_bytes_raw().hex()


def public_key_base64_from_hex(public_key_hex: str) -> str:
    raw = bytes.fromhex(public_key_hex)
    if len(raw) != 32:
        raise ValueError("Ed25519 raw public key must be exactly 32 bytes (64 hex chars).")
    return base64.b64encode(raw).decode("ascii")


def verify_ed25519_signature(public_key_hex: str, message: bytes, signature: bytes) -> bool:
    pub = Ed25519PublicKey.from_public_bytes(bytes.fromhex(public_key_hex))
    try:
        pub.verify(signature, message)
        return True
    except Exception:  # noqa: BLE001
        return False


def sign_v1_envelope(payload: dict, private_key: Ed25519PrivateKey, *, kid: str | None = None) -> dict:
    """Signs compact UTF-8 JSON bytes and returns TradeFlow V1 hex envelope."""
    raw = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    sig = private_key.sign(raw)
    envelope = {
        "payload": raw.hex(),
        "signature": sig.hex(),
    }
    if kid:
        envelope["kid"] = kid
    return envelope


def sign_vanflow_envelope(payload: dict, private_key: Ed25519PrivateKey, *, kid: str) -> dict:
    """Signs compact UTF-8 JSON bytes and returns VanFlow `vanflow-license/1` base64url envelope."""
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    sig = private_key.sign(raw)
    return {
        "format": "vanflow-license/1",
        "key_id": kid,
        "payload": b64url_no_pad(raw),
        "signature": b64url_no_pad(sig),
    }
