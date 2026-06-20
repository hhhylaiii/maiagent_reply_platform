from __future__ import annotations

import random
import time
from typing import Protocol

# Routing strategies recognized by ``get_provider`` and validated at the API
# boundary (see ``ScenarioWriteSerializer.validate_config``). Kept here so the
# router and the validator agree on the allowed set from a single source.
STRATEGY_DEFAULT = "default"
STRATEGY_WEIGHTED = "weighted"
STRATEGY_FALLBACK = "fallback"
ROUTING_STRATEGIES = frozenset(
    {STRATEGY_DEFAULT, STRATEGY_WEIGHTED, STRATEGY_FALLBACK},
)

# Tag used when a routing block carries no usable provider, so a reply is still
# produced (and traceable) instead of erroring on a misconfiguration.
DEFAULT_MODEL_NAME = "simulated-v1"


class AIServiceError(Exception):
    """Raised when a reply provider fails to generate a reply.

    The Celery task retries on this error and, once retries are exhausted, marks
    the conversation as failed (FR-008).

    ``retryable`` classifies the failure so the task can tell transient provider
    errors (429/5xx/timeout) — worth retrying with backoff — from permanent ones
    (4xx parameter errors), which should fail fast. It defaults to ``True`` so an
    unclassified failure is still retried, the safer default for transient-looking
    errors (issue #18).
    """

    def __init__(self, *args: object, retryable: bool = True) -> None:
        super().__init__(*args)
        self.retryable = retryable


class ReplyProvider(Protocol):
    """Seam for reply generation backends (the multi-model routing point).

    ``name`` identifies which model produced a reply; the reply service records
    it on the assistant ``Message`` so every reply is traceable to its model.
    """

    name: str

    def generate(self, prompt: str, config: dict) -> str: ...


class SimulatedReplyProvider:
    """Deterministic-ish provider used until real models are wired in.

    Honors ``config`` keys: ``model_name`` (tagged in the reply), ``max_latency_ms``
    with ``simulate_latency`` (optional injected delay), and ``force_failure`` (raises
    ``AIServiceError`` to exercise the failure path).

    A routing-supplied ``name`` takes precedence over ``config["model_name"]`` so a
    weighted/fallback split is reflected in the reply tag and recorded metadata.
    """

    def __init__(self, name: str | None = None) -> None:
        self._name = name

    @property
    def name(self) -> str:
        return self._name or DEFAULT_MODEL_NAME

    def generate(self, prompt: str, config: dict) -> str:
        if config.get("force_failure"):
            msg = "Simulated provider failure"
            raise AIServiceError(msg)
        if config.get("force_failure_non_retryable"):
            # Models a permanent (4xx-style) failure: fail fast, never retry.
            msg = "Simulated non-retryable provider failure"
            raise AIServiceError(msg, retryable=False)
        if config.get("simulate_latency"):
            latency_ms = min(int(config.get("max_latency_ms", 0)), 1000)
            time.sleep(latency_ms / 1000)
        model_name = self._name or config.get("model_name", DEFAULT_MODEL_NAME)
        return f"[{model_name}] Reply to: {prompt.strip()[:500]}"


# Registry mapping a routing provider name to the class that serves it. New real
# model backends register here (name → class) without touching routing logic.
# Until the real SDKs land (depends on #18 retry/backoff and #20 observability,
# plus ml-platform sign-off), unknown names fall back to the simulated provider
# so weighted/fallback routing is exercisable end-to-end and stays traceable.
PROVIDER_REGISTRY: dict[str, type[ReplyProvider]] = {
    DEFAULT_MODEL_NAME: SimulatedReplyProvider,
}


def build_provider(name: str) -> ReplyProvider:
    """Instantiate the registered provider for ``name`` (simulated if unknown).

    The chosen class is constructed with the routing ``name`` so its ``name``
    property reflects the model that was actually selected.
    """
    provider_cls = PROVIDER_REGISTRY.get(name, SimulatedReplyProvider)
    return provider_cls(name=name)


