// Auth helper. POSTs to /api/v1/auth/login with the test user's
// credentials, returns the tokens, and provides an inject() helper
// that drops them into the browser's localStorage so the next
// driver.get() lands on /app already signed in.
//
// We deliberately skip the UI login form — it adds 3-5 seconds per run,
// is flaky against animations, and the resulting screenshot of /login
// already covers the form layout.

const { TEST_USER, API_URL, STORAGE } = require("./constants");

async function loginViaApi() {
  const res = await fetch(`${API_URL}/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      email: TEST_USER.email,
      password: TEST_USER.password,
    }),
  });
  if (!res.ok) {
    const body = await res.text();
    throw new Error(
      `Test user login failed (${res.status}). Did you run the one-time ` +
        `setup? See README. Body: ${body.slice(0, 300)}`,
    );
  }
  const json = await res.json();
  return { access: json.access_token, refresh: json.refresh_token };
}

/**
 * Inject tokens + theme into the browser's localStorage. Must run
 * after a driver.get(BASE_URL/...) so the origin is set — localStorage
 * is per-origin and is unwritable before the first navigation.
 */
async function injectAuthAndTheme(driver, tokens, theme) {
  await driver.executeScript(
    `localStorage.setItem(${JSON.stringify(STORAGE.accessKey)}, arguments[0]);
     localStorage.setItem(${JSON.stringify(STORAGE.refreshKey)}, arguments[1]);
     localStorage.setItem(${JSON.stringify(STORAGE.themeKey)}, arguments[2]);`,
    tokens.access,
    tokens.refresh,
    theme,
  );
}

module.exports = { loginViaApi, injectAuthAndTheme };
