// Every screen state the suite captures. This file is the list; nothing else
// needs to change to add, drop or rename one.
//
// A state is:
//   name     the snapshot is called <look>-<mode>__<name>
//   tier     1 every screen, filled; 2 states a theme change is likely to
//            break; 3 phone
//   path     where to go (trailing slash matters: the app is a static export)
//   session  "demo" (default), "lender" or "none" (signed out)
//   phone    true: 390x844 instead of 1440x900
//   mocks    how the fixture's answers are changed for this state (lib/api.mjs)
//   act      what to click once the page has loaded
//   ready    a selector (or several) visible only when the state has been
//            reached: its own words, not a container the page always has.
//            The run fails if one never shows
//   liveErrors  while recording only: API answers this state expects to be
//            an error, as { "/path": [403] }. Any other error fails the
//            recording
//   window   true: capture the window (the state has a pop-up fixed to it).
//            Otherwise the whole page is captured, top to bottom.
//   modeOnly true: the page ignores themes, so it is captured once per mode
//            and called <mode>__<name>
import { REAL_ACCOUNT, empty, eveningCall, failing, loginRefused, me } from "./lib/api.mjs";

export const LOOKS = ["ember", "fresh", "noir", "graphite", "aside", "tide", "clear", "classic"];
export const MODES = ["light", "dark"];

const rowMenu = async (page) => {
  // Shown only while its row is hovered.
  const button = page.locator("button[aria-label='Transaction actions']").first();
  await button.scrollIntoViewIfNeeded();
  await button.click({ force: true });
};

// An evening call that already happened needs a call time before the frozen
// time, or the Today card would still be waiting for it.
const CALLED = { ...REAL_ACCOUNT, daily_call_time: "19:00:00" };

