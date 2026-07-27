---
mode: testing
max_steps: 30
timeout: 360
variables: {}
---

# Create and save a recurring proposal via agent chat

## Step 1 — Log in
Open http://localhost:3000/login.
Type "user@example.com" into the Email field.
Type "TestPass123" into the Password field.
Click the "Sign in" button.

## Step 2 — Open the Agent and request a recurring rule
Open http://localhost:3000/app/agent in the same tab.
Wait up to 30 seconds until the heading "Fivo Agent" becomes visible.
In the textarea at the bottom, type "Set rent of 28000 as recurring monthly starting today".
Click the round send button with the upward arrow icon.
Wait up to 120 seconds until an inline card titled "Recurring rule" appears.
Verify a "Save" button is visible inside the card.

## Step 3 — Save and verify the rule landed
Click the "Save" button inside the Recurring rule card.
Wait up to 30 seconds until a confirmation banner appears containing the text "Recurring rule saved".
Open http://localhost:3000/app/recurring in the same tab.
Verify a row with the merchant name "Rent" and amount "28000" is visible.
