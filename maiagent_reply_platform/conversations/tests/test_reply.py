from __future__ import annotations

from unittest import mock

import pytest

from maiagent_reply_platform.conversations.models import Role
from maiagent_reply_platform.conversations.models import Status
from maiagent_reply_platform.conversations.services import reply as reply_mod
from maiagent_reply_platform.conversations.tests.factories import ConversationFactory
from maiagent_reply_platform.conversations.tests.factories import MessageFactory
from maiagent_reply_platform.conversations.tests.factories import ScenarioFactory

pytestmark = pytest.mark.django_db


class _SpyProvider:
    """Captures what ``generate_reply`` hands to the provider seam."""

    name = "spy"

    def __init__(self, captured: dict) -> None:
        self._captured = captured

    def generate(self, prompt: str, config: dict) -> str:
        self._captured["prompt"] = prompt
        self._captured["config"] = config
        return "pong"


class TestGenerateReplyPromptHandoff:
    def test_passes_user_content_as_prompt_and_persona_via_config(self):
        # The scenario persona must reach the provider through ``config`` (so a
        # provider can route it to a model's dedicated system field) instead of
        # being pre-concatenated into the prompt text.
        scenario = ScenarioFactory(config={"system_prompt": "Be terse."})
        conversation = ConversationFactory(scenario=scenario, status=Status.PENDING)
        MessageFactory(conversation=conversation, role=Role.USER, content="ping")

        captured: dict = {}
        spy = _SpyProvider(captured)
        with mock.patch.object(reply_mod, "get_provider", return_value=spy):
            reply_mod.generate_reply(conversation)

        assert captured["prompt"] == "ping"
        assert captured["config"]["system_prompt"] == "Be terse."

    def test_persists_assistant_reply_with_provider_name(self):
        scenario = ScenarioFactory(config={"system_prompt": "Be terse."})
        conversation = ConversationFactory(scenario=scenario, status=Status.PENDING)
        MessageFactory(conversation=conversation, role=Role.USER, content="ping")

        spy = _SpyProvider({})
        with mock.patch.object(reply_mod, "get_provider", return_value=spy):
            reply = reply_mod.generate_reply(conversation)

        assert reply.role == Role.ASSISTANT
        assert reply.content == "pong"
        assert reply.metadata == {"model_name": "spy"}
