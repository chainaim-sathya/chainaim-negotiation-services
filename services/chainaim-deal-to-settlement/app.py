"""Service B -- chainaim-deal-to-settlement.

The composer. It sits between Service A (negotiation-certifier) and the settlement-verifier
(nisha `-ext` repo) and runs the whole chain server-side:

    A.POST /certify  ->  ref = cert.task_id (== provenance.trace_sha256)
    build committed reference + per-unit artifacts (ref embedded so verifier L3 passes)
    verifier.open / advance* / close  ->  one metered settlement
    -> ONE combined `display` the OpenClaw agent prints verbatim.

Service B shares NO code with the verifier; they agree only on the JSON wire contract
(see contract.py). Category A use-cases run `hash-only` (no keys); Category B run `signed`
and additionally need B's attestor pubkey (GET /pubkey) added to the verifier's
SETTLEMENT_TRUSTED_PUBKEYS allow-list (and != SETTLEMENT_PAYEE_PUBKEY).

Base URLs for the two upstreams are explicit config (flag > env > default), so the same code
runs locally or against hosted URLs without edits:

    --certifier-base-url / CERTIFIER_BASE_URL   (default http://localhost:7011)
    --verifier-base-url  / VERIFIER_BASE_URL    (default http://localhost:7016)
    --attestor-seed-hex  / B_ATTESTOR_SEED_HEX  (default: ephemeral key at startup)

Run:
    uv run python app.py --host 0.0.0.0 --port 7021
    # or point at hosted upstreams:
    uv run python app.py --certifier-base-url https://certifier.example --verifier-base-url https://verifier.example
"""

from __future__ import annotations

import argparse
import os
import secrets
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

import usecases
from attestor import Signer, delivery_attestation_message
from clients import CertifierClient, VerifierClient
from contract import (
    CommittedReference,
    SettleAdvanceIn,
    SettleCloseIn,
    SettleOpenIn,
    SettleOut,
    UnitIn,
    artifact_hash,
    canonical_bytes,
    sha256_hex,
)

HERE = Path(__file__).parent

DEFAULT_CERTIFIER_BASE_URL = "http://localhost:7011"
DEFAULT_VERIFIER_BASE_URL = "http://localhost:7016"

app = FastAPI(title="chainaim-deal-to-settlement")


# --------------------------------------------------------------------------- #
# Config + wiring (flag > env > default). Built lazily so both entry paths work:
#   `uv run python app.py --flags`  (main() seeds os.environ from flags)
#   `uvicorn app:app`               (env / defaults only)
# --------------------------------------------------------------------------- #

@dataclass
class AppState:
    certifier: CertifierClient
    verifier: VerifierClient
    signer: Signer
    certifier_base_url: str
    verifier_base_url: str


_STATE: Optional[AppState] = None


def state() -> AppState:
    global _STATE
    if _STATE is None:
        cert_url = os.environ.get("CERTIFIER_BASE_URL", DEFAULT_CERTIFIER_BASE_URL)
        ver_url = os.environ.get("VERIFIER_BASE_URL", DEFAULT_VERIFIER_BASE_URL)
        seed = os.environ.get("B_ATTESTOR_SEED_HEX")
        signer = Signer.from_seed_hex(seed) if seed else Signer()
        _STATE = AppState(
            certifier=CertifierClient(cert_url),
            verifier=VerifierClient(ver_url),
            signer=signer,
            certifier_base_url=cert_url,
            verifier_base_url=ver_url,
        )
    return _STATE


def _upstream(call, who: str):
    """Run an upstream HTTP call, surfacing its failure legibly instead of a bare 500."""
    try:
        return call()
    except httpx.HTTPStatusError as e:
        body = e.response.text
        raise HTTPException(
            status_code=502,
            detail=f"{who} returned {e.response.status_code}: {body[:500]}",
        ) from e
    except httpx.HTTPError as e:
        raise HTTPException(status_code=502, detail=f"{who} unreachable: {e}") from e


# --------------------------------------------------------------------------- #
# Artifact builder -- the ref MUST be embedded so the verifier's L3
# `ref.encode() in chunk` passes; committed hash uses B's canonical rule.
# --------------------------------------------------------------------------- #

def _tamper(raw: bytes) -> bytes:
    """Flip one byte so sha256(chunk) != declared_checksum -> the unit fails L2 (integrity)."""
    if not raw:
        return b"\x00"
    return raw[:-1] + bytes([raw[-1] ^ 0x01])


