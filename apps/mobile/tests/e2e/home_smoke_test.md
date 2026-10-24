---
mode: testing
max_steps: 30
timeout: 300
---

# Home smoke

## Sign in
@import ./helpers/login.md

## Summary strip
Verify the Home screen shows "Balance", "Income" and "Spent" amounts with a rupee sign.

## Recent activity
Verify a "Recent activity" section lists at least one transaction with an amount.
Keep scrolling down until a "Monthly budget" heading is visible (several scrolls on small screens).
Verify the "Monthly budget" section shows a progress bar.

## Tab bar
Verify the bottom tab bar shows Home, Assistant, a round microphone button, Activity and Analytics.
