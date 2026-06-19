---
description: "Task list for Gen AI Auto-Reply Platform Backend"
---

# Tasks: Gen AI Auto-Reply Platform Backend

**Input**: Design documents from `/specs/001-ai-auto-reply/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/openapi.yaml, quickstart.md

**Tests**: INCLUDED. The constitution (Principle V — Test Synchronization), the plan
(pytest + pytest-django, factory_boy), and quickstart.md all mandate tests alongside
logic with an 80%+ coverage target. Test tasks are therefore first-class here.

**Organization**: Tasks are grouped by user story (P1 → P2 → P3) so each story is
independently implementable and testable. Bonus stories P4/P5 and remaining OPT backlog
items are out of scope this iteration (see spec.md) and intentionally excluded; OPT-003
rate limiting was delivered later as FR-017.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependency on incomplete tasks)
- **[Story]**: US1 / US2 / US3 — maps to spec.md user stories
- Every task includes an exact file path

## Path Conventions

New Django app lives at `maiagent_reply_platform/conversations/`, mirroring the existing
`maiagent_reply_platform/users/` app. Shared wiring is in `config/`. All paths below are
relative to the repository root `/Users/hhhylaiii/Project/maiagent_reply_platform/`.

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Create the new app skeleton and register it, matching the `users` app layout.

- [X] T001 Create the `conversations` app package skeleton: `maiagent_reply_platform/conversations/__init__.py`, `apps.py` (an `AppConfig` named `ConversationsConfig` with `default_auto_field = "django.db.models.BigAutoField"` and `name = "maiagent_reply_platform.conversations"`), and empty packages `services/__init__.py`, `api/__init__.py`, `migrations/__init__.py`, `tests/__init__.py`, `tests/api/__init__.py` (mirror `maiagent_reply_platform/users/apps.py`).
- [X] T002 Register the app in `config/settings/base.py` by adding `"maiagent_reply_platform.conversations"` to `LOCAL_APPS` (after the `users` entry, line ~89).
- [X] T003 [P] Ensure Celery runs eagerly under test in `config/settings/test.py` by setting `CELERY_TASK_ALWAYS_EAGER = True` and `CELERY_TASK_EAGER_PROPAGATES = True` (verify they are not already present before adding) so async flows are synchronously testable per research.md Decision 2.

**Checkpoint**: `python manage.py check` passes and the empty app is recognized by Django.

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Data layer shared by ALL user stories — the three entities, their migration,
the seeded default scenario, test factories, and model-level tests.

**⚠️ CRITICAL**: No user story work can begin until this phase is complete. The Scenario,
Conversation, and Message models live in a single `models.py`, so model tasks T004–T006
edit the same file and run sequentially (not parallel).

- [X] T004 Define `Status` and `Role` `TextChoices` and the `Scenario` model in `maiagent_reply_platform/conversations/models.py` per data-model.md (fields: `name` unique, `slug` unique, `description`, `config` JSONField default=dict, `is_default`, `is_active`, timestamps). Implement the single-default invariant in `save()` (setting `is_default=True` unsets it on all others) and `__str__` returning `name`. Use type hints and a concise English docstring.
- [X] T005 Add the `Conversation` model to `maiagent_reply_platform/conversations/models.py` per data-model.md (UUID PK `default=uuid4, editable=False`; FK `user` → `AUTH_USER_MODEL` CASCADE `related_name="conversations"`; FK `scenario` → `Scenario` PROTECT `related_name="conversations"`; `status` using `Status` default `PENDING`; `error_detail` TextField blank; timestamps). Add `Meta` indexes on `(user, created_at)` and `(status)`, default ordering `-created_at`, and `__str__`.
- [X] T006 Add the `Message` model to `maiagent_reply_platform/conversations/models.py` per data-model.md (BigAutoField PK; FK `conversation` → `Conversation` CASCADE `related_name="messages"`; `role` using `Role`; `content` TextField; `created_at`). Add `Meta` index on `(conversation, created_at)`, default ordering `created_at`, and `__str__` returning role + truncated content.
- [X] T007 Generate the initial schema migration into `maiagent_reply_platform/conversations/migrations/0001_initial.py` via `python manage.py makemigrations conversations`; verify it creates all three tables and the declared indexes.
- [X] T008 Create a data migration `maiagent_reply_platform/conversations/migrations/0002_default_scenario.py` that seeds one `Scenario` with `slug="default"`, `name="Default"`, `is_default=True`, `is_active=True`, and a sensible `config` (e.g. `{"system_prompt": "...", "model_name": "simulated-v1", "max_latency_ms": 200}`). Provide a reverse operation. This satisfies FR-009 / the "system default scenario exists" assumption required by US1.
- [X] T009 [P] Create test factories in `maiagent_reply_platform/conversations/tests/factories.py` (`ScenarioFactory`, `ConversationFactory`, `MessageFactory`) using `factory_boy`, mirroring `maiagent_reply_platform/users/tests/factories.py` conventions (reuse the existing `UserFactory`).
- [X] T010 [P] Write model unit tests in `maiagent_reply_platform/conversations/tests/test_models.py`: the single-default invariant (saving a second `is_default=True` unsets the first), status default = `PENDING`, `__str__` outputs, and ordering. Run and confirm they pass against the models.

**Checkpoint**: `migrate` succeeds, the default scenario exists, factories build valid
objects, and model tests pass. User stories can now begin.

---

## Phase 3: User Story 1 — Submit a query and receive an AI-generated reply (Priority: P1) 🎯 MVP

**Goal**: A user submits a query under a scenario; it is persisted immediately
(`status=pending`), a reply is generated asynchronously (simulated provider, bounded
retries), and the client polls a retrieval endpoint that distinctly reports
pending/processing/completed/failed. Supports follow-up turns.

**Independent Test**: POST `/api/conversations/` with a message → 201 with a UUID id and
`status=pending` and a `user` message recorded; with Celery eager the task runs and the
conversation reaches `completed` with an appended `assistant` message; GET
`/api/conversations/{id}/` returns the messages and terminal status. Forcing the provider
to fail drives the conversation to `failed` (not stuck pending) without leaking
`error_detail`.

### Tests for User Story 1 (write first, ensure they FAIL before implementation) ⚠️

- [X] T011 [P] [US1] API tests for the conversation flow in `maiagent_reply_platform/conversations/tests/api/test_views.py`: submit valid query → 201 `pending` + user message; submit with no scenario → default scenario applied (FR-009); submit empty/oversized (>4000 chars) message → 400 and no record created (SC-004); submit unknown/inactive scenario slug → 400; retrieve own conversation → 200 with messages + status; unauthenticated → 401; retrieve another user's conversation → 404 (ownership); confirm `error_detail` is never present in any response (FR-014).
- [X] T012 [P] [US1] Task/orchestration tests in `maiagent_reply_platform/conversations/tests/test_tasks.py`: success path transitions `pending → processing → completed` and appends one `assistant` message; provider raising `AIServiceError` exhausts retries and sets `status=failed` with sanitized `error_detail` recorded internally (FR-008, SC-003); a follow-up message on a completed conversation resets status to `pending` and re-enqueues.

### Implementation for User Story 1

- [X] T013 [P] [US1] Implement the provider seam in `maiagent_reply_platform/conversations/services/ai_client.py`: a `ReplyProvider` `Protocol` with `generate(prompt: str, config: dict) -> str`, a concrete `SimulatedReplyProvider` (deterministic-ish reply text honoring `config`, with optional injected latency and a failure flag that raises `AIServiceError`), the `AIServiceError` exception, and `get_provider(scenario) -> ReplyProvider` (the P4 routing seam). Per research.md Decision 3.
- [X] T014 [US1] Implement orchestration in `maiagent_reply_platform/conversations/services/reply.py`: build the prompt from the scenario `config` + latest user message, call `get_provider(scenario).generate(...)`, and persist the `assistant` `Message`. Keep it thin and unit-testable (depends on T013).
- [X] T015 [US1] Implement the Celery task `generate_ai_reply(self, conversation_id, message_id)` in `maiagent_reply_platform/conversations/tasks.py` with `bind=True`, `autoretry_for=(AIServiceError,)`, `retry_backoff=True`, `max_retries=3`; set `processing` at start, delegate to `services/reply.py`, set `completed` on success, and on final failure set `failed` + sanitized `error_detail`. Mirror `maiagent_reply_platform/users/tasks.py` style (depends on T014). Concurrency safety: append the assistant reply as a new `Message` row (never overwrite) and write status once, so concurrent tasks cannot interleave or clobber a completed reply (see spec.md Edge Cases; verified by T033).
- [X] T016 [P] [US1] Implement serializers in `maiagent_reply_platform/conversations/api/serializers.py`: `MessageSerializer` (read), `ConversationSerializer` (read; exposes `id`, `scenario` slug, `status`, nested `messages`, timestamps; NO `error_detail` per FR-014), `ConversationCreateSerializer` (`message` 1–4000 chars required, optional `scenario` slug), and `MessageCreateSerializer` (`content` 1–4000). Validate scenario slug references an existing active scenario, else raise `ValidationError`.
- [X] T017 [US1] Implement `ConversationViewSet` in `maiagent_reply_platform/conversations/api/views.py`: `IsAuthenticated`; `get_queryset` filtered to `request.user` with `select_related("scenario", "user").prefetch_related("messages")`; `create` resolves scenario (slug or default), creates the `Conversation` + user `Message`, enqueues `generate_ai_reply`, returns 201 with `pending`; `retrieve`/`list` for polling; a `messages` detail action (`POST /conversations/{id}/messages/`) that appends a user message, resets status to `pending`, and re-enqueues. Lookup field = UUID `id` (depends on T016, T015).
- [X] T018 [US1] Register `ConversationViewSet` in `config/api_router.py` (`router.register("conversations", ConversationViewSet)`), mirroring the existing `users` registration.
- [X] T019 [US1] Enable DRF page-number pagination for list responses (FR-012, SC-006) — confirm/add `REST_FRAMEWORK["DEFAULT_PAGINATION_CLASS"]` + `PAGE_SIZE` in `config/settings/base.py` (only if not already configured) so `/api/conversations/` returns the paginated envelope from the contract.

**Checkpoint**: US1 is fully functional — submit, async generate, poll, follow-up, failure
path — and T011/T012 pass. This is the demoable MVP.

---

## Phase 4: User Story 2 — Business staff review & monitor conversation history (Priority: P2)

**Goal**: Staff browse, filter (by user, scenario, status), and inspect individual
conversations with their full message history through Django Admin (FR-010).

**Independent Test**: With several conversations seeded, open
`/admin/conversations/conversation/`, see a paginated list with user/scenario/status/
timestamps, filter by scenario and status, and open one conversation to view its full
query + reply messages.

### Tests for User Story 2 (write first) ⚠️

- [X] T020 [P] [US2] Admin tests in `maiagent_reply_platform/conversations/tests/test_admin.py`: a staff client can load the conversation changelist (200), list filters by status/scenario work, search returns expected rows, and the change view shows inline messages (use the Django test client logged in as staff; mirror `maiagent_reply_platform/users/tests/test_admin.py`).

### Implementation for User Story 2

- [X] T021 [US2] Implement admin in `maiagent_reply_platform/conversations/admin.py`: register `ConversationAdmin` with `list_display` (user, scenario, status, created_at, updated_at), `list_filter` (status, scenario, created_at), `search_fields` (user email/username, message content), `list_per_page` for pagination (FR-012), `date_hierarchy`, read-only timestamps/error_detail, and a `MessageInline` (read-only) to inspect the full turn history.

**Checkpoint**: US1 and US2 both work independently; staff can monitor history.

---

## Phase 5: User Story 3 — Manage scenario settings (Priority: P3)

**Goal**: Staff create and update scenarios (name, slug, description, config, flags);
changes apply to subsequent queries; a default applies when none is specified; invalid
references are rejected. Managed via REST (staff-gated writes) and Django Admin (FR-011).

**Independent Test**: Create a scenario via `POST /api/scenarios/` as staff, update its
`config` via `PATCH /api/scenarios/{slug}/`, submit a query under that scenario, and
confirm the conversation references it and the updated config drives generation; non-staff
writes are rejected 403; reads are allowed to any authenticated user.

### Tests for User Story 3 (write first) ⚠️

- [X] T022 [P] [US3] Scenario API tests in `maiagent_reply_platform/conversations/tests/api/test_scenarios.py`: list scenarios as authenticated user (200); create/update as staff (201/200); create/update as non-staff → 403 (FR-013); retrieve by slug (200) and unknown slug → 404; creating a second `is_default=True` enforces the single-default invariant; a query referencing the new active scenario records that scenario.

### Implementation for User Story 3

- [X] T023 [P] [US3] Add `ScenarioSerializer` (read) and `ScenarioWriteSerializer` (write: `name`, `slug` required; `description`, `config`, `is_default`, `is_active`) to `maiagent_reply_platform/conversations/api/serializers.py` per the contract schema.
- [X] T024 [US3] Implement `ScenarioViewSet` in `maiagent_reply_platform/conversations/api/views.py`: `lookup_field="slug"`; read (`list`/`retrieve`) allowed to any authenticated user; write (`create`/`update`/`partial_update`) restricted to staff via `IsAdminUser` (per-action `get_permissions`); list returns active scenarios (depends on T023).
- [X] T025 [US3] Register `ScenarioViewSet` in `config/api_router.py` (`router.register("scenarios", ScenarioViewSet)`).
- [X] T026 [P] [US3] Add `ScenarioAdmin` to `maiagent_reply_platform/conversations/admin.py` with `list_display` (name, slug, is_default, is_active, updated_at), `prepopulated_fields={"slug": ("name",)}`, and `list_filter` (is_default, is_active) for staff management (FR-011).

**Checkpoint**: All three user stories function independently.

---

## Phase 6: Polish & Cross-Cutting Concerns

**Purpose**: Schema, quality, security, and end-to-end verification across stories.

- [X] T027 [P] Add an OpenAPI schema smoke test in `maiagent_reply_platform/conversations/tests/api/test_openapi.py` asserting the drf-spectacular schema generates without errors and lists `/conversations/` and `/scenarios/` paths (mirror `maiagent_reply_platform/users/tests/api/test_openapi.py`); reconcile any drift against `specs/001-ai-auto-reply/contracts/openapi.yaml`.
- [X] T028 [P] Review all new modules for type hints, concise English docstrings, and no hardcoded secrets (Principles IV & VI); confirm `error_detail` and exception internals are never serialized to clients or logged to API responses (FR-014).
- [X] T029 Run the full suite with coverage and confirm ≥ 80%: `coverage run -m pytest maiagent_reply_platform/conversations && coverage report`; add targeted tests for any uncovered branches (retry exhaustion, ownership 404, validation 400s).
- [X] T030 Execute the quickstart.md verification flow end-to-end (`docker compose -f docker-compose.local.yml up`, migrate, createsuperuser, submit a query via curl, poll until `completed`) and confirm SC-001 (sub-second acknowledgment) and SC-003 (failure reported) hold.
- [X] T031 [P] Update `CLAUDE.md` / feature docs if any endpoint or model detail diverged from the design artifacts during implementation (keep design docs authoritative per Principle VII).
- [X] T032 [P] Verify SC-006 (responsive at ≥10,000 conversations): add a performance check in `maiagent_reply_platform/conversations/tests/test_performance.py` that bulk-creates ~10,000 conversations (e.g. `bulk_create`) and asserts the first page of `/api/conversations/` returns within a bounded query count (use `assertNumQueries` to confirm no N+1, validating the `select_related`/`prefetch_related` + indexes from research.md Decision 6). Closes analysis gap G1.
- [X] T033 [P] Verify the concurrency edge case (spec.md Edge Cases): add a test in `maiagent_reply_platform/conversations/tests/test_tasks.py` confirming that running `generate_ai_reply` against an already-`COMPLETED` conversation, or two reply tasks for the same conversation, never overwrites or interleaves an existing assistant reply (append-only `Message` rows + single guarded status write). Closes analysis gap G2.

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: No dependencies — start immediately.
- **Foundational (Phase 2)**: Depends on Setup — **BLOCKS all user stories** (shared models/migrations/factories).
- **User Stories (Phase 3–5)**: All depend on Foundational. US1 → US2 → US3 by priority; US2 and US3 are independent of US1's runtime behavior and can be built in parallel by separate developers once Foundational is done.
- **Polish (Phase 6)**: Depends on the targeted user stories being complete.

### User Story Dependencies

- **US1 (P1)**: Depends only on Foundational. Delivers the MVP.
- **US2 (P2)**: Depends only on Foundational (reads the Conversation/Message models). Independent of US1 code.
- **US3 (P3)**: Depends only on Foundational. The default-scenario behavior US1 relies on is already seeded in T008; US3 adds management on top.

### Within Each User Story

- Tests are written first and must FAIL before implementation.
- Services (ai_client → reply) before the task; task + serializers before the viewset; viewset before router registration.

### File-contention notes (why some tasks are NOT [P])

- T004–T006 all edit `models.py` → sequential.
- T016 and T023 both edit `api/serializers.py`, but in different phases → sequential across phases; within their own phase each is [P] relative to other files.
- T017 and T024 both edit `api/views.py` → sequential across phases.
- T021 and T026 both edit `admin.py` → sequential across phases.
- T018 and T025 both edit `config/api_router.py` → sequential across phases.

---

## Parallel Opportunities

- **Setup**: T003 can run alongside T001/T002 work review.
- **Foundational**: T009 (factories) and T010 (model tests) are [P] once models exist.
- **US1**: T011 and T012 (tests) run in parallel; T013 (ai_client) and T016 (serializers) are [P] (different files).
- **US3**: T023 (serializers) and T026 (admin) are [P] (different files).
- **Polish**: T027, T028, T031 are [P].

### Parallel Example: User Story 1

```bash
# Write the failing tests together:
Task: "API tests for conversation flow in conversations/tests/api/test_views.py"   # T011
Task: "Task tests in conversations/tests/test_tasks.py"                            # T012

