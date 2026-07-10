# Phase-2 Combo — Architecture (Visual) — ph2-combo-1
**Date:** 2026-07-09
**Companions:** `ph2-combo-1_session-log_2026-07-09.md` (locked decisions) · `ph2-combo-1_detailed-design_2026-07-09.md` (file inventory + contract).
**This doc:** the architecture in text diagrams only. No code.

Legend:  `[EXISTS]` on disk today · `[NEW]` to build · `===>` HTTP · `-->` in-process call · `<sig>` Ed25519 signature · `#hash` sha256 binding.

---

## 1. System context — who talks to what

```
                                   +---------------------------------------------+
                                   |            JUDGE (human)                    |
                                   |   types ONE line, then only observes        |
                                   +----------------------+----------------------+
                                                          | pastes SKILL.md, one prompt
                                                          v
                                   +---------------------------------------------+
                                   |      OpenClaw agent (plain vanilla)         |
                                   |  reads SKILL.md -> calls ONE endpoint ->    |
                                   |  prints the `display` field VERBATIM        |
                                   +----------------------+----------------------+
                                                          | GET /demo/deal?usecase=...  (===> HTTP)
                                                          v
   +-----------------------------------------------------------------------------------------------+
   |                        THE COMPOSED RAIL  (all orchestration server-side)                     |
   |                                                                                               |
   |   Service B  ===> Service A          Service B  ===> settlement-verifier                      |
   |   (deal-to-settlement)               (deal-to-settlement)                                      |
   |        gets the cert                      drives L1/L2/L3 settlement                           |
   +-----------------------------------------------------------------------------------------------+
```

Key property: **no endpoint success depends on a human.** The judge's single line triggers a
fully server-side chain; everything returns as one printable transcript (mirrors Service A,
verified in its `app.py` / `SKILL.md`).

---

## 2. Container view — 2 repos, 3 services, isolated forks

```
 REPO A: chainaim-negotiation-services (sathya)          REPO B: chainaim-outcome-verified-settlement-ext (nisha)
 +-----------------------------------------------+       +----------------------------------------------------+
 |                                               |       |                                                    |
 |  +------------------------+  +--------------+ |       |   +------------------------------------------+     |
 |  | Service A              |  | Service B    | |       |   | settlement-verifier            [NEW]      |     |
 |  | negotiation-certifier  |  | deal-to-     | |       |   | (generic, use-case AGNOSTIC)             |     |
 |  |            [EXISTS]     |  | settlement   | |       |   |                                          |     |
 |  |                        |  |      [NEW]   | |       |   |  app.py  (FastAPI house shape)           |     |
 |  |  /certify /cert/{id}   |<-+--===> (HTTP) | |       |   |    GET  /health /skill.md /pubkey        |     |
 |  |  /verify /pubkey       |  |  usecases/   | |=====> |   |    GET  /demo/settlement                 |     |
 |  |                        |  |   registry   | |(HTTP) |   |    POST /settle/open                     |     |
 |  |  imports PR #47 fork   |  |   +5 packs   | |       |   |    POST /settle/advance                  |     |
 |  +-----------+------------+  |  attestor.py | |       |   |    POST /settle/close                    |     |
 |              |               +------+-------+ |       |   |    POST /verify                          |     |
 |              |                      |         |       |   |                                          |     |
 |              | imports NO fork (v1) |         |       |   |  packages/core/  --> imports PR #61      |     |
 |              | stdlib artifact bld  |         |       |   |    engine . gates . trace . attestor .   |     |
 |              v                      v         |       |   |    signing . contract                    |     |
 |        +--------------+    +--------------+   |       |   +--------------------+---------------------+     |
 |        | PR #47 fork  |    |  (none)      |   |       |                        | imports (SHA-pinned)      |
 |        | nest-core    |    |              |   |       |                        v                           |
 |        +--------------+    +--------------+   |       |            +--------------------------+            |
 |                                               |       |            | PR #61 fork              |            |
 |  DESIGN/  session-log . detailed-design .     |       |            | nest-core +              |            |
 |           architecture (this)      [EXISTS]   |       |            | nest-plugins-reference   |            |
 +-----------------------------------------------+       |            | (FROZEN, import-only)    |            |
                                                         |            +--------------------------+            |
                                                         +----------------------------------------------------+

 FORK ISOLATION:  A -> PR#47 only   .   B -> no fork   .   verifier -> PR#61 only
 => two nest-cores NEVER share an interpreter => collision structurally impossible.
```

---

## 3. End-to-end sequence — the composed demo (judge observes only)

