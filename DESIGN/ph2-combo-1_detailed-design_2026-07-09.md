# Phase-2 Combo — Detailed Design (ph2-combo-1)
**Date:** 2026-07-09
**Companion to:** `ph2-combo-1_session-log_2026-07-09.md` (locked decisions) — read that first.
**Scope of this doc:** the buildable design that lets us implement *many* Category-A and Category-B use cases on one generic engine, composed over HTTP, observable end-to-end from plain OpenClaw with **zero judge action**. No code here; design only.

> Grounding tags: **[read]** verified in code this session · **[carried]** from prior chats, not re-verified · **[design]** decision from the session log · **[new]** design decision introduced in THIS doc (flag for sign-off).

---

## 0. Current on-disk state (verified this session) [read]

| Repo | Path | State now |
|---|---|---|
| nisha `-ext` (settlement verifier) | `...\FINAGENTS1\chainaim-outcome-verified-settlement-ext` | **EMPTY / greenfield** — nothing built yet |
| sathya negotiation-services | `...\FINAGENTS1\chainaim-negotiation-services` | Only **Service A** (`chainaim-agent-negotiation-certifier`: `app.py`, `pyproject.toml`, `scenarios/*4attr*.yaml`, `SKILL.md`, `smoke.py`) + `DESIGN/` |

Consequence: **everything is additive.** nisha is all-new; sathya gets one new service + this design doc. **Service A is not edited (0 changes).** The frozen PR #47 / PR #61 forks are import-only.

---

## 1. The judged property (design north star) [read: Service A app.py + SKILL.md]

Service A already encodes the winning pattern; we copy it exactly:

- All scenario data lives **server-side** (`GET /demo/... ` says "data is server-side").
- The service returns a `display` string (a pre-formatted human-readable transcript).
- The SKILL.md `## How the agent should use this` tells OpenClaw to **print the `display` field verbatim**.
- Result: a judge pastes the skill into vanilla OpenClaw, types **one line**, and observes the whole transcript. **No human input, no clicking, no keys.** [read]

Everything below preserves this. The composed demo endpoint does the A→biz→verifier chain **server-side** and returns one combined `display`, so the judge experience is identical to Service A: one line in, transcript out.

---

## 2. Architecture — 3 parts, 2 repos, meet only over HTTP

```
                        ┌─────────────────────────────────────────────┐
                        │  OpenClaw agent (judge types ONE line)       │
                        └───────────────────────┬─────────────────────┘
                                                │ 1 HTTP call
                                                ▼
   REPO: sathya/chainaim-negotiation-services                REPO: nisha/chainaim-outcome-verified-settlement-ext
   ┌──────────────────────────────┐   ┌───────────────────────────────┐   ┌──────────────────────────────────┐
   │ Service A                    │   │ Service B                     │   │ settlement-verifier              │
   │ negotiation-certifier        │   │ deal-to-settlement            │   │ (generic, use-case AGNOSTIC)     │
   │ EXISTS, unchanged            │   │ NEW — HTTP orchestrator +     │   │ NEW                              │
   │                              │   │ biz-rule + use-case packs     │   │                                  │
   │ POST /certify ──────────────►│   │                               │   │ POST /settle/open                │
   │   → cert{trace_sha256}       │◄──┤ (server-side) calls A         │   │ POST /settle/advance (per unit)  │
   │ GET  /pubkey                 │   │ builds committed artifact+hash│──►│ POST /settle/close               │
   │                              │   │ signs delivery attestation    │   │ GET  /pubkey  /verify  /demo/... │
   └──────────────────────────────┘   │ POSTs units to verifier ──────┼──►│ imports PR #61 (ONLY fork import)│
                                       └───────────────────────────────┘   └──────────────────────────────────┘
        imports PR #47 fork (its own)      imports NO fork (v1) [new]            imports PR #61 fork
```

**The three parts:**
1. **Service A — negotiation-certifier (sathya, EXISTS).** Emits the hash-committed cert; `trace_sha256` = settlement `task_id`. Untouched. [read]
2. **Service B — deal-to-settlement (sathya, NEW).** The biz brain + the composer. Holds the biz-rule layer and the pluggable **use-case packs**; orchestrates A and the verifier over HTTP; signs the delivery attestation. **Imports no `nest-core` fork in v1** (pure HTTP + plain-Python artifact builder) → sidesteps the collision entirely. [new]
3. **settlement-verifier (nisha, NEW).** The generic engine. Imports PR #61 (`OutcomeVerifiedSettlement` + `artifact_match`/`checksum`/`ack_received`), runs L1/L2/L3, releases per-tick, emits trace, signs verdict. **Knows nothing about business.** [design]

