# Plan — Issue #18 (Celery retry backoff) + Issue #20 (Observability)

> Branch: `feat/18-20-retry-backoff-and-observability` (already created)
> Write this plan now; execute when quota recovers. Analysis below is done.

## Confirmed decisions (asked & answered)

- **#20 metrics backend:** structured-logging **seam** (a metrics abstraction
  mirroring the existing `PROVIDER_REGISTRY` pattern). Default backend emits
  structured log records — **no new dependency**, self-contained PR, testable.
  Prometheus/StatsD pluggable later once @sre confirms the backend.
- **#18 retry mechanism:** keep the **in-task loop** (preserve the deterministic
  terminal-state property documented in `tasks.py`); add exponential backoff +
  jitter + retryable/non-retryable classification. Real `time.sleep` is skipped
  under eager execution (tests); backoff math is a pure, unit-tested function.

## Constitution / workflow guardrails (MUST follow)

- **TDD-first:** write the test (RED) → run & see it fail → minimal impl (GREEN)
  → refactor. Do NOT write impl before tests.
- **Test-edit gate:** if any *existing* test needs changing, STOP and ask the
  user first. New tests are fine to add freely.
- Coverage target ≥ 80% (project trends to 100%; do not game it).
- Commits: English, `type: description`, segmented for readability, no Claude
  attribution.
- Reply to user in Traditional Chinese.

## Pre-flight (Python 3.14 note)

`ai_client.py:186` uses `except TypeError, ValueError:` — this is **valid** in
Python 3.14 (PEP 758, parenthesis-free multi-exception). Not a bug; leave it.

---

## Issue #18 — Exponential backoff + jitter + error classification

### Files
- `maiagent_reply_platform/conversations/services/ai_client.py` — extend
  `AIServiceError` with a `retryable` flag; simulate a non-retryable failure.
- `maiagent_reply_platform/conversations/tasks.py` — add backoff helper, gate
  real sleep on eager, branch on `retryable`.
- `maiagent_reply_platform/conversations/tests/test_tasks.py` — new tests.
- `maiagent_reply_platform/conversations/tests/test_services.py` — new tests
  for `AIServiceError.retryable` + backoff pure function (or a new
  `test_retry.py` — prefer a focused new file to keep files small).

### Design

1. **`AIServiceError` carries classification** (default retryable to preserve the
   existing `force_failure` exhausts-retries test):
   ```python
   class AIServiceError(Exception):
       def __init__(self, *args, retryable: bool = True) -> None:
           super().__init__(*args)
           self.retryable = retryable
   ```
   Real providers (when wired) set `retryable=False` for 4xx param errors and
   `retryable=True` for 429/5xx/timeout. Document this mapping in the docstring.

2. **Simulate a non-retryable failure** in `SimulatedReplyProvider.generate`:
   honor a config key, e.g. `force_failure_non_retryable: True` →
   `raise AIServiceError("...", retryable=False)`. Keep `force_failure` as the
   existing retryable path (do not change its semantics).

3. **Pure backoff function** (unit-test this directly; this is how the
   "間隔隨次數遞增並帶 jitter" acceptance is proven without real sleeps):
   ```python
   # tasks.py module constants (or read from settings with these defaults)
   RETRY_BASE_DELAY = 1.0   # seconds
   RETRY_MAX_DELAY = 30.0   # cap
   def retry_backoff_seconds(attempt: int) -> float:
       """Full-jitter exponential backoff: random in [0, min(cap, base*2**attempt)]."""
       ceiling = min(RETRY_BASE_DELAY * (2 ** attempt), RETRY_MAX_DELAY)
       return random.uniform(0, ceiling)  # noqa: S311 (not security-relevant)
   ```
   (If "增遞" must be strictly monotonic in the non-jitter component, test the
   `ceiling` separately: assert `ceiling(attempt)` is non-decreasing and capped.)

