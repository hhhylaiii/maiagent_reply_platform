from __future__ import annotations

from unittest import mock

import pytest

from maiagent_reply_platform.conversations import tasks as tasks_mod
from maiagent_reply_platform.conversations.models import Role
from maiagent_reply_platform.conversations.models import Status
from maiagent_reply_platform.conversations.tasks import generate_ai_reply
from maiagent_reply_platform.conversations.tests.factories import ConversationFactory
from maiagent_reply_platform.conversations.tests.factories import MessageFactory
from maiagent_reply_platform.conversations.tests.factories import ScenarioFactory

pytestmark = pytest.mark.django_db


def _seed(**scenario_kwargs):
    """Build a pending conversation with one user message ready for reply."""
    scenario = ScenarioFactory(**scenario_kwargs)
    conversation = ConversationFactory(scenario=scenario, status=Status.PENDING)
    user_message = MessageFactory(
        conversation=conversation,
        role=Role.USER,
        content="hello",
    )
    return conversation, user_message


class TestGenerateAIReply:
    def test_success_completes_and_appends_one_assistant_message(self):
        conversation, user_message = _seed()

        generate_ai_reply.delay(str(conversation.id), user_message.id)

        conversation.refresh_from_db()
        assert conversation.status == Status.COMPLETED
        assert conversation.messages.filter(role=Role.ASSISTANT).count() == 1

    def test_sets_processing_before_generating(self):
        conversation, user_message = _seed()
        observed = {}
        real_generate_reply = tasks_mod.generate_reply

        def spy(conv):
            conv.refresh_from_db()
            observed["status"] = conv.status
            return real_generate_reply(conv)

        with mock.patch.object(tasks_mod, "generate_reply", side_effect=spy):
            generate_ai_reply.delay(str(conversation.id), user_message.id)

        assert observed["status"] == Status.PROCESSING

    def test_failure_exhausts_retries_and_marks_failed(self):
        conversation, user_message = _seed(config={"force_failure": True})

        generate_ai_reply.delay(str(conversation.id), user_message.id)

        conversation.refresh_from_db()
        assert conversation.status == Status.FAILED
        # error_detail is recorded internally (never serialized to clients).
        assert conversation.error_detail
        assert conversation.messages.filter(role=Role.ASSISTANT).count() == 0

    def test_skips_already_completed_conversation(self):
        conversation, user_message = _seed()
        conversation.status = Status.COMPLETED
        conversation.save(update_fields=["status"])
        MessageFactory(
            conversation=conversation,
            role=Role.ASSISTANT,
            content="already done",
        )

        generate_ai_reply.delay(str(conversation.id), user_message.id)

        conversation.refresh_from_db()
        assert conversation.status == Status.COMPLETED
        assert conversation.messages.filter(role=Role.ASSISTANT).count() == 1
