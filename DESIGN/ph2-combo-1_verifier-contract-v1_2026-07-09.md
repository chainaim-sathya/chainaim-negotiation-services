# Phase-2 Combo - FROZEN Verifier Contract - v1.0

**Status:** FROZEN (v1.0) - 2026-07-09
**Companions:** `ph2-combo-1_session-log_...md` (locked decisions) - `ph2-combo-1_detailed-design_...md` (file inventory) - `ph2-combo-1_architecture_...md` (visual).
**Purpose:** the single source of truth both build tracks implement against. nisha's `packages/core/contract.py` (pydantic) and sathya's Service B request/response models are faithful realizations of THIS doc. Change = version bump (v1.1+), never silent edit.

Grounding tags: **[read]** verified in `gates.py` this session - **[design]** locked decision - **[carried]** prior chat, not re-verified.

---

## 0. The three decisions locked at freeze

| # | Decision | Locked value |
|---|---|---|
| 1 (S4.1) | `committed_reference.expected` shape | Always a `{seq: sha256}` map. Single-artifact demo = 1 entry. |
| 2 (S13.2) | Service B fork imports (v1) | NONE. B builds the artifact with stdlib `json`+`hashlib` (+ `pydantic` for shape). No `nest-core` in B. Importing PR #61 `json_schema` is a labeled v1.1 follow-up (collision-free, not needed). |
| 3 (S13.3) | Canonical JSON rule | `json.dumps(obj, sort_keys=True, separators=(",",":")).encode("utf-8")` -> `sha256().hexdigest()` = the committed hash. Buyer and delivered bytes MUST both be produced by this exact rule. |

---

## 1. Endpoints (verifier, nisha `-ext`)

House trio + settlement verbs (mirror Service A shape):
`GET /health` - `GET /skill.md` - `GET /pubkey` - `GET /demo/settlement` - `POST /settle/open` - `POST /settle/advance` - `POST /settle/close` - `POST /verify`.

---

## 2. `POST /settle/open` - IN

```json
{
  "ref": "str            // == cert provenance.trace_sha256 (binds settlement to the exact deal)",
  "rate": "int           // price released per verified unit",
  "max_total": "int      // spending cap; remainder stays unspent",
  "attestor": "str       // \"hash-only\" | \"signed\"  (tier flag; default \"hash-only\")",
  "committed_reference": {
    "criterion": "str    // \"artifact_match\" | \"checksum\" | \"ack_received\"",
    "task_id":   "str    // == ref; embedded in payload bytes for the task_id check",
    "expected":  { "8": "<sha256hex>", "9": "<sha256hex>" }
    //           ^ {seq: sha256} MAP (decision 1). criterion=checksum/ack_received => expected may be {} .
  }
}
```

Concrete example (single-artifact demo = 1-entry map):
```json
{
  "ref": "a1b2c3...deadbeef",
  "rate": 100,
  "max_total": 500,
  "attestor": "hash-only",
  "committed_reference": {
    "criterion": "artifact_match",
    "task_id": "a1b2c3...deadbeef",
    "expected": { "0": "9f2c...e71a" }
  }
}
```

---

## 3. `POST /settle/advance` - IN (one unit)

```json
{
  "ref": "str",
  "unit": {
    "seq": "int",
    "payload_hex": "str          // hex(chunk_bytes); chunk = the delivered artifact bytes",
    "declared_checksum": "str|null // seller's own sha256(chunk) hex; null => L2 never settles [read]"
  },
  "attestation": {               // REQUIRED only when attestor=\"signed\"; omit/null in hash-only
    "signer_pubkey": "str",
    "sig": "str"
  }
}
```

---

## 4. OUT (shared by `/settle/advance` and `/settle/close`)

```json
{
  "per_unit": [ { "seq": "int", "verdict": "pass|fail", "reason": "str" } ],
  "settled_total": "int",
  "remainder_unspent": "int",
  "trace": [ "str", "..." ],
  "verdict_signature": "str|null   // nisha Ed25519 over receipt+trace; null in hash-only tier",
  "display": "str                   // pre-formatted transcript; OpenClaw prints verbatim"
}
```

---

## 5. How the verifier evaluates ONE unit (grounded in gates.py) [read]

Per unit `seq`, the engine builds:
```
UnitContext(ref, seq, ack_received=True, chunk=bytes.fromhex(payload_hex), declared_checksum=unit.declared_checksum)
```
Fields are exactly `gates.UnitContext(ref, seq, ack_received=False, chunk=b"", declared_checksum=None)`. [read]

