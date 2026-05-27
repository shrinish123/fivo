# Postman

Hand-authored collection for the Fivo API.

## Files

- `fivo.postman_collection.json` — the collection (Postman v2.1).
- `fivo.local.postman_environment.json` — local environment (`baseUrl=http://localhost:8000`, empty token vars).

## Import

In Postman: **Import → File** and drop both files. Select **Fivo — Local** as the active environment (top-right).

## Use

1. `docker compose up` (from repo root).
2. Run **Auth → Signup** once — creates a user and saves `accessToken`, `refreshToken`, `userId` into the environment.
3. Run any other request. Collection-level Bearer auth pulls from `{{accessToken}}` automatically.
4. POST endpoints (create account / category / transaction / budget) save the new `id` back into the environment, so the `Get`, `Update`, `Delete` requests in the same folder work with no copy-paste.

## What's wired in

| Feature                | Where                                                                 |
| ---------------------- | --------------------------------------------------------------------- |
| Collection Bearer auth | `auth` block at the top — reads `{{accessToken}}`                     |
| Auto-refresh           | Collection **Pre-request Script** — decodes JWT `exp`, refreshes within 30s of expiry |
| Auth opt-out           | `auth: noauth` on `/auth/*` and `/health`                             |
| Global response check  | Collection **Tests** script                                           |
| Per-request tests      | Each POST saves the returned `id` to env; auth responses save tokens  |
| Secret variables       | `testPassword`, `accessToken`, `refreshToken` — hidden in UI/logs     |
| Toggleable filters     | List transactions — all filters present in Params tab, disabled by default |

## Regenerating from OpenAPI

If you'd rather have a spec-generated collection alongside this one, FastAPI exposes `http://localhost:8000/openapi.json`. In Postman: **Import → Link** and paste that URL. You'll lose the auth/ID chaining scripts though.

## Environment variables

| Key              | Purpose                                                        |
| ---------------- | -------------------------------------------------------------- |
| `baseUrl`        | API host (`http://localhost:8000`)                             |
| `testEmail`      | Signup/login email                                             |
| `testPassword`   | Signup/login password (secret)                                 |
| `accessToken`    | Bearer (secret, auto-populated, auto-refreshed)                |
| `refreshToken`   | Refresh (secret, auto-populated)                               |
| `userId`         | Current user UUID                                              |
| `accountId`      | Last-created account UUID                                      |
| `categoryId`     | Last-created category UUID                                     |
| `transactionId`  | Last-created transaction UUID                                  |
| `budgetId`       | Last-created budget UUID                                       |

Duplicate this environment for staging/prod — just change `baseUrl` and creds.