**Why B imports no fork in v1 [new — flag]:** B consumes A's *output* over HTTP, not A's code (confirmed in NANDA-Neg-Sub-32: "B needs A's output, not A's code"). The committed artifact is canonical JSON → `sha256`, buildable with stdlib (`json` + `hashlib`), so B needs neither PR #47's nor PR #61's `nest-core`. This makes the "two repos share no code" story literally true and removes any `nest-core` collision risk. (Importing PR #61's `json_schema` for prettier shape-error messages is a labeled *follow-up*, not v1 — and even then it's collision-free because B imports zero other fork.)

---

## 3. The generic settlement-verifier (nisha) — responsibilities

Use-case-agnostic. Given the frozen contract it: opens a metered stream (rate, cap) bound to `ref`, runs each unit through **L1 ack → L2 checksum → L3 `artifact_match`**, releases `rate` per passing unit while `billed ≤ rate × verified`, closes deterministically, emits the trace, and signs its verdict. It calls `artifact_match` **directly** (like the b7 tests) — no scenario YAML, no PR #61 edit. [design; artifact_match/checksum behavior — read]

**Endpoints (mirror Service A house shape):**

| Method + path | Purpose |
|---|---|
| `GET /health` | liveness |
| `GET /skill.md` | serves its own generic SKILL.md verbatim |
| `GET /pubkey` | the verifier's Ed25519 verdict-signing public key |
| `GET /demo/settlement` | describes the server-side self-contained demo (match vs mismatch) |
| `POST /settle/open` | open a stream: `{ref, rate, max_total, committed_reference, attestor}` |
| `POST /settle/advance` | submit one unit `{ref, unit, attestation?}` → gate runs → settle or refuse |
| `POST /settle/close` | `{ref}` → final receipt + trace + verdict signature |
| `POST /verify` | offline re-check of a returned receipt/trace (verdict-signature check in `signed` tier) |

