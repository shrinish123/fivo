---
mode: testing
max_steps: 30
timeout: 360
---

# Assistant answers a question

## Sign in
@import ./helpers/login.md

## Ask
Tap the "Assistant" tab.
Type "How much did I spend this month?" into the message field and send it.
Wait for the assistant's reply to finish.
Verify the reply mentions an amount of money.
