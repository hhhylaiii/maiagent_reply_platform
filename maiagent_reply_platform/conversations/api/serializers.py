from __future__ import annotations

from rest_framework import serializers

from maiagent_reply_platform.conversations.models import Conversation
from maiagent_reply_platform.conversations.models import Message
from maiagent_reply_platform.conversations.models import Scenario

MESSAGE_MAX_LENGTH = 4000


class MessageSerializer(serializers.ModelSerializer[Message]):
    """Read serializer for a single message turn."""

    class Meta:
        model = Message
        fields = ["id", "role", "content", "created_at"]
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
    by ``Scenario.save()`` so it is not duplicated here.
    """

    class Meta:
        model = Scenario
        fields = ["name", "slug", "description", "config", "is_default", "is_active"]
