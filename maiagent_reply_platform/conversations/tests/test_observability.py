from __future__ import annotations

from unittest import mock

from maiagent_reply_platform.conversations import tasks as tasks_mod
from maiagent_reply_platform.conversations.services import metrics


class TestEmitQueueDepth:
    """Issue #20: the Celery backlog is emitted as a gauge on a beat schedule,
    and broker hiccups must not break the tick.
    """

    def test_reports_queue_depth_gauge(self):
        depth = 5
        backend = mock.Mock()
        with (
            mock.patch.object(tasks_mod, "_read_queue_depth", return_value=depth),
            mock.patch.object(tasks_mod, "get_metrics", return_value=backend),
        ):
            tasks_mod.emit_queue_depth()

        backend.gauge.assert_called_once_with(metrics.METRIC_REPLY_QUEUE_DEPTH, depth)

    def test_survives_broker_error(self):
        backend = mock.Mock()
        with (
            mock.patch.object(
                tasks_mod,
                "_read_queue_depth",
                side_effect=RuntimeError("broker down"),
            ),
            mock.patch.object(tasks_mod, "get_metrics", return_value=backend),
        ):
            tasks_mod.emit_queue_depth()  # must not raise

        backend.gauge.assert_not_called()
