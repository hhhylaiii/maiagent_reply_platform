from __future__ import annotations

import logging
from unittest import mock

import pytest
from django_celery_beat.models import PeriodicTask

from maiagent_reply_platform.conversations import tasks as tasks_mod
from maiagent_reply_platform.conversations.models import Status
from maiagent_reply_platform.conversations.services import metrics
from maiagent_reply_platform.conversations.tests.factories import ConversationFactory


class TestReadQueueDepth:
    """The broker-read seam reports the default queue's length via Redis LLEN."""

    def test_reads_default_queue_llen(self):
        expected_depth = 9
        conn = mock.MagicMock()
        conn.__enter__.return_value = conn
        conn.default_channel.client.llen.return_value = expected_depth

        with mock.patch.object(
            tasks_mod.current_app,
            "connection_for_read",
            return_value=conn,
        ):
            depth = tasks_mod.read_queue_depth()

        assert depth == expected_depth
        conn.default_channel.client.llen.assert_called_once_with(
            tasks_mod.DEFAULT_QUEUE_NAME,
        )

    def test_uses_configured_default_queue(self, settings):
        settings.CELERY_TASK_DEFAULT_QUEUE = "high_priority"
        conn = mock.MagicMock()
        conn.__enter__.return_value = conn
        conn.default_channel.client.llen.return_value = 0

        with mock.patch.object(
            tasks_mod.current_app,
            "connection_for_read",
            return_value=conn,
        ):
            tasks_mod.read_queue_depth()

        conn.default_channel.client.llen.assert_called_once_with("high_priority")


class TestEmitQueueDepth:
    """Issue #20: the Celery backlog is emitted as a gauge on a beat schedule,
    and broker hiccups must not break the tick.
    """

    def test_reports_queue_depth_gauge(self):
        depth = 5
        backend = mock.Mock()
        with (
            mock.patch.object(tasks_mod, "read_queue_depth", return_value=depth),
            mock.patch.object(tasks_mod, "get_metrics", return_value=backend),
        ):
            tasks_mod.emit_queue_depth()

        backend.gauge.assert_called_once_with(metrics.METRIC_REPLY_QUEUE_DEPTH, depth)

    def test_survives_broker_error(self):
        backend = mock.Mock()
        with (
            mock.patch.object(
                tasks_mod,
                "read_queue_depth",
                side_effect=RuntimeError("broker down"),
            ),
            mock.patch.object(tasks_mod, "get_metrics", return_value=backend),
        ):
            tasks_mod.emit_queue_depth()  # must not raise

        backend.gauge.assert_not_called()


@pytest.mark.django_db
class TestBeatScheduleRegistration:
    """Issue #20: the observability beat tasks are registered out of the box
    (via the data migration) so the alert fires without manual admin setup.
    """

    def test_observability_beat_tasks_are_registered(self):
        registered = set(PeriodicTask.objects.values_list("task", flat=True))
        assert (
            "maiagent_reply_platform.conversations.tasks.emit_queue_depth" in registered
        )
        assert (
            "maiagent_reply_platform.conversations.tasks.check_failure_rate"
            in registered
        )


@pytest.mark.django_db
class TestCheckFailureRate:
    """Issue #20: the failure-rate alert fires (WARNING + gauge) only when the
    rate exceeds the threshold over a meaningful sample.
    """

    @staticmethod
    def _seed(completed: int, failed: int) -> None:
        ConversationFactory.create_batch(completed, status=Status.COMPLETED)
        ConversationFactory.create_batch(failed, status=Status.FAILED)

    def test_warns_and_gauges_when_above_threshold(self, settings, caplog):
        min_sample = 4
        threshold = 0.5
        expected_rate = 0.8
        settings.REPLY_FAILURE_RATE_MIN_SAMPLE = min_sample
        settings.REPLY_FAILURE_RATE_THRESHOLD = threshold
        self._seed(completed=1, failed=4)  # 4 of 5 failed → 0.8
        backend = mock.Mock()

        with (
            mock.patch.object(tasks_mod, "get_metrics", return_value=backend),
            caplog.at_level(logging.WARNING),
        ):
            tasks_mod.check_failure_rate()

        name, rate = backend.gauge.call_args.args
        assert name == metrics.METRIC_REPLY_FAILURE_RATE
        assert rate == pytest.approx(expected_rate)
        assert any("failure rate" in r.getMessage().lower() for r in caplog.records)

    def test_silent_below_threshold(self, settings, caplog):
        min_sample = 4
        threshold = 0.5
        settings.REPLY_FAILURE_RATE_MIN_SAMPLE = min_sample
        settings.REPLY_FAILURE_RATE_THRESHOLD = threshold
        self._seed(completed=8, failed=2)  # 0.2 < 0.5
        backend = mock.Mock()

        with (
            mock.patch.object(tasks_mod, "get_metrics", return_value=backend),
            caplog.at_level(logging.WARNING),
        ):
            tasks_mod.check_failure_rate()

        backend.gauge.assert_called_once()  # still observed for dashboards
        assert not any("failure rate" in r.getMessage().lower() for r in caplog.records)

    def test_ignores_small_sample(self, settings):
        min_sample = 20
        settings.REPLY_FAILURE_RATE_MIN_SAMPLE = min_sample
        self._seed(completed=0, failed=3)  # below min_sample → no signal
        backend = mock.Mock()

        with mock.patch.object(tasks_mod, "get_metrics", return_value=backend):
            tasks_mod.check_failure_rate()

        backend.gauge.assert_not_called()
