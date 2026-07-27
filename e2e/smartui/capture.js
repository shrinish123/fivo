// SmartUI capture entrypoint.
//
// Run with:
//   npm run capture          # against $SMARTUI_BASE_URL (default localhost:3000)
//   npm run capture:local    # localhost:3000
//   npm run capture:prod     # https://fivoai.netlify.app
//
// What it does, per theme (dark + light):
//   1. Open BASE_URL/login (anonymous origin)
//   2. Inject access_token + refresh_token + theme into localStorage
//   3. Snapshot every public page
//   4. Snapshot every auth-gated page
//
// Snapshot names are `${theme}__${page.name}` so SmartUI tracks each
// theme as an independent baseline.

const { Builder } = require("selenium-webdriver");
const { smartuiSnapshot } = require("@lambdatest/selenium-driver");
const chrome = require("selenium-webdriver/chrome");

const { BASE_URL, THEMES, CAPTURE, STORAGE } = require("./constants");
const { PUBLIC_PAGES, AUTH_PAGES } = require("./pages");
const { loginViaApi, injectAuthAndTheme } = require("./auth");

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function makeDriver() {
  const opts = new chrome.Options();
  opts.addArguments("--headless=new");
  opts.addArguments(`--window-size=${CAPTURE.viewport.width},${CAPTURE.viewport.height}`);
  opts.addArguments("--disable-gpu");
  // CI-friendly: avoids /dev/shm exhaustion in Docker.
  opts.addArguments("--disable-dev-shm-usage");
  opts.addArguments("--no-sandbox");
  return new Builder().forBrowser("chrome").setChromeOptions(opts).build();
}

async function snapshot(driver, name) {
  // Settle: covers React Query effect-driven fetches, chart animations,
  // font-swap, and the page-transition fade. 1.5s on local dev; bump
  // if prod runs are flaky against animations.
  await sleep(CAPTURE.settleMs);
  await smartuiSnapshot(driver, name);
  console.log(`✓ ${name}`);
}

async function captureTheme(driver, theme, tokens) {
  console.log(`\n=== theme: ${theme} ===`);

  // --- Public pages: anonymous session ----------------------------------
  //
  // Important: must NOT have tokens in localStorage here. If we do,
  // /login and /signup detect the auth'd user and bounce to /app —
  // which silently turned our login screenshots into dashboard screenshots
  // on the first baseline. Clear everything, set ONLY the theme.
  await driver.get(`${BASE_URL}/`);
  await driver.executeScript("localStorage.clear();");
  await driver.executeScript(
    `localStorage.setItem(arguments[0], arguments[1]);`,
    STORAGE.themeKey,
    theme,
  );
  for (const page of PUBLIC_PAGES) {
    await driver.get(`${BASE_URL}${page.path}`);
    await snapshot(driver, `${theme}__${page.name}`);
  }

  // --- Auth pages: inject tokens, then visit ---------------------------
  //
  // localStorage is per-origin; the previous /signup visit left us on the
  // right origin, so we can write directly.
  await injectAuthAndTheme(driver, tokens, theme);
  for (const page of AUTH_PAGES) {
    await driver.get(`${BASE_URL}${page.path}`);
    await snapshot(driver, `${theme}__${page.name}`);
  }
}

(async function main() {
  console.log(`SmartUI capture — base URL: ${BASE_URL}`);
  console.log(`Logging in via API…`);
  const tokens = await loginViaApi();
  console.log(`Got tokens (access len=${tokens.access.length})`);

  const driver = await makeDriver();
  try {
    for (const theme of THEMES) {
      await captureTheme(driver, theme, tokens);
    }
    const total = (PUBLIC_PAGES.length + AUTH_PAGES.length) * THEMES.length;
    console.log(`\nDone. ${total} snapshots captured.`);
  } finally {
    await driver.quit();
  }
})().catch((err) => {
  console.error("Capture failed:", err);
  process.exit(1);
});
