"""RFC 6238 TOTP & HKDF+Fernet secret encryption helpers (stdlib + cryptography)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import io
import secrets
import struct
import time
import unicodedata
from urllib.parse import quote

import qrcode
import qrcode.image.svg
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from django.conf import settings

TOTP_PERIOD = 30
TOTP_DIGITS = 6
TOTP_WINDOW = 1
RECOVERY_CODE_COUNT = 8


def _get_fernet() -> Fernet:
    raw_key = (getattr(settings, "MFA_ENCRYPTION_KEY", "") or settings.SECRET_KEY).encode("utf-8")
    hkdf = HKDF(
        algorithm=SHA256(),
        length=32,
        salt=b"sparkwings-licensehub-v2-mfa",
        info=b"totp-secret-encryption",
    )
    derived = hkdf.derive(raw_key)
    return Fernet(base64.urlsafe_b64encode(derived))


def generate_totp_secret() -> str:
    """Generate a 160-bit Base32 TOTP secret (no padding)."""
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def encrypt_secret(secret: str) -> str:
    return _get_fernet().encrypt(secret.encode("utf-8")).decode("ascii")


def decrypt_secret(encrypted: str) -> str:
    try:
        return _get_fernet().decrypt(encrypted.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError) as exc:
        raise ValueError("Unable to decrypt stored MFA secret.") from exc


def _normalize_base32(secret: str) -> bytes:
    cleaned = secret.strip().upper().replace(" ", "")
    padding = "=" * (-len(cleaned) % 8)
    return base64.b32decode(cleaned + padding, casefold=True)


def totp_code_for_step(secret: str, step: int, digits: int = TOTP_DIGITS) -> str:
    key = _normalize_base32(secret)
    counter = struct.pack(">Q", step)
    digest = hmac.new(key, counter, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code_int = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(code_int % (10**digits)).zfill(digits)


def verify_totp_code(
    secret: str,
    code: str,
    *,
    last_verified_step: int | None = None,
    now_ts: float | None = None,
    window: int = TOTP_WINDOW,
) -> int | None:
    """Returns matched time-step integer if valid & not replayed, else None."""
    normalized = str(code or "").strip().replace(" ", "")
    if len(normalized) != TOTP_DIGITS or not normalized.isdigit():
        return None
    # Arabic keyboards may type Arabic-Indic digits.
    normalized = "".join(str(unicodedata.digit(char)) for char in normalized)
    current_step = int((now_ts if now_ts is not None else time.time()) // TOTP_PERIOD)
    for offset in range(-window, window + 1):
        step = current_step + offset
        if last_verified_step is not None and step <= last_verified_step:
            continue
        expected = totp_code_for_step(secret, step)
        if hmac.compare_digest(expected, normalized):
            return step
    return None


def provisioning_uri(secret: str, account_email: str, issuer: str | None = None) -> str:
    issuer_name = issuer or getattr(settings, "MFA_ISSUER_NAME", "Sparkwings License Hub")
    label = f"{quote(issuer_name)}:{quote(account_email)}"
    return (
        f"otpauth://totp/{label}"
        f"?secret={secret}&issuer={quote(issuer_name)}"
        f"&algorithm=SHA1&digits={TOTP_DIGITS}&period={TOTP_PERIOD}"
    )


def render_qr_svg(uri: str) -> str:
    factory = qrcode.image.svg.SvgPathImage
    img = qrcode.make(uri, image_factory=factory, box_size=8, border=2)
    buf = io.BytesIO()
    img.save(buf)
    return buf.getvalue().decode("utf-8")


def generate_recovery_codes(count: int = RECOVERY_CODE_COUNT) -> list[str]:
    """Generate human-friendly single-use recovery codes."""
    codes = []
    for _ in range(count):
        raw = secrets.token_hex(4).upper()
        codes.append(f"{raw[:4]}-{raw[4:]}")
    return codes


def hash_recovery_code(code: str) -> str:
    salt = secrets.token_hex(16)
    normalized = code.strip().upper().replace("-", "").replace(" ", "")
    digest = hashlib.pbkdf2_hmac("sha256", normalized.encode("utf-8"), salt.encode("ascii"), 100_000)
    return f"{salt}${digest.hex()}"


def verify_recovery_code(code: str, stored_hash: str) -> bool:
    if "$" not in stored_hash:
        return False
    salt, expected_hex = stored_hash.split("$", 1)
    normalized = code.strip().upper().replace("-", "").replace(" ", "")
    digest = hashlib.pbkdf2_hmac("sha256", normalized.encode("utf-8"), salt.encode("ascii"), 100_000)
    return hmac.compare_digest(digest.hex(), expected_hex)
