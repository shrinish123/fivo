---
test: ../log_expense_text_test.md
status: passed
started: 2026-10-24T02:02:33.595Z
duration_s: 502
session_id: 3764c608-133c-4154-9032-ffdd294f7dc9
---

# Log an expense by typing it — Result

## Sign in ✓ passed (via @import ./helpers/login.md — 2 inlined steps, 31.95s → ../helpers/output-login/Result.md)
md5: 97c1de6e7a647bc013c37ec72cbe4ce8

## Open the command sheet ✓ passed (56.43s)
md5: d3051c0e92dada587d9675027461a7db
Tap the round microphone button in the middle of the tab bar.
If a microphone permission prompt appears, allow it.
Tap the "Text" tab in the sheet that opens.

## Type the expense ✓ passed (50.6s)
md5: 0e7d9bf92937ddad60b7b18d1c97ed18
Type "45 on samosa" into the command field and send it.
Verify a review shows a merchant like "samosa" and an amount of 45.
Tap the button that saves or confirms the expense.

## It shows up in Activity ✓ passed (65.5s)
md5: 619c8d887211291adbe2bc30f49896f8
Close the sheet if it is still open.
Tap the "Activity" tab and verify a transaction for samosa with amount 45 is listed under today.
