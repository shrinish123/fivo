---
mode: testing
max_steps: 30
timeout: 300
variables: {}
---

# Handle backend API key failure gracefully in the UI

## Step 1
Handle backend API key failure gracefully in the UI

Validates that the agent UI remains functional and displays a user-friendly message when the backend fails to process a request due to a missing API key.

Steps:
1. Navigate to the login page and log in with valid credentials.
2. Navigate to the agent page at /app/agent.
3. Click the suggestion chip with the text **What did I spend at Starbucks this month?**.
4. Wait for the agent's response.
5. Verify the state of the chat composer.
