from __future__ import annotations

from unittest import mock

import pytest

from maiagent_reply_platform.conversations import tasks as tasks_mod
from maiagent_reply_platform.conversations.models import Role
from maiagent_reply_platform.conversations.models import Status
from maiagent_reply_platform.conversations.services import metrics
from maiagent_reply_platform.conversations.services.ai_client import AIServiceError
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

    def test_non_retryable_failure_marks_failed_without_retrying(self):
        # Permanent (4xx-style) errors must fail fast: one attempt, no retries.
        conversation, user_message = _seed()
        attempts = []

        def boom(conv):
            attempts.append(1)
            msg = "bad request"
            raise AIServiceError(msg, retryable=False)

        with mock.patch.object(tasks_mod, "generate_reply", side_effect=boom):
            generate_ai_reply.delay(str(conversation.id), user_message.id)

        conversation.refresh_from_db()
        assert len(attempts) == 1
        assert conversation.status == Status.FAILED
        assert conversation.error_detail
        assert conversation.messages.filter(role=Role.ASSISTANT).count() == 0

    def test_unexpected_exception_marks_failed_not_stuck_processing(self):
        # H1 (#24): a non-AIServiceError — e.g. Celery's SoftTimeLimitExceeded when
        # a slow Ollama call overruns the soft time limit, or an unexpected bug —
        # must still reach a terminal state. It must fail fast (one attempt, no
        # retries) and never leave the conversation stuck in PROCESSING.
        conversation, user_message = _seed()
        attempts = []

        def boom(conv):
            attempts.append(1)
            msg = "soft time limit exceeded"
            raise RuntimeError(msg)

        with mock.patch.object(tasks_mod, "generate_reply", side_effect=boom):
            generate_ai_reply.delay(str(conversation.id), user_message.id)

        conversation.refresh_from_db()
        assert len(attempts) == 1
        assert conversation.status == Status.FAILED
        assert conversation.error_detail
        assert conversation.messages.filter(role=Role.ASSISTANT).count() == 0

    def test_retryable_failure_then_success_completes(self):
        # A transient failure is retried; a later success still completes.
        expected_attempts = 2  # one failure + one success
        conversation, user_message = _seed()
        real_generate_reply = tasks_mod.generate_reply
        attempts = []

        def flaky(conv):
            attempts.append(1)
            if len(attempts) == 1:
                msg = "transient"
                raise AIServiceError(msg, retryable=True)
            return real_generate_reply(conv)

        with mock.patch.object(tasks_mod, "generate_reply", side_effect=flaky):
            generate_ai_reply.delay(str(conversation.id), user_message.id)

        conversation.refresh_from_db()
        assert len(attempts) == expected_attempts
        assert conversation.status == Status.COMPLETED
        assert conversation.messages.filter(role=Role.ASSISTANT).count() == 1

    def test_retries_apply_increasing_backoff(self):
        # Exhausting retryable failures must back off before each retry with the
        # attempt index increasing, and never after the final attempt.
        conversation, user_message = _seed(config={"force_failure": True})

        with mock.patch.object(tasks_mod, "backoff_sleep") as sleeper:
            generate_ai_reply.delay(str(conversation.id), user_message.id)

        backed_off_attempts = [call.args[1] for call in sleeper.call_args_list]
        assert backed_off_attempts == [0, 1, 2]

    def test_reply_records_routed_model_in_metadata(self):
        # Acceptance (issue #17): every reply is traceable to the model used.
        # A default-strategy routing block pins the provider deterministically.
        conversation, user_message = _seed(
            config={
                "routing": {
                    "strategy": "default",
                    "providers": [{"name": "gpt-4o", "weight": 100}],
                },
            },
        )

        generate_ai_reply.delay(str(conversation.id), user_message.id)

        reply = conversation.messages.get(role=Role.ASSISTANT)
        assert reply.metadata == {"model_name": "gpt-4o"}

    def test_malformed_routing_completes_via_simulated_fallback(self):
        # M1: routing saved directly (bypassing serializer validation) must not
        # crash the task or leave the conversation stuck in PROCESSING — it
        # degrades to the simulated provider and still completes.
        conversation, user_message = _seed(
            config={"routing": {"strategy": "weighted", "providers": [{"weight": 5}]}},
        )

        generate_ai_reply.delay(str(conversation.id), user_message.id)

        conversation.refresh_from_db()
        assert conversation.status == Status.COMPLETED
        assert conversation.messages.filter(role=Role.ASSISTANT).count() == 1

    def test_reply_without_routing_records_default_model(self):
        conversation, user_message = _seed(config={})

        generate_ai_reply.delay(str(conversation.id), user_message.id)

        reply = conversation.messages.get(role=Role.ASSISTANT)
        assert reply.metadata == {"model_name": "simulated-v1"}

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

    def test_deleted_conversation_is_skipped_without_error(self):
        # A user can delete a conversation (issue #38) while its reply task is
        # still queued; the task must exit cleanly rather than raise
        # DoesNotExist (which would surface as a noisy Celery failure).
        conversation, user_message = _seed()
        message_id = user_message.id
        conversation_id = str(conversation.id)
        conversation.delete()

        # Must not raise.
        generate_ai_reply.delay(conversation_id, message_id)


