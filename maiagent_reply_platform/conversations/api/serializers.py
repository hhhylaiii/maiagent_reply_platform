from __future__ import annotations

import json

from rest_framework import serializers

from maiagent_reply_platform.conversations.models import Conversation
from maiagent_reply_platform.conversations.models import Message
from maiagent_reply_platform.conversations.models import Scenario
from maiagent_reply_platform.conversations.services.ai_client import ROUTING_STRATEGIES

MESSAGE_MAX_LENGTH = 4000

# Bounds for the free-form scenario ``config`` JSON. Staff supply it, but it
# feeds reply generation, so validate the recognized keys' types and cap the
# overall size. Unknown keys are allowed through as the forward-compatible
# extension point for P4 multi-model routing.
CONFIG_MAX_BYTES = 10_000
CONFIG_MAX_LATENCY_MS = 60_000
# Recognized config keys consumed by the reply provider, mapped to their
# expected JSON type. ``max_latency_ms`` is validated separately (range + the
# bool-is-an-int pitfall).
CONFIG_FIELD_TYPES: dict[str, type] = {
    "system_prompt": str,
    "model_name": str,
    "simulate_latency": bool,
    "force_failure": bool,
}
# Bounds for the optional ``routing`` block (issue #17). Weight is a relative,
# non-negative share; the upper bound keeps a single misconfigured entry from
# overflowing the weighted draw and caps the provider list to a sane size.
ROUTING_MAX_PROVIDERS = 20
ROUTING_MAX_WEIGHT = 1_000_000


class MessageSerializer(serializers.ModelSerializer[Message]):
    """Read serializer for a single message turn."""

    class Meta:
        model = Message
        fields = ["id", "role", "content", "metadata", "created_at"]
        read_only_fields = fields


class ConversationSerializer(serializers.ModelSerializer[Conversation]):
    """Read serializer for a conversation and its turns.

    Intentionally omits ``error_detail`` so internal failure context is never
    exposed to clients (FR-014).
    """

    scenario = serializers.SlugRelatedField(slug_field="slug", read_only=True)
    messages = MessageSerializer(many=True, read_only=True)

    class Meta:
        model = Conversation
        fields = ["id", "scenario", "status", "messages", "created_at", "updated_at"]
        read_only_fields = fields


class ConversationCreateSerializer(serializers.Serializer):
    """Validate a new query submission.

    ``scenario`` (slug) is optional; when provided it must reference an active
    scenario, otherwise the default scenario is applied by the view (FR-009).
    """

    message = serializers.CharField(min_length=1, max_length=MESSAGE_MAX_LENGTH)
    scenario = serializers.SlugField(required=False, allow_null=True)

    def validate_scenario(self, value: str | None) -> Scenario | None:
        if not value:
            return None
        try:
            return Scenario.objects.get(slug=value, is_active=True)
        except Scenario.DoesNotExist as exc:
            msg = "Unknown or inactive scenario."
            raise serializers.ValidationError(msg) from exc


class MessageCreateSerializer(serializers.Serializer):
    """Validate a follow-up user message."""

    content = serializers.CharField(min_length=1, max_length=MESSAGE_MAX_LENGTH)


