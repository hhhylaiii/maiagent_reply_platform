# Feature Specification: Gen AI Auto-Reply Platform Backend

**Feature Branch**: `001-ai-auto-reply`

**Created**: 2026-06-17

**Status**: Draft

**Input**: User description: "Gen AI 自動回覆平台後端系統 — conversation management, asynchronous AI reply flow, REST API, and admin interface, per MaiAgent_Test.md. Core functional requirements first; bonus challenges and optimization items planned as follow-up work."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Submit a query and receive an AI-generated reply (Priority: P1)

An end user (via a frontend client) sends a message tied to a scenario (for example
customer support or internal knowledge lookup). The platform immediately records the
query, processes the reply generation in the background, and lets the client retrieve
the generated reply once it is ready. This is the core value of the platform and the
minimum viable slice.

**Why this priority**: Without query intake, asynchronous reply generation, and reply
retrieval there is no product. Every other story builds on this flow.

**Independent Test**: Submit a query through the API, confirm a conversation record is
created in a "pending" state, confirm the reply is produced asynchronously, then poll
the retrieval endpoint and confirm the reply text and a "completed" state are returned.

**Acceptance Scenarios**:

1. **Given** a valid scenario, **When** a user submits a query message, **Then** the
   system persists the message, returns an identifier for the conversation, and marks
   the reply as pending.
2. **Given** a submitted query, **When** the background reply generation completes,
   **Then** the conversation record is updated with the generated reply and a completed
   status.
3. **Given** a conversation identifier, **When** the client requests the reply before
   generation finishes, **Then** the system returns the current pending status without
   error.
4. **Given** a conversation identifier, **When** the client requests the reply after
   generation finishes, **Then** the system returns the generated reply and completed
   status.
5. **Given** the external AI generation fails, **When** the background task gives up,
   **Then** the conversation is marked failed and the retrieval endpoint reports the
   failure rather than hanging.

---

### User Story 2 - Business staff review and monitor conversation history (Priority: P2)

A business staff member needs to browse, filter, and inspect historical conversations
to monitor quality and intervene when needed, through an internal management interface.

**Why this priority**: Monitoring and oversight are explicitly required, but they
depend on conversations already existing (P1). They add operational value without being
required for the core reply loop.

**Independent Test**: After several conversations exist, open the management interface,
list conversations, filter by user/scenario/status, and open a single conversation to
view its full message and reply history.

**Acceptance Scenarios**:

1. **Given** existing conversations, **When** staff open the management interface,
   **Then** they see a paginated list with user, scenario, status, and timestamps.
2. **Given** the list view, **When** staff filter by scenario or status, **Then** only
   matching conversations are shown.
3. **Given** a single conversation, **When** staff open it, **Then** they see the full
   query and generated reply with their timestamps and status.

---

### User Story 3 - Manage scenario settings (Priority: P3)

A business staff member configures scenarios (for example "customer support" vs
"internal knowledge"), each carrying default settings and processing behavior that
drive how replies are generated.

**Why this priority**: Scenario-specific behavior is a stated differentiator, but a
single default scenario is sufficient to run P1. Configurable scenarios add flexibility
on top of the working core.

**Independent Test**: Create a scenario, update its settings, submit a query under that
scenario, and confirm the recorded conversation references the chosen scenario and its
settings are applied to reply generation.

**Acceptance Scenarios**:

1. **Given** the management interface, **When** staff create or update a scenario's
   settings, **Then** the changes persist and apply to subsequent queries.
2. **Given** a query submitted without an explicit scenario, **When** it is processed,
   **Then** a system default scenario is applied.
3. **Given** an invalid scenario reference on submission, **When** the query is
   received, **Then** the system rejects it with a clear validation error.

---

### User Story 4 - Multi-model routing (Priority: P4, bonus / deferred)

Staff configure a routing mechanism that selects among multiple AI models or reply
templates per scenario, with adjustable weights, so reply generation can be tuned
without code changes.

**Why this priority**: Listed as an optional advanced challenge in the brief. Planned
only after the core flow (P1–P3) is complete.

**Independent Test**: Configure two models with weights for a scenario, submit multiple
queries, and confirm replies are routed across models in line with the configured
weights.

**Acceptance Scenarios**:

1. **Given** multiple models configured for a scenario with weights, **When** queries
   are submitted, **Then** model selection follows the configured routing.
2. **Given** staff adjust the weights, **When** new queries are submitted, **Then**
   routing reflects the updated weights without redeploying.

