"""Smoke test for Service B (chainaim-deal-to-settlement).

Drives the running Service B over HTTP -- no imports of B's internals, so it is cwd-independent
and exercises exactly what OpenClaw would. Requires Service B (and, for the deal check, Services
A and the verifier) to be running.

Usage:
    uv run python smoke.py
    uv run python smoke.py --base-url http://localhost:7002 --usecase invoice
    uv run python smoke.py --skip-deal          # health/pubkey/usecases only (no A/verifier needed)

Exit code is non-zero if any checked step fails.
"""

from __future__ import annotations

import argparse
import sys
from typing import Any

import httpx


def _get(client: httpx.Client, base: str, path: str) -> dict[str, Any]:
    r = client.get(f"{base}{path}")
    r.raise_for_status()
    return r.json()


def main() -> int:
    ap = argparse.ArgumentParser(description="Service B smoke test")
    ap.add_argument("--base-url", default="http://localhost:7002")
    ap.add_argument("--usecase", default="invoice", help="use-case pack for the /demo/deal check")
    ap.add_argument("--attrs", type=int, default=4)
    ap.add_argument("--timeout", type=float, default=30.0)
    ap.add_argument(
        "--skip-deal",
        action="store_true",
        help="only check health/pubkey/usecases (no upstream A/verifier required)",
    )
    args = ap.parse_args()
    base = args.base_url.rstrip("/")

    ok = True
    with httpx.Client(timeout=args.timeout) as client:
        try:
            health = _get(client, base, "/health")
            assert health.get("status") == "ok", health
            print(f"[ok]   GET /health -> {health}")
        except Exception as e:  # noqa: BLE001 - smoke test reports and continues
            ok = False
            print(f"[FAIL] GET /health -> {e}")

        try:
            pk = _get(client, base, "/pubkey")
            assert len(pk.get("pubkey", "")) == 64, pk
            print(f"[ok]   GET /pubkey -> {pk['pubkey']}")
        except Exception as e:  # noqa: BLE001
            ok = False
            print(f"[FAIL] GET /pubkey -> {e}")

        try:
            uc = _get(client, base, "/usecases")
            print(f"[ok]   GET /usecases -> {uc['usecases']}")
        except Exception as e:  # noqa: BLE001
            ok = False
            print(f"[FAIL] GET /usecases -> {e}")

        if not args.skip_deal:
            try:
                deal = _get(client, base, f"/demo/deal?usecase={args.usecase}&attrs={args.attrs}")
                assert deal.get("ref"), deal
                assert deal.get("display"), "empty display"
                settled = deal["settlement"].get("settled_total")
                print(f"[ok]   GET /demo/deal?usecase={args.usecase} -> ref={deal['ref']} "
                      f"settled_total={settled}")
                print("----- display -----")
                print(deal["display"])
                print("-------------------")
            except Exception as e:  # noqa: BLE001
                ok = False
                print(f"[FAIL] GET /demo/deal?usecase={args.usecase} -> {e}")

    print("SMOKE: PASS" if ok else "SMOKE: FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