Ladder (cumulative; L2 short-circuits L3 - `EvaluatorGate(require_integrity=True)`):
- **L1 ack_received** - a unit arrived.
- **L2 checksum** (`ChecksumGate`) - `hmac.compare_digest(sha256(chunk).hexdigest(), declared_checksum)`. Constant-time; `declared_checksum is None` => never settles. [read]
- **L3 artifact_match** - called DIRECTLY (not via `Gate.from_name`, which does not forward its kwargs):
  ```
  artifact_match(ctx, expected_sha256=committed_reference.expected[str(seq)], task_id=ref)
  ```
  `artifact_match` requires `sha256(chunk).hexdigest() == expected_sha256` AND `ref.encode() in chunk` (task_id-in-payload). At least one of the two must be given; we always pass both. [read]

criterion routing: `artifact_match` -> L1+L2+L3 above; `checksum` -> L1+L2 only; `ack_received` -> L1 only.

**Good path:** B delivers `chunk = canonical artifact bytes`, `declared_checksum = sha256(chunk)`. L2 passes, `sha256(chunk) == expected[seq]` so L3 passes -> settle `rate`, while `billed <= rate * verified`.
**Corrupted unit:** bytes mutated but `declared_checksum` unchanged -> L2 fail -> close, remainder unspent.
**Swapped unit (honest checksum for the WRONG bytes):** L2 passes, but `sha256(chunk) != expected[seq]` -> **L3 fail** -> close, remainder unspent. (This is the case L2 alone cannot catch. [read])

---

## 6. Canonical bytes rule (decision 3) - both sides recompute identically

The committed hash and the delivered `chunk` are produced by ONE rule so `sha256(chunk) == expected[seq]`:
```python
def canonical_bytes(obj: dict) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")

committed_hash = hashlib.sha256(canonical_bytes(conforming_unit)).hexdigest()
# delivered:  unit.payload_hex = canonical_bytes(conforming_unit).hex()
#             unit.declared_checksum = hashlib.sha256(canonical_bytes(conforming_unit)).hexdigest()
```
sathya Service B (builder) and any buyer re-check MUST use `canonical_bytes` verbatim. No pretty-printing, no trailing whitespace, keys sorted, compact separators, UTF-8.

---

## 7. Trace grammar (emitted in `trace[]`) [read: README + driver]

```
stream-open:<ref>:<payer>:<payee>:<rate>:<max_total>:<opened_tick>
tick:<ref>:<seq>:<rate>:<now_tick>
ack:<ref>:<seq>                                  (L1 only)
ack:<ref>:<seq>:<chunk_hex>:<declared_checksum>  (content gate L2/L3)
gate:<ref>:<seq>:pass|fail                        (content gate)
stream-close:<ref>:<seq>:<drained>:<close_tick>:<reason>
```
Invariant carried from PR #61: `billed <= rate * verified_units`; four adversarial validators reconcile billed-vs-verified FROM THE TRACE, not the plugin's own accounting. [read]

---

## 8. Out of scope by design (never reach the verifier)

quantity - grade - date - field/op/value operators - schemas - value bounds. All business judgment happens UPSTREAM in sathya Service B's `conforms()` and is frozen into the committed hash. The verifier proves identity/integrity/delivery only. [design]

---

## 9. Signing tiers (one flag: `attestor`)

- **hash-only** (SHIP FIRST): bind to `ref`=`trace_sha256`; no fulfillment signature; `attestation` omitted; `verdict_signature` null.
- **signed**: B co-signs a delivery attestation with a NON-PAYEE Ed25519 key; verifier checks it against its trusted-pubkey allow-list BEFORE releasing; verifier returns `verdict_signature`. Uses in-tree `cryptography>=42`. [read]
- **zkpret / vlei**: SAME seam, stronger proof. OUT OF SCOPE now -> "contact ChainAIM".

Signature VERIFICATION against a published/allow-listed pubkey - not key-matching. Machine-to-machine; no judge/human key step. [design]

---

## 10. Change control

This contract is FROZEN at v1.0. Any change (new field, shape change, criterion semantics) requires a version bump and a note here. Both tracks may now build in parallel against v1.0 with no further coordination.

### Open, still [carried] - verify before writing the signing/attestor files (AI-side, not a freeze blocker)
- PR #47 emitter Ed25519 signing details (Service A wrapper).
- PR #61 fork root `LICENSE` file (Apache-2.0 confirmed via pyproject + SPDX headers, not root LICENSE). [read: gates.py SPDX header = Apache-2.0]
