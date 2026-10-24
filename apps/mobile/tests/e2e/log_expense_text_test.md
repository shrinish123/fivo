---
mode: testing
max_steps: 40
timeout: 420
---

# Log an expense by typing it

## Sign in
@import ./helpers/login.md

## Open the command sheet
Tap the round microphone button in the middle of the tab bar.
If a microphone permission prompt appears, allow it.
Tap the "Text" tab in the sheet that opens.

## Type the expense
Type "45 on samosa" into the command field and send it.
Verify a review shows a merchant like "samosa" and an amount of 45.
Tap the button that saves or confirms the expense.

## It shows up in Activity
Close the sheet if it is still open.
Tap the "Activity" tab and verify a transaction for samosa with amount 45 is listed under today.
