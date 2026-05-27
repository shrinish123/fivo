---
test: ../assistant_page_test.md
status: passed
started: 2026-05-20T12:57:33.815Z
duration_s: 602
session_id: 77687023-f272-4b9d-8f75-8dae4fe8fd47
---

# Assistant page renders (authenticated) — Result

## Sign in ✓ passed (via @import ./helpers/login.md — 3 inlined steps, 218.5s)

## Open the Assistant page ✓ passed (99.1s)
md5: b9303191932b0cf127d761fcbf6bd550
Click the "Assistant" link in the left sidebar.
Verify the URL ends with "/assistant".

## Verify chrome still renders ✓ passed (70.9s)
md5: 27819aea69373564a72c8ddab6247332
Verify the sidebar with the "Fivo" logo is visible on the left.
Verify the top nav with the search input is visible at the top.

## Verify the Assistant content area ✓ passed (114s)
md5: 7a88e594417ecea2c8c023bebc272802
Verify the "Assistant" link in the sidebar is styled as the active item.
Assert at least one input, textarea, or button is visible in the main content area.
Assert no error message, 404, or "Application error" text is visible.
