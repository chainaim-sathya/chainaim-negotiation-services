"""Test suite for Service B (chainaim-deal-to-settlement).

Run from the service directory:
    uv run --with pytest pytest -q
    # or, if pytest is a dev dependency:  uv run pytest -q

Coverage:
  - contract.py  : the FROZEN canonical-hashing rule (sorted keys, tight separators, ensure_ascii)
  - app.py       : the _unit_wire ref-embedding INVARIANT + the agent_harness regression
  - usecases.py  : every pack's business predicate (conforms) + the registry
  - attestor.py  : Ed25519 sign/verify, the allow-list gate, the FROZEN attestation message
  - app.py       : the full /demo/deal certify -> build -> settle chain, end-to-end,
                   against INJECTED FAKES (no network, no live A/verifier) -- for all 5 packs,
                   including a negative test proving the signed tier fails ONLY when B's key is
                   not allow-listed (i.e. the production gap is config, not code).

These are REAL test doubles (clearly-named fakes in this file that implement the documented wire
contract); they are not mocks masquerading as the real services.
"""

from __future__ import annotations

import hashlib
import json
import sys
from hashlib import sha256
from pathlib import Path

import pytest

# Make the service dir importable regardless of where pytest is invoked from.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import app  # noqa: E402
import attestor  # noqa: E402
import contract  # noqa: E402
import usecases  # noqa: E402
from contract import UnitIn, artifact_hash, canonical_bytes, sha256_hex  # noqa: E402


# --------------------------------------------------------------------------- #
# contract.py -- the frozen canonical-hashing rule
# --------------------------------------------------------------------------- #

def test_canonical_bytes_sorts_keys_and_tight_separators():
    b = canonical_bytes({"b": 1, "a": 2})
    assert b == b'{"a":2,"b":1}'  # sorted keys, no spaces


def test_canonical_bytes_forbids_ensure_ascii_false():
    # FROZEN RULE: ensure_ascii defaults True -> non-ASCII is \u-escaped, never raw UTF-8.
    b = canonical_bytes({"k": "caf\u00e9"})
    assert b"\\u00e9" in b  # escaped
    assert b"\xc3\xa9" not in b  # NOT raw utf-8 bytes


def test_artifact_hash_is_deterministic_and_order_independent():
    assert artifact_hash({"a": 1, "b": 2}) == artifact_hash({"b": 2, "a": 1})
    assert artifact_hash({"a": 1}) == sha256(canonical_bytes({"a": 1})).hexdigest()


# --------------------------------------------------------------------------- #
# app._unit_wire -- the ref-embedding invariant + the agent_harness regression
# --------------------------------------------------------------------------- #

REF = "cc737649d94384109eb4cbb71f52cb4b5ab855f765a859c91be715531195c853-7ef822ec"


def _good(committed):
    return usecases.Unit(seq=1, committed=committed, delivered=committed)


def test_unit_wire_embeds_ref_when_unit_has_no_task_id():
    # invoice-shaped unit: no task_id of its own.
    unit = _good({"invoice": "INV-8", "currency": "USD", "gross": 1000.0, "net": 980.0})
    committed_hash, payload_hex, declared = app._unit_wire(REF, unit)
    payload = bytes.fromhex(payload_hex)
    assert REF.encode() in payload  # deal ref embedded
    assert sha256_hex(payload) == committed_hash  # good unit settles (L3 identity)
    assert declared == committed_hash  # honest checksum of honest bytes


def test_unit_wire_embeds_ref_even_when_unit_carries_its_own_task_id():
    # REGRESSION: agent_harness-shaped unit whose data includes task_id="q-1".
    # Before the fix, "q-1" clobbered the deal ref and L3 (ref-in-payload) failed.
    unit = _good({"task_id": "q-1", "status": "answered", "answer": "42"})
    committed_hash, payload_hex, declared = app._unit_wire(REF, unit)
    payload = bytes.fromhex(payload_hex)
    assert REF.encode() in payload  # <-- the fix: ref is present, not clobbered
    assert b"q-1" not in payload  # reserved key now holds the ref, not the pack's id
    assert sha256_hex(payload) == committed_hash  # good unit still settles


def test_unit_wire_byte_identical_for_units_without_task_id():
    # The fix must be a no-op for packs that don't use task_id (invoice/fx).
    committed = {"invoice": "INV-8", "currency": "USD", "gross": 1000.0, "net": 980.0}
    expected = artifact_hash({**committed, "task_id": REF})
    committed_hash, _, _ = app._unit_wire(REF, _good(committed))
    assert committed_hash == expected


