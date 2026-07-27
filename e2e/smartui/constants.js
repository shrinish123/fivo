// SmartUI visual regression — single-source-of-truth constants.
//
// Per the team's call: keep the test user creds and the LambdaTest
// PROJECT_TOKEN hardcoded for the POC. Once the SmartUI flow stabilises
// we'll graduate to a production project and lift creds into CI secrets.
//
// LT_USERNAME and LT_ACCESS_KEY remain env vars because they're shared
// lab access (same key used across many projects on the LT account);
// hardcoding them in a public repo would leak them more broadly than
// just this suite.

// --- The Fivo test user ---------------------------------------------------
//
// One long-lived user with seeded data so dashboards have realistic
// content to diff. Re-running the suite logs in via /auth/login each
// time — no re-signup, no per-run state churn.
//
// First-time setup (manual, once per environment):
//   1. POST /auth/signup with this email + password to create the user
//   2. Log in once and create ~30 representative transactions across
//      a handful of categories + 1 recurring rule + 1 budget. This
//      seeds the dashboard so screenshots aren't empty-state.
//   3. After that, this suite just logs in and snapshots.
const TEST_USER = {
  // .test / .local are reserved TLDs that Pydantic's email validator
  // rejects, so we use a real-looking domain. The address never
  // receives mail — it's just an identifier for our baseline user.
  email: "smartui-baseline@fivobaseline.app",
  password: "SmartUI2026Baseline!",
  firstName: "SmartUI",
  lastName: "Baseline",
};

// --- LambdaTest SmartUI -------------------------------------------------
const SMARTUI = {
  // POC project. Replace once we move past prototyping.
  projectToken: "1639932#01KTBC94KKP6GY6YA1HDCG2TRK#fivo-smartuiPOC",
  // Env-only — never check these in.
  ltUsername: process.env.LT_USERNAME || "",
  ltAccessKey: process.env.LT_ACCESS_KEY || "",
};

// --- Target environment -------------------------------------------------
//
// Defaults to local Next dev. Override with SMARTUI_BASE_URL for prod runs:
//   SMARTUI_BASE_URL=https://fivoai.netlify.app npm run capture
const BASE_URL =
  process.env.SMARTUI_BASE_URL?.replace(/\/$/, "") || "http://localhost:3000";

const API_URL = `${BASE_URL.replace(/^https?:\/\//, (m) =>
  m === "https://" ? "https://" : "http://",
)}/api/v1`;

// For local dev, the API is on a different port. Override explicitly:
//   SMARTUI_API_URL=http://localhost:8000/api/v1
const RESOLVED_API_URL = process.env.SMARTUI_API_URL || API_URL;

// --- Themes -------------------------------------------------------------
//
// Both dark + light run in the same script. Theme is encoded in the
// snapshot name (e.g. `dark__app-home`, `light__app-home`) so SmartUI
// pairs them as separate baselines and we get independent diffs per
// theme on every run.
const THEMES = ["dark", "light"];

// --- localStorage keys (must match the web app) ------------------------
const STORAGE = {
  accessKey: "fivo:access_token",
  refreshKey: "fivo:refresh_token",
  themeKey: "fivo:theme",
};

// --- Capture knobs -----------------------------------------------------
const CAPTURE = {
  viewport: { width: 1920, height: 1080 },
  // Wait after navigation before taking the snapshot — covers chart
  // animations, font-swap, the post-mount data-fetch on each page, and
  // the 2500ms scroll-reveal fallback in <LandingFx /> (plus the 600ms
  // reveal transition itself). Bumped from 1500ms when reveals shipped.
  settleMs: 3500,
};

module.exports = {
  TEST_USER,
  SMARTUI,
  BASE_URL,
  API_URL: RESOLVED_API_URL,
  THEMES,
  STORAGE,
  CAPTURE,
};
