"""Wire contract between Service B (deal-to-settlement) and the nisha settlement-verifier.

Service B and the settlement-verifier share NO code. This module is Service B's authoritative
view of the JSON wire shapes; the verifier (nisha `-ext` repo) implements the mirror
independently. The two must agree only at the JSON level.

Canonical hashing lives here because buyer (Service B), seller, and verifier must all recompute
the committed hash identically. The rule is fixed: sorted keys, tight separators, UTF-8.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

Criterion = Literal["artifact_match", "checksum", "ack_received"]
Attestor = Literal["hash-only", "signed"]


def canonical_bytes(obj: Any) -> bytes:
    """Deterministic JSON encoding whose sha256 is the committed hash.

    FROZEN RULE (do not change without re-issuing every committed reference):
    json.dumps(obj, sort_keys=True, separators=(",", ":")) -> utf-8
    (default ensure_ascii=True). `ensure_ascii=False` is FORBIDDEN: it diverges the
    hash on the first non-ASCII byte, and the verifier core explicitly forbids it.
    """
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")


def artifact_hash(obj: Any) -> str:
    """sha256 hex of the canonical bytes of `obj`. This is the committed hash."""
    return hashlib.sha256(canonical_bytes(obj)).hexdigest()


def sha256_hex(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


# ---- Request shapes (Service B -> verifier) --------------------------------

class CommittedReference(BaseModel):
    criterion: Criterion = "artifact_match"
    task_id: str                       # == ref == cert provenance.trace_sha256
    expected: dict[str, str]           # {str(seq): sha256hex}; single-artifact = 1 entry


class SettleOpenIn(BaseModel):
    ref: str
    rate: int
    max_total: int
    attestor: Attestor = "hash-only"
    committed_reference: CommittedReference


class UnitIn(BaseModel):
    seq: int
    payload_hex: str
    declared_checksum: Optional[str] = None


class Attestation(BaseModel):
    signer_pubkey: str
    sig: str


class SettleAdvanceIn(BaseModel):
    ref: str
    unit: UnitIn
    attestation: Optional[Attestation] = None


class SettleCloseIn(BaseModel):
    ref: str


# ---- Response shapes (verifier -> Service B) -------------------------------

class UnitVerdict(BaseModel):
    seq: int
    verdict: Literal["pass", "fail"]
    reason: str


class SettleOut(BaseModel):
    """Parse target for the verifier reply (advance & close). Mirrors the verifier's
    SettleOut EXACTLY: no `ref`, no `rate` -- the verifier never returns them.

    If Service B wants ref/rate in a combined deal receipt, app.py supplies them itself
    (B opened the stream, so it owns them); they are never parsed from this reply. Extra
    fields are ignored (pydantic default) so an additive verifier change can't break B's
    inbound parse.
    """

    per_unit: list[UnitVerdict] = Field(default_factory=list)
    settled_total: int = 0
    remainder_unspent: int = 0
    trace: list[str] = Field(default_factory=list)
    verdict_signature: Optional[str] = None
    display: str = ""
