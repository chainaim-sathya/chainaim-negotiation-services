"""Use-case packs: the biz-rule layer that turns ONE generic settlement engine into MANY skills.

Each pack = a business predicate (`conforms`) + a demo `scenario`. Adding a use case is one class
here (and, if you prefer external data, one JSON file) -- no engine change, Service A untouched,
the verifier untouched.

Design note (the core realization): the business judgment ("grade-A, 500, on time") is made HERE,
upstream, and frozen into the committed hash. The verifier only proves identity/integrity/delivery.
So `conforms()` gives the human-readable reason; the settlement verdict is the hash match downstream.

Category A (self-verifying): buyer can recompute the hash -> attestor tier `hash-only`.
Category B (attestor-needed): physical/subjective delivery -> attestor tier `signed`.
The ONLY difference between A and B is `attestor_tier`; the flow is identical.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

Category = Literal["A_self_verifying", "B_attestor_needed"]
AttestorTier = Literal["hash-only", "signed"]


@dataclass
class Unit:
    """One delivery tick.

    `committed` = the agreed artifact (buyer's expectation) -> its hash goes into the committed
    reference at /settle/open.
    `delivered` = what the seller actually sent -> its bytes are advanced to the verifier.
    Good unit: delivered == committed (settles). Honest-but-wrong: delivered != committed
    (passes L2 checksum, fails L3 identity). Corrupt: bytes tampered in transit (fails L2).
    """

    seq: int
    committed: dict[str, Any]
    delivered: dict[str, Any]
    corrupt: bool = False
    note: str = ""


@dataclass
class Scenario:
    terms: dict[str, Any]
    rate: int
    max_total: int
    units: list[Unit] = field(default_factory=list)


class UseCasePack:
    """Subclass and set the class attrs + implement `scenario` and `conforms`."""

    name: str
    category: Category
    attestor_tier: AttestorTier

    def scenario(self) -> Scenario:  # pragma: no cover - abstract
        raise NotImplementedError

    def conforms(self, delivered: dict[str, Any], terms: dict[str, Any]) -> tuple[bool, str]:  # pragma: no cover
        raise NotImplementedError

    def skill_line(self) -> str:
        return f"{self.name} [{self.category}] attestor={self.attestor_tier}"


# --------------------------------------------------------------------------- #
# Category A -- self-verifying (hash-only)
# --------------------------------------------------------------------------- #

class InvoicePack(UseCasePack):
    name = "invoice"
    category = "A_self_verifying"
    attestor_tier = "hash-only"

    def conforms(self, delivered, terms):
        if delivered.get("currency") != terms["currency"]:
            return False, f"currency {delivered.get('currency')} != agreed {terms['currency']}"
        disc = terms["discount_pct"]
        expected_total = round(delivered["gross"] * (1 - disc / 100), 2)
        if delivered.get("net") != expected_total:
            return False, (
                f"net {delivered.get('net')} != gross*(1-{disc}%)={expected_total}"
            )
        return True, "invoice math + currency conform to agreed dynamic-discount terms"

    def scenario(self):
        terms = {"currency": "USD", "discount_pct": 2.0}
        good1 = {"invoice": "INV-8", "currency": "USD", "gross": 1000.0, "net": 980.0}
        good2 = {"invoice": "INV-9", "currency": "USD", "gross": 500.0, "net": 490.0}
        # honest but wrong: discount not applied (net == gross). committed=correct, delivered=wrong
        # -> passes L2 (intact) but fails L3 (hash != committed).
        committed7 = {"invoice": "INV-7", "currency": "USD", "gross": 800.0, "net": 784.0}
        delivered7 = {"invoice": "INV-7", "currency": "USD", "gross": 800.0, "net": 800.0}
        return Scenario(
            terms=terms,
            rate=10,
            max_total=100,
            units=[
                Unit(8, good1, good1, note="correct discounted invoice"),
                Unit(9, good2, good2, note="correct discounted invoice"),
                Unit(7, committed7, delivered7, note="honest-but-wrong: discount not applied"),
            ],
        )


class FxRatePack(UseCasePack):
    name = "fx_rate"
    category = "A_self_verifying"
    attestor_tier = "hash-only"

    def conforms(self, delivered, terms):
        if delivered.get("pair") != terms["pair"]:
            return False, f"pair {delivered.get('pair')} != agreed {terms['pair']}"
        return True, f"rate observation for agreed pair {terms['pair']}"

    def scenario(self):
        terms = {"pair": "EUR/USD"}
        good1 = {"pair": "EUR/USD", "date": "2026-07-08", "rate": 1.0921}
        good2 = {"pair": "EUR/USD", "date": "2026-07-09", "rate": 1.0935}
        # honest but wrong: right shape, wrong pair (a decoy feed). committed=agreed, delivered=decoy
        committed3 = {"pair": "EUR/USD", "date": "2026-07-10", "rate": 1.0940}
        delivered3 = {"pair": "GBP/USD", "date": "2026-07-10", "rate": 1.2790}
        return Scenario(
            terms=terms,
            rate=5,
            max_total=50,
            units=[
                Unit(1, good1, good1, note="agreed-pair reference rate"),
                Unit(2, good2, good2, note="agreed-pair reference rate"),
                Unit(3, committed3, delivered3, note="honest-but-wrong: decoy pair"),
            ],
        )


class AgentHarnessPack(UseCasePack):
    name = "agent_harness"
    category = "A_self_verifying"
    attestor_tier = "hash-only"

    def conforms(self, delivered, terms):
        req = set(terms["schema_fields"])
        got = set(delivered.keys())
        if not req.issubset(got):
            return False, f"response missing required fields {sorted(req - got)}"
        if delivered.get("status") != "answered":
            return False, f"status {delivered.get('status')} != answered (looped/refused)"
        return True, "response conforms to committed spec -> billable"

    def scenario(self):
        terms = {"schema_fields": ["task_id", "status", "answer"]}
        good1 = {"task_id": "q-1", "status": "answered", "answer": "42"}
        good2 = {"task_id": "q-2", "status": "answered", "answer": "yes"}
        # honest but wrong: looping harness returns no answer -> can't bill tokens.
        committed3 = {"task_id": "q-3", "status": "answered", "answer": "7"}
        delivered3 = {"task_id": "q-3", "status": "looping", "answer": ""}
        return Scenario(
            terms=terms,
            rate=8,
            max_total=80,
            units=[
                Unit(1, good1, good1, note="spec-conforming response"),
                Unit(2, good2, good2, note="spec-conforming response"),
                Unit(3, committed3, delivered3, note="looping harness: refused payment"),
            ],
        )


# --------------------------------------------------------------------------- #
# Category B -- attestor-needed (signed)
# --------------------------------------------------------------------------- #

class SupplyChainPack(UseCasePack):
    name = "supply_chain"
    category = "B_attestor_needed"
    attestor_tier = "signed"

    def conforms(self, delivered, terms):
        if delivered.get("grade") != terms["grade"]:
            return False, f"grade {delivered.get('grade')} != agreed {terms['grade']}"
        if delivered.get("qty", 0) < terms["min_qty"]:
            return False, f"qty {delivered.get('qty')} < agreed min {terms['min_qty']}"
        return True, f"milestone attested: grade {terms['grade']}, qty ok"

    def scenario(self):
        terms = {"grade": "A", "min_qty": 100}
        good1 = {"milestone": "M1", "grade": "A", "qty": 120}
        good2 = {"milestone": "M2", "grade": "A", "qty": 100}
        # honest but wrong: grade B delivered against grade-A commitment
        committed3 = {"milestone": "M3", "grade": "A", "qty": 150}
        delivered3 = {"milestone": "M3", "grade": "B", "qty": 150}
        return Scenario(
            terms=terms,
            rate=20,
            max_total=200,
            units=[
                Unit(1, good1, good1, note="attested grade-A milestone"),
                Unit(2, good2, good2, note="attested grade-A milestone"),
                Unit(3, committed3, delivered3, note="honest-but-wrong: grade B"),
            ],
        )


class ParametricInsurancePack(UseCasePack):
    name = "parametric_insurance"
    category = "B_attestor_needed"
    attestor_tier = "signed"

    def conforms(self, delivered, terms):
        if delivered.get("station") != terms["station"]:
            return False, f"station {delivered.get('station')} != agreed {terms['station']}"
        if delivered.get("rainfall_mm", 0) < terms["trigger_mm"]:
            return False, (
                f"rainfall {delivered.get('rainfall_mm')}mm < trigger {terms['trigger_mm']}mm"
            )
        return True, f"trigger met at {terms['station']} (>= {terms['trigger_mm']}mm)"

    def scenario(self):
        terms = {"station": "STN-42", "trigger_mm": 50}
        good1 = {"station": "STN-42", "day": 1, "rainfall_mm": 60}
        good2 = {"station": "STN-42", "day": 2, "rainfall_mm": 75}
        # honest but wrong: below trigger -> no payout owed. committed=trigger-met, delivered=below
        committed3 = {"station": "STN-42", "day": 3, "rainfall_mm": 55}
        delivered3 = {"station": "STN-42", "day": 3, "rainfall_mm": 20}
        return Scenario(
            terms=terms,
            rate=25,
            max_total=250,
            units=[
                Unit(1, good1, good1, note="oracle-attested trigger day"),
                Unit(2, good2, good2, note="oracle-attested trigger day"),
                Unit(3, committed3, delivered3, note="honest-but-wrong: below trigger"),
            ],
        )


# --------------------------------------------------------------------------- #
# Registry
# --------------------------------------------------------------------------- #

_PACKS: dict[str, UseCasePack] = {
    p.name: p
    for p in (
        InvoicePack(),
        FxRatePack(),
        AgentHarnessPack(),
        SupplyChainPack(),
        ParametricInsurancePack(),
    )
}


def get(name: str) -> UseCasePack:
    if name not in _PACKS:
        raise KeyError(name)
    return _PACKS[name]


def names() -> list[str]:
    return list(_PACKS)


def all_packs() -> list[UseCasePack]:
    return list(_PACKS.values())