**Self-contained demo (nisha's guaranteed deliverable, runs without sathya) [design]:** `GET /demo/settlement` opens a stream with a committed `expected_sha256`, advances a **matching** unit (settles per-tick), then a **swapped/corrupted** unit (L2 or L3 fail → closes, remainder unspent), returns the `display` transcript + receipt. This alone is nisha's ≥1 submittable skill.

---

## 4. The frozen verifier contract (freeze BEFORE either side builds) [design]

**`POST /settle/open` — IN**
```
ref            : str      # == cert provenance.trace_sha256 (binds settlement to the exact deal)
rate           : int      # price released per verified unit
max_total      : int      # spending cap (remainder stays unspent)
attestor       : str      # "hash-only" | "signed"   (tier flag; default hash-only)
committed_reference:
    criterion      : "artifact_match" | "checksum" | "ack_received"
    task_id        : str            # == ref (embedded in payloads for the task_id check)
    expected       : <see §4.1 open decision>   # the committed hash(es)
```

**`POST /settle/advance` — IN (one unit)**
```
ref            : str
unit           : { seq:int, payload_hex:str, declared_checksum:str|null }
attestation    : { signer_pubkey:str, sig:str }   # REQUIRED only when attestor="signed"
```

**OUT (advance + close)**
```
per_unit  : [ { seq, verdict:"pass"|"fail", reason } ]
settled_total     : int
remainder_unspent : int
trace     : [ str ]        # grammar from session-log §6
verdict_signature : str|null   # nisha's Ed25519 sig over receipt+trace (signed tier)
display   : str            # pre-formatted transcript for OpenClaw to print verbatim
```

`UnitContext` the verifier builds per unit (fields verified): `ref, seq, ack_received, chunk(bytes), declared_checksum`. **Absent by design:** quantity / grade / date / operators — those never reach nisha. [read]

### 4.1 OPEN DECISION to resolve at freeze [new — needs your call]
`gates.artifact_match` compares `sha256(chunk)` to a committed hash (+ optional `task_id`-in-payload check). For a stream whose units carry **different** payloads, one `expected_sha256` can't match them all. Two shapes:

- **(a) single-artifact stream** — one `expected_sha256`; every unit must deliver that same artifact. Matches nisha's self-contained demo literally. Simplest.
- **(b) per-seq map** — `expected: { "8": "<sha>", "9": "<sha>", ... }`; each unit checked against its own committed hash. Needed for real multi-unit deals (invoice lines, per-day FX).

**Recommendation [new]:** ship the contract as **(b) with (a) as the degenerate 1-entry case** — `expected` is always a `{seq: sha256}` map; a single-artifact demo just has one entry. One shape, both behaviors, no engine change later. Confirm and I'll lock it.

---

## 5. The biz layer + use-case pack model (sathya Service B) — how "many use cases" happens

This is the 80/20 from session-log §9 made concrete. Service B owns a **use-case registry**; each use case is a **pack** = *one predicate + one data file* (plus a short SKILL.md snippet). Adding a use case touches **2 files and no engine.** [design]

**`UseCasePack` protocol (what every pack implements) [new]:**
```
name            : str
category         : "A_self_verifying" | "B_attestor_needed"
attestor_tier    : "hash-only" | "signed"           # A→hash-only, B→signed
terms()          -> negotiated terms (or pulls from A's cert)
deliver()        -> [ raw delivery units ]           # server-side demo data, incl. one honest-but-wrong
conforms(unit, terms) -> (bool, reason)              # THE business predicate (grade/qty/date/schema)
build_artifact(unit)  -> bytes                       # canonical JSON of the CONFORMING unit
                                                     # sha256(bytes) = the committed hash
skill_snippet()  -> str                              # narrative lines for the composed display
```

Flow inside B for a use case:
1. (server-side) `POST A:/certify` → cert, `task_id = trace_sha256`.
2. For each demo unit: `conforms()` decides yes/no (this is where "grade-A, on time, 500 units" is judged — upstream, per the core realization).
3. Conforming units → `build_artifact()` → canonical bytes → `sha256` → committed `{seq: hash}` map.
4. B signs a **delivery attestation** (non-payee key) over the delivery receipt (only used in `signed` tier).
5. `POST verifier:/settle/open {ref=task_id, rate, max_total, committed_reference, attestor=tier}`.
6. `POST verifier:/settle/advance` per unit (deliver the actual bytes; the wrong unit delivers non-conforming bytes → its `sha256` ≠ committed → **L3 fail**; a corrupted unit → **L2 fail**).
7. `POST verifier:/settle/close` → receipt.
8. B assembles a combined `display` (negotiation cert + settlement transcript, both under one `trace_sha256`).

---

## 6. Category-A and Category-B use cases (what we can implement) [design + carried]

Same engine, same code path; the **only** difference is `attestor_tier` (a flag) and the pack's `conforms()` predicate. Ship Category A first (self-verifying — buyer recomputes the hash, no external attestor).

| # | Use case | Category | `conforms()` checks | Attestor | Ship |
|---|---|---|---|---|---|
| 1 | **Invoice / dynamic-discount settlement** | A self-verifying | invoice fields + discount math conform to negotiated terms; canonical JSON | hash-only | first |
| 2 | **Verified FX / rate-fed settlement** (original ChainAIM) | A self-verifying | delivered rate == committed reference bytes for `(ref,seq)` | hash-only | first |
| 3 | **Agent-harness outcome-verified settlement** (sharpest) | A self-verifying | response conforms to committed spec/schema; looping/hallucinating unit fails → can't bill tokens | hash-only | first |
| 4 | **Supply-chain milestone pay-on-verified-delivery** | B attestor | physical milestone attested (grade/qty/date) → signed receipt | signed (Ed25519) | after A |
| 5 | **Parametric insurance payout** | B attestor | trigger event attested by oracle/notary key | signed (Ed25519) | after A |

**Cost to add use case N+1:** one `usecases/<name>.py` + one `usecases/data/<name>_demo.json`. No change to the engine, to Service A, or to the verifier. [design]

**Category B seam [design]:** `signed` tier = B signs the delivery attestation with a **non-payee** key; the verifier checks that signature against its trusted-pubkey allow-list **before** releasing. Future `zkpret`/`vlei` reuse the identical seam (out of scope now → "contact ChainAIM").

---

## 7. Trust & signing across HTTP [design]

- Every service exposes `GET /pubkey` + carries a small **trusted-pubkey allow-list**; each declares what it signs and whose signature it checks before acting.
- **Three signatures, composition-level:** (1) cert sig — A's wrapper; (2) delivery-attestation sig — B's non-payee key (the Gap-2 sig); (3) verdict sig — verifier signs receipt+trace for offline `/verify`.
- It is **signature verification against a published/allow-listed pubkey**, not "key matching."
- **Attestor tiers as one flag:** `hash-only` (bind to `trace_sha256`, no fulfillment sig — SHIP FIRST) → `signed` (Ed25519 co-signed receipt) → `zkpret`/`vlei` (same seam, out of scope). All reuse in-tree `cryptography>=42`. Machine-to-machine; **no judge/human key step.** [design; cryptography in-tree — read]
- Mirror Service A's convention exactly: the stronger tier is a **labeled hook** (Service A ships `signature:null`, `cert_trust:"hash-only"`, with `--cert-trust=signed` as a documented not-yet-implemented follow-up). We do the same for `--attestor`. [read]

---

## 8. Composition & the OpenClaw "judges observe only" flow [read pattern + design]

**One-line judge experience (identical to Service A):**
```
GET  B:/demo/deal?usecase=invoice     # server-side runs the WHOLE chain, returns combined display
```
Server-side inside `/demo/deal`: B calls `A:/demo/negotiation` + `A:/certify`, builds the artifact, calls `verifier:/settle/open|advance|close`, and returns one `display`. The agent prints `display` verbatim. Judge does nothing else.

**Programmatic endpoints (for by-value / by-reference composition):**

| Method + path (Service B) | Purpose |
|---|---|
| `GET /health`, `GET /skill.md`, `GET /pubkey` | house trio |
| `GET /demo/deal?usecase=<name>` | full server-side A→B→verifier chain → combined `display` |
| `POST /deal` | run negotiation (via A) → return settled deal + cert `{task_id}` |
| `POST /settle/open`·`/advance`·`/close` | thin pass-throughs binding units to `task_id`, calling the verifier |
| `POST /verify` | combined check: frontier-optimal (A) **and** paid-for-verified (verifier), same hash |

Two ingest modes (both cheap, support both): **by value** (cert JSON pasted into B's body — `curl`-testable, self-contained) and **by reference** (B fetches `A:/cert/{task_id}` — nicer for the agent-chaining demo). [carried]

---

## 9. Import model & the one-fork rule [read + new]

- **nisha core** imports **PR #61 fork only** (`nest-core` + `nest-plugins-reference`), via `[tool.uv.sources]` LOCAL(editable)/GITHUB(`git`+`rev=<SHA>`) toggle. SHA-pinned for deploy. [read]
- **Service A** imports **PR #47 fork only** (already set up this way). [read]
- **Service B** imports **no fork** in v1 (HTTP + stdlib artifact builder). [new]
- ⇒ No two `nest-core`s ever share an interpreter. Collision structurally impossible. [design]
- Do **not** run PR #61's sim driver in the live service; import the plugin + gate functions and drive them directly. [read]

---

## 10. FILE INVENTORY — counts (no code written yet)

**Everything is NEW or ADDITIVE. Files CHANGED in existing code = 0** (Service A untouched; both forks import-only).

### nisha `-ext` (greenfield → all new): ~18 files
| Group | Files | Count |
|---|---|---|
| `packages/core/` package | `pyproject.toml`, `__init__.py`, `contract.py`, `engine.py`, `gates.py`, `trace.py`, `attestor.py`, `signing.py` | 8 |
| `services/settlement-verifier/` | `app.py`, `SKILL.md`, `pyproject.toml`, `smoke.py` | 4 |
| verifier demo data | `demo_data/committed_reference.json`, `delivery_good.json`, `delivery_bad.json` | 3 |
| repo root | `README.md`, `LICENSE` (Apache-2.0), `.gitignore` | 3 |
| **nisha total** | | **18 new / 0 changed** |

### sathya negotiation-services (add one service + this doc): ~17 files
| Group | Files | Count |
|---|---|---|
| Service B shell | `app.py`, `SKILL.md`, `pyproject.toml`, `smoke.py`, `attestor.py` | 5 |
| use-case framework | `usecases/__init__.py` (registry), `usecases/base.py` (protocol) | 2 |
| use-case packs | `invoice.py`, `fx_rate.py`, `agent_harness.py`, `supply_chain.py`, `parametric_insurance.py` | 5 |
| demo data | `usecases/data/*_demo.json` (one per pack) | 5 |
| design doc | `DESIGN/ph2-combo-1_detailed-design_2026-07-09.md` (this file) | 1 |
| **sathya total** | | **17 new / 0 changed** (Service A = 0 changes) |

**Grand total: ~35 new files, 0 files changed.** After the first use case, each additional use case = **+2 files** (`usecases/<name>.py` + `data/<name>_demo.json`).

---

## 11. Project structure (target)

```
chainaim-outcome-verified-settlement-ext/            (nisha; greenfield)
├── LICENSE                      # Apache-2.0 (imports Apache-2.0 PR #61)
├── README.md
├── .gitignore
├── packages/
│   └── core/
│       ├── pyproject.toml       # [tool.uv.sources] PR #61 fork, SHA-pinned
│       └── src/chainaim_settlement_core/
│           ├── __init__.py
│           ├── contract.py      # pydantic: SettleOpenIn, UnitIn, CommittedReference, Verdict, Receipt
│           ├── engine.py        # imports OutcomeVerifiedSettlement; per-tick release loop
│           ├── gates.py         # imports artifact_match/checksum/ack_received; gate runner
│           ├── trace.py         # trace emitter (grammar = session-log §6)
│           ├── attestor.py      # tiers hash-only|signed; verify attestation vs allow-list
│           └── signing.py       # Ed25519 keygen + verdict signing
└── services/
    └── settlement-verifier/
        ├── app.py               # FastAPI; house shape; imports packages/core
        ├── SKILL.md             # generic verifier skill (print `display` verbatim)
        ├── pyproject.toml       # core (editable) + PR #61 fork (SHA)
        ├── smoke.py
        └── demo_data/
            ├── committed_reference.json
            ├── delivery_good.json
            └── delivery_bad.json

chainaim-negotiation-services/                        (sathya)
├── DESIGN/
│   ├── ph2-combo-1_session-log_2026-07-09.md         # exists
│   └── ph2-combo-1_detailed-design_2026-07-09.md     # this doc (new)
└── services/
    ├── chainaim-agent-negotiation-certifier/         # Service A — EXISTS, UNCHANGED
    │   ├── app.py  pyproject.toml  SKILL.md  smoke.py
    │   └── scenarios/…4attr….yaml
    └── chainaim-deal-to-settlement/                  # Service B — NEW
        ├── app.py               # FastAPI orchestrator; server-side A→verifier chain
        ├── SKILL.md             # composed deal-to-settlement narrative
        ├── pyproject.toml       # NO fork import (v1): fastapi, httpx, cryptography
        ├── smoke.py
        ├── attestor.py          # delivery-attestation signing (non-payee key) + /pubkey
        └── usecases/
            ├── __init__.py      # registry: name -> pack
            ├── base.py          # UseCasePack protocol
            ├── invoice.py            # Cat A
            ├── fx_rate.py            # Cat A
            ├── agent_harness.py      # Cat A (sharpest)
            ├── supply_chain.py       # Cat B (attestor=signed)
            ├── parametric_insurance.py  # Cat B (attestor=signed)
            └── data/
                ├── invoice_demo.json
                ├── fx_rate_demo.json
                ├── agent_harness_demo.json
                ├── supply_chain_demo.json
                └── parametric_insurance_demo.json
```

---

## 12. Build order (AI-can-do vs Manual) — parallelizable

**AI can do (I execute in-repo when you say go, one contract-freeze gate first):**
- Freeze the contract (§4) once §4.1 is decided.
- nisha track: scaffold `packages/core` (import PR #61) → `engine.py`/`gates.py`/`trace.py` → `settlement-verifier/app.py` → self-contained `/demo` → `smoke.py`.
- sathya track: scaffold Service B shell → `usecases/base.py` + registry → invoice pack (Cat A) → `/demo/deal` server-side chain → add packs 2–5.
- Both tracks are independent after the contract freezes.

**Manual — you do this (I can't):**
- Create the two GitHub repos / push (I can prep the tree + commit messages).
- Get the PR #61 fork commit **SHA** to pin (from your `chainaim-nisha/nandatown` branch).
- Confirm forks are public (or add deploy token) for Render/Railway.
- Hosting + keep-warm for judging (cold-start kills judge probes).
- Paste hosted URLs back into each SKILL.md `## Base URL` + into OpenClaw.

I'll walk manual steps **one at a time** when we reach them.

---

## 13. Open decisions to resolve before/at contract-freeze (Rule 3)
1. **§4.1** — `committed_reference.expected` shape: single-artifact vs per-seq map. **Recommend: always a `{seq: sha256}` map** (single-artifact = 1 entry). — *needs your call*
2. **Service B fork imports** — confirm v1 = **no `nest-core` import** (stdlib artifact builder). If you'd rather reuse PR #61 `json_schema` for shape errors, that's a labeled follow-up (still collision-free). — *needs your call*
3. **Canonical JSON rule** — the exact serialization (sorted keys, separators, encoding) whose `sha256` = committed hash, so buyer/verifier recompute identically. **Recommend `json.dumps(obj, sort_keys=True, separators=(",",":")).encode("utf-8")`.** — *needs your confirm*
4. **[carried, not re-verified]** PR #47 emitter Ed25519 signing details; root `LICENSE` of PR #61 fork. Verify before relying.
5. Naming: `chainaim-deal-to-settlement` (Service B) — confirm or rename.

---

## 14. Immediate next step
Confirm §13.1–§13.3 (and the §4 contract). On confirm, I freeze the contract JSON and scaffold both tracks in parallel — no engine change, Service A untouched, forks import-only.
