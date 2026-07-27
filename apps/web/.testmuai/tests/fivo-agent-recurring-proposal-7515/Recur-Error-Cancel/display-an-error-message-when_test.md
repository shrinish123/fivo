---
mode: testing
max_steps: 30
timeout: 300
variables: {}
---

# Display an error message when saving a recurring proposal fails due to a network error

## Step 1
Display an error message when saving a recurring proposal fails due to a network error

Ensures that if a network or server error occurs when committing a new proposal, the user is shown a clear error message and the proposal is not created.

Steps:
1. Navigate to ${APP_URL}/app/agent and log in with the test account.
2. In the chat input, type 'Set rent of 28000 as recurring monthly' and submit the message.
3. Click the **Save** button on the card.
4. Verify that an error message is displayed on or near the card, such as 'Failed to save proposal. Please try again.'
5. Verify the **RecurringConfirm** card remains visible and its fields are still populated.

## Step 2
Navigate to the recurring payments page at ${APP_URL}/app/recurring.
Verify that no new recurring payment for 'rent' has been created.
