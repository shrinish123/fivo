---
mode: testing
max_steps: 30
timeout: 300
variables: {}
---

# Cancel the creation of a recurring proposal from the confirmation card

## Step 1
Cancel the creation of a recurring proposal from the confirmation card

Verifies that a user can cancel the recurring proposal flow from the agent's confirmation card, ensuring no recurring payment is created.

Steps:
1. Navigate to ${APP_URL}/app/agent and log in with the test account.
2. In the chat input, type 'Set rent of 28000 as recurring monthly' and submit the message.
3. Verify the **Amount** field on the card is pre-filled with '28000'.
4. Click the **Cancel** button on the **RecurringConfirm** card.

## Step 2
5. Navigate to the recurring payments page at ${APP_URL}/app/recurring.
6. Verify that no new recurring payment for 'rent' with an amount of '28000' appears in the list.
