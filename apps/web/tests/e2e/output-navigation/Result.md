---
test: ../navigation_test.md
status: passed
started: 2026-05-20T15:39:31.002Z
duration_s: 922
session_id: 1166bc16-a3f3-434e-88b9-5a0f1d03bf1f
---

# Sidenav navigation (authenticated) — Result

## Sign in ✓ passed (via @import ./helpers/login.md — 3 inlined steps, 259.2s)

## Navigate to Transactions ✓ passed (142.1s)
md5: 8f61d55aa1b1317faa7656ef926dbf7a
Click the "Transactions" link in the left sidebar.
Verify the URL changes to a path ending in "/transactions".
Verify the "Transactions" link in the sidebar is now styled as the active item.
Verify a large "History" heading is visible at the top of the main content area.

## Navigate to Analytics ✓ passed (133.2s)
md5: 3946a5b8d609068f4bf7ce7f3096c068
Click the "Analytics" link in the left sidebar.
Verify the URL changes to a path ending in "/analytics".
Verify the "Analytics" link in the sidebar is now styled as the active item.
Verify a large "Financial Analytics" heading is visible at the top of the main content area.

## Navigate to Assistant ✓ passed (154.9s)
md5: c63b958583fefe9deebda4b4d8f1e683
Click the "Assistant" link in the left sidebar.
Verify the URL changes to a path ending in "/assistant".
Verify the "Assistant" link in the sidebar is now styled as the active item.
Verify the breadcrumb text "AI Assistant" is visible at the top of the main content area.

## Navigate back Home ✓ passed (112s)
md5: 3607efff7a163af618b3c7060de2bc9e
Click the "Home" link in the left sidebar.
Verify the URL is back at the root path "/".
Verify the voice hero bar with placeholder "Tap to speak or type your command..." is visible again.
