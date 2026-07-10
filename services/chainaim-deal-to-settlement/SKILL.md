---
name: chainaim-deal-to-settlement
description: Composes a negotiation best-deal certificate, a committed-reference build, and a metered outcome-verified settlement into ONE deal skill. Given a use-case name it runs the whole chain server-side (certify -> commit -> settle) and returns a single human-readable transcript proving the deal was negotiated on the Pareto frontier and then settled unit-by-unit against its committed hash.
---

# ChainAIM Deal -> Settlement

The composer. It runs three things end-to-end, server-side, so the agent supplies only a use-case
name:

1. **Certify** — calls the negotiation certifier (Service A); the certificate's `task_id`
   (`provenance.trace_sha256`) becomes the settlement deal `ref`.
2. **Commit + build** — builds the committed reference (`{seq: sha256}`) and the per-unit
   artifacts, embedding `ref` in every payload so the verifier's identity gate can bind them.
3. **Settle** — opens a stream on the settlement-verifier and advances each unit: good units
   settle per tick, an honest-but-wrong unit passes integrity but fails identity and the stream
   closes with the remainder unspent.

It proves **identity + integrity + delivery**; all business judgement (invoice math, grade,
trigger, schema) is decided upstream and frozen into the committed hash before settlement.

## Base URL
https://chainaim-deal-to-settlement-production.up.railway.app
<!-- Hosted on Railway (Service B). LOCAL default was http://localhost:7021. Refresh the copy in OpenClaw whenever this URL changes. -->

## Use-case packs

| pack | category | attestor tier |
|---|---|---|
| `invoice` | self-verifying | hash-only |
| `fx_rate` | self-verifying | hash-only |
| `agent_harness` | self-verifying | hash-only |
| `supply_chain` | attestor-needed | signed |
| `parametric_insurance` | attestor-needed | signed |

`hash-only` packs need no keys. `signed` packs (Category B) additionally require B's attestor
public key (`GET /pubkey`) to be added to the verifier's trusted-pubkey allow-list first.

## How the agent should use this (observe-only — the judge supplies nothing)
1. Call `GET /demo/deal` — no parameters needed. It defaults to the `invoice` deal and runs the
   entire flow server-side: negotiation → best-deal certificate → certificate trust → downstream
   settlement. (Optionally pick another pack: `?usecase=fx_rate`, `?usecase=agent_harness`.)
2. Print the `display` field **verbatim** — it is the complete, self-contained transcript. Do not
   summarise or reformat it. The observer just reads it.

## What the transcript shows (four stages, in order)
1. **Negotiation** — the agreed deal per pair, whether each sits on the feasible Pareto frontier,
   its `pareto_distance` (0 = optimal, no deal beats it), utilities, and the negotiation verdicts.
2. **Certificate trust** — the trust tier and the provenance hash (`trace_sha256`) that anchors and
   tamper-evidences the certificate (and doubles as the settlement `task_id`).
3. **Downstream trigger** — that `task_id` opening a metered settlement on the verifier.
4. **Outcome-verified settlement** — per-unit gate verdicts (L1/L2/L3), what settled, and the
   remainder left unspent.

## Output format (print exactly this, filling <display> from the response)
=== ChainAIM Deal Skill ===
<display>
=== END — negotiated on the frontier, settled against the committed hash ===

## Endpoints

| Method + path | Purpose |
|---|---|
| `GET /health` | liveness |
| `GET /skill.md` | this document |
| `GET /pubkey` | B's Ed25519 delivery-attestor public key (hex); allow-list it for signed packs |
| `GET /usecases` | list the available use-case packs |
| `GET /demo/deal?usecase=<n>&attrs=4` | run the full certify -> commit -> settle chain, one combined `display` |
| `POST /deal` | same chain, body `{"usecase": "invoice", "attrs": 4}` |
| `POST /settle/open` | thin pass-through to the verifier |
| `POST /settle/advance` | thin pass-through to the verifier |
| `POST /settle/close` | thin pass-through to the verifier |
| `POST /verify` | thin pass-through: offline re-check of a returned `{receipt, trace, verdict_signature}` |

## Examples
```
curl "https://chainaim-deal-to-settlement-production.up.railway.app/demo/deal?usecase=invoice"
curl -s -X POST https://chainaim-deal-to-settlement-production.up.railway.app/deal -H "Content-Type: application/json" -d '{"usecase":"fx_rate"}'
curl "https://chainaim-deal-to-settlement-production.up.railway.app/pubkey"
```

## Configuration (flag > env > default)
| flag | env | default | purpose |
|---|---|---|---|
| `--certifier-base-url` | `CERTIFIER_BASE_URL` | `http://localhost:7011` | Service A base URL |
| `--verifier-base-url` | `VERIFIER_BASE_URL` | `http://localhost:7016` | settlement-verifier base URL |
| `--attestor-seed-hex` | `B_ATTESTOR_SEED_HEX` | ephemeral | stable attestor key for Category B allow-listing |
| `--host` / `--port` | — | `0.0.0.0` / `7021` | bind address |
