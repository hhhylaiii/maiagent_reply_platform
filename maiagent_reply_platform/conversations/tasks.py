from __future__ import annotations

import logging
import random
import time
from datetime import timedelta

from celery import Task
from celery import current_app
from celery import shared_task
from django.conf import settings
from django.db.models import Count
from django.db.models import Q
from django.utils import timezone

from .models import Conversation
from .models import Status
from .services.ai_client import AIServiceError
from .services.metrics import METRIC_REPLY_COMPLETED
from .services.metrics import METRIC_REPLY_FAILED
from .services.metrics import METRIC_REPLY_FAILURE_RATE
from .services.metrics import METRIC_REPLY_LATENCY
from .services.metrics import METRIC_REPLY_QUEUE_DEPTH
from .services.metrics import get_metrics
from .services.reply import generate_reply

logger = logging.getLogger(__name__)

# Fallback Celery queue name when ``CELERY_TASK_DEFAULT_QUEUE`` is unset; the
# queue whose backlog the observability beat task reports (issue #20).
DEFAULT_QUEUE_NAME = "celery"

# Exponential-backoff bounds for provider retries (issue #18). The first retry
# waits up to ``RETRY_BASE_DELAY`` seconds and the ceiling doubles each attempt,
# capped at ``RETRY_MAX_DELAY`` so a long retry chain cannot stall a worker.
# Worst-case total backoff across max_retries=3 (~1+2+4 = 7s) stays well under
# CELERY_TASK_SOFT_TIME_LIMIT (60s); revisit this bound if max_retries or the
# delays grow, since the in-task sleep holds the worker slot.
RETRY_BASE_DELAY = 1.0
RETRY_MAX_DELAY = 30.0

# Failure-rate alert tuning lives in settings (REPLY_FAILURE_RATE_*); see
# config/settings/base.py for the single source of the defaults.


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


def backoff_sleep(task: Task, attempt: int) -> None:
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
    try:
        conversation = Conversation.objects.get(pk=conversation_id)
    except Conversation.DoesNotExist:
        # The conversation was deleted (issue #38) before this queued task ran.
        # There is nothing to reply to, so exit cleanly rather than let the
        # unhandled lookup surface as a noisy Celery task failure.
        logger.info(
            "Conversation %s no longer exists; skipping reply generation",
            conversation_id,
        )
        return

    if conversation.status == Status.COMPLETED:
        return

    if conversation.status != Status.PROCESSING:
        conversation.status = Status.PROCESSING
        conversation.save(update_fields=["status", "updated_at"])

    last_error: Exception | None = None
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
        except Exception as exc:  # noqa: BLE001
            # Any non-AIServiceError — e.g. Celery's SoftTimeLimitExceeded when a
            # slow provider (a local Ollama model, #24) overruns the soft time
            # limit, or an unexpected bug — is terminal from the task's view. Fail
            # fast so the conversation reaches a terminal state instead of being
            # left stuck in PROCESSING (the failure path FR-008 must always close).
            last_error = exc
            break
        conversation.status = Status.COMPLETED
        conversation.save(update_fields=["status", "updated_at"])
        # Observability (issue #20): record end-to-end latency (submission →
        # completion) and the completed-status counter.
        metrics_backend = get_metrics()
        latency_seconds = (timezone.now() - conversation.created_at).total_seconds()
        metrics_backend.timing(METRIC_REPLY_LATENCY, latency_seconds)
        metrics_backend.increment(METRIC_REPLY_COMPLETED)
        return

    conversation.status = Status.FAILED
    conversation.error_detail = str(last_error)
    conversation.save(update_fields=["status", "error_detail", "updated_at"])
    get_metrics().increment(METRIC_REPLY_FAILED)


def read_queue_depth() -> int:
    """Return the number of queued Celery messages on the default queue.

    Reads the broker directly (Redis ``LLEN``); kept as a small seam so the
    backlog source can be mocked in tests and swapped if the broker changes. The
    queue name follows ``CELERY_TASK_DEFAULT_QUEUE`` so a custom default queue is
    inspected correctly.
    """
    queue_name = getattr(settings, "CELERY_TASK_DEFAULT_QUEUE", DEFAULT_QUEUE_NAME)
    with current_app.connection_for_read() as conn:
        return conn.default_channel.client.llen(queue_name)


@shared_task
def emit_queue_depth() -> None:
    """Emit the Celery queue backlog as a gauge (issue #20).

    Intended to run on a beat schedule.
    """
    try:
        depth = read_queue_depth()
    except Exception:  # noqa: BLE001
        # Top-level resilience boundary for a periodic tick: broker inspection is
        # broker-specific and may fail transiently, so log (with traceback) and
        # skip this tick rather than break the beat schedule. Intentionally broad.
        logger.warning("Unable to read Celery queue depth", exc_info=True)
        return
    get_metrics().gauge(METRIC_REPLY_QUEUE_DEPTH, depth)


@shared_task
def check_failure_rate() -> None:
    """Alert when the recent reply failure rate exceeds the threshold (issue #20).

    Intended to run on a beat schedule. Computes ``failed / terminal`` over a
    rolling window; below a minimum sample size it stays silent (too few replies
    to be meaningful). When there is enough data it always emits the rate as a
    gauge for dashboards, and logs a WARNING — the alert signal routed by the
    log/metrics pipeline — only when the rate is above the threshold.
    """
    window_minutes = settings.REPLY_FAILURE_RATE_WINDOW_MINUTES
    since = timezone.now() - timedelta(minutes=window_minutes)
    # Single round-trip: total and failed counts via conditional aggregation.
    counts = Conversation.objects.filter(
        updated_at__gte=since,
        status__in=[Status.COMPLETED, Status.FAILED],
    ).aggregate(
        total=Count("id"),
        failed=Count("id", filter=Q(status=Status.FAILED)),
    )
    total = counts["total"]
    if total < settings.REPLY_FAILURE_RATE_MIN_SAMPLE:
        return

    failed = counts["failed"]
    rate = failed / total
    get_metrics().gauge(METRIC_REPLY_FAILURE_RATE, rate)
    if rate > settings.REPLY_FAILURE_RATE_THRESHOLD:
        logger.warning(
            "Reply failure rate %.2f exceeds threshold %.2f (%d/%d in last %dm)",
            rate,
            settings.REPLY_FAILURE_RATE_THRESHOLD,
            failed,
            total,
            window_minutes,
        )
