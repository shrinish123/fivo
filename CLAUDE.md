# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Repository shape

Fivo is a voice-first financial management product split into two independent stacks that share a repo root but not a build system:

- **JS/TS monorepo** (`apps/`, `packages/`) — pnpm workspace + Turborepo. Node >=20, pnpm@10.33.0.
- **Python backend** (`backend/`) — standalone FastAPI app, NOT part of the pnpm workspace. Has its own `pyproject.toml` and `docker-compose.yml`.

`package.json` references `@fivo/mobile` (`dev:mobile`), but no `apps/mobile` exists yet — that workspace is planned, not implemented.

## Frontend (JS/TS)

### Critical: Next.js version

`apps/web/AGENTS.md` warns that Next.js **16.2.2** has breaking changes vs. training data. Before writing any Next.js code (routing, data fetching, configuration, server components, etc.), read the relevant guide in `apps/web/node_modules/next/dist/docs/` and heed deprecation notices. Do not assume Next.js 13/14/15 conventions still apply.

### Commands (run from repo root)

```bash
pnpm dev:web          # start Next.js dev server for @fivo/web
pnpm build:web        # production build of @fivo/web
pnpm lint             # turbo lint across workspace
pnpm check-types      # turbo tsc --noEmit across workspace
```

Per-package commands (from inside `apps/web` or a `packages/*` dir): `pnpm dev`, `pnpm build`, `pnpm lint`, `pnpm check-types`. The shared packages currently stub lint (`echo 'no lint configured yet'`).

### Workspace layout

- `apps/web` — Next.js 16 + React 19 + Tailwind v4. App Router under `src/app/`, with a `(dashboard)` route group. Shared voice UI lives in `src/components/` (`voice-provider.tsx`, `voice-modal.tsx`, `voice-hero-bar.tsx`).
- `packages/api` — shared TypeScript types and zod schemas for API contracts (`@fivo/api`). Entry: `src/index.ts`.
- `packages/store` — shared Zustand stores (`@fivo/store`). Voice state lives in `src/voice-store.ts`.
- `packages/ui` — shared design tokens (`@fivo/ui`, `src/tokens.ts`). Not a component library — tokens only.

Shared packages are consumed via `workspace:*` and export directly from `src/index.ts` (no build step). TS project references in `tsconfig.base.json`.

## Backend (Python)

### Stack

FastAPI + SQLAlchemy 2 async + asyncpg + Alembic, PostgreSQL with pgvector, Redis, Celery, MinIO/S3, Anthropic SDK, Voyage AI (embeddings), WeasyPrint/openpyxl (exports). Python >=3.12, strict mypy, ruff (line-length 99).

### Running locally

All services are orchestrated via `backend/docker-compose.yml`:

```bash
cd backend
docker compose up        # api (port 8000) + postgres+pgvector (5432) + redis (6379) + minio (9000/9001)
```

The `api` container runs `alembic upgrade head` then `uvicorn app.main:app --reload`. The `./app` directory is bind-mounted for live reload. A `.env` file next to `docker-compose.yml` is required (referenced via `env_file`).

### Commands (from `backend/`)

```bash
alembic upgrade head                          # apply migrations
alembic revision --autogenerate -m "message"  # create migration
pytest                                         # run tests (asyncio_mode=auto, testpaths=tests)
pytest tests/path/to/test_file.py::test_name  # single test
ruff check . && ruff format .                  # lint + format
mypy app                                       # strict type-check
```

Install dev deps: `pip install -e ".[dev]"`.

PDF export (WeasyPrint) needs Pango/Cairo. On macOS: `brew install pango`, then run tests with `DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib pytest` — Python doesn't search Homebrew's lib folder on Apple Silicon, so without it `test_summary_pdf` fails with "cannot load library". The Docker image installs them (Dockerfile), so prod is unaffected.

### Code architecture

Layered FastAPI app (`backend/app/`):

- `main.py` — `create_app()` factory; `lifespan` seeds default categories on startup via `seed_default_categories`.
- `api/` — thin HTTP routers per resource (auth, users, accounts, categories, transactions, budgets). Aggregated in `api/router.py` under prefix `/api/v1`.
- `services/` — business logic. Routers delegate here; models/DB access should not leak into routers.
- `models/` — SQLAlchemy ORM models (account, budget, category, chat, insight, transaction, user, voice_record).
- `schemas/` — Pydantic request/response models.
- `core/` — cross-cutting infra: `database.py` (engine + `async_session_factory`), `security.py`, `exceptions.py`.
- `rag/`, `tasks/` — placeholders for RAG pipeline and Celery tasks (currently skeletal).
- `config.py` — `pydantic-settings` config; exposes `settings.is_development`, `settings.cors_origins`, etc. Docs (`/docs`, `/redoc`) are only mounted in development.

Default auth = JWT (pyjwt[crypto]) + passlib/bcrypt. Keys live in `backend/keys/`.

## Designs & plans

- `designs/` — static design references (`web/`, `mobile/`).
- `plans/backend-plan.md`, `plans/frontend-plan.md` — architecture plans authored for this project. Treat as aspirational context, not ground truth; the code is authoritative where they disagree.
