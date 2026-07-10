---
name: parametric-insurance-payout
description: Pays parametric insurance claims only when an oracle-attested trigger (e.g. rainfall at or above threshold) is met; below-trigger readings pay nothing. Requires an allow-listed oracle.
---

# Parametric-Insurance Payout

**Pay the claim only when a trusted oracle attests the trigger was actually met.**

## What it does (business)
Runs a full deal-to-settlement flow for parametric insurance: it certifies the agreed terms (a station and a trigger threshold, e.g. rainfall >= 50mm), then pays per day that a trusted oracle attests the trigger was met. A day below the trigger pays nothing.

## How it works (technical, brief)
Composed, **signed-tier** skill: the weather reading is an external fact, so each attested day carries an Ed25519 signature from a non-payee oracle key. Server-side it certifies the deal, commits the trigger-met days, and meters settlement through the outcome-verified verifier, which checks the oracle's attestation against its trusted-key allow-list before paying. Trigger-met days settle at the fixed rate; a below-trigger day is refused.

## Base URL
https://chainaim-deal-to-settlement-production.up.railway.app

## How the agent should use this
1. `GET /demo/deal?usecase=parametric_insurance`
2. Print the `display` field verbatim.

## What the transcript shows (business-plain)
1. **Negotiation** — the agreed deal, on the frontier.
2. **Certificate** — tamper-evident hash of that deal.
3. **Trigger** — the hash opens metered settlement.
4. **Settlement** — oracle-attested trigger days pay out; the below-trigger day pays nothing; remainder unspent.

## Endpoints
| Method + path | Purpose |
|---|---|
| `GET /demo/deal?usecase=parametric_insurance` | run the full chain, one transcript |
| `POST /deal` | same, body `{"usecase":"parametric_insurance"}` |
| `GET /pubkey` | the oracle attestor's public key (to be allow-listed on the verifier) |
| `GET /health` | liveness |

## Potential impact
Fast, dispute-reduced catastrophe payouts: claims settle on trusted trigger data with no manual adjustment and a reconstructable audit trail.

## Honest scope / status
**Signed** tier, **fail-closed**: until the oracle's public key (`GET /pubkey`) is on the verifier's trusted-key allow-list, every day is refused and nothing settles — by design. Once allow-listed, trigger-met days settle. The attestation proves a *trusted oracle signed the reading*, not an independent measurement by this service.
