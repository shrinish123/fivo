---
mode: testing
max_steps: 30
timeout: 300
variables: {}
---

# Prevent message submission when input is empty

## Step 1
Prevent message submission when input is empty

Verifies that the send button is disabled when the composer is empty to prevent sending blank messages.

Steps:
1. Navigate to /app/agent and log in.
2. Observe the composer's send button.
3. Attempt to click the disabled send button.
4. Type 'Hello' into the composer textarea.
5. Delete the text 'Hello' from the composer.
