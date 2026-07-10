# Phase-2 Combo (ph2-combo-1) — Session Analysis: Service B gap + cross-codebase mismatches

**Saved:** 2026-07-09T22:51Z (UTC)
**Author:** analysis session (assistant), driven by user Q&A
**Continues:** chat "PH2 combo 1" (claude.ai/chat/b9063b2b-d609-45dd-9923-43de5ba89c40)
**Repos in scope:**
- `C:\SATHYA\CHAINAIM3003\mcp-servers\FINAGENTS\FINAGENTS1\chainaim-negotiation-services` (Services A + B)
- `C:\SATHYA\CHAINAIM3003\mcp-servers\FINAGENTS\FINAGENTS1\chainaim-outcome-verified-settlement-ext` (Service C = settlement-verifier)

**Goal of the session:** stand up the three SKILL.md services (A, B, C — **B in particular**) so they are testable from vanilla OpenClaw over HTTP/JSON. Questions answered: are the designed files built out? what's missing? are there cross-codebase mismatches (and the safe/easy fix)? how much work is left? how to group it? can it be tested locally like Service A?

> Grounding tags: **[read]** = verified by reading the file this session (fact) · **[carried]** = from prior chat / handoff, NOT re-verified this session · **[design]** = frozen decision from DESIGN docs.

---

## 0. Provenance — what was actually read this session (so the next chat trusts the right things)

**Read this session [read] (facts):**
- `DESIGN/ph2-combo-1_detailed-design_2026-07-09.md`
- `DESIGN/ph2-combo-1_verifier-contract-v1_2026-07-09.md` (FROZEN contract v1.0)
- Service B: `services/chainaim-deal-to-settlement/{contract.py, clients.py, usecases.py, attestor.py}`
- Service A: `services/chainaim-agent-negotiation-certifier/app.py`
- Service C (-ext): `services/settlement-verifier/app.py`; `packages/core/src/chainaim_settlement_core/{contract.py, gates.py, attestor.py}`
- Directory trees of both repos.

**NOT verified this session [carried] — verify before relying:**
- Service A is "frozen/working" — files present on disk, contents (except `app.py`) not re-read; tests not run.
- Service C "132 tests green / ruff clean / pyright clean" — from the prior `-ext` deploy handoff, NOT re-run here.
- Verifier `signing.py`, `engine.py`, `trace.py` — not read this session (not needed for the wire-contract analysis).

---

## 1. On-disk state (verified this session) [read]

**Service C — `chainaim-outcome-verified-settlement-ext` (settlement-verifier): FILE-COMPLETE.**
All designed files present: `packages/core/src/chainaim_settlement_core/{__init__,contract,engine,gates,trace,attestor,signing}.py`; `packages/core/tests/{test_contract,test_engine,test_gates,test_signing,test_trace,test_attestor}.py`; `services/settlement-verifier/{app.py,SKILL.md,pyproject.toml,smoke.py}`; `demo_data/{committed_reference,delivery_good,delivery_bad}.json`; `tests/{conftest,test_app}.py`; root `README.md,LICENSE,.gitignore,pyproject.toml,uv.lock`. No missing files. (Deploy source-flip + hosting still pending — config, not code.)

**Service A — `chainaim-agent-negotiation-certifier`: FILE-COMPLETE** (`app.py,pyproject.toml,SKILL.md,smoke.py,scenarios/…4attr….yaml,uv.lock`). `app.py` read this session; the rest present, not re-read.

**Service B — `chainaim-deal-to-settlement`: BRAIN BUILT, BODY MISSING.**
- Present & solid [read]: `contract.py` (pydantic wire models + `canonical_bytes`/`artifact_hash`), `usecases.py` (5 packs — invoice/fx_rate/agent_harness = Cat A; supply_chain/parametric_insurance = Cat B — + registry), `clients.py` (HTTP clients for A `/certify` and verifier `/settle/*`), `attestor.py` (Ed25519 signer + allow-list verify).
- **Missing — blocks any OpenClaw test:** `app.py` (the FastAPI orchestrator), `SKILL.md`, `pyproject.toml`, `smoke.py`.
- **Missing — for green build / e2e (not blocking a first curl):** `tests/*` (dir empty), `scripts/e2e_smoke.py` (`scripts/` empty).
- Divergences from the older §11 design that are **fine, not gaps:** `usecases/` package + `usecases/data/*.json` were consolidated into one `usecases.py` with demo data embedded in each pack's `scenario()` (data still server-side); `contract.py` + `clients.py` are new, sound factorings.

**Bottom line:** all missing code lives in **one codebase** (negotiation-services), in **Service B**. A and C are file-complete.

