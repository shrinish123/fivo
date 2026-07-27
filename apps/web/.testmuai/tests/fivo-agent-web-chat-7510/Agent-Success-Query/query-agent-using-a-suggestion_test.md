---
mode: testing
max_steps: 30
timeout: 300
variables: {}
---

# Query Agent using a suggestion chip and start a new chat

## Step 1
Query Agent using a suggestion chip and start a new chat

Verifies a user can initiate a query by clicking a suggestion chip and subsequently clear the session using the '+ New chat' button to return to the Hub.

Steps:
1. Navigate to ${APP_URL}/login and log in as the test user.
2. Navigate to the Agent Hub at ${APP_URL}/app/agent.
3. Click the suggestion chip with the text **Show my last 5 transactions**.
4. Wait for the agent's response to complete.
5. Click the **+ New chat** button in the header of the agent view.
6. Verify the view returns to the initial Hub state.
