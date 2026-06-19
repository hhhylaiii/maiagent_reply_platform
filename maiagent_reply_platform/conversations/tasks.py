from __future__ import annotations

import random
import time

from celery import shared_task

from .models import Conversation
from .models import Status
from .services.ai_client import AIServiceError
from .services.reply import generate_reply

# Exponential-backoff bounds for provider retries (issue #18). The first retry
# waits up to ``RETRY_BASE_DELAY`` seconds and the ceiling doubles each attempt,
# capped at ``RETRY_MAX_DELAY`` so a long retry chain cannot stall a worker.
RETRY_BASE_DELAY = 1.0
RETRY_MAX_DELAY = 30.0


def retry_backoff_ceiling(attempt: int) -> float:
    """Deterministic exponential ceiling for a 0-based retry ``attempt``.

    The upper bound the jittered delay draws from; exposed separately so the
    "interval grows with attempts and is capped" property is unit-testable
    without depending on random jitter.
    """
    return min(RETRY_BASE_DELAY * (2**attempt), RETRY_MAX_DELAY)


def retry_backoff_seconds(attempt: int) -> float:
    """Full-jitter exponential backoff: a random delay in ``[0, ceiling]``.

    Full jitter spreads retries out to avoid a thundering herd hammering a
    recovering provider (issue #18). The randomness only spreads load and is not
    security-relevant.
    """
    return random.uniform(0, retry_backoff_ceiling(attempt))  # noqa: S311


def backoff_sleep(task, attempt: int) -> None:
    """Pause before the next retry, skipping the real sleep under eager execution.

    Eager mode is used in tests, where a real backoff sleep would slow the suite
    without exercising anything; production workers honor the jittered delay.
    """
    if task.request.is_eager:
        return
    time.sleep(retry_backoff_seconds(attempt))


@shared_task(bind=True, max_retries=3)
def generate_ai_reply(
    self,
    conversation_id: str,
    message_id: int | None = None,
) -> None:
    """Generate the AI reply for a conversation's latest user message.

    Transitions ``pending → processing → completed`` on success and appends one
    assistant message. Transient provider failures are retried up to
    ``max_retries`` times with exponential backoff and jitter (issue #18); a
    non-retryable failure (e.g. a 4xx parameter error) fails fast. Once retries
    are exhausted — or on a non-retryable error — the task records a sanitized
    ``error_detail`` and sets ``failed`` (FR-008, SC-003).

    Retries are handled in-task (rather than via Celery's ``autoretry_for``) so the
    terminal state is recorded deterministically — Celery's retry counter is
    unreliable under eager execution used in tests. The backoff sleep is skipped
    under eager execution so the test suite stays fast (see ``backoff_sleep``).

    Concurrency safety: an already-completed conversation is skipped, the reply is
    appended as a new row (never overwritten), and status is written once, so
    overlapping tasks cannot interleave or clobber a finished reply.
    """
    conversation = Conversation.objects.get(pk=conversation_id)

    if conversation.status == Status.COMPLETED:
        return

    if conversation.status != Status.PROCESSING:
        conversation.status = Status.PROCESSING
        conversation.save(update_fields=["status", "updated_at"])

    last_error: AIServiceError | None = None
    for attempt in range(self.max_retries + 1):
        try:
            generate_reply(conversation)
        except AIServiceError as exc:
            last_error = exc
            if not exc.retryable:
                # Permanent failure: do not retry, fail fast.
                break
            if attempt < self.max_retries:
                backoff_sleep(self, attempt)
            continue
        conversation.status = Status.COMPLETED
        conversation.save(update_fields=["status", "updated_at"])
        return

    conversation.status = Status.FAILED
    conversation.error_detail = str(last_error)
    conversation.save(update_fields=["status", "error_detail", "updated_at"])