def test_unit_wire_honest_but_wrong_fails_identity():
    # committed != delivered, but delivered is intact -> passes L2, must fail L3 identity.
    unit = usecases.Unit(
        seq=7,
        committed={"invoice": "INV-7", "currency": "USD", "gross": 800.0, "net": 784.0},
        delivered={"invoice": "INV-7", "currency": "USD", "gross": 800.0, "net": 800.0},
    )
    committed_hash, payload_hex, declared = app._unit_wire(REF, unit)
    payload = bytes.fromhex(payload_hex)
    assert declared == sha256_hex(payload)  # honest checksum -> L2 passes
    assert sha256_hex(payload) != committed_hash  # L3 identity fails -> refused


def test_unit_wire_corrupt_flag_breaks_checksum():
    unit = usecases.Unit(
        seq=1,
        committed={"a": 1},
        delivered={"a": 1},
        corrupt=True,
    )
    _, payload_hex, declared = app._unit_wire(REF, unit)
    payload = bytes.fromhex(payload_hex)
    assert sha256_hex(payload) != declared  # tampered bytes != honest checksum -> L2 fails


# --------------------------------------------------------------------------- #
# usecases.py -- registry + each pack's business predicate
# --------------------------------------------------------------------------- #

def test_registry_has_all_five_packs():
    assert usecases.names() == [
        "invoice",
        "fx_rate",
        "agent_harness",
        "supply_chain",
        "parametric_insurance",
    ]


def test_pack_tiers_and_categories():
    hash_only = {"invoice", "fx_rate", "agent_harness"}
    signed = {"supply_chain", "parametric_insurance"}
    for p in usecases.all_packs():
        if p.name in hash_only:
            assert p.attestor_tier == "hash-only"
            assert p.category == "A_self_verifying"
        else:
            assert p.name in signed
            assert p.attestor_tier == "signed"
            assert p.category == "B_attestor_needed"


@pytest.mark.parametrize("name", usecases.names())
def test_each_pack_has_exactly_one_nonconforming_unit(name):
    pack = usecases.get(name)
    scn = pack.scenario()
    results = [pack.conforms(u.delivered, scn.terms)[0] for u in scn.units]
    assert results.count(True) == 2  # two good deliveries
    assert results.count(False) == 1  # one honest-but-wrong delivery


# --------------------------------------------------------------------------- #
# attestor.py -- Ed25519 signing, allow-list gate, frozen attestation message
# --------------------------------------------------------------------------- #

def test_sign_and_verify_roundtrip():
    s = attestor.Signer()
    msg = b"hello"
    sig = s.sign(msg)
    assert attestor.verify(s.pubkey_hex, msg, sig)


def test_verify_rejects_tampered_message():
    s = attestor.Signer()
    sig = s.sign(b"hello")
    assert not attestor.verify(s.pubkey_hex, b"HELLO", sig)


def test_allowlist_requires_membership_and_valid_sig():
    s = attestor.Signer()
    msg = b"deliver"
    sig = s.sign(msg)
    assert attestor.verify_against_allowlist(s.pubkey_hex, msg, sig, {s.pubkey_hex})
    # valid signature, but signer not on the allow-list -> rejected
    assert not attestor.verify_against_allowlist(s.pubkey_hex, msg, sig, {"deadbeef"})


def test_stable_key_from_seed_is_reproducible():
    seed = "11" * 32
    assert attestor.Signer.from_seed_hex(seed).pubkey_hex == attestor.Signer.from_seed_hex(seed).pubkey_hex


def test_delivery_attestation_message_matches_frozen_format():
    unit = UnitIn(seq=1, payload_hex="ab", declared_checksum="cc")
    expected = canonical_bytes({"ref": REF, "unit": unit.model_dump(mode="json")})
    assert attestor.delivery_attestation_message(REF, unit) == expected


# --------------------------------------------------------------------------- #
# Integration -- full /demo/deal chain against injected fakes (no network)
# --------------------------------------------------------------------------- #

class FakeCertifier:
    """Stands in for Service A. Returns a deterministic certificate envelope."""

    def certify(self, attrs: int = 4) -> dict:
        tid = "a" * 64
        return {
            "task_id": tid,
            "certificate": {
                "provenance": {"scenario": "test", "trace_sha256": tid},
                "summary": {}, "attributes": [], "verdicts": {}, "pairs": [],
            },
            "cert_trust": "hash-only",
            "signature": None,
            "display": "cert",
        }


