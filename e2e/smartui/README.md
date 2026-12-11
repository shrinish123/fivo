# Fivo visual regression suite (SmartUI)

Captures the important screen states of the Fivo web app in all 16 theme and
mode combinations (8 themes x light and dark) and sends them to SmartUI, which
compares each one with its baseline.

- 44 states, 676 snapshots: every screen filled, the states a theme change is
  most likely to break (empty, error, pop-ups, forms, the Today card's call
  states), and five screens at phone size. The list is `states.mjs`.
- A snapshot is called `<look>-<mode>__<state>`, for example
  `noir-dark__transactions-edit`. The landing page ignores themes, so it has
  two: `light__landing` and `dark__landing`.
- The suite needs only the web app running. The API is not used: every
  request the app makes is answered from `fixtures/`.

## Run

```bash
cd e2e/smartui
npm install
npx playwright install chromium      # once

pnpm dev:web                         # from the repo root, in another terminal

# Send a build to SmartUI. The credentials come from your shell, never a file.
export LT_USERNAME=...  LT_ACCESS_KEY=...
PROJECT_NAME=fivo-web npx smartui --config .smartui.json exec --fetch-results out/results.json -- node capture.mjs
```

The first build of a project becomes its baseline. Every later build is
compared with it; `out/results.json` lists each snapshot's status and mismatch,
and the build's page in SmartUI shows the differences. Approve a build there
to make it the new baseline, or run it with `--markBaseline` (before `exec`)
to make it the baseline as it is uploaded.

A full build takes about 50 minutes: 3 to capture, the rest for the CLI to
upload the 676 pages one at a time. Don't stop it part-way; a build that is
cut off keeps only what had been uploaded. `out/results.json` is written
before SmartUI has finished rendering, so it can list fewer than 676; the
build's page has the final count. (`capture.mjs` makes the `out/` folder;
the CLI won't.)

A snapshot the CLI refuses, or a state that is never reached, fails the run:
it is listed as `FAILED <name>` and the command exits with an error, so a
build can't quietly come up short.

To use a SmartUI environment other than production, set `SMARTUI_UPLOAD_URL`
to its API host and `SMARTUI_CLIENT_API_URL` to that host plus `/visualui/1.0`.

Without SmartUI:

```bash
npm run check                               # open every state, send nothing; fails if a state isn't reached
npm run states                              # print the snapshot names
node capture.mjs --dry --shots out/shots    # local PNGs of what would be captured
node capture.mjs --dry --dom out/a          # the captured HTML; run twice and `diff -r` to prove a run repeats
```

Part of the suite, for a quick look or a rerun of one state:

```bash
LOOKS=noir,tide MODES=dark TIERS=1,2 ONLY='home|login' PARALLEL=4 BASE_URL=http://localhost:3000 \
  node capture.mjs --dry --shots out/shots
```

## How a capture is made the same every time

SmartUI does not receive a picture. It receives the page's HTML and
stylesheets, and renders them in its own Chrome with JavaScript off. So the
suite's job is to put the page in one exact state and hand over HTML that
doesn't move.

- **The clock is frozen** at the instant in `fixtures/meta.json` (7:30 pm
  Asia/Kolkata on the day the fixtures were recorded), in that timezone, in
  the `en-IN` locale. The greeting, "19 hours ago", the Tonight strip's "now"
  mark and every date come out the same on any machine at any hour.
- **The data is recorded.** `fixtures/demo.json` and `fixtures/lender.json`
  hold what the API answered for one demo account and one demo lender.
  `lib/api.mjs` answers the app's requests from them. A request with no
  fixture fails the state instead of reaching a server.
- **States are made by changing those answers**, not by keeping extra
  accounts: `empty` answers what a brand-new account's API answers (no
  spends, zero balances, no budget, goal, calls or streak), `failing` answers
  500, `me({...})` rewrites the account (a real account with a phone number,
  onboarding not finished), `eveningCall(...)` sets tonight's call.