---

## 2. Cross-codebase mismatches + safe/easy fix (the crux) [read both sides]

The verifier (Service C) matches the FROZEN contract; all three drifts are on **Service B**, so all three fixes are on B. Do not edit the verifier.

### Mismatch 1 — canonical JSON rule drift (dormant today, but violates the freeze)
- B `services/chainaim-deal-to-settlement/contract.py` → `json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)`.
- Verifier `packages/core/.../contract.py` → `json.dumps(obj, sort_keys=True, separators=(",", ":"))` (default `ensure_ascii=True`), with an explicit code comment forbidding `ensure_ascii=False` as hash-diverging.
- Identical bytes for all-ASCII data (today's demos) → nothing fails now. Diverges on the first non-ASCII char on any independent recompute.
- **SAFE FIX (1 line, zero-risk, on the drifted side = B):** delete `, ensure_ascii=False`. Byte-identical output for current data; restores the "one identical rule" invariant.

```python
# B/contract.py  BEFORE
return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
# B/contract.py  AFTER (matches frozen rule + verifier core)
return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")
```

### Mismatch 2 — signed-tier delivery-attestation bytes DIFFER (real; breaks Category B; would 403)
- Verifier `attestor.py` verifies the signature over the FROZEN message:
  `attestation_message(ref, unit) = canonical_bytes({"ref": ref, "unit": unit.model_dump(mode="json")})` where `unit = {seq, payload_hex, declared_checksum}`.
- B `attestor.py` signs a DIFFERENT message: `f"delivery:{ref}:{seq}:{payload_hex}".encode("utf-8")`.
- Result in signed tier: `InvalidSignature` → `clear_for_release` → `bad-attestation-sig` → **HTTP 403 on every signed advance**. Category A (hash-only) never hits this path, so it is unaffected.
- **SAFE FIX:** replace B's message builder with the verifier's frozen form (B already owns `canonical_bytes`).

```python
# B/attestor.py  AFTER — must equal the verifier's frozen attestation_message
from contract import canonical_bytes, UnitIn  # adjust import to B's module layout
def delivery_attestation_message(ref: str, unit: UnitIn) -> bytes:
    return canonical_bytes({"ref": ref, "unit": unit.model_dump(mode="json")})
```
- **Plus config for signed mode (manual, deploy-time):** B's attestor pubkey must be in the verifier's `SETTLEMENT_TRUSTED_PUBKEYS` allow-list AND must not equal `SETTLEMENT_PAYEE_PUBKEY` (non-payee rule). Hash-only needs none of this.

### Mismatch 3 — B's response model carries fields the verifier never returns
- B `contract.py` `Receipt` requires `ref` (and has `rate`). Verifier `SettleOut` returns only `{per_unit, settled_total, remainder_unspent, trace, verdict_signature, display}` — no `ref`, no `rate`. Validating the verifier response into B's `Receipt` fails on missing required `ref`.
- **SAFE FIX:** give B a response model that mirrors `SettleOut` exactly for parsing the verifier reply. If B wants `ref`/`rate` in a combined "deal receipt", B fills them itself (it opened the stream) — B-supplied, not parsed from the verifier.

### Not a field mismatch, but a REQUIRED builder behavior in B's `app.py`
- Verifier L3 `artifact_match` requires `ref.encode() in chunk` (task_id-in-payload). B's business objects (invoice/fx/…) do NOT contain the ref → good units would fail L3 with `artifact-mismatch`.
- **DO in `app.py`'s artifact builder:** embed the ref, e.g. hash & deliver `{"task_id": ref, **unit_business_fields}` (mirrors the verifier's own `_demo_artifact`, which embeds `task_id`). Also: set `committed_reference.task_id == ref`, and `expected` must be a NON-EMPTY `{str(seq): sha256hex}` map for `criterion="artifact_match"`. Use B's `artifact_hash` (lowercase hex, 64 chars — passes the verifier's validators).

---

## 3. Work left + grouping

- **Group 1 — correctness fixes to existing B files (tiny, do first, zero new behavior):** the 3 edits in §2 (B `contract.py` canonical rule; B `attestor.py` message; B `Receipt` model).
- **Group 2 — Service B HTTP surface (the real build, AI-side):**
  - `app.py` — house trio `GET /health` `GET /skill.md` `GET /pubkey`; `GET /demo/deal?usecase=<name>` (server-side A→build→verifier chain → one combined `display`); `POST /deal`; `POST /settle/open|advance|close` (thin pass-throughs binding units to `task_id`); `POST /verify`. Artifact builder embeds `ref` (see §2). Base URLs for A and the verifier as **explicit flags/env** (e.g. `CERTIFIER_BASE_URL`, `VERIFIER_BASE_URL`) — Rule 8.
  - `pyproject.toml` — deps: `fastapi, uvicorn, httpx, cryptography>=42, pydantic`. NO nest-core fork import (v1 decision).
  - `SKILL.md` — "print the `display` field verbatim" + `## Base URL` (mirror A/C convention).
  - `smoke.py` — cwd-independent driver.
