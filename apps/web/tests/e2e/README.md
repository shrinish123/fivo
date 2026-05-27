# Fivo Web — E2E flows (kane-cli)

Browser-driven smoke tests for `apps/web`, run via [kane-cli](https://www.testmuai.com/kane-cli/). Every authenticated flow imports `helpers/login.md` and pulls credentials from `.testmuai/variables/test-user.json`.

## One-time setup

1. **Use Node 20** — kane-cli requires Node ≥18.17; Fivo requires ≥20:
   ```bash
   nvm use 20.20.2
   ```

2. **Install kane-cli globally:**
   ```bash
   npm i -g @testmuai/kane-cli
   ```

3. **Log in to TestMu** (credentials from your TestMu dashboard → Settings → Keys):
   ```bash
   kane-cli login --username <user> --access-key <key>
   kane-cli whoami    # verify
   ```

4. **Bring up the Fivo stack** (from repo root):
   ```bash
   pnpm dev:web          # http://localhost:3000
   (cd backend && docker compose up -d)   # http://localhost:8000
   ```

5. **Seed the kane-e2e test user** (one-time; safe to skip if already seeded):
   ```bash
   curl -X POST http://localhost:8000/api/v1/auth/signup \
     -H "Content-Type: application/json" \
     -d '{"email":"kane-e2e@fivo.dev","password":"KaneTest123","first_name":"Kane","last_name":"Tester"}'
   ```
   If you get a 409 / "email already registered", you're already good. The credentials are mirrored in `.testmuai/variables/test-user.json` (password is marked `secret: true` so it's masked in logs).

## Running flows

```bash
cd apps/web/tests/e2e

# Single flow, visible browser (good for authoring + debugging)
kane-cli testmd run dashboard_smoke_test.md --agent

# Headless for CI
kane-cli testmd run dashboard_smoke_test.md --agent --headless --timeout 240

# Run the full suite sequentially
for f in *_test.md; do kane-cli testmd run "$f" --agent --headless --timeout 300; done
```

After the first authored run, kane-cli caches the recording in `output-<stem>/`. Later runs replay from cache — no LLM cost, much faster, deterministic. **Commit the `output-*/` directories**, including `helpers/helper-output-login-*` — that's how teammates and CI replay the same recordings.

## Flows in this suite

| File | What it checks |
|---|---|
| `dashboard_smoke_test.md` | Login → sidenav + top nav + voice hero bar + **wired empty-state copy** (`$0.00` balance, "No transactions yet") |
| `navigation_test.md` | Login → all four sidenav routes load and show the correct active state |
| `voice_modal_test.md` | Login → voice modal opens from sidebar FAB, hero-bar mic, and input focus; ESC closes it. **Positive-phrasing assertions only** (previous version failed step 3 to inverted-assertion bug) |
| `assistant_page_test.md` | Login → `/assistant` renders chrome + has an interactive element. Backend chat router still missing, so this is shape-only |
| `logout_test.md` | Login → click logout icon → asserts back on `/login` and that `/` redirects to `/login` |

## Editing tests

The cache invalidates cascading: editing step N re-authors step N **and every step after it** in the same file. Editing `helpers/login.md` re-authors that step in **every test that imports it** plus everything after the import.

- Re-record just the last step → edit only that step's prose.
- Force-author the whole file once → `--author`.
- Nuke the cache for one test → `rm -rf output-<stem>/`.

## Failure triage

`kane-cli`'s `run_end` output points at a `session_dir` containing `actions.ndjson` (per-step record) and `tui.log` (session events). For failures during a replay run, also check the test's `output-<stem>/Result.md` for the per-step pass/fail summary. Read those before guessing at causes.

## Known gaps

- **No `unauth_redirect_test.md`** yet — Kane's default Chrome profile persists localStorage across runs, so verifying "unauthenticated visit to `/` redirects to `/login`" needs an explicit storage-clear step or a fresh profile. Punt for now; add when needed.
- **Signup flow not tested** — would require a unique email per run; not stable for replay.