def _unit_wire(ref: str, unit: usecases.Unit) -> tuple[str, str, str]:
    """Return (committed_hash, payload_hex, declared_checksum) for one delivery tick.

    committed_hash -> goes into the committed reference `expected[seq]` (buyer's expectation).
    payload_hex    -> the bytes actually delivered to the verifier (ref embedded).
    declared_checksum -> the seller's HONEST sha256 of the delivered bytes (L2 target).

    good unit:            delivered == committed          -> passes L2 and L3.
    honest-but-wrong:     delivered != committed, intact  -> passes L2, fails L3 (identity).
    corrupt (flag):       bytes tampered in transit       -> fails L2.
    """
    committed_obj = {**unit.committed, "task_id": ref}
    delivered_obj = {**unit.delivered, "task_id": ref}
    committed_hash = artifact_hash(committed_obj)
    delivered_bytes = canonical_bytes(delivered_obj)
    declared_checksum = sha256_hex(delivered_bytes)  # honest checksum of the honest bytes
    payload_bytes = _tamper(delivered_bytes) if unit.corrupt else delivered_bytes
    return committed_hash, payload_bytes.hex(), declared_checksum


def _run_deal(usecase: str, attrs: int = 4) -> dict[str, Any]:
    """Server-side A -> build -> verifier chain for one use-case pack. Returns a combined result
    whose `display` is meant to be printed verbatim."""
    try:
        pack = usecases.get(usecase)
    except KeyError:
        raise HTTPException(
            status_code=404,
            detail=f"unknown usecase '{usecase}'; try one of {usecases.names()}",
        )

    st = state()

    # 1) Negotiation certificate from Service A. A's cert is deterministic (same task_id every
    #    call) and the verifier keeps a closed ref's session (re-opening the same ref -> HTTP 409),
    #    so each deal gets a UNIQUE settlement ref derived from the cert id: linkage preserved,
    #    re-runs and multi-usecase demos stay safe.
    cert_env = _upstream(lambda: st.certifier.certify(attrs=attrs), "certifier /certify")
    cert_task_id = cert_env.get("task_id")
    if not cert_task_id:
        raise HTTPException(status_code=502, detail="certifier response missing task_id")
    ref = f"{cert_task_id}-{secrets.token_hex(4)}"

    # 2) Build committed reference + per-unit wire from the pack's server-side scenario.
    scenario = pack.scenario()
    expected: dict[str, str] = {}
    wire: list[tuple[usecases.Unit, str, str]] = []
    conformance: list[dict[str, Any]] = []
    for u in scenario.units:
        committed_hash, payload_hex, declared = _unit_wire(ref, u)
        expected[str(u.seq)] = committed_hash
        wire.append((u, payload_hex, declared))
        ok, reason = pack.conforms(u.delivered, scenario.terms)
        conformance.append({"seq": u.seq, "conforms": ok, "reason": reason})

    open_in = SettleOpenIn(
        ref=ref,
        rate=scenario.rate,
        max_total=scenario.max_total,
        attestor=pack.attestor_tier,
        committed_reference=CommittedReference(
            criterion="artifact_match", task_id=ref, expected=expected
        ),
    )
    _upstream(lambda: st.verifier.open(open_in.model_dump(mode="json")), "verifier /settle/open")

    # 3) Advance each unit. In `signed` tier attach B's non-payee attestation (frozen message).
    last: dict[str, Any] = {}
    for u, payload_hex, declared in wire:
        unit_in = UnitIn(seq=u.seq, payload_hex=payload_hex, declared_checksum=declared)
        advance_in = SettleAdvanceIn(ref=ref, unit=unit_in)
        body = advance_in.model_dump(mode="json")
        if pack.attestor_tier == "signed":
            sig = st.signer.sign(delivery_attestation_message(ref, unit_in))
            body["attestation"] = {"signer_pubkey": st.signer.pubkey_hex, "sig": sig}
        try:
            last = st.verifier.advance(body)
        except httpx.HTTPError:
            # Verifier may close the stream on a refusal; stop advancing and read final state.
            break
        verdicts = {d.get("seq"): d.get("verdict") for d in last.get("per_unit", [])}
        if verdicts.get(u.seq) == "fail":
            break

    # 4) Close and parse into the mirror model.
    try:
        closed = st.verifier.close(SettleCloseIn(ref=ref).model_dump(mode="json"))
    except httpx.HTTPError:
        closed = last
    settle_out = SettleOut.model_validate(closed) if closed else SettleOut()

    display = _combined_display(cert_env, pack, ref, scenario, conformance, settle_out)
    return {
        "usecase": pack.name,
        "category": pack.category,
        "attestor": pack.attestor_tier,
        "ref": ref,
        "rate": scenario.rate,
        "max_total": scenario.max_total,
        "certificate_task_id": cert_task_id,
        "cert_trust": cert_env.get("cert_trust"),
        "cert_signature": cert_env.get("signature"),
        "business_conformance": conformance,
        "settlement": settle_out.model_dump(mode="json"),
        "display": display,
    }


