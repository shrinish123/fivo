# fivo

## Running locally

Everything runs in Docker: web (Next.js), api (FastAPI), postgres (pgvector), redis, minio.

### Prerequisites

- Docker Desktop (or Docker Engine + Compose v2)
- `backend/.env` — copy from `backend/.env.example` and fill in secrets:
  ```bash
  cp backend/.env.example backend/.env
  ```
  Values for `DATABASE_URL`, `REDIS_URL`, and `S3_ENDPOINT_URL` are overridden by `docker-compose.yml` so container-to-container networking works; you don't need to change them there.

### Dev mode (hot reload)

```bash
docker compose up
```

The auto-loaded `docker-compose.override.yml` wires up hot reload:

- **Web** runs `next dev` with `apps/web/src`, `apps/web/public`, configs, and all `packages/*/src` bind-mounted.
- **API** runs `uvicorn --reload` with `backend/app` bind-mounted.

Services:

| Service  | URL / port                                  |
| -------- | ------------------------------------------- |
| Web      | http://localhost:3000                       |
| API      | http://localhost:8000                       |
| Postgres | localhost:5432 (user/pass/db: `fivo`)       |
| Redis    | localhost:6379                              |
| MinIO    | http://localhost:9000, console :9001        |

### Prod-style run

Built image, no bind mounts:

```bash
docker compose -f docker-compose.yml up --build
```

### When to rebuild

| Change                                                                     | Action                            |
| -------------------------------------------------------------------------- | --------------------------------- |
| `apps/web/src/**`, `packages/*/src/**`, `next.config.ts`, tailwind configs | Nothing — hot reload              |
| `backend/app/**`                                                           | Nothing — uvicorn `--reload`      |
| `package.json` / `pnpm-lock.yaml` (any workspace)                          | `docker compose up --build web`   |
| `backend/pyproject.toml`                                                   | `docker compose up --build api`   |
| Added a new top-level file in `apps/web/` (e.g. `middleware.ts`)           | Add it to `volumes:` in the override, then restart |
| Edited `backend/.env` (new keys, changed values)                            | `docker compose up -d --force-recreate api` — see gotcha below |

### Backend env-file completeness invariant

Every field declared in `backend/app/config.py:Settings` should appear in `backend/.env.production`, `backend/.env.example`, and `render.yaml`. Catches drift where a new Settings field would silently fall back to a dev default in prod (or never make it to Render at all).

Run before you push:

```bash
./scripts/check-env-completeness.sh
```

Not enforced in CI — it's a local discipline. Add it to your pre-push hook if you want it automatic. `.env.production` is gitignored and the script skips it when missing, so the check works whether you have prod values locally or not.

### Gotcha: `docker compose restart` does NOT re-read `.env`

`docker compose restart api` keeps the container running with whatever environment variables it was originally started with. Editing `backend/.env` after a container is already up does nothing on `restart`.

To pick up new `.env` values you need:

```bash
docker compose up -d --force-recreate api
```

`--force-recreate` rebuilds the container from the latest image + env, which is the only way new keys (e.g. `SENTRY_DSN`, a new third-party API token) actually reach the running process.

Symptoms when this trips you: app behaves as if a setting isn't set even though `cat backend/.env` shows it clearly there. Sanity check: `docker exec backend-api-1 env | grep YOUR_VAR` — if it's missing from the container's env, you need `--force-recreate`.


### Useful commands

```bash
# Rebuild a single service
docker compose up --build web
docker compose up --build api

# Tail logs
docker compose logs -f web
docker compose logs -f api

# Shell into a container
docker compose exec api sh
docker compose exec web sh

# Run an alembic migration
docker compose exec api alembic revision --autogenerate -m "message"
docker compose exec api alembic upgrade head

# Wipe DB / MinIO data
docker compose down -v
```

### Running without Docker

Backend alone (venv + local postgres/redis/minio):

```bash
cd backend
# create venv, install, run — see backend/pyproject.toml
```

Web alone (requires api + deps already running somewhere):

```bash
pnpm install
pnpm dev:web
```