4. **Task loop** — keep in-task loop; branch on `retryable`; skip real sleep when
   eager:
   ```python
   last_error = None
   for attempt in range(self.max_retries + 1):
       try:
           generate_reply(conversation)
       except AIServiceError as exc:
           last_error = exc
           if not exc.retryable:
               break  # non-retryable → straight to failed
           if attempt < self.max_retries and not self.request.is_eager:
               time.sleep(retry_backoff_seconds(attempt))
           continue
       conversation.status = Status.COMPLETED
       conversation.save(update_fields=["status", "updated_at"])
       return
   conversation.status = Status.FAILED
   conversation.error_detail = str(last_error)
   conversation.save(update_fields=["status", "error_detail", "updated_at"])
   ```

### TDD steps (RED → GREEN per item)

1. `test_retry_backoff_increases_and_is_capped` — ceiling non-decreasing in
   `attempt`, never exceeds `RETRY_MAX_DELAY`, result ≥ 0 and ≤ ceiling.
2. `test_aiserviceerror_defaults_to_retryable` / `test_can_mark_non_retryable`.
3. `test_non_retryable_failure_marks_failed_without_retrying` — spy/mock
   `generate_reply` to raise `AIServiceError(retryable=False)`; assert it is
   called exactly **once**, status `FAILED`, `error_detail` set, 0 assistant msgs.
4. `test_retryable_failure_then_success_completes` — `generate_reply` raises
   retryable once then succeeds; assert COMPLETED, 1 assistant message.
