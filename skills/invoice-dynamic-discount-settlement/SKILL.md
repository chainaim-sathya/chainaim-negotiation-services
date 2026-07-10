---
name: invoice-dynamic-discount-settlement
description: Settles a supplier invoice stream end-to-end, paying only invoice lines whose math matches the agreed dynamic-discount terms; wrong lines are refused, remainder unspent.
---

# Invoice Dynamic-Discount Settlement

**Pay each invoice line only if its discounted amount is exactly what was agreed.**

## What it does (business)
Runs a whole deal-to-settlement flow for supplier invoices: it negotiates and certifies the terms, then settles an invoice stream, paying only the lines whose net amount matches the agreed dynamic-discount terms (e.g. 2% off gross). A line where the discount wasn't applied correctly is refused — the money for it stays unspent.

## How it works (technical, brief)
Composed skill. Server-side it calls the agreed-deal certifier, uses the certificate's id as the settlement reference, builds a committed reference of the correct discounted invoices, then meters settlement through the outcome-verified settlement verifier (hash-only tier — invoices are self-verifying, no keys needed). Conforming lines settle at the fixed rate; an honest-but-wrong line (discount not applied) passes the integrity check but fails identity against the commitment and is refused.

## Base URL
https://chainaim-deal-to-settlement-production.up.railway.app

## How the agent should use this
1. `GET /demo/deal?usecase=invoice`
2. Print the `display` field verbatim — the full four-stage transcript.

## What the transcript shows (business-plain)
1. **Negotiation** — the deal that was agreed, and that it's on the best-possible frontier.
2. **Certificate** — a tamper-evident hash anchoring that deal.
3. **Trigger** — that hash opens a metered settlement.
4. **Settlement** — line by line: correct invoices pay out; the mis-discounted one is refused; total billed <= rate x verified lines, remainder unspent.

## Endpoints
| Method + path | Purpose |
|---|---|
| `GET /demo/deal?usecase=invoice` | run the full certify -> commit -> settle chain, one transcript |
| `POST /deal` | same, body `{"usecase":"invoice"}` |
| `GET /health` | liveness |

## Potential impact
Automates "only pay invoices that are actually correct" for agent-run accounts payable — no human line-checking, with a reconstructable audit trail.

## Honest scope
Correctness here means the delivered invoice **matches the committed discount math** (self-verifying, hash-only). It does not audit the underlying goods, nor external tax/legal validity.
