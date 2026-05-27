---
test: ../logout_test.md
status: passed
started: 2026-05-20T16:13:30.905Z
duration_s: 735
session_id: 365f0e69-6791-46bb-bf4f-ec30afcc63a2
---

# Logout flow — Result

## Sign in ✓ passed (via @import ./helpers/login.md — 3 inlined steps, 265s)

## Click the logout icon ✓ passed (93.4s)
md5: 449602676887ce435272a07965c8e7e5
Click the logout icon button in the top-right of the top navigation bar (the icon next to the user profile area).
Wait for the browser URL to change to a path ending in "/login".

## Verify back on login page ✓ passed (135.7s)
md5: f3818c72b956b0c4f609d88a8e39deb5
Verify the heading "Welcome back" is visible on the page.
Verify input fields labeled "Email" and "Password" are visible.

## Confirm session was cleared ✓ passed (144.5s)
md5: 429a5d195d2337d191b469803ea94879
Open http://localhost:3000/ directly in a new navigation.
Verify the browser is redirected to a URL ending in "/login" (the dashboard is not accessible).
