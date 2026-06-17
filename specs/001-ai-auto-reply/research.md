# Phase 0 Research: Gen AI Auto-Reply Platform Backend

**Feature**: `001-ai-auto-reply` | **Date**: 2026-06-17

This document resolves the open technical questions for the plan. The stack is fixed by
the existing `cookiecutter-django` scaffold (verified in repo), so research focuses on
*how* to apply it, not *which* tools to pick.

## Decision 1 — Conversation modeled as a session with messages

**Decision**: Use three entities: `Scenario`, `Conversation` (a session), and `Message`
(each turn within a conversation, with a `role` of `user` or `assistant`).

**Rationale**:
- The brief asks to store "會話歷史" (conversation history) including conversation
  content. A `Conversation` + `Message` split is the natural, extensible model for chat
  history and supports multi-turn follow-ups without schema changes.
- It keeps a clean separation: the `Conversation` carries status/ownership/scenario; each
  `Message` carries content and role. Reply generation appends an `assistant` message.
- This directly serves the grading criterion "資料模型設計：清晰且具彈性".

**Alternatives considered**:
- *Single flat row* (`query_content` + `reply_content` on `Conversation`): simpler, but
  cannot represent multi-turn history and would need migration later. Rejected as it
  fights the "會話歷史 / extensibility" requirement.
- *Generic event log*: over-general for an MVP; rejected per Principle I (no overdesign).

## Decision 2 — Asynchronous reply via a single Celery task

**Decision**: A bound Celery task `generate_ai_reply(conversation_id, message_id)` runs
the simulated generation. The submission endpoint persists input, enqueues the task, and
returns immediately with `status="pending"`.

**Rationale**:
- Celery + Redis broker/result backend are already configured in `config/celery_app.py`
  and `config/settings/base.py` (verified). Reusing them satisfies Principle III and the
  Technology Constraints (async MUST be Celery).
- Non-blocking submission satisfies SC-001 (< 1s acknowledgment) and FR-003.

**Retry / failure policy**:
- Use `bind=True`, `autoretry_for=(AIServiceError,)`, `retry_backoff=True`,
  `max_retries=3`. After retries are exhausted, the task sets `Conversation.status =
  "failed"` and records a sanitized `error_detail` (internal only). This satisfies FR-008
  and SC-003 (no conversation left pending).
- Tests run Celery in eager mode (`CELERY_TASK_ALWAYS_EAGER=True` in test settings or via
  override) so the flow is testable synchronously.

**Alternatives considered**:
- Django background threads / `async def` views: not the project convention, no retry or
  durability guarantees. Rejected.

## Decision 3 — Simulated AI provider behind a selection seam

**Decision**: Define a small provider interface in `services/ai_client.py`:
a `ReplyProvider` protocol with `generate(prompt: str, config: dict) -> str`, a concrete
`SimulatedReplyProvider`, and a `get_provider(scenario: Scenario) -> ReplyProvider`
selector. The orchestration in `services/reply.py` calls the selected provider.

**Rationale**:
- Isolating the external call behind one function is the minimal seam needed to (a) swap
  in a real AI service later and (b) implement P4 multi-model routing by extending
  `get_provider`. This is justified abstraction, not speculative (Principle I).
- The simulated provider is a *complete* implementation (deterministic-ish reply text +
  optional injected latency/failure for tests), satisfying Principle II (no placeholders).

**Failure simulation**: `SimulatedReplyProvider` raises `AIServiceError` when configured
to (used by tests and by a scenario flag) so the retry/failed path is exercised.

**Alternatives considered**:
- Calling a simulated function inline in the task: works, but no seam for P4. Adding one
  thin protocol now avoids a later refactor and is cheap. Accepted.

## Decision 4 — UUID primary key for Conversation

**Decision**: `Conversation` uses a `UUIDField` primary key; `Scenario` uses a slug as
its stable external key; `Message` uses the default `BigAutoField`.

**Rationale**:
- Conversation ids appear in API URLs and are polled by clients. UUIDs prevent
  enumeration of other users' conversation ids (security, Principle IV / FR-013).
- Scenario slugs give human-readable, stable URLs for management.

**Alternatives considered**:
- Sequential integer ids in URLs: enumerable, leaks volume. Rejected for the externally
  exposed `Conversation`.

## Decision 5 — Authorization model

**Decision**: All endpoints require authentication (DRF default `IsAuthenticated`, already
configured). `ConversationViewSet.get_queryset` filters to `request.user` so users only
see their own conversations (mirrors `UserViewSet`). Scenario create/update requires staff
(`IsAdminUser`); scenario read is allowed to any authenticated user. Conversation
oversight for business staff is provided through Django Admin (FR-010).

**Rationale**:
- Reuses the scaffold's configured auth (Session + Token). Satisfies FR-013 and the brief's
  "業務人員" management need via Admin without building a custom UI (Principle I).

**Alternatives considered**:
- Custom roles/permissions framework: overkill for the MVP. Rejected.

## Decision 6 — Pagination and list performance

**Decision**: Enable DRF pagination (page-number) for list endpoints; add a DB index on
`Conversation(user, created_at)` and on `Conversation(status)` and `Message(conversation,
created_at)`. Use `select_related("scenario", "user")` and `prefetch_related("messages")`
to avoid N+1.

**Rationale**: Satisfies FR-012 and SC-006 (responsive at 10k conversations) and the
performance clause of the Technology Constraints. Indexes match the query/filter patterns.

## Resolved Unknowns

| Prior unknown | Resolution |
|---------------|------------|
| Data model shape | Scenario + Conversation + Message (Decision 1) |
| Async mechanism | Celery task with bounded retries (Decision 2) |
| External AI integration | Simulated provider behind selection seam (Decision 3) |
| Conversation id exposure | UUID PK (Decision 4) |
| AuthZ | IsAuthenticated + owner filter + staff-only scenario writes + Admin (Decision 5) |
| List performance | Pagination + indexes + select/prefetch (Decision 6) |

No `NEEDS CLARIFICATION` items remain.