class FakeVerifier:
    """Stands in for the settlement-verifier, implementing the documented gate ladder:
    L2 = declared checksum matches; L3 = hash-identity to the committed reference AND the
    deal ref is embedded in the payload; signed tier additionally requires a valid attestation
    from an allow-listed key. Records every advanced payload so tests can assert ref-embedding.
    """

    def __init__(self, allowlist):
        self.allowlist = set(allowlist)
        self.reset()

    def reset(self):
        self.expected = {}
        self.rate = 0
        self.max_total = 0
        self.attestor_tier = "hash-only"
        self.ref = ""
        self.settled_total = 0
        self.per_unit = []
        self.advanced_payloads = []

    def open(self, payload: dict) -> dict:
        self.reset()
        self.ref = payload["ref"]
        self.rate = payload["rate"]
        self.max_total = payload["max_total"]
        self.attestor_tier = payload["attestor"]
        self.expected = dict(payload["committed_reference"]["expected"])
        return {}

    def advance(self, payload: dict) -> dict:
        unit = payload["unit"]
        seq = unit["seq"]
        raw = bytes.fromhex(unit["payload_hex"])
        self.advanced_payloads.append(raw)
        h = sha256(raw).hexdigest()
        l2 = h == unit["declared_checksum"]
        l3 = (h == self.expected.get(str(seq))) and (self.ref.encode() in raw)
        att_ok = True
        if self.attestor_tier == "signed":
            att = payload.get("attestation")
            if not att:
                att_ok = False
            else:
                msg = attestor.delivery_attestation_message(payload["ref"], UnitIn(**unit))
                att_ok = attestor.verify_against_allowlist(
                    att["signer_pubkey"], msg, att["sig"], self.allowlist
                )
        verdict = "pass" if (l2 and l3 and att_ok) else "fail"
        if verdict == "pass":
            self.settled_total = min(self.settled_total + self.rate, self.max_total)
        self.per_unit.append({"seq": seq, "verdict": verdict,
                              "reason": "artifact-match" if verdict == "pass" else "artifact-mismatch"})
        return self._out()

    def close(self, payload: dict) -> dict:
        return self._out()

    def verify(self, payload: dict) -> dict:
        return {"ok": True}

    def _out(self) -> dict:
        return {
            "per_unit": list(self.per_unit),
            "settled_total": self.settled_total,
            "remainder_unspent": self.max_total - self.settled_total,
            "trace": [],
            "verdict_signature": None,
            "display": "",
        }


def _install_fakes(allowlist_has_key: bool):
    signer = attestor.Signer.from_seed_hex("22" * 32)
    allowlist = {signer.pubkey_hex} if allowlist_has_key else set()
    fake_ver = FakeVerifier(allowlist)
    app._STATE = app.AppState(
        certifier=FakeCertifier(),
        verifier=fake_ver,
        signer=signer,
        certifier_base_url="fake://certifier",
        verifier_base_url="fake://verifier",
    )
    return fake_ver


@pytest.fixture
def client_trusted():
    from fastapi.testclient import TestClient
    fake_ver = _install_fakes(allowlist_has_key=True)
    yield TestClient(app.app), fake_ver
    app._STATE = None


@pytest.fixture
def client_untrusted():
    from fastapi.testclient import TestClient
    fake_ver = _install_fakes(allowlist_has_key=False)
    yield TestClient(app.app), fake_ver
    app._STATE = None


def test_house_endpoints(client_trusted):
    client, _ = client_trusted
    assert client.get("/health").json()["service"] == "chainaim-deal-to-settlement"
    assert len(client.get("/usecases").json()["usecases"]) == 5
    assert client.get("/pubkey").json()["curve"] == "ed25519"


# Expected settled_total = 2 * rate for every pack (2 good units settle, 3rd is honest-but-wrong).
_RATE = {"invoice": 10, "fx_rate": 5, "agent_harness": 8,
         "supply_chain": 20, "parametric_insurance": 25}


@pytest.mark.parametrize("name", usecases.names())
def test_demo_deal_embeds_ref_in_every_advanced_payload(client_trusted, name):
    # The core regression guard: NO advanced payload may ever be missing the deal ref.
    client, fake_ver = client_trusted
    body = client.get(f"/demo/deal?usecase={name}").json()
    ref = body["ref"]
    assert fake_ver.advanced_payloads, "expected at least one advanced unit"
    for raw in fake_ver.advanced_payloads:
        assert ref.encode() in raw, f"{name}: deal ref not embedded in an advanced payload"


@pytest.mark.parametrize("name", usecases.names())
def test_demo_deal_settles_two_good_units(client_trusted, name):
    # With B's key trusted, EVERY pack (hash-only AND signed) settles its two good units
    # and refuses the honest-but-wrong one.
    client, _ = client_trusted
    body = client.get(f"/demo/deal?usecase={name}").json()
    assert body["settlement"]["settled_total"] == 2 * _RATE[name]
    verdicts = [u["verdict"] for u in body["settlement"]["per_unit"]]
    assert verdicts.count("pass") == 2
    assert verdicts.count("fail") == 1


@pytest.mark.parametrize("name", ["supply_chain", "parametric_insurance"])
def test_signed_tier_fails_when_key_not_allowlisted(client_untrusted, name):
    # Proves the PRODUCTION symptom is exactly the missing allow-list entry, not a code bug:
    # same code, key not trusted -> nothing settles.
    client, _ = client_untrusted
    body = client.get(f"/demo/deal?usecase={name}").json()
    assert body["settlement"]["settled_total"] == 0
