---
test: ../home_smoke_test.md
status: passed
started: 2026-10-24T12:07:49.707Z
duration_s: 132
session_id: 69150ebb-f981-428d-bc77-f9e7dfab1654
---

# Home smoke — Result

## Sign in ✓ passed (via @import ./helpers/login.md — 2 inlined steps, 34.57s → ../helpers/output-login/Result.md)
md5: 97c1de6e7a647bc013c37ec72cbe4ce8

## Summary strip ✓ passed (5.09s)
md5: f992b44138de05b0853cbae4886c5c64
Verify the Home screen shows "Balance", "Income" and "Spent" amounts with a rupee sign.

## Recent activity ✓ passed (43.6s)
md5: 348665dd0759632e22ea35fd3a6c1223
Verify a "Recent activity" section lists at least one transaction with an amount.
Keep scrolling down until a "Monthly budget" heading is visible (several scrolls on small screens).
Verify the "Monthly budget" section shows a progress bar.

## Tab bar ✓ passed (16.4s)
md5: 468df147667bcff2a894949d711de8e6
Verify the bottom tab bar shows Home, Assistant, a round microphone button, Activity and Analytics.