---

### User Story 5 - Full-text search of conversation history (Priority: P5, bonus) ✅ Delivered (issue #16)

Staff search conversation records by keyword to quickly locate specific past
conversations.

**Why this priority**: Listed as an optional advanced challenge. Adds investigative
convenience on top of the management interface (P2).

**Independent Test**: Seed conversations containing known keywords, run a keyword
search, and confirm only matching conversations are returned.

**Acceptance Scenarios**:

1. **Given** stored conversations, **When** staff search a keyword present in a query
   or reply, **Then** matching conversations are returned ranked by relevance.
2. **Given** a keyword with no matches, **When** staff search, **Then** an empty result
   set is returned without error.
3. **Given** Chinese-language conversations, **When** staff search a Chinese keyword,
   **Then** zhparser segmentation matches inner words (e.g. "延遲" inside "延遲到貨").

**Delivery notes**: Implemented via a `Message.search_vector` (PostgreSQL `tsvector`,
zhparser `chinese` config) with a GIN index; the admin search matches it with
`SearchQuery`/`SearchRank` instead of a sequential `ILIKE` scan. See FR-016, OPT-005.

---

### Edge Cases

- A query is submitted with empty or oversized message content → rejected at the
  boundary with a clear validation error.
- The external AI generation times out or returns an error → the conversation is marked
  failed after bounded retries; the failure is observable via the retrieval endpoint.
- Duplicate or repeated submission for the same conversation → does not corrupt or
  overwrite an already-completed reply.
- Reply retrieval is requested for an unknown conversation identifier → returns a
  not-found response, not a server error.
- Concurrent background tasks update the same conversation → final state is consistent
  (no partial or interleaved writes). Safety rests on an append-only message model (each
  turn is a new `Message` row, never an in-place overwrite) plus a single guarded status
  write per task, so concurrent tasks cannot interleave or clobber a completed reply.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: System MUST accept a user query submission containing the user reference,
  the message content, and an optional scenario reference, and persist it before any
  reply generation begins.
- **FR-002**: System MUST create a conversation record capturing user information,
  scenario, conversation status, message content, generated reply, and creation/update
  timestamps.
- **FR-003**: System MUST generate the AI reply asynchronously (the submission response
  MUST NOT block on reply generation) by simulating a call to an external generative AI
  service.
- **FR-004**: System MUST update the conversation record with the generated reply and a
  terminal status (completed or failed) once background processing finishes.
- **FR-005**: System MUST expose an endpoint to submit a query and an endpoint to
  retrieve the current status and reply for a conversation.
- **FR-006**: System MUST report intermediate (pending/processing) and terminal
  (completed/failed) states distinctly so clients can poll without ambiguity.
- **FR-007**: System MUST validate all submitted input at the boundary (presence of
  required fields, message length limits, valid scenario reference) and reject invalid
  input with a clear error and an appropriate client-error response.
- **FR-008**: System MUST handle external AI generation failures gracefully with bounded
  retries and MUST mark the conversation failed rather than leaving it pending
  indefinitely.
- **FR-009**: System MUST support scenarios that carry default settings influencing
  reply generation, and MUST apply a system default scenario when none is specified.
- **FR-010**: System MUST provide a management interface for business staff to list,
  filter (by user, scenario, status), and inspect individual conversation records.
- **FR-011**: System MUST allow business staff to create and update scenario settings,
  with changes applying to subsequent queries.
- **FR-012**: System MUST paginate conversation list responses and the management list
  view to remain responsive as history grows.
- **FR-013**: System MUST restrict query-submission and history-access endpoints to
  authenticated callers, and restrict scenario management to authorized staff.
- **FR-014**: System MUST NOT expose internal error detail or secrets in API responses
  or logs returned to clients.
- **FR-017**: System MUST rate-limit the query-submission endpoints per user, since each
  submission enqueues a paid external AI call. Submit endpoints enforce a per-minute
  burst cap and a per-hour sustained cap; read endpoints use a separate, looser cap.
  Over-limit requests MUST return `429` with a `Retry-After` header and MUST NOT create a
  conversation or enqueue a reply. All caps MUST be configurable via environment variables
  and MUST support per-tier overrides (extension point for paid plans). *(delivers OPT-003)*

*Deferred (bonus) requirements — planned after P1–P3:*

- **FR-015** (P4): System SHOULD support configuring multiple AI models/templates per
  scenario with adjustable weights and route reply generation accordingly.
