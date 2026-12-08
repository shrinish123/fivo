# Fivo SmartUI visual regression suite

Captures dark + light snapshots of every Fivo web screen against a
long-lived seeded user. Diffs land in the LambdaTest SmartUI dashboard.

## One-time setup (per environment)

1. **Install deps** (from this folder):

   ```bash
   npm install
   ```

   Selenium drives a local headless Chrome, so ensure Chrome / Chromium
   is installed on the runner.

2. **Create the test user** (one-time per env — local dev DB or prod):

   ```bash
   curl -X POST http://localhost:8000/api/v1/auth/signup \
     -H "Content-Type: application/json" \
     -d '{"email":"smartui-baseline@fivo.test",
          "password":"SmartUI2026Baseline!",
          "first_name":"SmartUI",
          "last_name":"Baseline"}'
   ```

   Credentials match `constants.js` — keep them in sync if you change them.

3. **Seed the user** with realistic data so dashboards aren't empty:

   - Log in as that user via the web UI.
   - Add ~30 transactions across 5–6 categories spread over the last 2
     months. Voice / type works.
   - Add 1 monthly recurring rule (Netflix style).
   - Set a monthly budget on Food & Dining (₹15,000).
   - That's enough to make every dashboard tile, chart, and list non-empty.

4. **Export LambdaTest credentials** (these are env-only — never in code):

   ```bash
   export LT_USERNAME='haiderk'
   export LT_ACCESS_KEY='…'
   ```

   The `PROJECT_TOKEN` is hardcoded in `constants.js` (POC project). When
   we graduate past POC, swap it there in one place.

## Run

```bash
# Local dev (defaults — Next dev on :3000, backend on :8000)
npm run capture:local

# Prod
npm run capture:prod

# Custom (use the env vars directly)
SMARTUI_BASE_URL=https://preview.fivoai.netlify.app \
SMARTUI_API_URL=https://fivo-api.onrender.com/api/v1 \
npm run capture
```

Each run produces `pages × themes` snapshots (currently 11 × 2 = 22).
Names follow `${theme}__${page}`, e.g. `dark__app-recurring`,
`light__landing`.

## What the suite does each run

1. POSTs to `/api/v1/auth/login` with the hardcoded test creds; gets
   `access_token` + `refresh_token`.
2. Starts headless Chrome at 1920×1080.
3. For each theme in `["dark", "light"]`:
   - Visits `/login` (any same-origin page) so localStorage is writable.
   - Injects the tokens + theme into localStorage.
   - Visits every public page → snapshot.
   - Visits every auth-gated page (the app reads tokens on mount and
     renders the dashboard) → snapshot.
4. Quits the browser. Snapshots upload to the SmartUI project via the
   `smartui exec --` wrapper.

## Excluding dynamic content from diffs

Currently `.smartui.json` excludes any element with
`[data-smartui-ignore="true"]`. To stop a noisy element (timestamp,
generated insight text, etc.) from triggering false-positive diffs:

```tsx
<span data-smartui-ignore="true">Just now</span>
```

The element will be visually masked in the diff but still rendered in
the screenshot.

## CI integration (future)

Planned, not wired yet — start manual to stabilise baselines, then add:

- `.github/workflows/smartui.yml` — `workflow_dispatch` first, then
  post-deploy to refresh baselines, then PR-blocking once flake rate is
  acceptable.
