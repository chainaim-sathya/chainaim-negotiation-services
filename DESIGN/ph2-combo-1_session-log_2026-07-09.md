# Phase-2 Combo — Session Log & Design Record
**Date:** 2026-07-09
**Next chat:** `ph2-combo-1`
**Source chats (pull both for full visibility via `conversation_search`):**
- THIS chat (PR #61 deep-dive + repo/architecture decisions) — search: "outcome verified settlement gates reference_match artifact_match repo split"
- `NANDA-Neg-Sub-32` (prior negotiation/settlement composition chat) — search: "NANDA-Neg-Sub-32 Service B deal-to-settlement trace_sha256"

> Grounding tags used below: **[read]** = verified in code this session · **[carried]** = from NANDA-Neg-Sub-32, not re-verified · **[design]** = decision made this session.

---

## 0. Repos & local paths

| Role | GitHub | Local path |
|---|---|---|
| **Settlement verifier (nisha)** — NEW repo | `github.com/chainaim-nisha/chainaim-outcome-verified-settlement-ext` | `C:\SATHYA\CHAINAIM3003\mcp-servers\FINAGENTS\FINAGENTS1\chainaim-outcome-verified-settlement-ext` |
| **Business + negotiation (sathya)** — biz lives here FOR NOW | `github.com/chainaim-sathya/chainaim-negotiation-services` | `C:\SATHYA\CHAINAIM3003\mcp-servers\FINAGENTS\FINAGENTS1\chainaim-negotiation-services` |
| **PR #61 fork (settlement engine, FROZEN — import only)** | `github.com/chainaim-nisha/nandatown` @ `hackathon/settlement-protocol-standards-eng-outcome-verified-settlement` | `C:\SATHYA\CHAINAIM3003\mcp-servers\FINAGENTS\FINAGENTS1\chainaim-nisha\nandatown` |
| **PR #47 fork (negotiation)** | `github.com/chainaim-sathya/nandatown` @ `hackathon/chainaim-sathya-nattr-comprehensive-negotiator` **[carried]** | (sathya fork, sibling) |

Biz will be separated into its own biz-services repo AFTER the hackathon; for now it goes in `chainaim-negotiation-services`. **[design]**

---

## 1. Two-repo split & ownership

- **nisha `-ext` = settlement verifier ONLY.** PR #61 stays frozen; this repo IMPORTS it, never edits it. Job: given `{delivered artifact, committed reference, rate, cap}` → run L1/L2/L3 as **delivery/integrity/identity** checks → release per-tick on match, close on mismatch, emit trace. **No business vocabulary** — no field/op/value, no schemas, no quantity/grade/date logic. **[design]**
- **sathya `chainaim-negotiation-services` = ALL business, for now.** Holds: negotiation+cert (Service A, exists — PR #47), the biz-rule layer, the composed deal-to-settlement orchestration, business `skill.md`s + demo data. **[design]**
- The two repos **share no code — they meet only over HTTP + a cert JSON.** nisha imports PR #61 fork; sathya imports PR #47 fork ⇒ **no `nest-core` collision** (disjoint interpreters/lockfiles). **[read: both pyprojects]**

---

## 2. Three layers

1. **Negotiation (sathya, PR #47):** produces the committed reference — cert with `trace_sha256`, bilaterally agreed. **[carried]**
2. **Biz-rule (sathya, in negotiation repo for now):** owns data model, rule language, operators, evaluation; takes real delivery + negotiated terms → computes "conforms: yes/no" → freezes the conforming delivery into a canonical artifact + hash. **[design]**
3. **Settlement verifier (nisha, `-ext`):** identity/integrity/delivery checks against the committed reference; releases per-tick; signs its verdict. **[design]**

---

## 3. Why nisha stays generic (CORE REALIZATION)

A `{field, op, value}` comparator **IS** business logic — it smuggles in a data model, an operator vocabulary, type/coercion semantics, and boolean composition. So business evaluation happens in **sathya's biz layer** and is **frozen into a hash**; nisha's L3 = **`artifact_match` against that committed hash** (pure identity).

**Honest consequence:** nisha's engine is **provenance/integrity-verified settlement, NOT business-semantics-verified**. The "500 grade-A on time" judgment is made upstream (sathya) and bound into the cert; nisha only proves the delivered thing equals the committed conforming artifact and is intact/delivered. **[design, grounded in `gates.py` purity — read]**

---

## 4. L1 / L2 / L3 (what the engine actually does) **[read: gates.py, driver, b7 tests]**

- **L1 `ack_received`** = delivered (something arrived).
- **L2 `checksum`** = intact (bytes match the seller's OWN declared checksum). Constant-time compare; no declared checksum ⇒ never settles.
- **L3** = conformance. Three criteria exist in `gates.py`:
  - `reference_match` — **WIRED**; checks `chunk == canonical_chunk(ref,seq)` = `f"{ref}#{seq}"`. This is a **mechanism proof / toy check**, NOT business content.
  - `json_schema` — shape only (required fields + types; **negative price PASSES** — value bounds are out of scope). **Written + unit-tested, NOT wired.**
  - `artifact_match` — matches delivered bytes against a hash the BUYER independently holds (`expected_sha256`) and/or a committed `task_id` in the payload. **Written + unit-tested, NOT wired.**
- **`EvaluatorGate`** composes `ChecksumGate` (require_integrity=True) then the criterion; integrity fail short-circuits. So an L3 pass = delivered AND intact AND conforming.
- **WIRING GAP is bypassed:** "not wired" only affects the scenario-YAML → `Gate.from_name` path. nisha's service **imports and calls `artifact_match` directly** (exactly like the b7 tests do) ⇒ **no PR #61 edit, no wiring needed.**
- Invariant nisha inherits: **`billed ≤ rate × verified units`**, remainder unspent, deterministic close. Four adversarial validators reconcile billed-vs-verified **from the trace**, never from the plugin's own `drained`/`_balances` accounting.
- **`json_schema` DECISION → sathya's side** (shape = data-model = business). Malformed payload won't match the committed hash anyway; sathya uses `json_schema` to build/validate the artifact and give readable error reasons; nisha uses the hash to prove identity. **NO PR #61 collision** — you import, never edit; even a fallback where nisha imports `json_schema` directly is collision-free. **[design + read]**

---

## 5. Import model **[read: Service A pyproject, PR #61 pyproject]**

- **Import, DON'T vendor** — matches Service A's established pattern.
- Each service's `pyproject.toml` uses a `[tool.uv.sources]` LOCAL (editable path) / GITHUB (`git` + **`rev=<SHA>`**, not branch) toggle.
- nisha's services pin **nisha's PR #61 fork** (`nest-core` + `nest-plugins-reference`), SHA-pinned for deploy.
- Confirmed: settlement plugin is an entry point (`nest_plugins_reference.payments.outcome_verified_settlement:OutcomeVerifiedSettlement`); repo is **Apache-2.0**; **`cryptography>=42` (Ed25519) is already a dependency** in `nest-plugins-reference`.
- **DO NOT run PR #61's sim driver / scenario runner in the live service.** The driver (`scenarios_builtin/outcome_verified_settlement.py`) is a discrete-event SIMULATION (StateMachineAgents, simulated clock, synthetic `canonical_chunk` payloads, ledger = in-process integer balances). Import the **plugin + gate functions** and drive them directly.

### Key import symbols
```python
from nest_plugins_reference.payments.outcome_verified_settlement import OutcomeVerifiedSettlement
from nest_core.scenarios_builtin.gates import UnitContext, artifact_match, json_schema, reference_match
```

---

## 6. THE VERIFIER CONTRACT (freeze this FIRST — ~10 min, unblocks both people)

**Input** (sathya biz layer → nisha verifier, per settlement):
- `ref` — stream id; **bind to the cert `trace_sha256`** so settlement is tied to the exact deal.
- `rate`, `max_total` — meter (price-per-unit, cap).
- `units`: `[{ seq, payload_hex, declared_checksum }, ...]`.
- `committed_reference`: `{ criterion: "artifact_match", expected_sha256, task_id }` (or `"checksum"` for L2-only, `"ack_received"` for L1-only).

**Output** (nisha → sathya):
- per-unit `{ seq, verdict: pass|fail, reason }`
- `settled_total`, `remainder_unspent`
- `trace` (lines: `stream-open / tick / ack / gate:pass|fail / stream-close`)

**Absent by design:** quantity/grade/date/operators. **[design; shapes grounded in `UnitContext`/`Verdict` — read]**

### `UnitContext` fields (read) — how nisha builds each unit
`ref:str, seq:int, ack_received:bool, chunk:bytes, declared_checksum:str|None`

### Trace grammar (read)
```
stream-open:<ref>:<payer>:<payee>:<rate>:<max_total>:<opened_tick>
tick:<ref>:<seq>:<rate>:<now_tick>
ack:<ref>:<seq>                                  (L1)
ack:<ref>:<seq>:<chunk_hex>:<declared_checksum>  (content gate L2/L3)
gate:<ref>:<seq>:pass|fail                        (content gate)
stream-close:<ref>:<seq>:<drained>:<close_tick>:<reason>
```

---

## 7. Signing — three signatures, planned at the COMPOSITION level in skill.md

1. **Cert signature** — sathya's negotiation wrapper signs the cert (Ed25519). **[carried]**
2. **Delivery-attestation signature** — sathya's biz layer signs the delivery receipt with a **NON-PAYEE** key (buyer/notary). This is the **Gap-2** signature.
3. **Verdict signature** — nisha signs her receipt + trace for offline `/verify`.

- **nisha verifies** the attestation signature (authenticity check — legitimately hers) + the hash binding, then releases. She never signs/interprets business facts.
- **Composition-level in skill.md:** each service exposes `GET /pubkey`, carries a small **trusted-pubkey allow-list**, and declares what it signs + whose signature it checks before acting.
- **Locked correction:** it is **signature verification against a published/allow-listed public key**, NOT "matching keys." (Matching keys proves key identity, not message authenticity.)
- **`--attestor` tiers:** `hash-only` (bind to `trace_sha256`, no fulfillment sig — SHIP FIRST) → `signed` (Ed25519 co-signed receipt, ~30–45 min) → `zkpret`/`vlei` (SAME seam, stronger proof — **OUT OF SCOPE now — "contact ChainAIM"**). All reuse in-tree `cryptography`; machine-to-machine, **no human/judge key step**.

---

## 8. Two independence gaps (the spine — why 47→61)

- **Gap 1 — criterion independence** (who set the acceptance rule): SOLVED by 47→61. Cert is pre-committed, bilateral, hash-bound.
- **Gap 2 — evidence independence** (who attests delivery met the rule): cert alone does NOT solve it. **Fully sufficient only when the deliverable is SELF-VERIFYING** (invoice-conforms-to-hash, answer-conforms-to-schema — buyer can recompute). Physical/subjective delivery needs an **independent attestor** → `--attestor` tiers → eventually ZK-PRET/vLEI (which tie back to vLEI OOR delegation; out of scope now). **[design]**

---

## 9. Common vs custom (~80/20)

- **Common (nisha `packages/core`, build ONCE):** settlement loop (import PR #61), gate runner, cert binding, trust/attestor tiers, service shell, trace emitter, generic `artifact_match`.
- **Custom (sathya):** business predicates + rule language + terms/demo data + business `skill.md`s. New use case = **one predicate + one data file**, no engine change.

---

## 10. skill.md use cases (layman) — start with SELF-VERIFYING ones

- Supply-chain milestone **pay-on-verified-delivery**.
- **Verified FX / rate-fed settlement** (the original ChainAIM service).
- **Invoice / dynamic-discount settlement** (ties to existing DD work).
- Parametric insurance payout.
- **Agent-harness outcome-verified settlement (SHARPEST):** bill an LLM/agent harness ONLY for responses meeting the committed spec; a wasteful/hallucinating/looping harness fails the gate and **cannot demand payment for tokens** that didn't clear the bar. Quality-correctness needs an independent grader (interface it; simple default now).

---

## 11. Deliverables / constraint

- **nisha's ≥1 submittable use case = the `settlement-verifier` service ITSELF**, demoed self-contained: committed `expected_sha256` + a matching delivery (settles per-tick) vs a swapped/corrupted one (fails, closes, remainder unspent), printing trace + receipt. **Runs WITHOUT sathya up.**
- **Composed deal-to-settlement** = the bonus story; lives in sathya's negotiation repo for now; calls nisha's verifier over HTTP; binds to cert `trace_sha256` (which **doubles as the settlement task_id** — **[carried]**).

---

## 12. Layout

```
chainaim-outcome-verified-settlement-ext/            (nisha; C:\...\FINAGENTS1\chainaim-outcome-verified-settlement-ext)
  packages/core/                 # imports PR #61 (SHA-pinned); gate runner; trace; release loop; signing
  services/settlement-verifier/  # app.py + SKILL.md (generic) + /demo (match vs mismatch) + smoke.py + pyproject

chainaim-negotiation-services/                        (sathya; C:\...\FINAGENTS1\chainaim-negotiation-services)
  services/chainaim-agent-negotiation-certifier/      # EXISTS (PR #47 cert, Service A)
  services/<biz-rule + deal-to-settlement>/           # rule eval, build committed artifact, sign attestation, call nisha over HTTP
  DESIGN/                                             # this log
```

Every service ships the house trio: `GET /health`, `GET /skill.md`, `GET /pubkey`, plus `GET /demo/...` (server-side scenario; judge types one line) and `POST /verify`. **Judge invariant:** no endpoint success depends on a human. **[carried]**

---

## 13. Carried facts from NANDA-Neg-Sub-32 (not re-verified this session) **[carried]**

- Certificate `provenance.trace_sha256` = content hash of the agreed deal; **doubles as the settlement `task_id`**.
- Competitive thesis: Simon's is the only negotiation skill on the registry (2-attr price+deadline, observed-bids Pareto, signed cert). Edge = generic-N (3/4-attr) **feasible-frontier** certificate (proves no *possible* deal beats it) + a **composed negotiate→settle** service Simon has no 2nd PR to build.
- #47 and #61 are **disjoint entry points** but both fork `nest-core`; can't install both `nest-core`s in one env → resolved by **B consumes A's cert over HTTP** (each service imports exactly one fork).
- Trust model: `--cert-trust` flag, `hash-only` first then `signed` (Ed25519, A signs on startup, B verifies via `/pubkey`). Signing lives in A's SERVICE WRAPPER; PR #47 emitter stays byte-frozen/deterministic.
- Pin forks by **commit SHA**, not branch. Confirm forks are public (or deploy token) for Render builds.
- Watch **Render/Railway free-tier cold-start** — judges' probes mark dead links; budget keep-warm for judging.

---

## 14. Files READ this session (paths + what each contains)

- `...\chainaim-nisha\nandatown\packages\nest-plugins-reference\nest_plugins_reference\payments\outcome_verified_settlement.py` — the **payment ledger** plugin (open_stream/advance/close_stream; spending-bound only; NO gate logic).
- `...\payments\README_outcome_verified_settlement.md` — plugin design doc (L1/L2/L3 ladder, 4 validators, threat model, trace grammar).
- `...\nest-core\nest_core\scenarios_builtin\gates.py` — **the gates**: `UnitContext`, `Verdict`, `Gate.from_name`, `AckReceivedGate`, `ChecksumGate`, `EvaluatorGate`, `_CRITERIA` (only `reference_match` wired), `reference_match`, `json_schema`, `artifact_match`, `canonical_chunk`.
- `...\nest-core\tests\test_outcome_verified_settlement_b7_criteria.py` — unit tests proving `json_schema`/`artifact_match` real but standalone (not wired).
- `...\nest-core\nest_core\scenarios_builtin\outcome_verified_settlement.py` — the **sim driver** (buyer/seller StateMachineAgents; how UnitContext is populated; factory reads `task.config`).
- `...\chainaim-nisha\nandatown\packages\nest-plugins-reference\pyproject.toml` — confirms importability, Apache-2.0, entry point, `cryptography>=42`.
- `...\chainaim-negotiation-services\services\chainaim-agent-negotiation-certifier\pyproject.toml` — Service A import pattern (uv.sources LOCAL/GITHUB toggle, sathya PR #47 fork).
- `...\chainaim-negotiation-services\services\chainaim-agent-negotiation-certifier\` tree — app.py, SKILL.md, scenarios/, smoke.py, uv.lock (house style).

---

## 15. Open items (NOT verified this session — Rule 3)

1. **PR #47 emitter** — "cert is bilateral + Ed25519-signed via wrapper" is [carried], not re-read. Reopen `nest_core/negotiation_certificate*` + Service A `app.py` if you want it nailed.
2. **Root `LICENSE`** — Apache-2.0 confirmed via pyproject + SPDX headers, not the root LICENSE file.
3. **Service A `app.py`** — house FastAPI shape from prior-chat notes, not read line-by-line this session.
4. Whether the deal-to-settlement demo narrative is negotiation-led (already hosting biz/B in sathya's repo, so consistent).

---

## 16. IMMEDIATE NEXT STEP
Freeze the **verifier contract JSON** (§6). Then, in parallel:
- **nisha:** build `packages/core` (import PR #61) + `services/settlement-verifier` + the self-contained match/mismatch `/demo`.
- **sathya:** build the biz-rule + deal-to-settlement service (rule eval → build committed artifact/hash → sign attestation → POST to nisha's verifier; consume Service A's cert for the hash binding).