```
Judge/OpenClaw        Service B (deal-to-settlement)        Service A            settlement-verifier
     |                          |                              |                        |
     |  GET /demo/deal?         |                              |                        |
     |  usecase=invoice         |                              |                        |
     | ========================>|                              |                        |
     |                          |  (1) POST /certify           |                        |
     |                          | ============================>|                        |
     |                          |      cert{trace_sha256} <====|  (deterministic,       |
     |                          |                              |   cached, signed cert) |
     |                          |  task_id = trace_sha256      |                        |
     |                          |                              |                        |
     |                          |  (2) usecases[invoice].conforms(unit, terms)          |
     |                          |      -> keep conforming units, drop honest-but-wrong   |
     |                          |  (3) build_artifact() -> canonical JSON -> #hash map   |
     |                          |  (4) sign delivery attestation <B non-payee key>       |
     |                          |                              |                        |
     |                          |  (5) POST /settle/open {ref=task_id, rate, max_total,  |
     |                          |            committed_reference{seq:#hash}, attestor}   |
     |                          | =====================================================>|
     |                          |                              |   open metered stream  |
     |                          |  (6) POST /settle/advance {unit, attestation?}  x N    |
     |                          | =====================================================>|
     |                          |                              |   L1 ack -> L2 checksum|
     |                          |                              |   -> L3 artifact_match |
     |                          |                              |   settle or refuse/tick|
     |                          |  (7) POST /settle/close {ref}                          |
     |                          | =====================================================>|
     |                          |     receipt + trace + verdict <verifier key>  <========|
     |                          |                              |                        |
     |                          |  (8) assemble combined `display`                      |
     |   combined `display` <===|      (cert + settlement, both under one trace_sha256)  |
     |                          |                              |                        |
     |  print `display`         |                              |                        |
     |  VERBATIM                |                              |                        |
     v                          |                              |                        |
```

One line in, full transcript out. Steps 1-8 are entirely server-side.

---

## 4. nisha's standalone demo — runs WITHOUT sathya (guaranteed deliverable)

```
OpenClaw                        settlement-verifier (self-contained)
   |  GET /demo/settlement                |
   | ====================================>|
   |                                      |  open stream (committed expected_sha256 from demo_data/)
   |                                      |
   |                                      |  advance GOOD unit -> L2 ok -> L3 #match -> SETTLE (rate)
   |                                      |  advance BAD  unit -> L2/L3 fail          -> REFUSE, close
   |                                      |  remainder_unspent > 0
   |   `display` transcript <=============|  (settled the verified unit, refused the wrong one)
   v
```

This is nisha's >=1 submittable skill. No Service A, no cert, no negotiation required.

---

## 5. The binding — how negotiation and settlement are tied by ONE hash

```
   NEGOTIATION (Service A)                          SETTLEMENT (verifier)
   +---------------------------+                    +----------------------------+
   | buyer <-> seller negotiate|                    | stream keyed on ref         |
   | settled deal -> cert       |                    |                             |
   |                           |                    |  ref  ===  trace_sha256     |
   | provenance.trace_sha256 --+------ SAME VALUE ---+--> committed_reference.     |
   |        |                  |      three roles:  |        task_id              |
   |        | = deal content   |      - cert id     |                             |
   |        |   hash           |      - settlement  |  each unit must match its   |
   |        v                  |        task_id     |  committed #hash (per seq)  |
   | "which deal"              |      - stream ref  |  or it does NOT settle      |
   +---------------------------+                    +----------------------------+

   ARTIFACT hash lifecycle (Category-A self-verifying):
     conforming unit --> canonical JSON bytes --> sha256 --> committed #hash (in /settle/open)
                                     |
                                     +--> same bytes delivered as payload_hex in /settle/advance
     verifier recomputes sha256(payload) == committed #hash  =>  L3 pass  (buyer can recompute too)
```

---

## 6. The gate ladder — what settles a unit

```
   incoming unit {seq, payload_hex, declared_checksum, attestation?}
        |
        v
   +-----------------+   no ack        +----------------------------+
   | L1 ack_received | --------------> | NO SETTLE (nothing arrived) |
   +--------+--------+                 +----------------------------+
            | delivered
            v
   +-----------------+   bytes != declared_checksum   +----------------------------+
   | L2 checksum     | ------------------------------>| NO SETTLE (corrupted / L2)  |
   | (constant-time) |   (no checksum => never settle)+----------------------------+
   +--------+--------+
            | intact
            v
   +----------------------+  sha256(chunk) != #hash   +----------------------------+
   | L3 artifact_match    | ------------------------->| NO SETTLE (wrong content/L3)|
   | vs committed #hash   |  (+ optional task_id      +----------------------------+
   |  (and/or task_id)    |      in-payload check)
   +--------+-------------+
            | identity holds
            v
   +----------------------+
   | SETTLE this tick:    |   INVARIANT (from PR #61, enforced by 4 validators
   |  release `rate`      |   reconciling from the TRACE, not internal balances):
   |  billed += rate      |        billed <= rate x (verified units)
   +----------------------+   remainder_unspent stays with payer . deterministic close
```