- **FR-016** (P5) ✅ *Delivered (issue #16)*: System provides keyword full-text search
  across stored conversation queries and replies for staff, ranked by relevance and with
  Chinese word segmentation (zhparser). Backed by a GIN-indexed `tsvector`, not a
  sequential `ILIKE` scan. *(delivers OPT-005)*

### Key Entities *(include if feature involves data)*

- **Conversation**: A single user interaction record. Holds the user reference, the
  associated scenario, status (e.g. pending, processing, completed, failed), the
  original query content, the generated reply content, and creation/update timestamps.
- **Scenario**: A named configuration (e.g. customer support, internal knowledge) that
  carries default settings and processing behavior applied during reply generation.
  Designed to be extended later with model-routing configuration (P4).
- **User**: The end user who submits queries; conversations are attributed to a user.
  Business staff are the authorized internal operators of the management interface.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A submitted query is acknowledged and persisted, returning a conversation
  identifier, in under 1 second under normal load (reply generation continues in the
  background).
- **SC-002**: For at least 95% of submissions, the generated reply becomes retrievable
  within the platform's configured generation window after submission. The window is
  defined per scenario via `config.max_latency_ms` (default 5000 ms) and is the upper
  bound the simulated provider honors before a reply is expected.
- **SC-003**: 100% of external-AI failures result in a clearly reported failed status on
  retrieval, with no conversation left pending indefinitely.
- **SC-004**: 100% of invalid submissions (missing fields, oversized content, invalid
  scenario) are rejected with a clear error and never create a conversation record.
- **SC-005**: Business staff can locate and open any individual conversation from the
  management interface in under 30 seconds given its user or scenario.
- **SC-006**: The conversation list remains responsive (first page returned promptly)
  with at least 10,000 stored conversations.

## Out of Scope (Current Iteration)

The following are intentionally deferred and tracked as follow-up work (see also the
optimization backlog below):

- Multi-model routing with adjustable weights (P4 / FR-015).
- ~~Full-text keyword search across conversation history (P5 / FR-016).~~ Delivered
  (issue #16) — see User Story 5 / FR-016.
- Real-time push of replies to clients (current iteration uses client polling).
- Frontend/UI presentation beyond the staff management interface.

## Optimization Backlog (Follow-up Tickets)

Per the brief's request to enumerate optimizable items and simulate raising support
tickets to colleagues, the following are recorded for planning and refined in the
implementation plan:

- **OPT-001 — Replace polling with push delivery**: Investigate server-sent events or
  websockets so clients receive replies without polling. *Ticket to: Backend/API owner.*
- **OPT-002 — Idempotency on submission**: Add an idempotency key so retried submissions
  do not create duplicate conversations. *Ticket to: API owner.*
- **OPT-003 — Rate limiting & abuse protection** ✅ *Delivered (issue #15)*: Per-user
  two-layer throttling (per-minute burst + per-hour sustained) on the submission
  endpoints, with a looser read scope and tier-aware, env-configurable caps. See FR-017.
  *Ticket to: Platform/security owner.*
- **OPT-004 — Observability**: Add structured logging, task metrics, and tracing around
  the async reply flow. *Ticket to: DevOps/observability owner.*
- **OPT-005 — Full-text search backend** ✅ *Delivered (issue #16)*: `Message.search_vector`
  (`tsvector`, zhparser `chinese` config) + GIN index replaces the naive `ILIKE` substring
  scan; the admin search ranks by relevance and segments Chinese keywords. See FR-016.
  *Ticket to: Data/search owner.*
- **OPT-006 — Model-routing policy engine**: Design the weight/routing configuration and
  management UX for P4. *Ticket to: AI platform owner.*
- **OPT-007 — Conversation retention & archival policy**: Define retention windows and
  archival for old conversations. *Ticket to: Data governance owner.*

## Assumptions

- The external generative AI service is **simulated** for this iteration (no real
  third-party credentials required); the integration boundary is designed so a real
  service can be substituted later.
- Clients retrieve replies by **polling** the retrieval endpoint; real-time push is
  deferred (OPT-001).
- The project is built on the existing `cookiecutter-django` scaffold already present in
  this repository; its conventions, settings layering, and async task tooling are reused
  rather than introducing new frameworks.
- A single **system default scenario** exists so the P1 flow works before scenario
  management (P3) is built.
- Authentication reuses the scaffold's existing user/auth mechanism; no new identity
  system is introduced.
- "Business staff" are trusted authenticated internal operators distinct from end users.
