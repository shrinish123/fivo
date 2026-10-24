# Fivo mobile — E2E flows (kane-cli)

Natural-language flows run by [kane-cli](https://www.testmuai.com/kane-cli/)
on TestMu cloud devices. Device and app are passed on the command line so the
same files run on Android and iOS.

1. Run the backend locally and `bolna/dev_tunnel.sh` (backend/), note the URL.
2. Build the app against it, e.g. Android:
   `EXPO_PUBLIC_API_URL=https://<tunnel>/api/v1 ./gradlew assembleRelease`
   (apps/mobile/android, after `expo prebuild -p android`).
3. Run (from this folder):

```bash
kane-cli testmd run home_smoke_test.md --env stage --target android \
  --app ../../android/app/build/outputs/apk/release/app-release.apk \
  --device-name "Pixel 9" --variables-file .testmuai/variables/test-user.json --agent
```

The first run uploads the build and prints its `APP…` id; reuse it with
`--app APP…` until you rebuild. A quick-tunnel URL is baked into the build,
so keep the tunnel running for the whole session (a new tunnel = rebuild).

| File | Checks |
|---|---|
| `home_smoke_test.md` | sign in, summary strip, recent activity, budget, tab bar |
| `activity_test.md` | search, transaction detail (no delete) |
| `calls_test.md` | Calls list, call transcript, daily-call settings |
| `log_expense_text_test.md` | type "45 on samosa", save, see it in Activity |
| `assistant_test.md` | assistant answers a spending question |
| `settings_theme_test.md` | light / system theme |

`.testmuai/variables/test-user.json` holds the seeded **local** test user
only — never a real account.

## Recordings are per platform

After the first run kane-cli replays each step from `output-<stem>/`
(and `helpers/output-login/`). Those recordings are bound to the platform
that made them: replaying an Android one on iOS fails with
`recording_invalid: platform mismatch`. This folder's recordings are
Android's. For iOS, run from a copy without any `output-*` directories (and
with `target: simulator` + `app:` added to each test's frontmatter, which
`testrun --remote` needs), so iOS authors its own.
