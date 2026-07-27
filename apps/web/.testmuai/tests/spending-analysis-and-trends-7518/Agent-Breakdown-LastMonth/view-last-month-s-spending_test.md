---
mode: testing
max_steps: 30
timeout: 360
variables: {}
---

# Category breakdown chart card on the agent

## Step 1 — Log in
Open http://localhost:3000/login.
Type "user@example.com" into the Email field.
Type "TestPass123" into the Password field.
Click the "Sign in" button.

## Step 2 — Ask for a category breakdown
Open http://localhost:3000/app/agent in the same tab.
Wait up to 30 seconds until the heading "Fivo Agent" becomes visible.
In the textarea at the bottom, type "Where did my money go this month — show me a category breakdown".
Click the round send button with the upward arrow icon.
Wait up to 120 seconds until an inline card containing the text "Spending by category" appears.

## Step 3 — Verify chart contents
Verify at least one category label is visible inside the "Spending by category" card (for example "Food & Dining" or "Shopping" or "Transport").
Verify at least one row inside the card shows a percentage value (a string ending with "%").
