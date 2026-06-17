from __future__ import annotations

import pytest

from maiagent_reply_platform.conversations.models import Conversation
from maiagent_reply_platform.conversations.models import Message
from maiagent_reply_platform.conversations.models import Role
from maiagent_reply_platform.conversations.models import Scenario
from maiagent_reply_platform.conversations.models import Status
from maiagent_reply_platform.conversations.tests.factories import ConversationFactory
from maiagent_reply_platform.conversations.tests.factories import MessageFactory
from maiagent_reply_platform.conversations.tests.factories import ScenarioFactory

pytestmark = pytest.mark.django_db


class TestScenario:
    def test_str_returns_name(self):
        scenario = ScenarioFactory(name="Customer Support")
        assert str(scenario) == "Customer Support"

    def test_single_default_invariant(self):
        first = ScenarioFactory(is_default=True)
        second = ScenarioFactory(is_default=True)

        first.refresh_from_db()
        second.refresh_from_db()

        assert second.is_default is True
        assert first.is_default is False
        assert Scenario.objects.filter(is_default=True).count() == 1

    def test_non_default_save_leaves_existing_default(self):
        default = ScenarioFactory(is_default=True)
        ScenarioFactory(is_default=False)

        default.refresh_from_db()
        assert default.is_default is True
        assert Scenario.objects.filter(is_default=True).count() == 1


class TestConversation:
    def test_status_defaults_to_pending(self):
        conversation = ConversationFactory()
        assert conversation.status == Status.PENDING

    def test_str_includes_user_scenario_status(self):
        conversation = ConversationFactory()
        rendered = str(conversation)
        assert str(conversation.user) in rendered
        assert str(conversation.scenario) in rendered
        assert conversation.status in rendered

    def test_default_ordering_is_newest_first(self):
        older = ConversationFactory()
        newer = ConversationFactory()
        ordered = list(Conversation.objects.all())
        assert ordered[0] == newer
        assert ordered[1] == older


class TestMessage:
    def test_str_includes_role_and_truncated_content(self):
        message = MessageFactory(role=Role.USER, content="hello world")
        assert str(message) == "user: hello world"

    def test_str_truncates_long_content(self):
        content = "x" * 100
        message = MessageFactory(content=content)
        assert str(message) == f"{message.role}: {'x' * 50}"

    def test_default_ordering_is_chronological(self):
        conversation = ConversationFactory()
        first = MessageFactory(conversation=conversation)
        second = MessageFactory(conversation=conversation)
        ordered = list(Message.objects.filter(conversation=conversation))
        assert ordered[0] == first
        assert ordered[1] == second