5. Confirm existing tests still pass (don't edit them):
   `test_failure_exhausts_retries_and_marks_failed`, concurrency tests.

### Acceptance mapping (#18)
- [ ] 重試間隔遞增 + jitter → `retry_backoff_seconds` unit test.
- [ ] 不可重試錯誤不重試、記 `error_detail`、標 `failed` → test #3.
- [ ] 既有終態確定性 + 並發安全測試仍通過 → existing suite green.

---

## Issue #20 — Observability (latency / failure-rate / queue backlog) + docs

### Files
- `maiagent_reply_platform/conversations/services/metrics.py` — **new** metrics
  seam (Protocol + default structured-logging backend + module accessor).
- `maiagent_reply_platform/conversations/tasks.py` — emit latency + status
  counters at terminal transitions; add periodic `check_failure_rate` and
  `emit_queue_depth` beat tasks.
- `config/settings/base.py` — register beat schedule entries (failure-rate check,
  queue-depth emit); optional `REPLY_FAILURE_RATE_THRESHOLD`, window settings.
- `maiagent_reply_platform/conversations/tests/test_metrics.py` — **new**.
- `maiagent_reply_platform/conversations/tests/test_tasks.py` — assert emissions.
- `maiagent_reply_platform/conversations/admin.py` — tighten `date_hierarchy`
  comment to point at the documented exit condition (no behavior change).
- Docs: `docs/operations/infrastructure.md` (or new
  `docs/operations/observability.md`) — metrics catalog, alert thresholds,
  `date_hierarchy` exit condition. Update `docs/governance/backlog.md`.

### Design

1. **Metrics seam** (mirrors provider registry idiom — DI-friendly, testable):
   ```python
   class MetricsBackend(Protocol):
       def timing(self, name: str, seconds: float, **tags) -> None: ...
       def increment(self, name: str, value: int = 1, **tags) -> None: ...
       def gauge(self, name: str, value: float, **tags) -> None: ...

   class LoggingMetricsBackend:
       """Default: emit structured records the existing log pipeline can scrape."""
       # logger = logging.getLogger("metrics"); log one JSON-ish line per metric.

   def get_metrics() -> MetricsBackend:  # swappable via settings later
       ...
   ```
   Metric names (document these): `reply.latency_seconds`,
   `reply.completed` / `reply.failed` (counters), `reply.queue_depth` (gauge).

2. **Instrument the task** at terminal transitions:
   - On COMPLETED: `metrics.timing("reply.latency_seconds", (now - conversation.created_at).total_seconds())`
     and `metrics.increment("reply.completed")`.
   - On FAILED: `metrics.increment("reply.failed")`.
   - Latency source: submission = `Conversation.created_at`; completion = now at
     the COMPLETED write. (Aligns with SC-002/SC-003.)

3. **Failure-rate alert (self-contained, testable)** — periodic beat task:
   ```python
   @shared_task
   def check_failure_rate():
       # window = last N minutes; rate = failed / (failed+completed)
       # if total >= MIN_SAMPLE and rate > THRESHOLD: emit WARNING + metric
   ```
   The "alert" = a structured WARNING log + `reply.failure_rate` gauge that the
   SRE pipeline routes. Threshold + window from settings.

4. **Queue backlog** — periodic beat task `emit_queue_depth` using broker
   inspection (best-effort; Redis `LLEN` on the default queue via
   `current_app.connection`/`broker`). Guard failures (broker unavailable →
   log debug, don't crash). Lower test priority (mock the broker call).

5. **`date_hierarchy` exit condition** — documentation only (issue accepts
   "文件記錄退場條件"): document that when `Conversation` approaches ~1M rows,
   drop `date_hierarchy` or move to a pre-aggregated report; add monitoring alert
   on row count. Update the admin comment to reference the doc. No code/behavior
   change to the admin now.

### TDD steps (RED → GREEN per item)

1. `test_logging_metrics_backend_emits_*` — timing/increment/gauge each produce a
   structured record (assert via `caplog`).
2. `test_get_metrics_returns_default_backend` (and is overridable if settings
   hook added).
3. `test_completed_reply_emits_latency_and_counter` — patch `get_metrics` with a
   spy backend; run task to success; assert `timing` + `increment("reply.completed")`.
4. `test_failed_reply_emits_failure_counter` — force failure; assert
   `increment("reply.failed")`.
5. `test_check_failure_rate_warns_above_threshold` / `…_silent_below_threshold` /
   `…_ignores_small_sample` — seed conversations, run beat task, assert WARNING +
   gauge only when above threshold with enough samples.
6. `test_emit_queue_depth_reports_gauge` — mock broker length; assert gauge;
   `test_emit_queue_depth_survives_broker_error`.

### Acceptance mapping (#20)
- [ ] 延遲 / 失敗率 / queue 積壓可視 → metrics emitted for all three (dashboard
      provisioning by @sre, documented; emission + names verified by tests).
- [ ] 失敗率超標觸發告警 → `check_failure_rate` test #5.
- [ ] 文件記錄 `date_hierarchy` 退場條件 → docs update + admin comment.

---

## Suggested commit segmentation

1. `feat: classify AIServiceError as retryable and add backoff helper` (#18 svc + unit tests)
2. `feat: apply exponential backoff with jitter to reply retries` (#18 task + tests)
3. `feat: add metrics seam with structured-logging backend` (#20 metrics.py + tests)
4. `feat: emit reply latency, status, and queue-depth metrics` (#20 task wiring + tests)
5. `feat: alert on reply failure-rate threshold via beat task` (#20 + settings + tests)
6. `docs: document observability metrics and date_hierarchy exit condition` (#20 docs + admin comment)

## Verification (run before PR)

```bash
docker compose -f docker-compose.local.yml run --rm django \
  pytest maiagent_reply_platform/conversations -q --cov=maiagent_reply_platform.conversations --cov-report=term-missing
docker compose -f docker-compose.local.yml run --rm django ruff check .
docker compose -f docker-compose.local.yml run --rm django ruff format --check .
# Mind CI pre-commit: run ruff check AFTER format; no auto-fix diffs may remain.
```

## External dependencies / open items (track in PR description)

- #18: confirm with **@ml-platform** the exact provider error-code → retryable
  mapping (429/5xx/timeout = retryable; 4xx params = non-retryable assumed).
- #20: confirm with **@sre** the real metrics backend + dashboard/alert routing;
  the logging seam is the interim contract.
- Consider whether #18 and #20 should ship as **two PRs** off this one branch for
  cleaner review (user requested a single branch; PR split is optional).