def _combined_display(
    cert_env: dict[str, Any],
    pack: usecases.UseCasePack,
    ref: str,
    scenario: usecases.Scenario,
    conformance: list[dict[str, Any]],
    settle_out: SettleOut,
) -> str:
    """One self-contained, observe-only transcript walking the whole flow:
    negotiation -> certificate trust -> downstream trigger -> outcome-verified settlement.
    The observer supplies nothing; every value below is produced server-side."""
    cert = cert_env.get("certificate") or {}
    provenance = cert.get("provenance") or {}
    summary = cert.get("summary") or {}
    task_id = cert_env.get("task_id") or provenance.get("trace_sha256") or "(none)"

    lines: list[str] = []
    lines.append("=== ChainAIM Deal -> Settlement  (observe-only; no input required) ===")
    lines.append(f"usecase: {pack.skill_line()}   rate={scenario.rate} max_total={scenario.max_total}")
    lines.append("")

    # STAGE 1 -- negotiation, straight from the best-deal certificate.
    lines.append("STAGE 1 -- NEGOTIATION  (Service A best-deal certificate)")
    if cert:
        lines.append(f"  scenario: {provenance.get('scenario', '(unknown)')}")
        lines.append(f"  attributes: {', '.join(cert.get('attributes', []))}")
        verdicts = cert.get("verdicts") or {}
        if verdicts:
            lines.append("  negotiation verdicts:")
            for name, v in verdicts.items():
                lines.append(f"    {name}: {'PASS' if v.get('passed') else 'FAIL'}")
        lines.append("  what was agreed  (pareto_distance 0 = on the feasible frontier; no deal beats it):")
        for p in cert.get("pairs", []):
            util = p.get("utility") or {}
            util_str = ", ".join(f"{k}={v}" for k, v in util.items())
            lines.append(
                f"    {p.get('pair')}: deal={p.get('deal')} "
                f"on_frontier={p.get('on_frontier')} pareto_distance={p.get('pareto_distance')} "
                f"utility[{util_str}]"
            )
        lines.append(
            f"  summary: pairs_scored={summary.get('pairs_scored')} "
            f"on_frontier={summary.get('on_frontier')} "
            f"mean_pareto_distance={summary.get('mean_pareto_distance')}"
        )
    else:
        # Fallback: A returned only a formatted display string, no structured certificate.
        lines.append(str(cert_env.get("display", "(no certificate returned)")))
    lines.append("")

    # STAGE 2 -- certificate trust ("signage").
    lines.append("STAGE 2 -- CERTIFICATE TRUST")
    lines.append(
        f"  kind: {cert.get('kind', 'negotiation_best_deal_certificate')} v{cert.get('version', 1)}"
        f"   trust tier: {cert_env.get('cert_trust', 'hash-only')}"
    )
    lines.append(f"  provenance hash (trace_sha256): {task_id}")
    lines.append("    ^ content-addressed + tamper-evident; doubles as the settlement task_id.")
    sig = cert_env.get("signature")
    if sig:
        lines.append(f"  signature: {sig}")
    else:
        lines.append(
            "  signature: null  (hash-only tier: trust is anchored by the provenance hash above; "
            "Ed25519 cert-signing is the labeled v1 follow-up)"
        )
    lines.append("")

    # STAGE 3 -- the certificate triggers the downstream settlement.
    lines.append("STAGE 3 -- DOWNSTREAM TRIGGER")
    lines.append("  the certificate's task_id opens a metered settlement on the verifier:")
    lines.append(f"    settlement ref: {ref}")
    lines.append(
        f"    criterion: artifact_match   rate: {scenario.rate}   attestor: {pack.attestor_tier}"
    )
    lines.append("")

    # STAGE 4 -- outcome-verified settlement, from the verifier.
    lines.append("STAGE 4 -- OUTCOME-VERIFIED SETTLEMENT  (Service C verifier)")
    lines.append("  business conformance (judged upstream, frozen into the committed hash):")
    for c in conformance:
        tag = "CONFORMS" if c["conforms"] else "NON-CONFORM"
        lines.append(f"    seq {c['seq']}: {tag} -- {c['reason']}")
    lines.append("  gate-ladder verdicts (L1 ack, L2 checksum, L3 identity + ref-in-payload):")
    for u in settle_out.per_unit:
        lines.append(f"    unit {u.seq}: {u.verdict.upper()} -- {u.reason}")
    lines.append(
        f"  settled_total={settle_out.settled_total} "
        f"remainder_unspent={settle_out.remainder_unspent}  [CLOSED]"
    )
    lines.append("")
    lines.append(
        "=== END -- negotiated on the frontier, cert hash-anchored, settled unit-by-unit against "
        "the committed hash; billed <= rate x verified_units, remainder unspent, "
        "reconstructable from the trace ==="
    )
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# House trio
# --------------------------------------------------------------------------- #

