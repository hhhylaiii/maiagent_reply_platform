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
| `config` | JSONField, default=dict | generation params (e.g. `system_prompt` persona driving reply style, `simulated_reply` fixed answer for the no-LLM path, simulated `model_name`, `max_latency_ms`); extension point for P4 routing/weights |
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
| `metadata` | JSONField, default=dict, blank | routing provenance; assistant turns record `{"model_name": ...}` — the provider scenario routing actually selected (issue #17) |
| `search_vector` | SearchVectorField (null, editable=False) | full-text vector over `content`; maintained by a DB trigger using the `chinese` (zhparser) config (issue #16) |
| `created_at` | DateTimeField(auto_now_add) | |

**Role choices** (`TextChoices`): `USER`, `ASSISTANT`.

**Indexes**: `(conversation, created_at)`, GIN on `search_vector`
(`message_search_vector_gin`). Default ordering: `created_at` (chronological).

**Rules**:
- A submission creates one `USER` message; the Celery task appends one `ASSISTANT`
  message on success.
- `__str__` returns `f"{role}: {truncated content}"`.
- `search_vector` is never written from Python; a `BEFORE INSERT OR UPDATE OF content`
  trigger recomputes `to_tsvector('chinese', content)`. A generated column is not used
  because `to_tsvector(regconfig, text)` is STABLE, not IMMUTABLE.
- The `chinese` configuration is tuned for **recall**: it maps every zhparser token type
  except punctuation, and the `zhparser.multi_short/multi_duality/multi_zall` GUCs (set as
  libpq connection options in settings — see `DATABASES["default"]["OPTIONS"]`) make short
  words, 2-character combinations, and single characters searchable. These GUCs must hold
  on every connection so indexing and querying segment identically.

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
- `config.routing` (optional, issue #17), when present, must be an object with a recognized
  `strategy` (`default` / `weighted` / `fallback`) and a non-empty `providers` list of
  `{name, weight}` objects (non-empty string name; non-negative integer weight); malformed
  routing → HTTP 400 so it never reaches `get_provider` at reply time.

## Notes on Extensibility (for backlog, not built now)

- ~~P4 multi-model routing: extend `Scenario.config` with a `routing` block (model
  weights) consumed by `get_provider`~~ **DONE (issue #17)**: `get_provider` resolves a
  provider per scenario via `default`/`weighted`/`fallback` strategies over a
  `name → class` registry; weights are read from `config` on every call (live, no
  redeploy); each assistant `Message.metadata` records the model actually used. See
  `conversations/services/ai_client.py` and `migrations/0005`.
- ~~P5 full-text search: add a search index over `Message.content`~~ **DONE (issue #16,
  OPT-005)**: `Message.search_vector` (zhparser `chinese` config) + GIN index backs the
  admin conversation search with relevance ranking. See `migrations/0004` and
  `conversations/admin.py`.
