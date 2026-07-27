---
mode: testing
max_steps: 30
timeout: 300
variables: {}
---

# Modify distribution plan to 12 months and verify workspace mirror update

## Step 1
Modify distribution plan to 12 months and verify workspace mirror update

Ensures that when a user modifies the distribution duration on the main card, the workspace mirror updates in real-time, and the modified plan is saved correctly.

Steps:
1. Navigate to ${APP_URL}/login and log in as user@example.com.
2. In the agent chat input, type 'Spread my Apple Store purchase over 6 months' and submit.
3. Drag the **months slider** on the card to the '12' position.
4. Verify the **Months** tile on the 'DistributeConfirm' card updates to '12'.
5. Verify the right-pane Workspace plan details simultaneously update to show a 12-month distribution.
6. Click the **Save** button.

## Step 2
Navigate to the transactions page at ${APP_URL}/app/transactions.
Locate the 'Apple Store' transaction and verify its distribution plan.
