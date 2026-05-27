---
test: ../dashboard_smoke_test.md
status: passed
started: 2026-05-20T13:36:26.787Z
duration_s: 841
session_id: e71768d9-2c11-44cc-8ce1-04f64657b914
---

# Dashboard smoke (authenticated) — Result

## Sign in ✓ passed (via @import ./helpers/login.md — 3 inlined steps, 228.3s)

## Sidenav renders ✓ passed (115.1s)
md5: 3ad57237456b73ce4cb7db6c358462c6
Verify the left sidebar shows the "Fivo" logo text and the "Voice Finance" tagline.
Verify the sidebar contains nav items labeled "Home", "Assistant", "Transactions", and "Analytics".
Verify the "Ask Fivo" button with a microphone icon is visible at the bottom of the sidebar.

## Top nav renders for the logged-in user ✓ passed (161.1s)
md5: 041925c094d22e5c94267ef312cf130e
Verify the top nav contains a search input with placeholder text mentioning "transactions", "categories", or "voice notes".
Verify notification and settings icons are visible in the top right.
Verify the profile area shows the name "{{full_name}}".
Verify a logout icon button is visible in the top-right action row.

## Voice hero bar renders ✓ passed (95.4s)
md5: 1a5397b3b16b75916e4e11229a22c6c8
Verify the main content area shows an input bar with placeholder text "Tap to speak or type your command...".
Verify a "Cmd + K" badge is visible near the voice input bar.

## Wired data shows fresh-account state ✓ passed (132.7s)
md5: 0c045a9e2d1720ccdfcc1ae05b645346
Verify a heading labeled "Total Balance" is visible.
Verify the amount under "Total Balance" is "$0.00" (zero USD for a freshly seeded account with no accounts created).
Verify a section labeled "Recent Activity" is visible.
Verify the recent activity section shows an empty-state message containing "No transactions yet".
