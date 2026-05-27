---
mode: testing
max_steps: 30
timeout: 240
---

# Dashboard smoke (authenticated)

Logs in as the kane-e2e test user, then verifies the dashboard chrome and the wired empty-state copy for a fresh account.

## Sign in
@import ./helpers/login.md

## Sidenav renders
Verify the left sidebar shows the "Fivo" logo text and the "Voice Finance" tagline.
Verify the sidebar contains nav items labeled "Home", "Assistant", "Transactions", and "Analytics".
Verify the "Ask Fivo" button with a microphone icon is visible at the bottom of the sidebar.

## Top nav renders for the logged-in user
Verify the top nav contains a search input with placeholder text mentioning "transactions", "categories", or "voice notes".
Verify notification and settings icons are visible in the top right.
Verify the profile area shows the name "{{full_name}}".
Verify a logout icon button is visible in the top-right action row.

## Voice hero bar renders
Verify the main content area shows an input bar with placeholder text "Tap to speak or type your command...".
Verify a "Cmd + K" badge is visible near the voice input bar.

## Wired data shows fresh-account state
Verify a heading labeled "Total Balance" is visible.
Verify the amount under "Total Balance" is "$0.00" (zero USD for a freshly seeded account with no accounts created).
Verify a section labeled "Recent Activity" is visible.
Verify the recent activity section shows an empty-state message containing "No transactions yet".
