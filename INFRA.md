# Infrastructure dashboards

Quick links to every external dashboard / console Fivo depends on. Logging
in requires the appropriate account; these URLs don't leak secrets, they
just save the 30 seconds of "which org was this under again."

If you add a new service, add a row.

## Data plane

| Service | Purpose | Dashboard |
| --- | --- | --- |
| **Neon** | Postgres + pgvector (production DB, project `fivo-singapore` in aws-ap-southeast-1) | https://console.neon.tech/app/projects/little-cake-62142485 |
| **Render Key Value** | Redis for model gateway state (`fivo-state`, Singapore, same private network as the API) | https://dashboard.render.com/ — key value: `fivo-state` |
| **Cloudflare R2** | Object storage (voice clips, receipts) | https://dash.cloudflare.com/ — pick the Fivo account → R2 → buckets |

## Application hosting

| Service | Purpose | Dashboard |
| --- | --- | --- |
| **Render** | Backend (`fivo-api` service in Singapore, `render.yaml`), https://fivo-api.onrender.com | https://dashboard.render.com/ — service: `fivo-api` |
| **Netlify** | Web frontend (`fivoai.netlify.app`) | https://app.netlify.com/sites/fivoai/overview |
| **Expo EAS** | Mobile builds (Android `.aab`) | https://expo.dev/accounts/shrinish123/projects/fivo |

## Observability

| Service | Purpose | Dashboard |
| --- | --- | --- |
| **Sentry** | Error monitoring (backend + web + mobile) | https://fivo.sentry.io/ — projects: `python-fastapi`, `javascript-nextjs`, `react-native` |

## Third-party APIs

| Service | Purpose | Dashboard |
| --- | --- | --- |
| **Groq** | Whisper STT, vision OCR | https://console.groq.com/ |
| **Anthropic** | Claude — AI assistant chat | https://console.anthropic.com/ |
| **Voyage AI** | Embeddings (RAG) | https://dash.voyageai.com/ |

## Auth & store presence

| Service | Purpose | Dashboard |
| --- | --- | --- |
| **Google Cloud** | OAuth clients (web + Android) | https://console.cloud.google.com/apis/credentials |
| **Google Play Console** | Android app listing + closed testing | https://play.google.com/console/ |

## Source & CI

| Service | Purpose | Dashboard |
| --- | --- | --- |
| **GitHub repo** | Code + Actions | https://github.com/shrinish123/fivo |
| **GitHub Actions** | `deploy-web.yml`, `sync-render-env.yml` | https://github.com/shrinish123/fivo/actions |

---

## Env source-of-truth files

These files are committed and drive the deployed env vars:

- **Backend (Render)** → `render.yaml` — `envVars` block. CI workflow: `.github/workflows/sync-render-env.yml`
- **Web (Netlify)** → `.github/web-env.yaml` — loaded by `.github/workflows/deploy-web.yml` and exported into the Next.js build
- **Local backend** → `backend/.env` (gitignored, see `backend/.env.example`)
- **Mobile dev** → `apps/mobile/.env.local` (gitignored)

Sentry DSNs and other `sync: false` secrets in `render.yaml` must be set
directly in the Render dashboard (they can't be committed).