class FallbackProvider:
    """Tries providers in declared order, returning the first successful reply.

    Records the name of the provider that actually produced the reply, so the
    caller can trace which model was used by reading ``name`` *after* ``generate``.
    Raises ``AIServiceError`` only when every candidate fails (the task then retries
    the whole chain).
    """

    def __init__(self, names: list[str]) -> None:
        self._names = names
        # Optimistic default; updated to whichever candidate actually succeeds.
        self._used = names[0] if names else DEFAULT_MODEL_NAME

    @property
    def name(self) -> str:
        return self._used

    def generate(self, prompt: str, config: dict) -> str:
        last_error: AIServiceError | None = None
        for candidate in self._names:
            try:
                reply = build_provider(candidate).generate(prompt, config)
            except AIServiceError as exc:
                last_error = exc
                continue
            self._used = candidate
            return reply
        if last_error is not None:
            raise last_error
        msg = "No providers configured for fallback routing"
        raise AIServiceError(msg)


def get_provider(scenario) -> ReplyProvider:
    """Resolve the reply provider for a scenario from its routing config.

    Reads the optional ``config["routing"]`` block and selects a provider by
    ``strategy``:

    - ``default`` (or absent routing): the first declared provider, else simulated.
    - ``weighted``: a random provider weighted by each entry's ``weight``.
    - ``fallback``: a chain that tries providers in order until one succeeds.

    Weights are read from ``config`` on every call, so adjustments made through the
    Scenario API/Admin take effect immediately with no redeploy or restart.
    """
    config = getattr(scenario, "config", None) or {}
    routing = config.get("routing")
    if not isinstance(routing, dict):
        return SimulatedReplyProvider()

    # Tolerate malformed entries here even though the API/admin validate routing:
    # config can still be written via shell/data-migration/direct ORM, and an
    # uncaught error in get_provider runs inside the Celery task — it would not be
    # an AIServiceError, so the task would crash and leave the conversation stuck
    # in PROCESSING. Degrading to the simulated provider keeps replies flowing.
    providers = _well_formed_providers(routing.get("providers"))
    if not providers:
        return SimulatedReplyProvider()

    strategy = routing.get("strategy", STRATEGY_DEFAULT)
    if strategy == STRATEGY_WEIGHTED:
        return _weighted_provider(providers)
    if strategy == STRATEGY_FALLBACK:
        return FallbackProvider([p["name"] for p in providers])
    # default strategy: serve the first declared provider.
    return build_provider(providers[0]["name"])


def _well_formed_providers(providers: object) -> list[dict]:
    """Keep only provider entries with a non-empty string ``name``.

    Drops anything malformed (non-list input, scalar entries, missing/blank name)
    so a bad routing block degrades gracefully instead of raising at reply time.
    """
    if not isinstance(providers, list):
        return []
    return [
        provider
        for provider in providers
        if isinstance(provider, dict)
        and isinstance(provider.get("name"), str)
        and provider["name"].strip()
    ]


def _safe_weight(value: object) -> int:
    """Coerce a provider ``weight`` to a non-negative int, defaulting to 0.

    A non-numeric weight (possible when validation was bypassed) must not raise
    inside the router; it simply contributes no share to the weighted draw.
    """
    try:
        return max(int(value), 0)  # type: ignore[arg-type]
    except TypeError, ValueError:
        return 0


def _weighted_provider(providers: list[dict]) -> ReplyProvider:
    """Pick one provider at random, weighted by each entry's ``weight``.

    A routing block whose weights sum to zero is treated as uniform so a
    misconfiguration still serves traffic instead of raising.
    """
    names = [p["name"] for p in providers]
    weights = [_safe_weight(p.get("weight", 0)) for p in providers]
    if sum(weights) <= 0:
        # Non-cryptographic traffic splitting; randomness is not security-relevant.
        chosen = random.choice(names)  # noqa: S311
    else:
        chosen = random.choices(names, weights=weights, k=1)[0]  # noqa: S311
    return build_provider(chosen)