@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "chainaim-deal-to-settlement"}


@app.get("/skill.md", response_class=PlainTextResponse)
def skill() -> str:
    return (HERE / "SKILL.md").read_text(encoding="utf-8")


@app.get("/pubkey")
def pubkey() -> dict[str, str]:
    """B's delivery-attestor public key. Add this to the verifier's SETTLEMENT_TRUSTED_PUBKEYS
    (and ensure it != SETTLEMENT_PAYEE_PUBKEY) to enable Category B (signed) use-cases."""
    return {
        "pubkey": state().signer.pubkey_hex,
        "curve": "ed25519",
        "encoding": "hex",
        "role": "delivery-attestor (non-payee)",
    }


# --------------------------------------------------------------------------- #
# The composed chain
# --------------------------------------------------------------------------- #

@app.get("/usecases")
def list_usecases() -> dict[str, Any]:
    return {"usecases": [p.skill_line() for p in usecases.all_packs()]}


@app.get("/demo/deal")
def demo_deal(usecase: str = "invoice", attrs: int = 4) -> dict[str, Any]:
    """One-line OpenClaw entry point: runs the full A -> build -> verifier chain server-side and
    returns one combined `display`. Category A packs need no keys; Category B packs need B's
    pubkey allow-listed on the verifier first (see GET /pubkey)."""
    return _run_deal(usecase, attrs)


class DealIn(BaseModel):
    usecase: str = "invoice"
    attrs: int = 4


@app.post("/deal")
def deal(body: DealIn) -> dict[str, Any]:
    return _run_deal(body.usecase, body.attrs)


# --------------------------------------------------------------------------- #
# Thin pass-throughs to the verifier (typed at the boundary, forwarded verbatim)
# --------------------------------------------------------------------------- #

@app.post("/settle/open")
def settle_open(body: SettleOpenIn) -> dict[str, Any]:
    return _upstream(
        lambda: state().verifier.open(body.model_dump(mode="json")), "verifier /settle/open"
    )


@app.post("/settle/advance")
def settle_advance(body: SettleAdvanceIn) -> dict[str, Any]:
    return _upstream(
        lambda: state().verifier.advance(body.model_dump(mode="json")),
        "verifier /settle/advance",
    )


@app.post("/settle/close")
def settle_close(body: SettleCloseIn) -> dict[str, Any]:
    return _upstream(
        lambda: state().verifier.close(body.model_dump(mode="json")), "verifier /settle/close"
    )


@app.post("/verify")
def verify(payload: dict[str, Any]) -> dict[str, Any]:
    return _upstream(lambda: state().verifier.verify(payload), "verifier /verify")


def main() -> None:
    import uvicorn

    ap = argparse.ArgumentParser(description="Service B -- chainaim-deal-to-settlement")
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=7021)
    ap.add_argument(
        "--certifier-base-url",
        default=None,
        help=f"Service A base URL (env CERTIFIER_BASE_URL; default {DEFAULT_CERTIFIER_BASE_URL})",
    )
    ap.add_argument(
        "--verifier-base-url",
        default=None,
        help=f"Verifier base URL (env VERIFIER_BASE_URL; default {DEFAULT_VERIFIER_BASE_URL})",
    )
    ap.add_argument(
        "--attestor-seed-hex",
        default=None,
        help="Ed25519 private seed hex for a STABLE attestor pubkey (env B_ATTESTOR_SEED_HEX; "
        "default: ephemeral key per start). Use a stable key for Category B allow-listing.",
    )
    args = ap.parse_args()

    # flag > env: a provided flag seeds the environment the lazy state() reads.
    if args.certifier_base_url:
        os.environ["CERTIFIER_BASE_URL"] = args.certifier_base_url
    if args.verifier_base_url:
        os.environ["VERIFIER_BASE_URL"] = args.verifier_base_url
    if args.attestor_seed_hex:
        os.environ["B_ATTESTOR_SEED_HEX"] = args.attestor_seed_hex

    st = state()
    print(f"[deal-to-settlement] certifier={st.certifier_base_url} verifier={st.verifier_base_url}")
    print(f"[deal-to-settlement] attestor pubkey={st.signer.pubkey_hex}")
    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
