# Phase 1 Data Model: Gen AI Auto-Reply Platform Backend

**Feature**: `001-ai-auto-reply` | **Date**: 2026-06-17

Three entities in the new `conversations` app. All models use type-hinted fields and
concise English docstrings (Principles IV, VI). Timestamps use `auto_now_add` /
`auto_now`.

## Entity: Scenario

A named configuration that drives reply generation (e.g. customer support vs internal
knowledge). Extensible to carry model-routing config later (P4).

| Field | Type | Rules / Notes |
|-------|------|---------------|
| `id` | BigAutoField (PK) | default |
| `name` | CharField(max_length=100), unique | human label; required |
| `slug` | SlugField(max_length=100), unique | stable external key (URL lookup) |
| `description` | TextField, blank | optional |
| `config` | JSONField, default=dict | generation params (e.g. `system_prompt`, simulated `model_name`, `max_latency_ms`); extension point for P4 routing/weights |
| `is_default` | BooleanField, default=False | exactly one active default (enforced in `save()`/validation) |
| `is_active` | BooleanField, default=True | inactive scenarios rejected on submission |
| `created_at` | DateTimeField(auto_now_add) | |
| `updated_at` | DateTimeField(auto_now) | |

**Rules**:
- Selecting a scenario for a query: explicit slug if provided and active; otherwise the
  single default scenario (FR-009).
- Setting `is_default=True` unsets it on any other scenario (one default invariant).
- `__str__` returns `name`.

## Entity: Conversation

A user session. Carries ownership, scenario, and the status of reply generation for the
latest turn.

| Field | Type | Rules / Notes |
|-------|------|---------------|
| `id` | UUIDField(PK, default=uuid4, editable=False) | exposed in API URLs; non-enumerable |
| `user` | FK → `AUTH_USER_MODEL`, on_delete=CASCADE, related_name="conversations" | owner (FR-002) |
| `scenario` | FK → `Scenario`, on_delete=PROTECT, related_name="conversations" | required |
| `status` | CharField(choices=Status), default=`PENDING` | lifecycle of latest reply |
| `error_detail` | TextField, blank | internal failure detail; NOT exposed in API (FR-014) |
| `created_at` | DateTimeField(auto_now_add) | |
| `updated_at` | DateTimeField(auto_now) | |

**Status choices** (`TextChoices`): `PENDING`, `PROCESSING`, `COMPLETED`, `FAILED`.

**State transitions**:

```
PENDING ──task starts──▶ PROCESSING ──reply saved──▶ COMPLETED
   │                          │
   │                          └──retries exhausted──▶ FAILED
   └──(stays PENDING until a worker picks it up)
```

A follow-up turn on a COMPLETED/FAILED conversation resets status to `PENDING` and
re-enqueues generation.

**Indexes**: `(user, created_at)`, `(status)`. Default ordering: `-created_at`.

**Rules**:
- `__str__` returns `f"{user} · {scenario} · {status}"`.
- Reply retrieval reads `status` + related `messages` (FR-005, FR-006).

## Entity: Message

A single turn within a conversation.

| Field | Type | Rules / Notes |
|-------|------|---------------|
| `id` | BigAutoField (PK) | default |
| `conversation` | FK → `Conversation`, on_delete=CASCADE, related_name="messages" | required |
| `role` | CharField(choices=Role) | `USER` or `ASSISTANT` |
| `content` | TextField | required; non-empty for USER (validated at API boundary) |
| `created_at` | DateTimeField(auto_now_add) | |

**Role choices** (`TextChoices`): `USER`, `ASSISTANT`.

**Indexes**: `(conversation, created_at)`. Default ordering: `created_at` (chronological).

**Rules**:
- A submission creates one `USER` message; the Celery task appends one `ASSISTANT`
  message on success.
- `__str__` returns `f"{role}: {truncated content}"`.

## Relationships

```
User (AUTH_USER_MODEL) 1───* Conversation *───1 Scenario
                                  │
                                  1
                                  │
                                  *
                               Message
```

## Validation Summary (boundary rules → enforced in serializers)

- Submission requires non-empty `message` content within a max length (e.g. 4000 chars);
  empty/oversized rejected with HTTP 400 (FR-007, SC-004).
- `scenario` (slug) optional on submission; if provided it must reference an existing
  active scenario, else HTTP 400. If omitted, the default scenario is used.
- Unknown conversation id on retrieval → HTTP 404 (edge case), never 500.
- Scenario writes restricted to staff → HTTP 403 for non-staff (FR-013).

## Notes on Extensibility (for backlog, not built now)

- P4 multi-model routing: extend `Scenario.config` with a `routing` block (model weights)
  consumed by `get_provider`; no schema migration of core tables required.
- P5 full-text search: add a search index over `Message.content` (e.g. PostgreSQL
  `SearchVector`); `Message` already isolates searchable text. Tracked as OPT-005.
