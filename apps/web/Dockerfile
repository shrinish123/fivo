# syntax=docker/dockerfile:1.7
#
# Build from the repo root so the pnpm workspace (packages/*) is available:
#   docker build -f apps/web/Dockerfile -t fivo-web .

FROM node:20-alpine AS base
RUN corepack enable
WORKDIR /app

# --- deps: install workspace deps (used by both dev and builder) ---
FROM base AS deps
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml turbo.json tsconfig.base.json ./
COPY apps/web/package.json ./apps/web/
COPY packages/api/package.json ./packages/api/
COPY packages/store/package.json ./packages/store/
COPY packages/ui/package.json ./packages/ui/
RUN pnpm install --frozen-lockfile

# --- dev: for `docker compose up` with hot reload (see docker-compose.override.yml) ---
FROM deps AS dev
ENV NEXT_TELEMETRY_DISABLED=1
# Source is bind-mounted at runtime, so nothing more to copy here.
WORKDIR /app/apps/web
EXPOSE 3000
CMD ["pnpm", "exec", "next", "dev", "-H", "0.0.0.0", "-p", "3000"]

# --- builder: build @fivo/web for production ---
FROM deps AS builder
ENV NEXT_TELEMETRY_DISABLED=1
COPY apps/web ./apps/web
COPY packages ./packages
RUN pnpm --filter @fivo/web build

# --- runner: serve the built app ---
FROM base AS runner
ENV NODE_ENV=production
ENV NEXT_TELEMETRY_DISABLED=1

COPY --from=builder /app ./

WORKDIR /app/apps/web
EXPOSE 3000
CMD ["pnpm", "exec", "next", "start", "-H", "0.0.0.0", "-p", "3000"]
