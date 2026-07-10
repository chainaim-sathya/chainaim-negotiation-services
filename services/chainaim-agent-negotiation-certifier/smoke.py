"""Smoke test — verifies the PR-47 import + run path in THIS environment.

Runs the negotiation scenario in-process and prints the certificate. If this prints a
certificate JSON, the whole foundation works and the web service (app.py) will run.

Usage:
    uv run python smoke.py                 # 4-attr, exhaustive
    uv run python smoke.py --grid-step 1
"""

from __future__ import annotations

import argparse
import asyncio
import tempfile
from pathlib import Path
from typing import Any

from nest_core.negotiation_certificate import certificate_json, negotiation_certificate
from nest_core.runner import ScenarioRunner
from nest_core.scenario import ScenarioConfig

SCENARIOS = Path(__file__).parent / "scenarios"
DEFAULT = "multi_attribute_market_4attr_price_deadline_quantity_quality.yaml"


async def build_cert(yaml_name: str, grid_step: int) -> dict[str, Any]:
    cfg = ScenarioConfig.from_yaml(SCENARIOS / yaml_name)
    with tempfile.TemporaryDirectory() as tmp:
        cfg.output.trace = str(Path(tmp) / "trace.jsonl")
        cfg.output.report = None
        cfg.metrics = []  # skip metrics/HTML report (avoids extra deps, faster)
        trace = await ScenarioRunner(cfg).run()
        # scenario= names the coarse 4-attr scenario in provenance (else it defaults to the
        # tempfile stem "trace").
        return negotiation_certificate(
            trace, grid_step=grid_step, scenario=Path(yaml_name).stem
        )


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenario", default=DEFAULT)
    ap.add_argument("--grid-step", type=int, default=1)
    args = ap.parse_args()

    cert = asyncio.run(build_cert(args.scenario, args.grid_step))
    print(certificate_json(cert))
    print(
        f"\nOK: {cert['summary']['pairs_scored']} pairs, "
        f"scenario={cert['provenance']['scenario']}, "
        f"attributes={cert['attributes']}, "
        f"on_frontier={cert['summary']['on_frontier']}, "
        f"task_id={cert['provenance']['trace_sha256'][:16]}..."
    )


if __name__ == "__main__":
    main()
