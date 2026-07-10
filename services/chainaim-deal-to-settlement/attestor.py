"""Ed25519 attestation for Service B.

Service B signs the DELIVERY ATTESTATION with a NON-PAYEE key (the Gap-2 signature): it attests
"this delivery was made", it never signs business facts. The verifier checks this signature
against its trusted-pubkey allow-list before releasing (only in the `signed` attestor tier).

This is signature VERIFICATION against a published/allow-listed public key -- not "key matching".
cryptography>=42 (Ed25519, RFC 8032) is declared explicitly in pyproject; do not rely on it
arriving transitively.
"""

from __future__ import annotations

from typing import Iterable, Optional

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

from contract import UnitIn, canonical_bytes

_RAW_PUB = serialization.PublicFormat.Raw
_RAW_ENC = serialization.Encoding.Raw


class Signer:
    """Holds one Ed25519 keypair. Defaults to an ephemeral key generated at startup
    (mirrors Service A shipping `signature: null` in hash-only mode)."""

    def __init__(self, private_key: Optional[Ed25519PrivateKey] = None) -> None:
        self._sk = private_key or Ed25519PrivateKey.generate()

    @classmethod
    def from_seed_hex(cls, seed_hex: str) -> "Signer":
        return cls(Ed25519PrivateKey.from_private_bytes(bytes.fromhex(seed_hex)))

    @property
    def pubkey_hex(self) -> str:
        return self._sk.public_key().public_bytes(_RAW_ENC, _RAW_PUB).hex()

    def sign(self, message: bytes) -> str:
        return self._sk.sign(message).hex()


def verify(pubkey_hex: str, message: bytes, sig_hex: str) -> bool:
    try:
        pk = Ed25519PublicKey.from_public_bytes(bytes.fromhex(pubkey_hex))
        pk.verify(bytes.fromhex(sig_hex), message)
        return True
    except (InvalidSignature, ValueError):
        return False


def verify_against_allowlist(
    pubkey_hex: str, message: bytes, sig_hex: str, allowlist: Iterable[str]
) -> bool:
    """Signature must be valid AND the signer must be on the allow-list."""
    if pubkey_hex not in set(allowlist):
        return False
    return verify(pubkey_hex, message, sig_hex)


def delivery_attestation_message(ref: str, unit: UnitIn) -> bytes:
    """The exact bytes both sides sign/verify for a delivery attestation.

    MUST byte-equal the verifier's FROZEN attestation_message:
        canonical_bytes({"ref": ref, "unit": unit.model_dump(mode="json")})
    where unit == {seq, payload_hex, declared_checksum}. Any divergence -> InvalidSignature
    in the verifier -> `clear_for_release` fails with `bad-attestation-sig` -> HTTP 403 on
    every signed advance. (Category A / hash-only never reaches this path, so it is unaffected
    by this function.)
    """
    return canonical_bytes({"ref": ref, "unit": unit.model_dump(mode="json")})
