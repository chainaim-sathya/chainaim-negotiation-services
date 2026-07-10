---
name: chainaim-agent-negotiation-certifier
description: Runs a multi-attribute (price / deadline / quantity / quality) negotiation between buyer and seller agents and returns a re-checkable best-deal certificate proving the settled deal sits on the feasible Pareto frontier — no possible deal beats it. Generic over N attributes (2, 3, 4).
---

# ChainAIM Agent Negotiation Certifier

Runs a multi-attribute negotiation between buyer and seller agents and emits a deterministic
"best-deal" certificate: for each agreed pair, the settled deal, both parties' utilities, and
whether the settlement is on the feasible Pareto frontier — plus four negotiation verdicts.
The certificate's `provenance.trace_sha256` doubles as the settlement `task_id`, so the deal can
be handed to a settlement service downstream.

## Base URL
https://chainaim-negotiation-services-production.up.railway.app
<!-- Hosted on Railway (Service A). LOCAL default was http://localhost:7011. Refresh the copy in OpenClaw whenever this URL changes. -->

## Endpoints

GET /health
  Liveness check.
  Response: {"status":"ok","service":"chainaim-agent-negotiation-certifier"}

GET /demo/negotiation?attrs=4
  Describes the server-side scenario that will run (all data is server-side).
  Example:
    curl "http://localhost:7011/demo/negotiation?attrs=4"

POST /certify
  Runs the negotiation and returns the certificate. Body: {"attrs": 4}
  Example:
    curl -s -X POST http://localhost:7011/certify -H "Content-Type: application/json" -d '{"attrs":4}'
  Response (shape):
    {"certificate": {...}, "certificate_json": "...", "signature": null,
     "cert_trust": "hash-only", "task_id": "<sha256>",
     "display": "=== Negotiation Best-Deal Certificate ===\n..."}

GET /cert/{task_id}
  Fetch a previously built certificate by its task_id (== provenance.trace_sha256).
  Example:
    curl "http://localhost:7011/cert/<task_id>"

## How the agent should use this
1. Call POST /certify with body {"attrs": 4}.
2. Print the `display` field from the response verbatim — it is the human-readable certificate.
3. The value printed after "task_id (for settlement):" is the handle to give the settlement skill.

## Output format (print exactly this, filling <...> from the /certify response)
=== ChainAIM Negotiation Certificate ===
<display>
=== END — this deal is certified on the feasible Pareto frontier ===