class TestMetricsEmission:
    """Issue #20: each terminal transition emits operational metrics so reply
    latency and the completed/failed split are observable.
    """

    def test_completed_reply_emits_latency_and_counter(self):
        conversation, user_message = _seed()
        backend = mock.Mock()

        with mock.patch.object(tasks_mod, "get_metrics", return_value=backend):
            generate_ai_reply.delay(str(conversation.id), user_message.id)

        backend.timing.assert_called_once()
        timing_args = backend.timing.call_args.args
        assert timing_args[0] == metrics.METRIC_REPLY_LATENCY
        assert timing_args[1] >= 0  # end-to-end latency in seconds
        backend.increment.assert_called_once_with(metrics.METRIC_REPLY_COMPLETED)

    def test_failed_reply_emits_failure_counter(self):
        conversation, user_message = _seed(config={"force_failure": True})
        backend = mock.Mock()

        with mock.patch.object(tasks_mod, "get_metrics", return_value=backend):
            generate_ai_reply.delay(str(conversation.id), user_message.id)

        backend.increment.assert_called_once_with(metrics.METRIC_REPLY_FAILED)
        backend.timing.assert_not_called()


class TestConcurrencySafety:
    """Edge case (spec.md): overlapping reply tasks must never interleave or
    clobber a finished reply. Closes analysis gap G2.

    Replies are appended as new ``Message`` rows (never overwritten) and the
    completed status is written once and then treated as terminal, so a second
    task for the same conversation is a no-op.
    """

    def test_existing_completed_reply_is_never_overwritten(self):
        conversation, user_message = _seed()
        conversation.status = Status.COMPLETED
        conversation.save(update_fields=["status"])
        MessageFactory(
            conversation=conversation,
            role=Role.ASSISTANT,
            content="the original reply",
        )

        generate_ai_reply.delay(str(conversation.id), user_message.id)

        conversation.refresh_from_db()
        replies = conversation.messages.filter(role=Role.ASSISTANT)
        assert replies.count() == 1
        # The original reply content survives, not replaced by a regenerated one.
        assert replies.get().content == "the original reply"

    def test_duplicate_task_for_same_conversation_does_not_duplicate_reply(self):
        conversation, user_message = _seed()

        # First task completes and appends one assistant reply.
        generate_ai_reply.delay(str(conversation.id), user_message.id)
        # A duplicate/overlapping enqueue for the same conversation must not
        # append a second reply: it sees COMPLETED and returns early.
        generate_ai_reply.delay(str(conversation.id), user_message.id)

        conversation.refresh_from_db()
        assert conversation.status == Status.COMPLETED
        assert conversation.messages.filter(role=Role.ASSISTANT).count() == 1
