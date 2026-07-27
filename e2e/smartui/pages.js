// The Fivo screens we snapshot. Each entry produces 2 SmartUI
// snapshots (one per theme), so total snapshot count = pages × themes.
//
// `name` becomes the SmartUI snapshot identifier suffix; theme is
// prefixed at capture time ("dark__landing", "light__landing", ...).
//
// `requiresAuth=true` pages are visited AFTER the auth helper injects
// the test user's JWT into localStorage. Public pages are visited as
// a fresh anonymous session each run.

const PUBLIC_PAGES = [
  { path: "/", name: "landing" },
  { path: "/privacy", name: "privacy" },
  { path: "/login", name: "login" },
  { path: "/signup", name: "signup" },
];

const AUTH_PAGES = [
  { path: "/app", name: "app-home" },
  { path: "/app/transactions", name: "app-transactions" },
  { path: "/app/recurring", name: "app-recurring" },
  { path: "/app/analytics", name: "app-analytics" },
  { path: "/app/assistant", name: "app-assistant" },
  { path: "/app/profile", name: "app-profile" },
  { path: "/app/settings", name: "app-settings" },
];

module.exports = { PUBLIC_PAGES, AUTH_PAGES };
