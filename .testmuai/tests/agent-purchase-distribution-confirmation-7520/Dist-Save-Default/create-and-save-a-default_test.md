---
mode: testing
max_steps: 30
timeout: 360
variables: {}
---

# Distribute Apple Store purchase via agent

## Step 1 — Log in
Open http://localhost:3000/login.
Type "user@example.com" into the Email field.
Type "TestPass123" into the Password field.
Click the "Sign in" button.

## Step 2 — Ask the agent to distribute the Apple Store purchase
Open http://localhost:3000/app/agent in the same tab.
Wait up to 30 seconds until the heading "Fivo Agent" becomes visible.
In the textarea at the bottom, type "Spread my Apple Store purchase over 6 months".
Click the round send button with the upward arrow icon.
Wait up to 150 seconds until an inline card titled "Distribute Apple Store" appears.
Verify a "Months" tile shows the value "6".

## Step 3 — Save and verify allocations
Click the "Save" button inside the Distribute Apple Store card.
Wait up to 30 seconds until a confirmation banner appears containing the text "Distributed".
Open http://localhost:3000/app/transactions in the same tab.
Verify a row for the merchant "Apple Store" is visible.
