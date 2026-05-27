---
mode: testing
max_steps: 25
timeout: 180
---

# Assistant page renders (authenticated)

Lightweight check that the Assistant route loads after auth. Backend has no chat router yet, so this is shape-only.

## Sign in
@import ./helpers/login.md

## Open the Assistant page
Click the "Assistant" link in the left sidebar.
Verify the URL ends with "/assistant".

## Verify chrome still renders
Verify the sidebar with the "Fivo" logo is visible on the left.
Verify the top nav with the search input is visible at the top.

## Verify the Assistant content area
Verify the "Assistant" link in the sidebar is styled as the active item.
Verify the breadcrumb text "AI Assistant" is visible at the top of the main content area.
Verify at least one input, textarea, or button is visible in the main content area.