- **Group 3 — local run + OpenClaw wiring (MANUAL, one step at a time):** `uv sync`, run all three locally, curl-smoke, paste base URLs into each `SKILL.md`, load skills in OpenClaw.
- **Group 4 — optional hardening:** B `tests/*` (`conftest.py`, `test_usecases.py`, `test_attestor_b.py`, `test_app_b.py` with A + verifier faked) + `scripts/e2e_smoke.py`; signed-tier allow-list config for Category B.

**Size:** one substantial file (`app.py`) + 3 small files + 3 tiny edits = the whole critical path to a Category-A OpenClaw demo. Signed tier (Cat B) additionally needs the §2 Mismatch-2 fix + allow-list config. Tests are separable.

---

## 4. Can it be tested locally like Service A, in OpenClaw?

Yes — integration is pure HTTP/JSON; localhost works exactly like Service A. Run C, A, B on three ports; B reads A's and C's base URLs from flags/env; OpenClaw loads B's `SKILL.md`, the judge types one line, B runs the chain server-side and returns one combined `display`. No internet, no keys for hash-only.

**Already testable today (no B needed):** Service C via its self-contained `GET /demo/settlement?case=good|bad`; Service A via `GET /demo/negotiation` + `POST /certify`. Only B (the composer) is blocked, on Groups 1–2.

---

## 5. Key wire facts (quick reference for the next chat) [read]

- **Verifier endpoints:** `GET /health` `GET /skill.md` `GET /pubkey` `GET /demo/settlement` `POST /settle/open` `POST /settle/advance` `POST /settle/close` `POST /verify`. `_Strict` models (`extra="forbid"`) — send only allowed fields.
- **`/settle/open` IN:** `{ref, rate>=0, max_total>=0, attestor:"hash-only"|"signed", committed_reference:{criterion:"artifact_match"|"checksum"|"ack_received", task_id(==ref), expected:{str(seq):sha256hex}}}`. Verifier rejects `task_id != ref`; `artifact_match` requires non-empty `expected`.
- **`/settle/advance` IN:** `{ref, unit:{seq>=0, payload_hex, declared_checksum|null}, attestation?:{signer_pubkey,sig}}` (attestation only in signed tier).
- **OUT (`SettleOut`, advance & close):** `{per_unit:[{seq,verdict:"pass"|"fail",reason}], settled_total, remainder_unspent, trace:[str], verdict_signature|null, display}`.
- **Gate ladder:** `artifact_match` → L1 ack + L2 checksum (`hmac.compare_digest`, null checksum never settles) + L3 `artifact_match(sha256(chunk)==expected[seq] AND ref in chunk)`; `checksum` → L1+L2; `ack_received` → L1. L2 short-circuits L3.
- **Service A `/certify`:** IN `{attrs:int=4, grid_step?:int}`; OUT envelope `{certificate, certificate_json, signature:null, cert_trust:"hash-only", task_id, display}` — `task_id` (= `certificate.provenance.trace_sha256`) is at TOP LEVEL. A also has `GET /demo/negotiation`, `GET /cert/{task_id}`, `POST /verify`.
- **Canonical rule (both sides, frozen):** `json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")` → `sha256().hexdigest()`.
- **Frozen attestation message (signed tier):** `canonical_bytes({"ref": ref, "unit": unit.model_dump(mode="json")})`.
- **Encoding:** Ed25519 pubkeys/sigs = lowercase hex (pubkey 64, sig 128). Verifier signs its verdict over `receipt + trace` in signed tier; hash-only leaves `verdict_signature` null.

---

## 6. Exact next step

**AI-side (do in the build chat):** apply Group 1 (3 fixes) → read A's and C's `SKILL.md` to copy the exact skill/display convention → write Group 2 (`app.py`, `pyproject.toml`, `SKILL.md`, `smoke.py`).
**Manual (user, one step at a time afterward):** `uv sync`; run C, A, B locally; curl-smoke; paste base URLs into each `SKILL.md`; load B's skill in OpenClaw and run the one-line demo.

**Open confirmations before/while building:** (a) confirm the 3 fixes are acceptable as written; (b) confirm B's local ports and the flag/env names for A/verifier base URLs; (c) Category B (signed) is after Category A — don't block the first demo on it.
