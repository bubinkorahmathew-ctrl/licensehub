"""Management command to generate an Ed25519 key pair safely outside the DB and repo."""

import contextlib
import json
import os
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from django.core.management.base import BaseCommand, CommandError

from apps.licensing import crypto
from apps.licensing.models import SigningKey
from apps.licensing.services import activate_signing_key


class Command(BaseCommand):
    help = "Generates an Ed25519 key pair to disk (never prints private key) and registers public key."

    def add_arguments(self, parser):
        parser.add_argument("--kid", required=True, help="Key ID (must not start with 'dev-mock-').")
        parser.add_argument("--output", required=True, help="Absolute path for private PEM file.")
        parser.add_argument("--activate", action="store_true", help="Set as active signing key.")

    def handle(self, *args, **options):
        kid = options["kid"].strip()
        output_path = Path(options["output"])
        if kid.lower().startswith("dev-mock-"):
            raise CommandError("Key ID prefix 'dev-mock-' is reserved and forbidden.")
        if output_path.exists():
            raise CommandError(f"Refusing to overwrite existing key file: {output_path}")

        output_path.parent.mkdir(parents=True, exist_ok=True)
        priv = Ed25519PrivateKey.generate()
        pem_bytes = priv.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
        output_path.write_bytes(pem_bytes)
        with contextlib.suppress(OSError):
            os.chmod(output_path, 0o600)

        pub_hex = crypto.public_key_hex_from_private(priv)
        pub_b64 = crypto.public_key_base64_from_hex(pub_hex)
        sk = SigningKey.objects.create(
            kid=kid,
            public_key_hex=pub_hex,
            private_key_ref=str(output_path),
        )
        if options["activate"]:
            activate_signing_key(sk)

        # Output PUBLIC key metadata ONLY
        self.stdout.write(
            json.dumps(
                {
                    "kid": sk.kid,
                    "is_active": sk.is_active,
                    "public_key_hex": pub_hex,
                    "public_key_base64": pub_b64,
                    "private_key_ref": str(output_path),
                },
                indent=2,
            )
        )
