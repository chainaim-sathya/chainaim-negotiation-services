"""The ONLY outbound I/O boundary of Service B.

Service B meets Service A and the settlement-verifier over HTTP only (no shared code). These thin
clients are what production uses; tests inject fakes with the same method signatures, so the whole
orchestration is exercised without any network or the `-ext` repo being up.
"""

from __future__ import annotations

from typing import Any

import httpx


class CertifierClient:
    """Talks to Service A (chainaim-agent-negotiation-certifier)."""

    def __init__(self, base_url: str, timeout: float = 15.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def certify(self, attrs: int = 4) -> dict[str, Any]:
        r = httpx.post(
            f"{self.base_url}/certify", json={"attrs": attrs}, timeout=self.timeout
        )
        r.raise_for_status()
        return r.json()


class VerifierClient:
    """Talks to the nisha settlement-verifier (`-ext` repo)."""

    def __init__(self, base_url: str, timeout: float = 15.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def open(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self._post("/settle/open", payload)

    def advance(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self._post("/settle/advance", payload)

    def close(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self._post("/settle/close", payload)

    def verify(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Offline re-check of a returned {receipt, trace, verdict_signature}."""
        return self._post("/verify", payload)

    def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        r = httpx.post(f"{self.base_url}{path}", json=payload, timeout=self.timeout)
        r.raise_for_status()
        return r.json()
