from __future__ import annotations

import json
import random
import time
import urllib.error
import urllib.request
from threading import Lock
from typing import Protocol

from django.conf import settings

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


def _apply_system_prompt(prompt: str, config: dict) -> str:
    """Prefix the scenario ``system_prompt`` persona onto ``prompt`` when present.

    Used by the simulated path so the active scenario stays visible in the echo.
    The Ollama path does not use this — it sends the persona in the dedicated
    ``system`` field instead (a far stronger signal for the model).
    """
    system_prompt = config.get("system_prompt", "")
    if isinstance(system_prompt, str) and system_prompt.strip():
        return f"{system_prompt}\n\n{prompt}".strip()
    return prompt


class SimulatedReplyProvider:
    """Deterministic-ish provider used until real models are wired in.

    Honors ``config`` keys: ``simulated_reply`` (a fixed canned answer returned
    verbatim so a scenario shows a stable style with no LLM available),
    ``model_name`` (tagged in the reply), ``system_prompt`` (the scenario persona,
    prefixed onto the echo so the active scenario stays visible in the simulated
    path), ``max_latency_ms`` with ``simulate_latency`` (optional injected delay),
    and ``force_failure`` (raises ``AIServiceError`` to exercise the failure path).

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
        canned = config.get("simulated_reply")
        if isinstance(canned, str) and canned.strip():
            # A scenario can pin a fixed simulated answer so each scenario shows a
            # stable, recognizable style even when no LLM (Ollama) is available.
            return canned
        model_name = self._name or config.get("model_name", DEFAULT_MODEL_NAME)
        styled = _apply_system_prompt(prompt, config)
        return f"[{model_name}] Reply to: {styled.strip()[:500]}"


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


# Reply source modes selected by ``AI_PROVIDER`` (issue #24). ``auto`` probes the
# local Ollama server and uses it when a model is available, otherwise falls back
# to the simulated provider; ``ollama``/``simulated`` force a single source.
SOURCE_AUTO = "auto"
SOURCE_OLLAMA = "ollama"
SOURCE_SIMULATED = "simulated"

# HTTP status boundaries used to classify an Ollama failure as retryable. 5xx and
# 429 are transient (worth a backoff retry); other 4xx are permanent config errors
# (e.g. model not pulled) that should fail fast. ``_HTTP_ERROR_FLOOR`` is the first
# non-success status the probe treats as unreachable.
_HTTP_ERROR_FLOOR = 400
_HTTP_TOO_MANY_REQUESTS = 429
_HTTP_SERVER_ERROR_FLOOR = 500


class OllamaReplyProvider:
    """Generates replies from a local Ollama server's ``/api/generate`` endpoint.

    Network, timeout, and HTTP errors are converted to ``AIServiceError`` so the
    Celery task's retry/fail-fast flow (FR-008) applies unchanged: transient
    failures (timeout, connection reset, 5xx, 429) are retryable; permanent ones
    (4xx, empty/garbled body) fail fast. The model is fixed by configuration
    (``OLLAMA_MODEL``); multi-model *routing* is a simulated-era concept and is
    bypassed when Ollama is the active source, but the scenario's ``system_prompt``
    is honored: it is sent in Ollama's dedicated ``system`` field so each scenario
    drives a distinct reply style.
    """

    def __init__(self, model: str, base_url: str, timeout: float) -> None:
        self._model = model
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout

    @property
    def name(self) -> str:
        return self._model

    def generate(self, prompt: str, config: dict) -> str:
        # The model is fixed by settings, but the scenario persona rides in
        # ``config["system_prompt"]`` and is forwarded to Ollama's ``system`` field
        # so each scenario yields a distinct reply style. Routing keys in ``config``
        # remain ignored (the active model is settings-driven).
        url = f"{self._base_url}/api/generate"
        payload: dict[str, object] = {
            "model": self._model,
            "prompt": prompt,
            "stream": False,
        }
        system_prompt = (config or {}).get("system_prompt", "")
        if isinstance(system_prompt, str) and system_prompt.strip():
            payload["system"] = system_prompt
        body = json.dumps(payload).encode()
        request = urllib.request.Request(  # noqa: S310 - URL is operator-configured
            url,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        raw = self._read(request)
        return self._parse(raw)

    def _read(self, request: urllib.request.Request) -> bytes:
        try:
            with urllib.request.urlopen(  # noqa: S310 - operator-configured URL
                request,
                timeout=self._timeout,
            ) as response:
                return response.read()
        except urllib.error.HTTPError as exc:
            retryable = (
                exc.code >= _HTTP_SERVER_ERROR_FLOOR
                or exc.code == _HTTP_TOO_MANY_REQUESTS
            )
            msg = f"Ollama returned HTTP {exc.code}"
            raise AIServiceError(msg, retryable=retryable) from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            # Connection refused / DNS / read timeout: transient, worth retrying.
            msg = "Ollama request failed to connect"
            raise AIServiceError(msg, retryable=True) from exc

    def _parse(self, raw: bytes) -> str:
        try:
            payload = json.loads(raw)
        except (json.JSONDecodeError, ValueError) as exc:
            msg = "Ollama returned a non-JSON body"
            raise AIServiceError(msg, retryable=False) from exc
        text = payload.get("response", "") if isinstance(payload, dict) else ""
        if not text:
            # A working model should not return empty; treat as a permanent
            # (config/model) problem and fail fast rather than burn retries.
            msg = "Ollama returned an empty response"
            raise AIServiceError(msg, retryable=False)
        return text


# Module-level probe cache so ``auto`` mode does not hit ``/api/tags`` on every
# reply. Guarded by a lock because Celery workers may call concurrently.
_probe_cache: dict[str, float | bool] = {"checked_at": 0.0, "available": False}
_probe_lock = Lock()


def reset_probe_cache() -> None:
    """Clear the cached Ollama liveness result (used by tests and on config change)."""
    with _probe_lock:
        _probe_cache["checked_at"] = 0.0
        _probe_cache["available"] = False


def ollama_available() -> bool:
    """Return whether the local Ollama server is reachable with a usable model.

    Result is cached for ``OLLAMA_PROBE_TTL`` seconds so ``auto`` mode stays cheap.
    """
    ttl = getattr(settings, "OLLAMA_PROBE_TTL", 60.0)
    now = time.monotonic()
    with _probe_lock:
        checked_at = _probe_cache["checked_at"]
        if checked_at and now - checked_at < ttl:
            return bool(_probe_cache["available"])

    # Probe outside the lock so concurrent callers don't serialize on network I/O.
    # A brief race may run the probe twice; the result is idempotent, so storing
    # the latest is fine.
    available = _probe_ollama()
    with _probe_lock:
        _probe_cache["checked_at"] = time.monotonic()
        _probe_cache["available"] = available
    return available


def _probe_ollama() -> bool:
    """One liveness check against ``/api/tags``; never raises (auto must degrade)."""
    base_url = settings.OLLAMA_BASE_URL.rstrip("/")
    timeout = getattr(settings, "OLLAMA_PROBE_TIMEOUT", 2.0)
    url = f"{base_url}/api/tags"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:  # noqa: S310
            if response.status >= _HTTP_ERROR_FLOOR:
                return False
            payload = json.loads(response.read())
    except urllib.error.URLError, TimeoutError, OSError, ValueError:
        return False
    models = payload.get("models") if isinstance(payload, dict) else None
    return _model_available(models)


def _model_available(models: object) -> bool:
    """Whether the configured ``OLLAMA_MODEL`` is among the server's tags.

    With no model configured, any available model counts. A bare model name (no
    ``:tag``) matches a pulled ``name:tag`` so ``llama3.2`` matches ``llama3.2:latest``.
    """
    if not isinstance(models, list):
        return False
    names = {m.get("name") for m in models if isinstance(m, dict)}
    wanted = getattr(settings, "OLLAMA_MODEL", "")
    if not wanted:
        return bool(names)
    if wanted in names:
        return True
    return any(isinstance(n, str) and n.startswith(f"{wanted}:") for n in names)


def _resolve_source() -> str:
    """Resolve the effective reply source from ``AI_PROVIDER`` (probing if ``auto``)."""
    mode = getattr(settings, "AI_PROVIDER", SOURCE_AUTO)
    if mode == SOURCE_OLLAMA:
        return SOURCE_OLLAMA
    if mode == SOURCE_SIMULATED:
        return SOURCE_SIMULATED
    # ``auto`` (and any unrecognized value): use Ollama only when it is reachable.
    return SOURCE_OLLAMA if ollama_available() else SOURCE_SIMULATED


def _build_ollama_provider() -> OllamaReplyProvider:
    return OllamaReplyProvider(
        model=settings.OLLAMA_MODEL,
        base_url=settings.OLLAMA_BASE_URL,
        timeout=getattr(settings, "OLLAMA_TIMEOUT", 30.0),
    )


def get_provider(scenario) -> ReplyProvider:
    """Resolve the reply provider for a scenario.

    First selects the reply *source* from ``AI_PROVIDER`` (issue #24): when Ollama
    is active, an ``OllamaReplyProvider`` is returned and scenario routing is
    bypassed. Otherwise the simulated source is used and the optional
    ``config["routing"]`` block selects a provider by ``strategy``:

    - ``default`` (or absent routing): the first declared provider, else simulated.
    - ``weighted``: a random provider weighted by each entry's ``weight``.
    - ``fallback``: a chain that tries providers in order until one succeeds.

    Weights are read from ``config`` on every call, so adjustments made through the
    Scenario API/Admin take effect immediately with no redeploy or restart.
    """
    if _resolve_source() == SOURCE_OLLAMA:
        return _build_ollama_provider()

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
