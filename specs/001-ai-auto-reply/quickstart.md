# Quickstart: Gen AI Auto-Reply Platform Backend

**Feature**: `001-ai-auto-reply` | **Date**: 2026-06-17

How the modules interact and how to run/verify the feature locally. This is the concise
design + module-interaction document required by Principle VII.

## Module interaction (request → reply → retrieval)

```
Client                API (DRF)                  Celery worker            DB
  │  POST /api/conversations/                                              │
  │ ───────────────▶ ConversationViewSet.create                           │
  │                    ├─ validate input (serializer)                      │
  │                    ├─ resolve Scenario (slug or default) ──────────────▶ read
  │                    ├─ create Conversation(status=pending) ────────────▶ write
  │                    ├─ create Message(role=user) ──────────────────────▶ write
  │                    └─ enqueue generate_ai_reply(conv_id, msg_id)       │
  │ ◀─── 201 {id, status=pending} ──┘                                      │
  │                                                                         │
  │                          generate_ai_reply (worker)                     │
  │                            ├─ status = processing ─────────────────────▶ write
  │                            ├─ provider = get_provider(scenario)         │
  │                            ├─ text = provider.generate(prompt, config)  │  (simulated)
  │                            ├─ create Message(role=assistant) ──────────▶ write
  │                            └─ status = completed                        │
  │                               (on AIServiceError: retry ×3 → failed)    │
  │                                                                         │
  │  GET /api/conversations/{id}/                                          │
  │ ───────────────▶ ConversationViewSet.retrieve ────────────────────────▶ read
  │ ◀─── 200 {status, messages:[user, assistant]} ──┘                      │
```

- **`api/views.py`** — HTTP boundary, validation, ownership filtering, enqueue.
- **`api/throttling.py`** — per-user, tier-aware throttles: submit endpoints carry a
  per-minute burst + per-hour sustained cap, reads a separate looser cap (FR-017).
- **`tasks.py`** — `generate_ai_reply`; owns retry/failure policy and status transitions.
- **`services/reply.py`** — orchestration the task delegates to (build prompt, call
  provider, persist assistant message). Keeps the task thin and unit-testable.
- **`services/ai_client.py`** — `ReplyProvider` protocol, `SimulatedReplyProvider`, and
  `get_provider(scenario)` (the P4 routing seam).
- **`admin.py`** — business-staff management interface (list/filter/inspect; FR-010).

## Local run

Prerequisites: Docker + Docker Compose (the scaffold's `docker-compose.local.yml` brings
up Django, PostgreSQL, Redis, and a Celery worker).

```bash
# Start the stack (web + postgres + redis + celeryworker)
docker compose -f docker-compose.local.yml up

# Apply migrations (in a separate shell)
docker compose -f docker-compose.local.yml run --rm django python manage.py migrate

# Create a superuser for Admin + a default scenario via Admin
docker compose -f docker-compose.local.yml run --rm django python manage.py createsuperuser
```

Seed a default scenario through Django Admin (`/admin/conversations/scenario/`) with
`is_default=True`, or via a data migration / management command if added later.

## Verify the core flow (P1)

```bash
# 1. Obtain a token (or use session auth via the browsable API while logged in)
#    Submit a query:
curl -X POST http://localhost:8000/api/conversations/ \
  -H "Authorization: Token <your-token>" \
  -H "Content-Type: application/json" \
  -d '{"message": "How do I reset my password?"}'
# → 201 { "id": "<uuid>", "status": "pending", "scenario": "default", "messages": [...] }

# 2. Poll for the reply:
curl http://localhost:8000/api/conversations/<uuid>/ \
  -H "Authorization: Token <your-token>"
# → 200 { "status": "completed", "messages": [ {role:user...}, {role:assistant...} ] }
```

## Verify with tests

```bash
# Run the feature's tests (Celery runs eagerly in test settings)
docker compose -f docker-compose.local.yml run --rm django pytest maiagent_reply_platform/conversations -v

# With coverage (project target: 80%+)
docker compose -f docker-compose.local.yml run --rm django coverage run -m pytest \
  maiagent_reply_platform/conversations && \
  docker compose -f docker-compose.local.yml run --rm django coverage report
```

Tests cover: model rules (default-scenario invariant, status transitions), the async task
(success path + failure→`failed` after retries), and the API (submit/list/retrieve,
validation 400s, auth 401/403, ownership 404).

## API surface (see contracts/openapi.yaml for full schema)

| Method | Path | Purpose | Auth |
|--------|------|---------|------|
| POST | `/api/conversations/` | Submit query (FR-001/003/005) | user |
| GET | `/api/conversations/` | List own conversations (FR-005/012) | user |
| GET | `/api/conversations/{id}/` | Poll status + messages (FR-005/006) | owner |
| POST | `/api/conversations/{id}/messages/` | Follow-up turn (multi-turn) | owner |
| GET | `/api/scenarios/` | List scenarios | user |
| POST | `/api/scenarios/` | Create scenario (FR-011) | staff |
| GET/PATCH | `/api/scenarios/{slug}/` | View / update settings (FR-011) | view: user, edit: staff |

> Conversation submit/read endpoints are rate-limited per user (FR-017); over-limit
> requests get `429` + `Retry-After` and create no conversation / enqueue no task. Caps are
> env-tunable via `DRF_THROTTLE_*` — see [api-reference.md §6.1](../../docs/product/api-reference.md).