Note: business judgment ("grade-A, 500, on time") happens UPSTREAM in Service B's `conforms()`,
is frozen into the #hash, and never reaches the verifier. The verifier proves
**identity + integrity + delivery**, not business semantics.

---

## 7. Trust topology — three signatures + attestor tiers

```
   +----------- Service A -----------+   +-------- Service B ---------+   +--- settlement-verifier ----+
   | signs: cert          <A key>    |   | signs: delivery-attestation |   | signs: verdict <verif key> |
   | exposes: GET /pubkey            |   |        <B NON-PAYEE key>     |   | exposes: GET /pubkey       |
   |                                 |   | exposes: GET /pubkey        |   | checks: attestation sig vs |
   |                                 |   |                             |   |   trusted-pubkey allow-list|
   +---------------------------------+   +-----------------------------+   +----------------------------+

   Each service carries a small trusted-pubkey ALLOW-LIST and declares what it signs + whose sig it
   verifies BEFORE acting.  This is signature VERIFICATION against a published key -- NOT "key matching."

   ATTESTOR TIERS  (one flag; same seam; Category A vs B differ ONLY here):
   +--------------+        +----------------------+        +---------------------------+
   | hash-only    |  --->  | signed (Ed25519)     |  --->  | zkpret / vlei             |
   | Cat A        |        | Cat B                |        | OUT OF SCOPE now          |
   | bind to      |        | B co-signs delivery; |        | "contact ChainAIM"        |
   | trace_sha256 |        | verifier checks it   |        | (same interface, stronger |
   | SHIP FIRST   |        | before release       |        |  proof; ties to vLEI OOR) |
   +--------------+        +----------------------+        +---------------------------+
   All reuse in-tree cryptography>=42.  Machine-to-machine.  NO judge/human key step.
```

---

## 8. Use-case plug-in model — "many use cases, one engine"

```
   Service B  usecases/ registry
   +--------------------------------------------------------------------------+
   |  base.py :: UseCasePack protocol                                         |
   |     name . category . attestor_tier . terms() . deliver() .              |
   |     conforms(unit,terms)->(bool,reason) . build_artifact(unit)->bytes .  |
   |     skill_snippet()                                                      |
   +--------------------------------------------------------------------------+
        ^            ^              ^                 ^                  ^
        |            |              |                 |                  |
   +---------+ +----------+ +---------------+ +---------------+ +----------------------+
   | invoice | | fx_rate  | | agent_harness | | supply_chain  | | parametric_insurance |
   | Cat A   | | Cat A    | | Cat A sharp   | | Cat B         | | Cat B                |
   | hash-   | | hash-    | | hash-only     | | signed        | | signed               |
   | only    | | only     | |               | |               | |                      |
   +----+----+ +----+-----+ +------+--------+ +------+--------+ +----------+-----------+
        |           |              |                 |                     |
     data/       data/          data/             data/                 data/
   invoice_    fx_rate_      agent_harness_    supply_chain_        parametric_
   demo.json   demo.json     demo.json         demo.json            insurance_demo.json

   COST TO ADD USE CASE N+1:  one <name>.py  +  one data/<name>_demo.json  = +2 files.
   NO engine change . Service A untouched . verifier untouched.
```

---

## 9. Deployment view (judging)

```
   +---------------+        +------------------------------+        +------------------------------+
   | NANDA registry|        | Render/Railway  (sathya)     |        | Render/Railway  (nisha)      |
   |  skill entries|        |  Service A :  /skill.md       |        |  settlement-verifier:/skill.md|
   |  (public URLs)|------->|  Service B :  /skill.md       |=======>|                              |
   +---------------+        |  GET /pubkey each             | HTTP   |  GET /pubkey                 |
                           +------------------------------+        +------------------------------+
   MANUAL (you): pin PR #61 fork SHA . confirm forks public/deploy-token . host . KEEP-WARM
   (cold start kills judge probes) . paste hosted URLs into each SKILL.md ## Base URL + OpenClaw.
```

---

## 10. What's proposed vs locked (read before relying — Rule 3)

```
   LOCKED [design/read]                         PROPOSED here [new -- needs your OK]
   -----------------------------------          ----------------------------------------------
   - fork isolation (A#47 / B none / V#61)      - committed_reference.expected = {seq:#hash} map
   - ref = task_id = trace_sha256               -   (single-artifact demo = 1 entry)
   - L1/L2/L3 ladder; artifact_match direct     - Service B imports NO nest-core in v1
   - 3 sigs; attestor tiers as one flag         - canonical JSON = json.dumps(sort_keys=True,
   - judges observe only; server-side chain     -   separators=(",",":")).encode("utf-8")
   - ~35 new files, 0 changed                   - Service B name: chainaim-deal-to-settlement

   CARRIED, not re-verified: PR #47 emitter signing details . PR #61 fork root LICENSE.
   INFERENCE to re-check at freeze: exact artifact_match seam for multi-unit streams (see 4.1).
```
