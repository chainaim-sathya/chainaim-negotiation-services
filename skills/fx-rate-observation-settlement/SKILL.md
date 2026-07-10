---
name: fx-rate-observation-settlement
description: Settles a metered stream of FX-rate observations, paying only readings for the agreed currency pair and refusing decoy or off-pair feeds; remainder stays unspent.
---

# FX-Rate Observation Settlement

**Pay only for rate readings on the currency pair you actually agreed to.**

## What it does (business)
Runs a full deal-to-settlement flow for a metered FX-rate data feed: it certifies the agreed terms (a specific currency pair), then pays per rate observation that is for that agreed pair — and refuses readings for any other pair (a decoy or wrong feed), leaving that money unspent.

## How it works (technical, brief)
Composed skill: server-side it certifies the deal, derives a settlement reference from the certificate, commits the agreed-pair observations, and meters settlement through the outcome-verified verifier (hash-only — self-verifying). Agreed-pair readings settle at the fixed rate; an off-pair reading passes the integrity check but fails identity against the commitment and is refused.

## Base URL
https://chainaim-deal-to-settlement-production.up.railway.app

## How the agent should use this
1. `GET /demo/deal?usecase=fx_rate`
2. Print the `display` field verbatim.

## What the transcript shows (business-plain)
1. **Negotiation** — the agreed deal, on the frontier.
2. **Certificate** — tamper-evident hash of that deal.
3. **Trigger** — the hash opens metered settlement.
4. **Settlement** — agreed-pair readings pay out; the decoy pair is refused; billed <= rate x verified readings, remainder unspent.

## Endpoints
| Method + path | Purpose |
|---|---|
| `GET /demo/deal?usecase=fx_rate` | run the full chain, one transcript |
| `POST /deal` | same, body `{"usecase":"fx_rate"}` |
| `GET /health` | liveness |

## Potential impact
Lets agents pay for market-data feeds strictly per correct, on-pair observation — metered, auditable, and resistant to wrong-feed billing.

## Honest scope
Verifies each reading **matches the committed agreed-pair observation** (self-verifying, hash-only). It does not independently audit whether the quoted rate is accurate against an external market source.
