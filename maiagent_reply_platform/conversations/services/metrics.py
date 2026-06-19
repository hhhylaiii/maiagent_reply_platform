from __future__ import annotations

import logging
from typing import Protocol

# Operational metric names (issue #20). Centralized so the emitting task and the
# dashboards/alerts agree on the signal names from a single source.
METRIC_REPLY_LATENCY = "reply.latency_seconds"
METRIC_REPLY_COMPLETED = "reply.completed"
METRIC_REPLY_FAILED = "reply.failed"
METRIC_REPLY_QUEUE_DEPTH = "reply.queue_depth"
METRIC_REPLY_FAILURE_RATE = "reply.failure_rate"

logger = logging.getLogger("maiagent.metrics")


class MetricsBackend(Protocol):
    """Seam for emitting operational metrics (the observability injection point).

    Mirrors the ``ReplyProvider`` registry idiom: a Protocol with a swappable
    default implementation so a real Prometheus/StatsD/APM exporter can replace
    the logging backend later without touching the call sites (issue #20).
    """

    def timing(self, name: str, seconds: float, **tags: object) -> None: ...

    def increment(self, name: str, value: int = 1, **tags: object) -> None: ...

    def gauge(self, name: str, value: float, **tags: object) -> None: ...


class LoggingMetricsBackend:
    """Default backend: emit one structured log record per metric.

    Keeps the platform dependency-free while exposing the three operational
    signals (latency, status counters, queue depth) for issue #20. An existing
    log pipeline — or @sre's chosen Prometheus/StatsD exporter — can scrape these
    records; swap the backend via ``get_metrics`` once the backend is confirmed.
    """

    def timing(self, name: str, seconds: float, **tags: object) -> None:
        self._emit("timing", name, seconds, tags)

    def increment(self, name: str, value: int = 1, **tags: object) -> None:
        self._emit("increment", name, value, tags)

    def gauge(self, name: str, value: float, **tags: object) -> None:
        self._emit("gauge", name, value, tags)

    @staticmethod
    def _emit(metric_type: str, name: str, value: float, tags: dict) -> None:
        # The structured fields (not the message) carry the metric; a log
        # processor reads them to forward to the metrics backend.
        logger.info(
            "metric",
            extra={
                "metric_type": metric_type,
                "metric_name": name,
                "metric_value": value,
                "metric_tags": tags,
            },
        )


_backend: MetricsBackend = LoggingMetricsBackend()


def get_metrics() -> MetricsBackend:
    """Return the active metrics backend.

    Call this at each emit site (rather than caching the instance) so a future
    backend swap, or a test double, takes effect without restarts.
    """
    return _backend