export const STATES = [
  // --- tier 1: every screen in its normal, filled state ---------------------
  { tier: 1, name: "landing", path: "/", session: "none", modeOnly: true, ready: "[data-testid=try-demo]" },
  { tier: 1, name: "login", path: "/login/", session: "none", ready: "input[type=email]" },
  { tier: 1, name: "signup", path: "/signup/", session: "none", ready: "input[type=email]" },
  { tier: 1, name: "privacy", path: "/privacy/", session: "none", ready: "h1" },
  { tier: 1, name: "talk", path: "/talk/", ready: "[data-testid=web-call-button]" },
  { tier: 1, name: "home", path: "/app/", ready: "[data-testid=today-card]" },
  { tier: 1, name: "agent", path: "/app/agent/" },
  { tier: 1, name: "analytics", path: "/app/analytics/", ready: "[data-testid=budget-row]" },
  { tier: 1, name: "calls", path: "/app/calls/", ready: "[data-testid=call-row]" },
  { tier: 1, name: "loans", path: "/app/loans/", ready: "[data-testid=loan-row]" },
  { tier: 1, name: "profile", path: "/app/profile/", ready: "[data-testid=profile-email]" },
  { tier: 1, name: "recurring", path: "/app/recurring/", ready: "[data-testid=recurring-row]" },
  { tier: 1, name: "settings", path: "/app/settings/", ready: "[data-testid=settings-appearance]" },
  { tier: 1, name: "transactions", path: "/app/transactions/", ready: "button[aria-label='Transaction actions']" },
  { tier: 1, name: "lender-board", path: "/lender/", session: "lender", ready: "[data-testid=lender-row]" },
  {
    tier: 1,
    name: "lender-borrower",
    path: "/lender/",
    session: "lender",
    act: async (page) => {
      await page.locator("a[href*='/lender/borrower']").first().click();
      await page.waitForURL(/\/lender\/borrower\//);
    },
    ready: "[data-testid=lender-borrower]",
  },

  // --- tier 2: the states a theme change is most likely to break --------------
  { tier: 2, name: "home-empty", path: "/app/", mocks: [empty], ready: ["text=No transactions yet", "text=No monthly budget yet", "[data-testid=weekly-goal-empty]"] },
  { tier: 2, name: "home-error", path: "/app/", mocks: [failing], ready: "[role=alert]" },
  { tier: 2, name: "home-onboarding-1", path: "/app/", mocks: [me({ onboarded_at: null })], ready: "[data-testid=onboarding-step-1]", window: true },
  // The call marker itself has no size; its label does.
  { tier: 2, name: "home-call-due", path: "/app/", mocks: [me(REAL_ACCOUNT), eveningCall(null)], ready: "[data-testid=tonight-call][data-call=due] span" },
  { tier: 2, name: "home-call-settled", path: "/app/", mocks: [me(CALLED), eveningCall("completed")], ready: "[data-testid=tonight-call][data-call=settled] span" },
  { tier: 2, name: "home-call-missed", path: "/app/", mocks: [me(CALLED), eveningCall("no-answer")], ready: "[data-testid=tonight-call][data-call=missed] span" },
  { tier: 2, name: "home-call-none", path: "/app/", mocks: [me({ ...REAL_ACCOUNT, daily_call_enabled: false }), eveningCall(null)], ready: "text=No call today" },
  { tier: 2, name: "transactions-empty", path: "/app/transactions/", mocks: [empty], ready: "text=No transactions yet" },
  { tier: 2, name: "transactions-filters", path: "/app/transactions/", act: (page) => page.getByTestId("tx-advanced-toggle").click(), ready: "[data-testid=tx-advanced-panel]" },
  {
    tier: 2,
    name: "transactions-edit",
    path: "/app/transactions/",
    act: async (page) => {
      await rowMenu(page);
      await page.locator("[data-testid^='tx-menu-edit-']").first().click();
    },
    ready: "[data-testid=tx-edit-modal]",
    window: true,
  },
  {
    tier: 2,
    name: "transactions-delete",
    path: "/app/transactions/",
    act: async (page) => {
      await rowMenu(page);
      await page.locator("[data-testid^='tx-menu-delete-']").first().click();
    },
    ready: "[data-testid=tx-delete-modal]",
    window: true,
  },
  { tier: 2, name: "analytics-empty", path: "/app/analytics/", mocks: [empty], ready: ["text=Once you log a few transactions", "text=No active budgets for this month yet"] },
  {
    tier: 2,
    name: "analytics-budget-open",
    path: "/app/analytics/",
    act: async (page) => {
      const row = page.getByTestId("budget-row").first();
      await row.scrollIntoViewIfNeeded();
      await row.locator("button").first().click();
    },
    ready: "[data-testid=budget-contribution]",
  },
  { tier: 2, name: "calls-empty", path: "/app/calls/", mocks: [empty], ready: "text=No calls yet" },
  { tier: 2, name: "loans-empty", path: "/app/loans/", mocks: [empty], ready: "text=No loans or cards yet" },
  { tier: 2, name: "recurring-empty", path: "/app/recurring/", mocks: [empty], ready: "text=No recurring rules yet" },
  { tier: 2, name: "loans-form", path: "/app/loans/", act: (page) => page.getByTestId("loan-add").click(), ready: "[data-testid=loan-form]" },
  { tier: 2, name: "recurring-form", path: "/app/recurring/", act: (page) => page.getByTestId("recurring-add").click(), ready: "[data-testid=recurring-form]" },
  { tier: 2, name: "settings-real-account", path: "/app/settings/", mocks: [me(REAL_ACCOUNT)], ready: "text=/call me now/i" },
  {
    tier: 2,
    name: "voice-listening",
    path: "/app/",
    act: (page) => page.locator("aside").getByRole("button", { name: /ask fivo/i }).click(),
    // The pop-up opens on "Ready / Starting..." and only then starts listening.
    ready: "[data-testid=voice-headline]:text-is('Listening...')",
    window: true,
  },
  {
    tier: 2,
    name: "notifications-open",
    path: "/app/",
    act: (page) => page.getByTestId("topnav-notifications").click(),
    ready: "[data-testid=notifications-popover]:has-text('all caught up')",
    window: true,
  },
  {
    tier: 2,
    name: "login-error",
    path: "/login/",
    session: "none",
    mocks: [loginRefused],
    act: async (page) => {
      // Made-up values; the request is answered here and never reaches an API.
      await page.locator("input[type=email]").fill("nobody@example.com");
      await page.locator("input[type=password]").fill("not-a-real-password");
      await page.getByRole("button", { name: /^sign in$/i }).click();
    },
    ready: "text=/invalid|incorrect|wrong|failed/i",
  },

  // --- tier 3: phone --------------------------------------------------------
  { tier: 3, name: "phone-home", path: "/app/", phone: true, ready: "[data-testid=today-card]" },
  { tier: 3, name: "phone-nav-drawer", path: "/app/", phone: true, act: (page) => page.getByTestId("topnav-menu").click(), ready: "button[aria-label='Close menu']", window: true },
  { tier: 3, name: "phone-transactions", path: "/app/transactions/", phone: true, ready: "button[aria-label='Transaction actions']" },
  { tier: 3, name: "phone-settings", path: "/app/settings/", phone: true, ready: "[data-testid=settings-appearance]" },
  { tier: 3, name: "phone-lender-board", path: "/lender/", session: "lender", phone: true, ready: "[data-testid=lender-row]" },
  { tier: 3, name: "landing-phone-menu", path: "/", session: "none", phone: true, modeOnly: true, act: (page) => page.getByRole("button", { name: "Open menu" }).click(), ready: "button[aria-label='Close menu']", window: true },
];

/** The snapshots a run takes: one per state per theme and mode (or per mode). */
export function plan({ looks = LOOKS, modes = MODES, tiers = [1, 2, 3], only = null } = {}) {
  const jobs = [];
  for (const state of STATES) {
    if (!tiers.includes(state.tier)) continue;
    for (const mode of modes) {
      // A page that ignores themes is captured in the default one.
      for (const look of state.modeOnly ? [LOOKS[0]] : looks) {
        const name = state.modeOnly ? `${mode}__${state.name}` : `${look}-${mode}__${state.name}`;
        if (only && !only.test(name)) continue;
        jobs.push({ name, look, mode, state });
      }
    }
  }
  return jobs;
}
