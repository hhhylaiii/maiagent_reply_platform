# MaiAgent Reply — Frontend (Next.js)

A decoupled single-page chat UI for the MaiAgent AI auto-reply platform
(issue #25). It is an independent Next.js application that talks to the existing
Django REST API over HTTP, so it builds and deploys separately from the backend.

## Stack

- **Next.js 16** (App Router) + **TypeScript**
- **TanStack Query** — request, cache, and reply polling
- **Tailwind CSS v4** — styling
- **Vitest** + **Testing Library** — component/unit tests

## Architecture

```
frontend/
├── app/
│   ├── layout.tsx        # root layout + Query provider
│   ├── page.tsx          # routes to /chat or /login by auth state
│   ├── login/page.tsx    # sign-in screen
│   └── chat/page.tsx     # auth-guarded chat screen
├── components/           # LoginForm, ChatPanel, ConversationList, MessageList/Bubble/Input, ScenarioSelect
├── lib/
│   ├── api/              # DRF client (token injection, error mapping) + endpoints
│   ├── auth/token.ts     # token persistence (localStorage)
│   ├── hooks/            # TanStack Query hooks (scenarios, conversation polling, list + delete)
│   └── config.ts         # API base URL + polling constants
└── test/test-utils.tsx   # render helper wrapping the Query provider
```

The app authenticates with a **DRF token** (`POST /api/auth-token/`) stored in
`localStorage` and sent as `Authorization: Token <token>` on every request — it
does not rely on session cookies or CSRF. After submitting a message it polls
`GET /api/conversations/<id>/` every ~1.5s until the status is `completed` or
`failed`, with an upper bound on attempts so a stuck reply never hammers the
backend.

## Prerequisites

- Node.js 20+ (developed against Node 25)
- A running backend API (see the repository root `README.md`). The backend must
  allow this app's origin via CORS — local dev defaults to `http://localhost:3000`.

## Setup

```bash
cd frontend
npm install
cp .env.local.example .env.local   # then edit if your API is not on :8000
```

Environment variables:

| Variable | Default | Purpose |
|----------|---------|---------|
| `NEXT_PUBLIC_API_BASE_URL` | `http://localhost:8000` | Base URL of the Django REST API (no trailing slash). |

## Run

```bash
npm run dev        # http://localhost:3000
```

Sign in with a backend user's email + password. Need one? From the repo root:

```bash
docker compose -f docker-compose.local.yml run --rm django python manage.py createsuperuser
```

## Scripts

| Command | Description |
|---------|-------------|
| `npm run dev` | Start the dev server (http://localhost:3000). |
| `npm run build` | Production build. |
| `npm run start` | Serve the production build. |
| `npm run typecheck` | `tsc --noEmit` type check. |
| `npm run test` | Run Vitest in watch mode. |
| `npm run test:run` | Run the test suite once (CI). |

## Testing

Component and unit tests live next to the code they cover (`*.test.ts[x]`). They
mock the API layer and the polling clock, so they run fast and need no backend:

```bash
npm run test:run
```

## Deployment

The app is a standard Next.js project and can be deployed independently (e.g.
Vercel or any Node host). Set `NEXT_PUBLIC_API_BASE_URL` to the production API
URL and add the deployed frontend origin to the backend's
`DJANGO_CORS_ALLOWED_ORIGINS`. Production must be served over HTTPS so the stored
token is not exposed in transit.