- **Before the HTML is taken** (`lib/page.mjs`): requests have finished, no
  skeleton is on screen, fonts are loaded and the DOM has been quiet for
  300 ms. Then Next's dev overlay and all scripts are removed, focus is
  dropped, and a stylesheet is added that ends every animation and
  transition and hides the caret, because SmartUI's browser has no
  reduced-motion setting. The copyright year in the landing and privacy
  footers is set to the frozen clock's year: the server prints it, out of
  the frozen clock's reach, and it would change every 1 January.
- **Nothing outside the app is loaded.** A request to any other host is
  blocked and fails the state.

Each state is captured whole, top to bottom, at 1440 px wide (390 px for
phone states). States with something fixed to the window (a pop-up, the nav
drawer, the voice pop-up) are captured as the window: 1440x900 or 390x844.

`.smartui.json` turns JavaScript off on both sides and leaves
`useGlobalCache` off on purpose: with it on, the CLI finds the two preloaded
fonts only, and SmartUI renders every icon as its name in letters.

If a snapshot still differs between two runs of the same code, fix the
capture (freeze it, record it, wait for it) rather than adding an ignore
region, and don't change app code to make a test pass.

## Add a state

Add one object to `STATES` in `states.mjs`: a `name`, the `path`, and as
needed `mocks` (what the API should answer), `act` (what to click), `ready`
and `window: true` if it has a pop-up.

`ready` is one selector or a list, and it has to prove the state, not the
page: the state's own words ("No calls yet", the headline reading
"Listening..."), never a container that is there before the content or on
the filled page too. Then:

```bash
ONLY='__my-state$' node capture.mjs --dry --shots out/shots   # look at it
node capture.mjs --dry --dom out/a && node capture.mjs --dry --dom out/b && diff -r out/a out/b
```

If the run says `no fixture for GET /something`, the state asks the API for
something that was never recorded: re-record (below), or answer it with a
mock. If it says `the empty mock has no rule for /something`, an `empty`
state asked for an endpoint `empty` doesn't know: add what a new account's
API answers there to `EMPTY` in `lib/api.mjs`. The new snapshot shows up as
new in the next build and joins the baseline when that build is approved.

## Re-record the fixtures

Needed when the API's answers change shape, or a new state needs an answer
that isn't there. It needs the local API as well as the web app
(`docker compose up` in `backend/`, with `LENDER_DEMO_ENABLED=true` for the
lender board). It never runs against production: it refuses an API that
isn't on localhost, and refuses any request the web app sends anywhere else.

Record before 7:30 pm IST. The clock is always frozen at 7:30 pm on the
recording day, and the demo account's data runs up to the moment it is made,
so a later recording would hold entries from the clock's future; the script
stops instead.

```bash
npm run record
```

It signs in to a fresh demo account and a demo lender, waits for the
account's insights to be written, opens every state once with the clock
frozen, and keeps what the API answered. It stops with an error, and leaves
`fixtures/` as it was, if the insights aren't ready after two minutes, if the
API answers an error or something that isn't JSON, or if a state isn't
reached. Only a complete recording is written, once, after email addresses,
phone numbers and anything token-like are replaced (`lib/scrub.mjs`) and
today's spends are spread over the day (the demo account bunches them just
before the time it is created).

A new recording is a new account: amounts, insight text and dates all
change, so the next build differs from the baseline on nearly every
snapshot. Record, run a build, and approve that build as the new baseline in
one go. Read the fixture diff before committing it; the repo is public.

## Files

| | |
|---|---|
| `states.mjs` | the state list, and which snapshots a run takes |
| `capture.mjs` | the run: `smartui exec -- node capture.mjs` |
| `record.mjs` | records `fixtures/` from a local API |
| `lib/api.mjs` | answers the app's API requests from fixtures; the mocks |
| `lib/page.mjs` | the browser context (clock, theme, session) and holding a page still |
| `lib/run.mjs` | opens each state and hands it to SmartUI |
| `lib/snapshot.mjs` | posts a page to the SmartUI CLI, and throws if that fails |
| `lib/scrub.mjs` | what is removed from or changed in a recording |
| `fixtures/` | the recorded answers and the frozen instant |
| `.smartui.json` | SmartUI CLI settings |
