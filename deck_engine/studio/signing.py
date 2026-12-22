"""Ed25519 signing through `cryptography`, with nothing else imported (the KB pack server checks run on a bare
Python with only this package)."""
from __future__ import annotations


class Ed25519:
    name = "ed25519"

    def __init__(self):
        from cryptography.hazmat.primitives.asymmetric import ed25519  # noqa: F401  (raises when not installed)

    def new_key(self) -> bytes:
        from cryptography.hazmat.primitives import serialization as ser
        from cryptography.hazmat.primitives.asymmetric import ed25519
        return ed25519.Ed25519PrivateKey.generate().private_bytes(ser.Encoding.Raw, ser.PrivateFormat.Raw, ser.NoEncryption())

    def public(self, priv: bytes) -> str:
        from cryptography.hazmat.primitives import serialization as ser
        from cryptography.hazmat.primitives.asymmetric import ed25519
        return ed25519.Ed25519PrivateKey.from_private_bytes(priv).public_key().public_bytes(ser.Encoding.Raw, ser.PublicFormat.Raw).hex()

    def sign(self, priv: bytes, data: bytes) -> str:
        from cryptography.hazmat.primitives.asymmetric import ed25519
        return ed25519.Ed25519PrivateKey.from_private_bytes(priv).sign(data).hex()

    def verify(self, pub: str, data: bytes, sig: str) -> bool:
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives.asymmetric import ed25519
        try:
            ed25519.Ed25519PublicKey.from_public_bytes(bytes.fromhex(pub)).verify(bytes.fromhex(sig), data)
            return True
        except (InvalidSignature, ValueError):
            return False


def signer():
    try:
        return Ed25519()
    except ImportError:
        return None