# Then build the independent-file pieces together:
Task: "Provider seam in conversations/services/ai_client.py"                       # T013
Task: "Serializers in conversations/api/serializers.py"                            # T016
```

---

## Implementation Strategy

### MVP First (User Story 1 only)

1. Phase 1: Setup.
2. Phase 2: Foundational (CRITICAL — blocks everything).
3. Phase 3: User Story 1.
4. **STOP and VALIDATE**: run T011/T012, demo submit → async reply → poll, including the failure path.
5. This is a shippable MVP satisfying FR-001..009, P1.

### Incremental Delivery

1. Setup + Foundational → foundation ready.
2. US1 → test → demo (MVP).
3. US2 → test → demo (staff oversight via Admin).
4. US3 → test → demo (configurable scenarios).
5. Polish → coverage ≥ 80%, schema check, quickstart verification.

### Out of Scope (this iteration)

- P4 multi-model routing (FR-015) and P5 full-text search (FR-016).
- Remaining backlog tickets (push delivery, idempotency, observability, search index,
  routing engine, retention). OPT-003 rate limiting is already delivered as FR-017. The
  provider seam (T013) and `Scenario.config` keep P4 a non-breaking extension later.

---

## Summary

- **Total tasks**: 33 (T001–T033)
- **Setup**: 3 · **Foundational**: 7 · **US1 (P1)**: 9 · **US2 (P2)**: 2 · **US3 (P3)**: 5 · **Polish**: 7
- **Test tasks**: T010, T011, T012, T020, T022, T027, T032, T033 (+ coverage gate T029)
- **MVP scope**: Phases 1–3 (T001–T019)
- **Parallel markers [P]**: T003, T009, T010, T011, T012, T013, T016, T020, T022, T023, T026, T027, T028, T031, T032, T033
- **Analysis remediation**: G1→T032, G2→T033 + T015 note, U1→spec SC-002, C1→plan Constraints
