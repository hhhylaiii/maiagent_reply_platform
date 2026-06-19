from __future__ import annotations

from .ai_client import ROUTING_STRATEGIES

# Bounds for the optional ``routing`` block (issue #17). Weight is a relative,
# non-negative share; the upper bound keeps a single misconfigured entry from
# overflowing the weighted draw and caps the provider list to a sane size.
ROUTING_MAX_PROVIDERS = 20
ROUTING_MAX_WEIGHT = 1_000_000


class ConfigValidationError(ValueError):
    """Raised when a scenario ``config`` fails boundary validation.

    A plain ``ValueError`` subclass so every boundary that edits a scenario (the
    DRF serializer and the Django admin form) can catch it and re-raise in its own
    framework's error type, while the routing rules live in one place.
    """


def validate_routing(routing: object) -> None:
    """Validate the optional multi-model ``routing`` block (issue #17).

    ``strategy`` must be a recognized value and ``providers`` a non-empty, bounded
    list of ``{name, weight}`` objects with a non-empty name and a non-negative
    integer weight. Raises ``ConfigValidationError`` on the first problem so a
    malformed block is rejected at every edit boundary instead of reaching
    ``get_provider`` at reply time.
    """
    if not isinstance(routing, dict):
        msg = "'routing' must be a JSON object."
        raise ConfigValidationError(msg)

    strategy = routing.get("strategy", "default")
    if strategy not in ROUTING_STRATEGIES:
        allowed = ", ".join(sorted(ROUTING_STRATEGIES))
        msg = f"'routing.strategy' must be one of: {allowed}."
        raise ConfigValidationError(msg)

    providers = routing.get("providers")
    if not isinstance(providers, list) or not providers:
        msg = "'routing.providers' must be a non-empty list."
        raise ConfigValidationError(msg)
    if len(providers) > ROUTING_MAX_PROVIDERS:
        msg = f"'routing.providers' must not exceed {ROUTING_MAX_PROVIDERS} entries."
        raise ConfigValidationError(msg)

    for provider in providers:
        _validate_routing_provider(provider)


def _validate_routing_provider(provider: object) -> None:
    """Validate a single ``{name, weight}`` entry within ``routing.providers``."""
    if not isinstance(provider, dict):
        msg = "Each routing provider must be a JSON object."
        raise ConfigValidationError(msg)

    name = provider.get("name")
    if not isinstance(name, str) or not name.strip():
        msg = "Each routing provider must have a non-empty 'name' string."
        raise ConfigValidationError(msg)

    if "weight" in provider:
        weight = provider["weight"]
        # bool is a subclass of int, so reject it explicitly.
        if isinstance(weight, bool) or not isinstance(weight, int):
            msg = "Routing provider 'weight' must be an integer."
            raise ConfigValidationError(msg)
        if not 0 <= weight <= ROUTING_MAX_WEIGHT:
            msg = (
                f"Routing provider 'weight' must be between 0 and {ROUTING_MAX_WEIGHT}."
            )
            raise ConfigValidationError(msg)
