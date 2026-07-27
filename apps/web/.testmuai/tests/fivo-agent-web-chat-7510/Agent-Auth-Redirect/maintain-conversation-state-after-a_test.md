---
mode: testing
max_steps: 30
timeout: 300
variables: {}
---

# Maintain conversation state after a page refresh mid-stream

## Step 1
Maintain conversation state after a page refresh mid-stream

Ensures that if a user refreshes the page during an active conversation with the agent, the existing chat history is preserved and displayed correctly upon reload.

Steps:
1. Navigate to the login page and log in with valid credentials.
2. Navigate to the agent page at /app/agent.
3. Enter "Show my last 5 transactions" in the chat input and click the **Send** button.
4. While the agent's response is streaming, refresh the browser page.
5. Verify the chat history after the page has fully loaded.
