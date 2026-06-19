# Implementation Plan: Gen AI Auto-Reply Platform Backend

**Branch**: `001-ai-auto-reply` | **Date**: 2026-06-17 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/001-ai-auto-reply/spec.md`

## Summary

Build a Django backend, on the existing `cookiecutter-django` scaffold, that lets an
authenticated user submit a query under a scenario, records it immediately, generates a
reply asynchronously by simulating an external generative AI call, and exposes REST
endpoints to submit queries and poll for replies. Business staff manage scenarios and
review conversation history through Django Admin. The design isolates the AI call behind
a swappable provider so additional models/routing (bonus P4) can be added later without
touching the core flow.

Core scope is P1–P3 (FR-001..FR-014). Bonus stories and the optimization backlog
(OPT-001..007) were initially deferred and recorded for follow-up, per the MVP-First and
Documented-Backlog principles. Since delivered as follow-up: OPT-003 rate limiting
(issue #15) and P5 full-text search / OPT-005 (issue #16, zhparser-backed admin search).
P4 multi-model routing remains deferred.

## Technical Context

**Language/Version**: Python 3.14

**Primary Dependencies**: Django 6.0.6, Django REST Framework 3.17.1, Celery 5.6.3,
drf-spectacular 0.29.0 (OpenAPI schema), redis 8 / django-redis (broker + result backend)

**Storage**: PostgreSQL via psycopg 3 (application data); Redis (Celery broker/result)

**Testing**: pytest + pytest-django 4.12, factory_boy (mirrors `users/tests/factories.py`)

**Target Platform**: Linux server (Docker Compose: `docker-compose.local.yml`)

**Project Type**: Web service (Django backend; no bundled frontend in scope)

**Performance Goals**: Query submission acknowledged and persisted in < 1s (SC-001);
conversation list first page responsive with ≥ 10,000 stored conversations (SC-006)

**Constraints**: Reply generation MUST be asynchronous (Celery task, non-blocking
submission); the external AI service is simulated (no real credentials); clients retrieve
replies by polling; external-AI failures resolve to a `failed` status after bounded
retries (SC-003). Note on the constitution's 502/503 rule: those upstream HTTP codes
apply to *synchronous* external calls. Here the AI call happens in the async task, so the
submission/poll endpoints stay 2xx and an upstream failure is surfaced via
`status="failed"` on the 200 poll response, not a 5xx — the equivalent guarantee for an
async flow.

**Scale/Scope**: One new Django app (`conversations`); 3 entities; ~6 REST endpoints;
target 10k+ conversations without list degradation

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

Evaluated against constitution v1.2.0:

| Principle | Gate | Status |
|-----------|------|--------|
| I. MVP-First, No Overdesign | Scope limited to P1–P3; bonus deferred; the only abstraction seam (AI provider) is justified by FR-009/P4 | PASS |
| II. Complete & Executable | No stubs/TODOs planned; the simulated AI is a real working implementation, not a placeholder | PASS |
| III. Respect Existing Architecture | New `conversations` app mirrors the `users` app layout; reuses Celery, DRF, settings layering, api_router; no new frameworks | PASS |
| IV. Robustness & Security | Type hints throughout; no hardcoded secrets; exceptions caught in task with bounded retries; DRF returns proper HTTP codes; UUID PKs avoid enumeration | PASS |
| V. Test Synchronization | pytest tests planned for models, task flow, and API per FR; tests authored alongside logic | PASS |
| VI. Clear Naming & English Docs | English names; concise English docstrings on services/tasks/API | PASS |
| VII. Documented Design & Backlog | research.md, data-model.md, quickstart.md produced; OPT-001..007 backlog maintained in spec | PASS |
| Branching & Merge Discipline | Work on short-lived `001-ai-auto-reply`; merge to `main` after verification | PASS |
| Technology & Security Constraints | Async via Celery; env-based settings; pagination on lists; appropriate HTTP status on upstream failure | PASS |

No violations. Complexity Tracking left empty.

## Project Structure

### Documentation (this feature)

```text
specs/001-ai-auto-reply/
├── plan.md              # This file (/speckit-plan command output)
├── research.md          # Phase 0 output
├── data-model.md        # Phase 1 output
├── quickstart.md        # Phase 1 output
├── contracts/           # Phase 1 output
│   └── openapi.yaml
├── checklists/
│   └── requirements.md  # Spec quality checklist (/speckit-specify)
└── tasks.md             # Phase 2 output (/speckit-tasks — NOT created here)
```

### Source Code (repository root)

A single new Django app is added under the existing project package, mirroring the
structure of the bundled `users` app.

```text
maiagent_reply_platform/
├── users/                       # existing app (reference pattern)
└── conversations/               # NEW app for this feature
    ├── __init__.py
    ├── apps.py                  # AppConfig
    ├── models.py                # Scenario, Conversation, Message
    ├── admin.py                 # management interface (FR-010): list/filter/inspect
    ├── tasks.py                 # Celery task: generate_ai_reply
    ├── services/
    │   ├── __init__.py
    │   ├── ai_client.py         # simulated AI provider + provider selection seam (P4)
    │   └── reply.py             # orchestration: run generation, update conversation
    ├── api/
    │   ├── __init__.py
    │   ├── serializers.py       # ScenarioSerializer, ConversationSerializer, MessageSerializer
    │   ├── throttling.py        # tier-aware per-user submit/read throttles (FR-017)
    │   └── views.py             # ConversationViewSet, ScenarioViewSet
    ├── migrations/
    │   └── __init__.py
    └── tests/
        ├── __init__.py
        ├── factories.py         # ScenarioFactory, ConversationFactory, MessageFactory
        ├── test_models.py
        ├── test_tasks.py        # async flow incl. failure/retry
        └── api/
            ├── __init__.py
            ├── test_views.py    # submit / list / retrieve / scenario mgmt + auth
            └── test_throttling.py  # burst/sustained caps, 429 side-effects, tiers

config/
├── settings/base.py             # LOCAL_APPS + CONVERSATION_THROTTLES (DRF_THROTTLE_* env)
└── api_router.py                # register ConversationViewSet, ScenarioViewSet
```

**Structure Decision**: Single Django web-service project (cookiecutter-django default).
One new app `conversations` keeps the feature cohesive and matches the existing
per-feature app convention (`users`). API code lives in the app's `api/` subpackage and
is wired through the shared `config/api_router.py`, exactly as `users` does.

## Complexity Tracking

> No constitution violations — no entries required.
