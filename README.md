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
