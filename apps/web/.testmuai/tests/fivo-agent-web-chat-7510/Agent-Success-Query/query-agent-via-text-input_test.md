---
mode: testing
max_steps: 30
timeout: 360
variables: {}
---

# Query Agent via text input and verify successful response

## Step 1 — Log in
Open http://localhost:3000/login.
Type "user@example.com" into the Email field.
Type "TestPass123" into the Password field.
Click the "Sign in" button.

## Step 2 — Open the Agent Hub
Open http://localhost:3000/app/agent in the same tab.
Wait up to 30 seconds until the heading "Fivo Agent" becomes visible on the page.

## Step 3 — Send a text query and verify response
In the textarea at the bottom of the page, type "Show my last 5 transactions".
Click the round send button with the upward arrow icon.
Wait up to 90 seconds until a reply text appears below the user's message.
Verify a card containing the text "Worked through" is visible (the ThinkingTrace).
