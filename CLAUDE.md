<!-- SPECKIT START -->
For additional context about technologies to be used, project structure,
shell commands, and other important information, read the current plan:
`specs/001-ai-auto-reply/plan.md` (with research.md, data-model.md,
contracts/openapi.yaml, and quickstart.md in the same directory).

Active feature: Gen AI Auto-Reply Platform Backend (branch `001-ai-auto-reply`).
Stack: Python 3.14, Django 6.0.6, DRF 3.17.1, Celery 5.6.3 + Redis, PostgreSQL.
New app: `maiagent_reply_platform/conversations/` (mirrors the `users` app layout).
<!-- SPECKIT END -->
