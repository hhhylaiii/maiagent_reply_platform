from __future__ import annotations

import time
from typing import Protocol


class AIServiceError(Exception):
    """Raised when a reply provider fails to generate a reply.

    The Celery task retries on this error and, once retries are exhausted, marks
    the conversation as failed (FR-008).
    """


class ReplyProvider(Protocol):
    """Seam for reply generation backends (the P4 multi-model routing point)."""

    def generate(self, prompt: str, config: dict) -> str: ...


class SimulatedReplyProvider:
    """Deterministic-ish provider used until a real model is wired in.

    Honors ``config`` keys: ``model_name`` (tagged in the reply), ``max_latency_ms``
    with ``simulate_latency`` (optional injected delay), and ``force_failure`` (raises
    ``AIServiceError`` to exercise the failure path).
    """

    def generate(self, prompt: str, config: dict) -> str:
        if config.get("force_failure"):
            msg = "Simulated provider failure"
            raise AIServiceError(msg)
        if config.get("simulate_latency"):
            latency_ms = min(int(config.get("max_latency_ms", 0)), 1000)
            time.sleep(latency_ms / 1000)
        model_name = config.get("model_name", "simulated-v1")
        return f"[{model_name}] Reply to: {prompt.strip()[:500]}"


def get_provider(scenario) -> ReplyProvider:
    """Resolve the reply provider for a scenario.

    Currently always returns the simulated provider; this is the extension point
    for scenario-driven model routing (P4) without changing callers.
    """
    return SimulatedReplyProvider()
