"""Service A — chainaim-agent-negotiation-certifier.

Runs the PR-47 multi-attribute negotiation and emits a re-checkable best-deal certificate.
Trust model v1 = hash-only: the certificate carries provenance.trace_sha256, which doubles as
the settlement task_id consumed by the PR-61 settlement service. (--cert-trust=signed, which
Ed25519-signs the cert via nest_plugins_reference.trust.agent_receipts, is a labeled follow-up
hook below; it is NOT implemented in v1.)

Run:
    uv run python app.py --host 0.0.0.0 --port 8000
"""

from __future__ import annotations

import argparse
import asyncio
import tempfile
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import PlainTextResponse
from nest_core.negotiation_certificate import certificate_json, negotiation_certificate
from nest_core.runner import ScenarioRunner
from nest_core.scenario import ScenarioConfig
from pydantic import BaseModel

HERE = Path(__file__).parent
SCENARIOS = HERE / "scenarios"

# attrs -> (scenario yaml, default grid_step). grid_step coarsens ONLY the verdict-neutral
# reporting metrics; the four negotiation verdicts are always exhaustive. grid_step=1 is correct
# for the COARSE ordinal-tier scenarios (small lattice -> instant); a real-unit domain would use
# a larger step (e.g. the 3-attr real-unit scenario uses 10).
SCENARIO_BY_ATTRS: dict[int, tuple[str, int]] = {
    4: ("multi_attribute_market_4attr_price_deadline_quantity_quality.yaml", 1),
    # 3: ("multi_attribute_market_3attr_price_deadline_quantity.yaml", 10),  # add after copying YAML
    # 2: ("chainaim_multi_attribute_market.yaml", 1),
}

app = FastAPI(title="chainaim-agent-negotiation-certifier")

# Certificates are deterministic (byte-reproducible per scenario+grid_step), so caching is safe.
_CACHE: dict[str, dict[str, Any]] = {}      # "yaml:grid_step" -> certificate
_BY_TASK: dict[str, dict[str, Any]] = {}     # trace_sha256 (task_id) -> certificate
_LOCK = asyncio.Lock()


async def _build(yaml_name: str, grid_step: int) -> dict[str, Any]:
    cfg = ScenarioConfig.from_yaml(SCENARIOS / yaml_name)
    with tempfile.TemporaryDirectory() as tmp:
        cfg.output.trace = str(Path(tmp) / "trace.jsonl")
        cfg.output.report = None
        cfg.metrics = []
        trace = await ScenarioRunner(cfg).run()
        # Pass scenario= explicitly: otherwise provenance.scenario defaults to the tempfile
        # stem ("trace"). Use the scenario YAML stem so the cert names the coarse 4-attr scenario.
        return negotiation_certificate(
            trace, grid_step=grid_step, scenario=Path(yaml_name).stem
        )


def _display(cert: dict[str, Any]) -> str:
    """Human-readable summary the agent prints verbatim (Nisha3 'Lever 2')."""
    v = cert["verdicts"]
    fe = v.get("negotiation_frontier_efficient", {})
    lines = [
        "=== Negotiation Best-Deal Certificate ===",
        f"scenario: {cert['provenance']['scenario']}",
        f"attributes: {cert['attributes']}",
        f"frontier_efficient (no possible deal beats these): {fe.get('passed')}",
    ]
    for p in cert["pairs"]:
        lines.append(
            f"  {p['pair']}: deal={p['deal']} on_frontier={p['on_frontier']} utility={p['utility']}"
        )
    s = cert["summary"]
    lines.append(f"pairs_scored={s['pairs_scored']} on_frontier={s['on_frontier']}")
    lines.append(f"=== task_id (for settlement): {cert['provenance']['trace_sha256']} ===")
    return "\n".join(lines)


def _envelope(cert: dict[str, Any]) -> dict[str, Any]:
    return {
        "certificate": cert,
        "certificate_json": certificate_json(cert),
        "signature": None,          # placeholder: filled by --cert-trust=signed (Ed25519, follow-up)
        "cert_trust": "hash-only",
        "task_id": cert["provenance"]["trace_sha256"],
        "display": _display(cert),
    }


class CertifyIn(BaseModel):
    attrs: int = 4
    grid_step: int | None = None


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "chainaim-agent-negotiation-certifier"}


@app.get("/skill.md", response_class=PlainTextResponse)
def skill() -> str:
    return (HERE / "SKILL.md").read_text(encoding="utf-8")


@app.get("/demo/negotiation")
def demo(attrs: int = 4) -> dict[str, Any]:
    if attrs not in SCENARIO_BY_ATTRS:
        raise HTTPException(400, f"attrs must be one of {sorted(SCENARIO_BY_ATTRS)}")
    yaml_name, gs = SCENARIO_BY_ATTRS[attrs]
    return {
        "attrs": attrs,
        "scenario": Path(yaml_name).stem,
        "grid_step": gs,
        "note": "Scenario data is server-side. POST /certify to run it and get the certificate.",
    }


@app.post("/certify")
async def certify(body: CertifyIn) -> dict[str, Any]:
    if body.attrs not in SCENARIO_BY_ATTRS:
        raise HTTPException(400, f"attrs must be one of {sorted(SCENARIO_BY_ATTRS)}")
    yaml_name, default_gs = SCENARIO_BY_ATTRS[body.attrs]
    gs = body.grid_step if body.grid_step is not None else default_gs
    key = f"{yaml_name}:{gs}"
    async with _LOCK:
        cert = _CACHE.get(key)
        if cert is None:
            cert = await _build(yaml_name, gs)
            _CACHE[key] = cert
            _BY_TASK[cert["provenance"]["trace_sha256"]] = cert
    return _envelope(cert)


@app.get("/cert/{task_id}")
def get_cert(task_id: str) -> dict[str, Any]:
    cert = _BY_TASK.get(task_id)
    if cert is None:
        raise HTTPException(404, "unknown task_id; POST /certify first")
    return _envelope(cert)


@app.post("/verify")
def verify(payload: dict[str, Any]) -> dict[str, Any]:
    # hash-only v1: echo the embedded frontier verdict + task_id. (Offline Ed25519 signature
    # verification lands with --cert-trust=signed; this is the labeled placeholder for it.)
    cert = payload.get("certificate", payload)
    fe = cert.get("verdicts", {}).get("negotiation_frontier_efficient", {})
    return {
        "frontier_efficient": fe.get("passed"),
        "task_id": cert.get("provenance", {}).get("trace_sha256"),
        "note": "hash-only: verdict echoed from certificate; signature check pending signed mode.",
    }


def main() -> None:
    import uvicorn

    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8000)
    args = ap.parse_args()
    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
