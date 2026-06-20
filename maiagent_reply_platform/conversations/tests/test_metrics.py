from __future__ import annotations

import logging

from maiagent_reply_platform.conversations.services import metrics

LOGGER_NAME = "maiagent.metrics"


class TestLoggingMetricsBackend:
    """The default backend emits one structured log record per metric so an
    existing log pipeline (or @sre's exporter) can scrape the operational
    signals without adding a runtime dependency (issue #20).
    """

    def test_timing_emits_structured_record(self, caplog):
        latency_seconds = 1.5
        backend = metrics.LoggingMetricsBackend()
        with caplog.at_level(logging.INFO, logger=LOGGER_NAME):
            backend.timing(
                metrics.METRIC_REPLY_LATENCY,
                latency_seconds,
                status="completed",
            )
        record = caplog.records[-1]
        assert record.metric_type == "timing"
        assert record.metric_name == metrics.METRIC_REPLY_LATENCY
        assert record.metric_value == latency_seconds
        assert record.metric_tags == {"status": "completed"}

    def test_increment_emits_structured_record(self, caplog):
        backend = metrics.LoggingMetricsBackend()
        with caplog.at_level(logging.INFO, logger=LOGGER_NAME):
            backend.increment(metrics.METRIC_REPLY_COMPLETED)
        record = caplog.records[-1]
        assert record.metric_type == "increment"
        assert record.metric_name == metrics.METRIC_REPLY_COMPLETED
        assert record.metric_value == 1

    def test_gauge_emits_structured_record(self, caplog):
        queue_depth = 7
        backend = metrics.LoggingMetricsBackend()
        with caplog.at_level(logging.INFO, logger=LOGGER_NAME):
            backend.gauge(metrics.METRIC_REPLY_QUEUE_DEPTH, queue_depth)
        record = caplog.records[-1]
        assert record.metric_type == "gauge"
        assert record.metric_name == metrics.METRIC_REPLY_QUEUE_DEPTH
        assert record.metric_value == queue_depth


class TestGetMetrics:
    def test_returns_logging_backend_by_default(self):
        assert isinstance(metrics.get_metrics(), metrics.LoggingMetricsBackend)
