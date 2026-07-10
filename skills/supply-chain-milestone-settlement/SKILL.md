---
name: supply-chain-milestone-settlement
description: Releases supply-chain milestone payments only on a trusted attestation that goods meet the agreed grade and quantity; off-grade milestones are refused. Requires an allow-listed attestor.
---

# Supply-Chain Milestone Settlement

**Release milestone money only when a trusted party attests the goods met the agreed grade.**

## What it does (business)
Runs a full deal-to-settlement flow for physical supply-chain milestones: it certifies the agreed terms (e.g. grade A, minimum quantity), then releases payment per milestone that a trusted attestor confirms meets those terms. A milestone delivering the wrong grade is refused, leaving that money unspent.

## How it works (technical, brief)
Composed, **signed-tier** skill: because grade and quantity are physical facts a buyer cannot recompute, each delivery carries an Ed25519 attestation from a non-payee key. Server-side it certifies the deal, commits the agreed milestones, and meters settlement through the outcome-verified verifier, which checks the attestation against its trusted-key allow-list **before** releasing. Conforming, attested milestones settle at the fixed rate; an off-grade milestone is refused.

## Base URL
https://chainaim-deal-to-settlement-production.up.railway.app

## How the agent should use this
1. `GET /demo/deal?usecase=supply_chain`
2. Print the `display` field verbatim.

## What the transcript shows (business-plain)
1. **Negotiation** — the agreed deal, on the frontier.
2. **Certificate** — tamper-evident hash of that deal.
3. **Trigger** — the hash opens metered settlement.
4. **Settlement** — attested grade-A milestones pay out; the grade-B one is refused; remainder unspent.

## Endpoints
| Method + path | Purpose |
|---|---|
| `GET /demo/deal?usecase=supply_chain` | run the full chain, one transcript |
| `POST /deal` | same, body `{"usecase":"supply_chain"}` |
| `GET /pubkey` | the delivery-attestor's public key (to be allow-listed on the verifier) |
| `GET /health` | liveness |

## Potential impact
A trust-gated payout rail for trade finance: milestone money moves only on a verifiable third-party attestation, not on an unverified claim.

## Honest scope / status
This is the **signed** tier and is **fail-closed**. Until the attestor's public key (`GET /pubkey`) is added to the verifier's trusted-key allow-list, every milestone is refused and nothing settles — by design. Once the key is allow-listed, attested milestones settle. The attestation proves a *trusted party signed off*, not an independent physical inspection by this service.
