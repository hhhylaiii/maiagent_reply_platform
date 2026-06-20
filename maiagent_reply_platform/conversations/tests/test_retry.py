from __future__ import annotations

from itertools import pairwise
from types import SimpleNamespace
from unittest import mock

from maiagent_reply_platform.conversations import tasks


class TestRetryBackoffCeiling:
    """The deterministic upper bound the jittered delay draws from.

    Exposed separately so issue #18's "interval grows with attempts and is
    capped" acceptance is provable without depending on random jitter.
    """

    def test_first_attempt_uses_base_delay(self):
        assert tasks.retry_backoff_ceiling(0) == tasks.RETRY_BASE_DELAY

    def test_doubles_each_attempt_until_capped(self):
        assert tasks.retry_backoff_ceiling(1) == min(
            tasks.RETRY_BASE_DELAY * 2,
            tasks.RETRY_MAX_DELAY,
        )
        assert tasks.retry_backoff_ceiling(2) == min(
            tasks.RETRY_BASE_DELAY * 4,
            tasks.RETRY_MAX_DELAY,
        )

    def test_is_non_decreasing(self):
        ceilings = [tasks.retry_backoff_ceiling(a) for a in range(8)]
        assert all(later >= earlier for earlier, later in pairwise(ceilings))

    def test_never_exceeds_cap_and_reaches_it(self):
        ceilings = [tasks.retry_backoff_ceiling(a) for a in range(12)]
        assert max(ceilings) <= tasks.RETRY_MAX_DELAY
        # A large enough attempt saturates the cap.
        assert ceilings[-1] == tasks.RETRY_MAX_DELAY


class TestRetryBackoffSeconds:
    """The actual delay: full-jitter random draw within the ceiling."""

    def test_stays_within_zero_and_ceiling(self):
        for attempt in range(6):
            ceiling = tasks.retry_backoff_ceiling(attempt)
            for _ in range(50):
                delay = tasks.retry_backoff_seconds(attempt)
                assert 0.0 <= delay <= ceiling

    def test_introduces_jitter(self):
        # Full jitter must actually vary; a constant would defeat its purpose.
        samples = {tasks.retry_backoff_seconds(3) for _ in range(50)}
        assert len(samples) > 1


class TestBackoffSleep:
    """The seam that gates the real sleep so tests (eager) stay fast."""

    def test_sleeps_within_ceiling_when_not_eager(self):
        task = SimpleNamespace(request=SimpleNamespace(is_eager=False))
        with mock.patch.object(tasks.time, "sleep") as sleeper:
            tasks.backoff_sleep(task, attempt=2)
        sleeper.assert_called_once()
        (delay,), _ = sleeper.call_args
        assert 0.0 <= delay <= tasks.retry_backoff_ceiling(2)

    def test_skips_real_sleep_under_eager(self):
        task = SimpleNamespace(request=SimpleNamespace(is_eager=True))
        with mock.patch.object(tasks.time, "sleep") as sleeper:
            tasks.backoff_sleep(task, attempt=2)
        sleeper.assert_not_called()
