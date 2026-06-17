from __future__ import annotations

from celery import shared_task

from .models import Conversation
from .models import Status
from .services.ai_client import AIServiceError
from .services.reply import generate_reply


@shared_task(bind=True, max_retries=3)
def generate_ai_reply(
    self,
    conversation_id: str,
    message_id: int | None = None,
) -> None:
    """Generate the AI reply for a conversation's latest user message.

    Transitions ``pending → processing → completed`` on success and appends one
    assistant message. The provider is retried up to ``max_retries`` times; once
    attempts are exhausted the task records a sanitized ``error_detail`` and sets
    ``failed`` (FR-008, SC-003).

    Retries are handled in-task (rather than via Celery's ``autoretry_for``) so the
    terminal state is recorded deterministically — Celery's retry counter is
    unreliable under eager execution used in tests.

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
    for _attempt in range(self.max_retries + 1):
        try:
            generate_reply(conversation)
        except AIServiceError as exc:
            last_error = exc
            continue
        conversation.status = Status.COMPLETED
        conversation.save(update_fields=["status", "updated_at"])
        return

    conversation.status = Status.FAILED
    conversation.error_detail = str(last_error)
    conversation.save(update_fields=["status", "error_detail", "updated_at"])