class ScenarioSerializer(serializers.ModelSerializer[Scenario]):
    """Read serializer exposing a scenario's full settings (FR-011)."""

    class Meta:
        model = Scenario
        fields = [
            "slug",
            "name",
            "description",
            "config",
            "is_default",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


class ScenarioWriteSerializer(serializers.ModelSerializer[Scenario]):
    """Write serializer for staff-managed scenario create/update.

    ``name`` and ``slug`` are required; the single-default invariant is enforced
    by ``Scenario.save()`` (which unsets the previous default) plus the DB-level
    constraint, so it is not duplicated here. ``config`` is validated for type
    and size (see ``validate_config``).
    """

    # Declared explicitly so DRF does not derive a field-level UniqueValidator
    # from the partial unique constraint on is_default. Promoting a scenario to
    # default is allowed (it demotes the previous one); rejecting it at write
    # time would break that flow.
    is_default = serializers.BooleanField(required=False)

    class Meta:
        model = Scenario
        fields = ["name", "slug", "description", "config", "is_default", "is_active"]

    def validate_config(self, value: object) -> dict:
        """Validate the free-form ``config`` object at the API boundary.

        Enforces that ``config`` is a JSON object within a size cap and that any
        recognized key carries the correct type/range, so a malformed config is
        rejected here rather than failing later during reply generation. Unknown
        keys pass through untouched (forward-compatible extension point).
        """
        if not isinstance(value, dict):
            msg = "Must be a JSON object."
            raise serializers.ValidationError(msg)

        if len(json.dumps(value)) > CONFIG_MAX_BYTES:
            msg = f"Must not exceed {CONFIG_MAX_BYTES} bytes when serialized."
            raise serializers.ValidationError(msg)

        for key, expected_type in CONFIG_FIELD_TYPES.items():
            if key in value and not isinstance(value[key], expected_type):
                msg = f"'{key}' must be of type {expected_type.__name__}."
                raise serializers.ValidationError(msg)

        if "max_latency_ms" in value:
            latency = value["max_latency_ms"]
            # bool is a subclass of int, so reject it explicitly.
            if isinstance(latency, bool) or not isinstance(latency, int):
                msg = "'max_latency_ms' must be an integer."
                raise serializers.ValidationError(msg)
            if not 0 <= latency <= CONFIG_MAX_LATENCY_MS:
                msg = f"'max_latency_ms' must be between 0 and {CONFIG_MAX_LATENCY_MS}."
                raise serializers.ValidationError(msg)

        if "routing" in value:
            self._validate_routing(value["routing"])

        return value

    @staticmethod
    def _validate_routing(routing: object) -> None:
        """Validate the optional multi-model ``routing`` block (issue #17).

        Rejects a malformed routing structure here so it cannot reach
        ``get_provider`` at reply time. ``strategy`` must be a recognized value and
        ``providers`` a non-empty list of ``{name, weight}`` objects with a
        non-negative integer weight. Weights need not sum to anything specific —
        they are relative shares — but every provider must be nameable.
        """
        if not isinstance(routing, dict):
            msg = "'routing' must be a JSON object."
            raise serializers.ValidationError(msg)

        strategy = routing.get("strategy", "default")
        if strategy not in ROUTING_STRATEGIES:
            allowed = ", ".join(sorted(ROUTING_STRATEGIES))
            msg = f"'routing.strategy' must be one of: {allowed}."
            raise serializers.ValidationError(msg)

        providers = routing.get("providers")
        if not isinstance(providers, list) or not providers:
            msg = "'routing.providers' must be a non-empty list."
            raise serializers.ValidationError(msg)
        if len(providers) > ROUTING_MAX_PROVIDERS:
            msg = (
                f"'routing.providers' must not exceed {ROUTING_MAX_PROVIDERS} entries."
            )
            raise serializers.ValidationError(msg)

        for provider in providers:
            ScenarioWriteSerializer._validate_routing_provider(provider)

    @staticmethod
    def _validate_routing_provider(provider: object) -> None:
        """Validate a single ``{name, weight}`` entry within ``routing.providers``."""
        if not isinstance(provider, dict):
            msg = "Each routing provider must be a JSON object."
            raise serializers.ValidationError(msg)

        name = provider.get("name")
        if not isinstance(name, str) or not name.strip():
            msg = "Each routing provider must have a non-empty 'name' string."
            raise serializers.ValidationError(msg)

        if "weight" in provider:
            weight = provider["weight"]
            # bool is a subclass of int, so reject it explicitly.
            if isinstance(weight, bool) or not isinstance(weight, int):
                msg = "Routing provider 'weight' must be an integer."
                raise serializers.ValidationError(msg)
            if not 0 <= weight <= ROUTING_MAX_WEIGHT:
                msg = (
                    f"Routing provider 'weight' must be between 0 "
                    f"and {ROUTING_MAX_WEIGHT}."
                )
                raise serializers.ValidationError(msg)
