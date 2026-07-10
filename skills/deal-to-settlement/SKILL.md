---
name: deal-to-settlement
description: The composer — chains a certifier and a settlement verifier into one call: certifies the agreed deal, then settles it unit-by-unit against the committed hash, paying only for verified delivery.
---

# Deal-to-Settlement (Composer)

**A composed service: one call that chains two other services — agree -> certify -> settle — paying only for verified delivery.**

## What it does (business)
This is the **orchestrator**. Given a use-case name it runs an entire deal-to-settlement flow server-side and returns one human-readable transcript: it negotiates and certifies what was agreed, anchors it in a tamper-evident hash, then meters an outcome-verified settlement that pays only for delivery matching the commitment. It ties two capabilities — agreed-deal certification and outcome-verified settlement — into a single call.

## How it composes (this is a composed service)
In one call, this composer (Service B) drives a chain across **two other services**, server-side over HTTP — it shares no code with them:

```
  agreed-deal-certifier          THIS composer                outcome-verified-settlement
      (Service A)          ->      (Service B)         ->            (Service C)
  certifies the deal,          finds conformance:               executes verified
  returns a task_id            builds the committed             settlement unit-by-unit,
                              reference, judges each            pays only verified units,
                              delivery vs agreed terms          remainder unspent
```

Those two upstreams are the **same capabilities exposed standalone** by the `agreed-deal-certifier` skill (A) and the `outcome-verified-settlement` skill (C). This composer chains both so an agent gets the whole rail from a **single** call, instead of running those two skills separately and stitching the `task_id` across by hand. (The composition is server-to-server HTTP between the *services*; it does not invoke the other OpenClaw skills — those are the agent-facing wrappers of the same services.)

The five use-case skills (`invoice` / `fx-rate` / `accountable-ai-agent-payments` / `supply-chain` / `parametric-insurance`) are this **same composer pinned to one `usecase`**.

## The flow, as it happens (three phases)
1. **Find the agreed negotiation** — *Service A* (transcript Stages 1-2). The certifier runs the multi-attribute negotiation, returns the agreed deals on the Pareto frontier, and a tamper-evident `trace_sha256` that anchors the deal and becomes the settlement id.
2. **Find conformance** — *this composer, Service B* (surfaced in Stage 4's "business conformance" block). B builds the committed reference — the exact conformant artifact each delivery must match — and judges every delivered unit against the agreed terms, marking each CONFORMS or NON-CONFORM.
3. **Execute verified settlement** — *Service C* (Stages 3-4). The certificate hash opens a metered stream; each unit runs the gate ladder (L1 ack, L2 checksum, L3 identity + ref-in-payload); a matching unit is paid, a mismatch is refused and closes the stream — billed <= rate x verified units, remainder unspent.

## Base URL
https://chainaim-deal-to-settlement-production.up.railway.app

## How the agent should use this
1. `GET /demo/deal?usecase=invoice` (or `fx_rate`, `agent_harness`, `supply_chain`, `parametric_insurance`). `GET /usecases` lists all packs.
2. Print the `display` field **verbatim** (the four-stage transcript).
3. Then narrate the run as the flow that happened — the three phases above — using **only values read from the transcript** (never invent numbers):
   - **Phase 1 — agreed negotiation (Service A):** how many pairs cleared, that all are `on_frontier` with `pareto_distance=0.0` (optimal), and the `trace_sha256` that anchors the deal. Scope the `negotiation_individually_rational` verdict as harness-reported, **not** an independent guarantee (reservations undisclosed) — cite Pareto optimality.
   - **Phase 2 — conformance (Service B, the composer):** which units CONFORM to the agreed terms and which is NON-CONFORM, and the reason for the non-conformant one.
   - **Phase 3 — verified settlement (Service C):** unit by unit, PAID (matched -> +rate) or NOT PAID (mismatch -> 0, reason). End with `settled_total`, `remainder_unspent`, and "billed <= rate x verified units".

## Endpoints
| Method + path | Purpose |
|---|---|
| `GET /demo/deal?usecase=<name>` | run the full certify -> commit -> settle chain, one transcript |
| `POST /deal` | same, body `{"usecase":"invoice"}` |
| `GET /usecases` | list the available use-case packs |
| `GET /pubkey` | B's delivery-attestor key (for signed use cases) |
| `GET /health` | liveness |
| `GET /skill.md` | this document |

## Relationship to the other skills
- **Composes** the capabilities of the `agreed-deal-certifier` (A) and `outcome-verified-settlement` (C) skills — calling those two services server-side, over HTTP, sharing no code with them.
- The five use-case skills are focused framings of this same composer with a fixed `usecase`.

## Potential impact
Collapses "negotiate, prove the deal, then pay only for what was verifiably delivered" into a single autonomous call — an end-to-end trust rail for agent commerce, assembled from independent, separately-verifiable services.

## Honest scope
It proves the deal was negotiated on the frontier, hash-anchored, and settled against the committed hash. It does not itself judge business-correctness (that is frozen into the commitment upstream). The `negotiation_individually_rational` verdict in Stage 1 is harness-reported, **not** an independently established guarantee (reservations undisclosed) — cite Pareto-frontier optimality, not IR. Signed use cases settle only once B's attestor key is allow-listed on the verifier.
