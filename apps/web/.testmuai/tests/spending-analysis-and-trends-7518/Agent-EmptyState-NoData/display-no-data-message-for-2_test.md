---
mode: testing
max_steps: 30
timeout: 300
variables: {}
---

# Display no data message for spending trend with no transaction history

## Step 1
Display no data message for spending trend with no transaction history

Verifies that when a user with no transaction data for the last six months asks for a spending trend, the agent displays a helpful empty state message.

Steps:
1. Navigate to the application's login page.
2. Log in with the account 'no-data-user@example.com' and password 'TestPass123'.
3. Navigate to the /app/agent page.
4. Enter 'Show my spending trend for the last 6 months' into the agent input field.
5. Submit the query to the agent.
6. Observe the agent's response area.
7. Verify the presence of an empty state message.
