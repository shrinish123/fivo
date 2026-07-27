---
mode: testing
max_steps: 30
timeout: 300
variables: {}
---

# Cancel a recurring proposal creation from agent chat

## Step 1
Cancel a recurring proposal creation from agent chat

A user initiates a recurring payment proposal via agent chat and then cancels the action, ensuring no proposal is created.

Steps:
1. Navigate to the agent chat page at `${APP_URL}/app/agent`.
2. In the chat input field, type 'Set rent of 28000 as recurring monthly' and submit.
3. Click the **Cancel** button on the card.

## Step 2
Navigate to the recurring payments page at `${APP_URL}/app/recurring`.
Verify that no new recurring payment for 'Rent' has been created.
